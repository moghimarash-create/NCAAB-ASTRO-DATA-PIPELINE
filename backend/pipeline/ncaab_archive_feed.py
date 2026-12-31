"""Multi-Season Official ESPN Men's College Basketball Division I (`NCAAB`) Schedule & Scoreboard Engine.

Fetches `2022-23` through `2026-27` (Nov 1 .. Apr 10 per season) from ESPN's official keyless D1 scoreboard:
- `https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?groups=50&limit=500&dates=YYYYMMDD`
- Uses `curl_cffi` (`impersonate="chrome"`) with async concurrency (`Semaphore(32)`) and incremental Parquet
  date-cache on `/app/data/ncaab_espn_scoreboard_cache.parquet` so historical dates never re-download while
  recent/today/future dates (`>= today_et - 3 days`) always refresh live.
- Supports:
  * Regular Season + Conference Tournaments (`season.type == 2`, always included)
  * Optional toggle `include_playoffs` for `NCAA Tournament (March Madness) & NIT` (`season.type == 3`)
  * 2-mode Scope Selector (`team_scope`):
    - `KALSHI_D1_MAJOR` (default ~150 major/Kalshi D1 teams: keeps any game where AT LEAST ONE team is in the set)
    - `FULL_D1_ALL` (all 365+ Division I games)
  * Preserves `Is_Neutral_Site` (`0` or `1`) from official ESPN `neutralSite` flag + full venue city/state/country.
"""
from __future__ import annotations

import asyncio
import csv
import datetime as dt
import io
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

from backend.config import (
    DEFAULT_START_SEASON,
    DEFAULT_TEAM_SCOPE,
    normalize_ascii_digits,
    normalize_ncaab_season,
    normalize_team_scope,
    resolve_data_dir,
)
from backend.json_sanitizer import dumps_safe_json
from backend.pipeline.ncaab_venues import (
    is_game_in_team_scope,
    register_or_resolve_espn_team,
    resolve_game_venue,
    resolve_ncaab_team,
)

NY_TZ = ZoneInfo("America/New_York")

ESPN_NCAAB_SCOREBOARD_URL_TEMPLATE = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
    "?groups=50&limit=500&dates={yyyymmdd}"
)

SCOREBOARD_PARQUET_CACHE_FILENAME = "ncaab_espn_scoreboard_cache.parquet"
VENUE_SIDECAR_FILENAME = "ncaab_game_venues_meta.json"

NCAAB_BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

MIN_VALID_NCAAB_SCORE = 20
MAX_VALID_NCAAB_SCORE = 220

NCAAB_GAMES_INPUT_HEADERS: list[str] = [
    "Game_ID",
    "Season",
    "Game_Date_ET",
    "Scheduled_Start_UTC",
    "Away_Team",
    "Home_Team",
    "Away_Score",
    "Home_Score",
    "Game_Status",
    "Neutral_Venue_Override",
]

_SCOREBOARD_CACHE_SCHEMA = pa.schema(
    [
        ("date_yyyymmdd", pa.string()),
        ("season", pa.string()),
        ("events_json", pa.large_string()),
        ("fetched_at", pa.string()),
    ]
)


def validate_ncaab_score(raw: Any) -> int | None:
    """Validate an integer college basketball team score in `[20, 220]`."""
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    s = normalize_ascii_digits(raw)
    if not s or s.upper() in ("PENDING", "N/A", "NA", "NULL", "NONE", "-"):
        return None
    try:
        val = int(round(float(s)))
    except (TypeError, ValueError):
        return None
    if MIN_VALID_NCAAB_SCORE <= val <= MAX_VALID_NCAAB_SCORE:
        return val
    return None


def _infer_season_from_game_id_or_date(game_id: str, game_date_et: dt.date) -> str:
    """Infer NCAAB season `YYYY-YY` from `Game_Date_ET` (college season spans Nov..Apr)."""
    yr = game_date_et.year if game_date_et.month >= 8 else (game_date_et.year - 1)
    return f"{yr:04d}-{(yr + 1) % 100:02d}"


def season_date_window(season_label: str) -> tuple[dt.date, dt.date]:
    """Return official NCAAB season date range `(YYYY-11-01, (YYYY+1)-04-10)`."""
    s_clean = normalize_ncaab_season(season_label, DEFAULT_START_SEASON)
    y1 = int(s_clean[:4])
    return dt.date(y1, 11, 1), dt.date(y1 + 1, 4, 10)


@dataclass
class NCAABGameRecord:
    game_id: str
    season: str
    game_date_et: dt.date
    scheduled_start_utc: dt.datetime
    away_tricode: str
    home_tricode: str
    away_full_name: str
    home_full_name: str
    away_espn_id: str = ""
    home_espn_id: str = ""
    away_score: int | None = None
    home_score: int | None = None
    status_num: int = 1  # 3 = Final (incl. OT), 1 = Scheduled/Pending, 2 = In Progress -> treated as PENDING
    status_text: str = "PENDING"
    is_postseason: bool = False  # True for NCAA Tournament (March Madness) & NIT (ESPN season.type == 3)
    is_neutral: bool = False
    arena_name: str = ""
    arena_city: str = ""
    arena_state: str = ""
    arena_country: str = "USA"
    neutral_venue_override: str = ""

    @property
    def is_final_settled(self) -> bool:
        return (
            self.status_num == 3
            and self.away_score is not None
            and self.home_score is not None
            and self.away_score != self.home_score
            and MIN_VALID_NCAAB_SCORE <= self.away_score <= MAX_VALID_NCAAB_SCORE
            and MIN_VALID_NCAAB_SCORE <= self.home_score <= MAX_VALID_NCAAB_SCORE
        )

    @property
    def is_neutral_site_int(self) -> int:
        return 1 if self.is_neutral else 0

    @property
    def status_label_for_sheet(self) -> str:
        if self.is_final_settled:
            st = (self.status_text or "Final").strip()
            return st if st.lower().startswith("final") else "Final"
        return "PENDING"

    @property
    def scheduled_start_utc_iso(self) -> str:
        utc_dt = (
            self.scheduled_start_utc.replace(tzinfo=dt.timezone.utc)
            if self.scheduled_start_utc.tzinfo is None
            else self.scheduled_start_utc.astimezone(dt.timezone.utc)
        )
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def resolved_neutral_override_cell(self) -> str:
        if self.neutral_venue_override:
            return self.neutral_venue_override
        if self.is_neutral:
            v = resolve_game_venue(
                self.home_tricode,
                season=self.season,
                game_date_et=self.game_date_et,
                is_neutral=True,
                arena_name=self.arena_name,
                arena_city=self.arena_city,
                arena_state=self.arena_state,
                arena_country=self.arena_country,
            )
            return f"{v.arena_name}|{v.arena_city}|{v.arena_state}|{v.lat:.4f}|{v.lon:.4f}|{v.tz}"
        return ""

    def to_input_row_10(self) -> list[Any]:
        return [
            str(self.game_id),
            self.season,
            self.game_date_et.isoformat(),
            self.scheduled_start_utc_iso,
            self.away_tricode,
            self.home_tricode,
            int(self.away_score) if self.is_final_settled and self.away_score is not None else "",
            int(self.home_score) if self.is_final_settled and self.home_score is not None else "",
            self.status_label_for_sheet,
            self.resolved_neutral_override_cell(),
        ]


def _parse_utc_datetime_flexible(raw_utc: str, fallback_et_date: dt.date) -> dt.datetime:
    s = normalize_ascii_digits(raw_utc)
    if s:
        s_iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        try:
            parsed = dt.datetime.fromisoformat(s_iso)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            else:
                parsed = parsed.astimezone(dt.timezone.utc)
            if parsed.hour == 0 and parsed.minute == 0 and parsed.date() == fallback_et_date:
                local_et = dt.datetime(
                    fallback_et_date.year, fallback_et_date.month, fallback_et_date.day, 19, 0, 0, tzinfo=NY_TZ
                )
                return local_et.astimezone(dt.timezone.utc)
            return parsed
        except ValueError:
            pass
    local_et = dt.datetime(
        fallback_et_date.year, fallback_et_date.month, fallback_et_date.day, 19, 0, 0, tzinfo=NY_TZ
    )
    return local_et.astimezone(dt.timezone.utc)


def _load_scoreboard_date_cache(cache_path: Path) -> dict[str, tuple[str, list[dict[str, Any]]]]:
    if not cache_path.is_file():
        return {}
    try:
        tbl = pq.read_table(cache_path)
        dates = tbl.column("date_yyyymmdd").to_pylist()
        seasons = tbl.column("season").to_pylist()
        ev_jsons = tbl.column("events_json").to_pylist()
        out: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        for d_s, s_s, ej in zip(dates, seasons, ev_jsons):
            if d_s and ej:
                out[str(d_s)] = (str(s_s or ""), json.loads(ej))
        return out
    except Exception:
        return {}


def _save_scoreboard_date_cache(cache_path: Path, cache_map: Mapping[str, tuple[str, list[dict[str, Any]]]]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    keys_sorted = sorted(cache_map.keys())
    arrays = [
        pa.array(keys_sorted, type=pa.string()),
        pa.array([cache_map[k][0] for k in keys_sorted], type=pa.string()),
        pa.array([dumps_safe_json(cache_map[k][1]) for k in keys_sorted], type=pa.large_string()),
        pa.array([now_iso] * len(keys_sorted), type=pa.string()),
    ]
    tbl = pa.Table.from_arrays(arrays, schema=_SCOREBOARD_CACHE_SCHEMA)
    tmp = cache_path.with_suffix(".parquet.tmp")
    pq.write_table(tbl, tmp, compression="zstd")
    tmp.replace(cache_path)


def save_venue_sidecar(data_dir: Path, games: Sequence[NCAABGameRecord]) -> None:
    """Persist exact ESPN per-game venue names & neutral flags for lossless roundtrip on alternate campus arenas."""
    p = data_dir / VENUE_SIDECAR_FILENAME
    mapping = {
        g.game_id: {
            "arena_name": g.arena_name,
            "arena_city": g.arena_city,
            "arena_state": g.arena_state,
            "arena_country": g.arena_country,
            "is_neutral": bool(g.is_neutral),
            "is_postseason": bool(g.is_postseason),
            "away_espn_id": g.away_espn_id,
            "home_espn_id": g.home_espn_id,
        }
        for g in games
    }
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(dumps_safe_json(mapping), encoding="utf-8")
    tmp.replace(p)


def load_venue_sidecar(data_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    base = (data_dir or resolve_data_dir()).resolve()
    p = base / VENUE_SIDECAR_FILENAME
    if not p.is_file():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def parse_espn_scoreboard_events(
    events: Sequence[Mapping[str, Any]],
    *,
    season_label: str,
    fallback_date_yyyymmdd: str = "",
) -> list[NCAABGameRecord]:
    """Parse ESPN NCAAB `scoreboard?groups=50` `events` array into `NCAABGameRecord` items."""
    out: list[NCAABGameRecord] = []
    fb_date = (
        dt.date(int(fallback_date_yyyymmdd[:4]), int(fallback_date_yyyymmdd[4:6]), int(fallback_date_yyyymmdd[6:8]))
        if len(fallback_date_yyyymmdd) == 8 and fallback_date_yyyymmdd.isdigit()
        else dt.date(int(season_label[:4]), 11, 15)
    )

    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        gid = str(ev.get("id") or "").strip()
        if not gid:
            continue
        comps = ev.get("competitions") or []
        if not comps or not isinstance(comps[0], Mapping):
            continue
        comp = comps[0]

        st_type = (comp.get("status") or {}).get("type") or {}
        st_name = str(st_type.get("name") or "").strip().upper()
        if st_name in ("STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_ABANDONED", "STATUS_FORFEIT"):
            continue

        season_obj = ev.get("season") if isinstance(ev.get("season"), Mapping) else {}
        stype = int(season_obj.get("type") or 2)
        if stype not in (2, 3):
            # Exclude preseason/exhibition type 1 or off-season type 4
            continue
        is_post = stype == 3

        competitors = comp.get("competitors") or []
        if len(competitors) != 2:
            continue
        home_c = next((c for c in competitors if isinstance(c, Mapping) and c.get("homeAway") == "home"), None)
        away_c = next((c for c in competitors if isinstance(c, Mapping) and c.get("homeAway") == "away"), None)
        if home_c is None or away_c is None:
            continue

        venue_obj = comp.get("venue") if isinstance(comp.get("venue"), Mapping) else {}
        addr_obj = venue_obj.get("address") if isinstance(venue_obj.get("address"), Mapping) else {}
        v_name = str(venue_obj.get("fullName") or "").strip()
        v_city = str(addr_obj.get("city") or "").strip()
        v_state = str(addr_obj.get("state") or "").strip()
        v_country = str(addr_obj.get("country") or "USA").strip()
        is_neut = bool(comp.get("neutralSite"))

        h_tm = home_c.get("team") if isinstance(home_c.get("team"), Mapping) else {}
        a_tm = away_c.get("team") if isinstance(away_c.get("team"), Mapping) else {}

        home_spec = register_or_resolve_espn_team(
            espn_id=str(h_tm.get("id") or ""),
            abbreviation=str(h_tm.get("abbreviation") or ""),
            display_name=str(h_tm.get("displayName") or ""),
            short_name=str(h_tm.get("shortDisplayName") or ""),
            conf_id=str(h_tm.get("conferenceId") or ""),
            fallback_city=v_city if not is_neut else "",
            fallback_state=v_state if not is_neut else "",
        )
        away_spec = register_or_resolve_espn_team(
            espn_id=str(a_tm.get("id") or ""),
            abbreviation=str(a_tm.get("abbreviation") or ""),
            display_name=str(a_tm.get("displayName") or ""),
            short_name=str(a_tm.get("shortDisplayName") or ""),
            conf_id=str(a_tm.get("conferenceId") or ""),
        )

        raw_dt_str = str(comp.get("date") or ev.get("date") or "").strip()
        start_utc = _parse_utc_datetime_flexible(raw_dt_str, fb_date)
        et_date = start_utc.astimezone(NY_TZ).date()

        completed = bool(st_type.get("completed")) or str(st_type.get("state") or "").lower() == "post"
        h_sc = validate_ncaab_score(home_c.get("score")) if completed else None
        a_sc = validate_ncaab_score(away_c.get("score")) if completed else None

        if completed and h_sc is not None and a_sc is not None and h_sc != a_sc:
            st_num = 3
            st_detail = str(st_type.get("shortDetail") or st_type.get("detail") or "Final").strip()
            st_txt = st_detail if st_detail.lower().startswith("final") else "Final"
        else:
            st_num = 1
            st_txt = "PENDING"
            h_sc = None
            a_sc = None

        out.append(
            NCAABGameRecord(
                game_id=gid,
                season=season_label,
                game_date_et=et_date,
                scheduled_start_utc=start_utc,
                away_tricode=away_spec.tricode,
                home_tricode=home_spec.tricode,
                away_full_name=away_spec.full_name,
                home_full_name=home_spec.full_name,
                away_espn_id=away_spec.espn_id,
                home_espn_id=home_spec.espn_id,
                away_score=a_sc,
                home_score=h_sc,
                status_num=st_num,
                status_text=st_txt,
                is_postseason=is_post,
                is_neutral=is_neut,
                arena_name=v_name,
                arena_city=v_city,
                arena_state=v_state,
                arena_country=v_country,
            )
        )
    return out


ESPN_CURL_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


async def fetch_espn_json_resilient_async(
    primary_url: str,
    *,
    curl_session: Any | None,
    httpx_client: Any | None,
    prefer_web_mirror: dict[str, bool],
    timeout: float = 20.0,
    max_attempts: int = 3,
) -> tuple[int, dict[str, Any] | None, str]:
    """Fetch ESPN NCAAB JSON using `curl_cffi(impersonate='chrome')` + `site.web.api.espn.com` mirror + `httpx` fallback.

    Mirrors the production-proven dual-mirror pattern from `NBA-ASTRO-DATA-PIPELINE` and `NCAAB-FUSION-SIGNAL`:
    - When datacenter WAF blocks `site.api.espn.com` (HTTP 403), automatically switches to `site.web.api.espn.com`
      and sets `prefer_web_mirror['active'] = True` so all subsequent requests hit the working mirror first.
    - Preserves `curl_cffi`'s native Chrome `User-Agent` so TLS JA3/HTTP2 fingerprint matches 100%.
    """
    mirror_url = primary_url.replace("://site.api.espn.com/", "://site.web.api.espn.com/")
    if mirror_url != primary_url:
        candidate_urls = [mirror_url, primary_url] if prefer_web_mirror.get("active") else [primary_url, mirror_url]
    else:
        candidate_urls = [primary_url]

    last_code = 0
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        for cand_url in candidate_urls:
            is_mirror = "://site.web.api.espn.com/" in cand_url
            if curl_session is not None:
                try:
                    c_resp = await curl_session.get(cand_url, headers=ESPN_CURL_HEADERS, timeout=timeout)
                    c_code = int(c_resp.status_code)
                    last_code = c_code
                    if c_code == 200:
                        data = c_resp.json()
                        if isinstance(data, dict):
                            if is_mirror:
                                prefer_web_mirror["active"] = True
                            return 200, data, ""
                    if c_code == 404:
                        return 404, None, ""
                except Exception as exc:
                    last_err = f"curl:{type(exc).__name__}"

            if httpx_client is not None:
                try:
                    h_resp = await httpx_client.get(cand_url, headers=NCAAB_BROWSER_HEADERS, timeout=timeout)
                    h_code = int(h_resp.status_code)
                    last_code = h_code
                    if h_code == 200:
                        data = h_resp.json()
                        if isinstance(data, dict):
                            if is_mirror:
                                prefer_web_mirror["active"] = True
                            return 200, data, ""
                    if h_code == 404:
                        return 404, None, ""
                except Exception as exc:
                    last_err = f"httpx:{type(exc).__name__}"

        if attempt < max_attempts:
            await asyncio.sleep(0.45 * attempt)

    return last_code, None, last_err


async def _fetch_espn_dates_async(
    dates_to_fetch: Sequence[tuple[str, str]],
    *,
    concurrency: int = 28,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, tuple[str, list[dict[str, Any]]]]:
    """Fetch `(season_label, YYYYMMDD)` scoreboard JSONs in parallel via `curl_cffi(impersonate='chrome')` + mirror/httpx fallback."""
    if not dates_to_fetch:
        return {}
    sem = asyncio.Semaphore(max(1, int(concurrency)))
    fetched: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    prefer_web_mirror: dict[str, bool] = {"active": True}
    diag_samples: list[str] = []

    import httpx

    curl_cls = None
    try:
        from curl_cffi.requests import AsyncSession as _CurlAsyncSession

        curl_cls = _CurlAsyncSession
    except Exception:
        curl_cls = None

    httpx_limits = httpx.Limits(max_connections=max(36, concurrency + 8), max_keepalive_connections=concurrency)

    async def _run_batches(c_sess: Any | None, hx_client: Any) -> None:
        async def _one(s_lbl: str, ymd: str) -> tuple[str, str, list[dict[str, Any]] | None]:
            url = ESPN_NCAAB_SCOREBOARD_URL_TEMPLATE.format(yyyymmdd=ymd)
            async with sem:
                code, data, err = await fetch_espn_json_resilient_async(
                    url,
                    curl_session=c_sess,
                    httpx_client=hx_client,
                    prefer_web_mirror=prefer_web_mirror,
                    timeout=20.0,
                    max_attempts=3,
                )
            if code == 200 and isinstance(data, Mapping):
                evs = data.get("events")
                return s_lbl, ymd, (list(evs) if isinstance(evs, list) else [])
            if code == 404:
                return s_lbl, ymd, []
            if len(diag_samples) < 3:
                diag_samples.append(f"{ymd}:HTTP_{code}:{err}")
            return s_lbl, ymd, None

        batch_sz = 200
        for i in range(0, len(dates_to_fetch), batch_sz):
            batch = dates_to_fetch[i : i + batch_sz]
            res = await asyncio.gather(*(_one(s, d) for s, d in batch))
            for s_lbl, ymd, evs in res:
                if evs is not None:
                    fetched[ymd] = (s_lbl, evs)
            if log_fn and len(dates_to_fetch) > batch_sz:
                extra = f" | diag={diag_samples[0]}" if (not fetched and diag_samples) else ""
                log_fn(
                    f"  [ESPN NCAAB Scoreboard] دریافت {min(i + len(batch), len(dates_to_fetch)):,}/{len(dates_to_fetch):,} روز تقویم (موفق={len(fetched):,}{extra})..."
                )

    async with httpx.AsyncClient(limits=httpx_limits, follow_redirects=True, timeout=22.0) as hx_client:
        if curl_cls is not None:
            async with curl_cls(impersonate="chrome", max_clients=max(36, concurrency + 8)) as c_sess:
                await _run_batches(c_sess, hx_client)
        else:
            await _run_batches(None, hx_client)

    return fetched


def fetch_multi_season_ncaab_games(
    seasons: Sequence[str],
    *,
    team_scope: str = DEFAULT_TEAM_SCOPE,
    include_playoffs: bool = False,
    data_dir: Path | None = None,
    date_fetcher: Callable[[str], dict[str, Any]] | None = None,
    season_fetcher: Callable[[str], dict[str, Any]] | None = None,
    scoreboard_fetcher: Callable[[], dict[str, Any]] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[NCAABGameRecord], dict[str, Any]]:
    """Fetch & merge multi-season NCAAB D1 games (`Final` + `OT` + `PENDING`) with incremental Parquet caching."""
    t0 = time.monotonic()
    base_dir = (data_dir or resolve_data_dir()).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    cache_path = base_dir / SCOREBOARD_PARQUET_CACHE_FILENAME

    norm_scope = normalize_team_scope(team_scope, DEFAULT_TEAM_SCOPE)
    norm_seasons = [normalize_ncaab_season(s) for s in seasons]

    all_season_dates: list[tuple[str, str, dt.date]] = []
    for s_clean in norm_seasons:
        d_start, d_end = season_date_window(s_clean)
        cur = d_start
        while cur <= d_end:
            all_season_dates.append((s_clean, cur.strftime("%Y%m%d"), cur))
            cur += dt.timedelta(days=1)

    events_by_ymd: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    if season_fetcher is not None:
        for s_clean in norm_seasons:
            payload = season_fetcher(s_clean) or {}
            evs = payload.get("events") if isinstance(payload, Mapping) else []
            events_by_ymd[f"SEASON_{s_clean}"] = (s_clean, list(evs) if isinstance(evs, list) else [])
    elif date_fetcher is not None:
        for s_clean, ymd, _d_obj in all_season_dates:
            payload = date_fetcher(ymd) or {}
            evs = payload.get("events") if isinstance(payload, Mapping) else []
            events_by_ymd[ymd] = (s_clean, list(evs) if isinstance(evs, list) else [])
    else:
        cached_map = _load_scoreboard_date_cache(cache_path)
        today_et = dt.datetime.now(NY_TZ).date()
        refresh_cutoff = today_et - dt.timedelta(days=3)

        missing_or_live: list[tuple[str, str]] = []
        for s_clean, ymd, d_obj in all_season_dates:
            if ymd not in cached_map:
                missing_or_live.append((s_clean, ymd))
            elif refresh_cutoff <= d_obj <= (today_et + dt.timedelta(days=14)):
                missing_or_live.append((s_clean, ymd))

        if missing_or_live:
            if log_fn:
                log_fn(
                    f"  [NCAAB Archive] همگام‌سازی {len(missing_or_live):,} روز از ESPN D1 (`groups=50` · کش قبلی={len(cached_map):,} روز)..."
                )
            newly_fetched = asyncio.run(_fetch_espn_dates_async(missing_or_live, concurrency=32, log_fn=log_fn))
            merged_cache = dict(cached_map)
            if newly_fetched:
                merged_cache.update(newly_fetched)
                _save_scoreboard_date_cache(cache_path, merged_cache)
            events_by_ymd = {ymd: merged_cache[ymd] for _s, ymd, _d in all_season_dates if ymd in merged_cache}
        else:
            if log_fn:
                log_fn(f"  [NCAAB Archive] بارگذاری فوری ۱۰۰٪ از کش Parquet ({len(all_season_dates):,} روز تقویم)...")
            events_by_ymd = {ymd: cached_map[ymd] for _s, ymd, _d in all_season_dates if ymd in cached_map}

    by_gid: dict[str, NCAABGameRecord] = {}
    full_d1_total = 0

    for ymd_key, (s_lbl, ev_list) in events_by_ymd.items():
        fb_ymd = ymd_key if len(ymd_key) == 8 and ymd_key.isdigit() else ""
        parsed_records = parse_espn_scoreboard_events(ev_list, season_label=s_lbl, fallback_date_yyyymmdd=fb_ymd)
        for g in parsed_records:
            if g.is_postseason and not include_playoffs:
                continue
            # Ensure date falls within requested season window Nov 1 .. Apr 10
            d0, d1 = season_date_window(g.season)
            if not (d0 <= g.game_date_et <= d1):
                continue
            full_d1_total += 1
            h_spec = resolve_ncaab_team(g.home_tricode)
            a_spec = resolve_ncaab_team(g.away_tricode)
            if not is_game_in_team_scope(h_spec, a_spec, norm_scope):
                continue
            prev = by_gid.get(g.game_id)
            if prev is None or (g.is_final_settled and not prev.is_final_settled):
                by_gid[g.game_id] = g

    ordered = sorted(
        by_gid.values(),
        key=lambda g: (g.game_date_et.isoformat(), g.scheduled_start_utc_iso, g.game_id),
    )
    if not ordered and season_fetcher is None and date_fetcher is None:
        if cache_path.is_file():
            cache_path.unlink(missing_ok=True)
        raise RuntimeError("هیچ مسابقه معتبری از فید ESPN NCAAB دریافت نشد؛ کش موقت پاک‌سازی شد، لطفاً مجدداً اجرا کنید.")
    save_venue_sidecar(base_dir, ordered)

    per_season_summary: dict[str, dict[str, int]] = {
        s: {"total": 0, "settled": 0, "pending": 0, "neutral": 0, "postseason": 0}
        for s in norm_seasons
    }
    settled_total = 0
    pending_total = 0
    neutral_total = 0
    postseason_total = 0
    settled_dates: list[str] = []

    for g in ordered:
        b = per_season_summary.setdefault(
            g.season,
            {"total": 0, "settled": 0, "pending": 0, "neutral": 0, "postseason": 0},
        )
        b["total"] += 1
        if g.is_final_settled:
            b["settled"] += 1
            settled_total += 1
            settled_dates.append(g.game_date_et.isoformat())
        else:
            b["pending"] += 1
            pending_total += 1
        if g.is_neutral:
            b["neutral"] += 1
            neutral_total += 1
        if g.is_postseason:
            b["postseason"] += 1
            postseason_total += 1

    dur = round(time.monotonic() - t0, 3)
    summary = {
        "seasons": norm_seasons,
        "teamScope": norm_scope,
        "includePlayoffs": bool(include_playoffs),
        "totalGames": len(ordered),
        "fullD1ScannedGames": full_d1_total,
        "settledGames": settled_total,
        "pendingGames": pending_total,
        "neutralGames": neutral_total,
        "postseasonGames": postseason_total,
        "firstDate": ordered[0].game_date_et.isoformat() if ordered else None,
        "lastDate": ordered[-1].game_date_et.isoformat() if ordered else None,
        "lastSettledDate": max(settled_dates) if settled_dates else None,
        "perSeason": per_season_summary,
        "durationSec": dur,
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if log_fn:
        log_fn(
            f"  [NCAAB Archive · {norm_scope}] جمع‌بندی در {dur:.2f}s: کل={len(ordered):,} بازی "
            f"(Final={settled_total:,} | PENDING={pending_total:,} | Neutral={neutral_total:,})"
        )
    return ordered, summary


def games_to_input_sheet_matrix(games: Sequence[NCAABGameRecord]) -> list[list[Any]]:
    """Convert `NCAABGameRecord` list to the exact 10-column `NCAAB_Games_Input` 2D matrix."""
    ordered = sorted(
        games,
        key=lambda g: (g.game_date_et.isoformat(), g.scheduled_start_utc_iso, g.game_id),
    )
    return [list(NCAAB_GAMES_INPUT_HEADERS), *(g.to_input_row_10() for g in ordered)]


def _parse_et_date_cell(raw: Any) -> dt.date | None:
    s = normalize_ascii_digits(raw)
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d"):
        try:
            cand = s[:10] if ("-" in s and len(s) >= 10) else s
            return dt.datetime.strptime(cand, fmt).date()
        except ValueError:
            continue
    return None


def parse_input_sheet_matrix(
    rows: Sequence[Sequence[Any]],
    *,
    data_dir: Path | None = None,
) -> list[NCAABGameRecord]:
    """Parse the 10-column `NCAAB_Games_Input` matrix into `NCAABGameRecord`s with sidecar venue restoration."""
    if not rows or len(rows) < 2:
        raise ValueError("تب ورودی NCAAB_Games_Input خالی است یا ردیف مسابقه‌ای ندارد.")

    sidecar = load_venue_sidecar(data_dir)
    hdr = [re.sub(r"[^a-z0-9]", "", str(c or "").strip().lower()) for c in rows[0]]

    def _col(names: Sequence[str], fallback: int) -> int:
        for nm in names:
            if nm in hdr:
                return hdr.index(nm)
        return fallback

    idx_gid = _col(("gameid", "id"), 0)
    idx_season = _col(("season",), 1)
    idx_date_et = _col(("gamedateet", "dateet", "date"), 2)
    idx_start_utc = _col(("scheduledstartutc", "startutc", "tipoffutc", "datetimeutc"), 3)
    idx_away = _col(("awayteam", "away", "awaytricode", "visitor"), 4)
    idx_home = _col(("hometeam", "home", "hometricode"), 5)
    idx_away_sc = _col(("awayscore", "visitorscore", "openprice"), 6)
    idx_home_sc = _col(("homescore", "closeprice"), 7)
    idx_status = _col(("gamestatus", "status"), 8)
    idx_override = _col(("neutralvenueoverride", "venueoverride", "neutralvenue"), 9)

    by_gid: dict[str, NCAABGameRecord] = {}
    for row_num, raw_r in enumerate(rows[1:], start=2):
        if not any(str(c or "").strip() for c in raw_r):
            continue

        def _get(i: int) -> str:
            return str(raw_r[i] if 0 <= i < len(raw_r) and raw_r[i] is not None else "").strip()

        et_date = _parse_et_date_cell(_get(idx_date_et))
        if et_date is None:
            continue

        away_raw = _get(idx_away)
        home_raw = _get(idx_home)
        if not away_raw or not home_raw:
            continue

        away_spec = resolve_ncaab_team(away_raw)
        home_spec = resolve_ncaab_team(home_raw)

        raw_gid = normalize_ascii_digits(_get(idx_gid)).lstrip("'")
        if not raw_gid:
            gid = f"CUSTOM_{et_date.strftime('%Y%m%d')}_{away_spec.tricode}_{home_spec.tricode}"
        else:
            gid = raw_gid

        season_raw = _get(idx_season)
        inferred_s = _infer_season_from_game_id_or_date(gid, et_date)
        season_clean = normalize_ncaab_season(season_raw, inferred_s) if season_raw else inferred_s

        utc_raw = _get(idx_start_utc)
        start_utc = _parse_utc_datetime_flexible(utc_raw, et_date)

        a_sc = validate_ncaab_score(_get(idx_away_sc))
        h_sc = validate_ncaab_score(_get(idx_home_sc))
        status_raw = _get(idx_status)
        st_up = status_raw.upper()

        if a_sc is not None and h_sc is not None and a_sc != h_sc and st_up != "PENDING":
            st_num = 3
            st_txt = status_raw if status_raw.lower().startswith("final") else "Final"
        else:
            st_num = 1
            st_txt = "PENDING"
            a_sc = None
            h_sc = None

        override_val = _get(idx_override)
        sc_meta = sidecar.get(gid) or {}
        is_neut = bool(override_val) or bool(sc_meta.get("is_neutral"))

        rec = NCAABGameRecord(
            game_id=gid,
            season=season_clean,
            game_date_et=et_date,
            scheduled_start_utc=start_utc,
            away_tricode=away_spec.tricode,
            home_tricode=home_spec.tricode,
            away_full_name=away_spec.full_name,
            home_full_name=home_spec.full_name,
            away_espn_id=str(sc_meta.get("away_espn_id") or away_spec.espn_id),
            home_espn_id=str(sc_meta.get("home_espn_id") or home_spec.espn_id),
            away_score=a_sc,
            home_score=h_sc,
            status_num=st_num,
            status_text=st_txt,
            is_postseason=bool(sc_meta.get("is_postseason")),
            is_neutral=is_neut,
            arena_name=str(sc_meta.get("arena_name") or ""),
            arena_city=str(sc_meta.get("arena_city") or ""),
            arena_state=str(sc_meta.get("arena_state") or ""),
            arena_country=str(sc_meta.get("arena_country") or "USA"),
            neutral_venue_override=override_val,
        )
        by_gid[gid] = rec

    ordered = sorted(
        by_gid.values(),
        key=lambda g: (g.game_date_et.isoformat(), g.scheduled_start_utc_iso, g.game_id),
    )
    if not ordered:
        raise ValueError("هیچ ردیف مسابقه معتبری در NCAAB_Games_Input یافت نشد.")
    return ordered


def parse_uploaded_games_bytes(
    file_bytes: bytes,
    filename: str,
    *,
    data_dir: Path | None = None,
) -> list[NCAABGameRecord]:
    """Parse an uploaded `.csv` or `.xlsx` `NCAAB_Games_Input` file into `NCAABGameRecord`s."""
    low = (filename or "").strip().lower()
    if low.endswith((".xlsx", ".xlsm")):
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        ws = (
            wb["NCAAB_Games_Input"]
            if "NCAAB_Games_Input" in wb.sheetnames
            else wb[wb.sheetnames[0]]
        )
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        return parse_input_sheet_matrix(rows, data_dir=data_dir)

    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows_csv = [list(r) for r in reader]
    return parse_input_sheet_matrix(rows_csv, data_dir=data_dir)
