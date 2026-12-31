"""5-Season Official ESPN NCAAB Boxscore Incremental Parquet Cache & Live Rosters/Injuries Layer.

Strict Zero Data Leakage (`game_date_et < Target_Date_ET`) & Resumable Parquet Cache (`/app/data/ncaab_boxscores.parquet`):
1. Historical Boxscores:
   - Fetched in parallel via `curl_cffi` (`impersonate="chrome"`) from:
     `https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={event_id}`
   - Persisted incrementally with chunked checkpoints into `/app/data/ncaab_boxscores.parquet` so repeat runs
     or interrupted runs resume instantaneously without re-downloading cached `Final` games.
   - Preserves exact `raw_jersey_str` (`"0"` vs `"00"` vs `"1".."99"`), `pregame_status` (`ACTIVE` / `INACTIVE`),
     and `minutes_played`.
2. Live Rosters & Injuries for `PENDING` Games:
   - Fetches `https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries`
   - Fetches `summary?event={event_id}` for today's & upcoming `PENDING` games to extract per-game `injuries`
   - Fetches active team rosters (`teams/{espn_id}/roster`) for teams in `PENDING` games & `KALSHI_D1_MAJOR` teams,
     excluding definite `Out` / `Suspension` players.
3. Strict Zero-Leakage `< Game_Date_ET` `PreGame_MPG` Top-12 Selection:
   - NEVER uses `minutes_played` from the target game itself (`game_date_et == Target_Date_ET`).
   - Clean fallback for Opening Night / Week 1 (`1.0` / `5.0` min floor) and non-D1 guest opponents
     (`historical_team_fallback` or `club_fallback_no_roster_cache` using `SCENARIO_C` without ever crashing).
"""
from __future__ import annotations

import asyncio
import bisect
import datetime as dt
import json
import re
import time
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from backend.config import resolve_data_dir
from backend.json_sanitizer import dumps_safe_json
from backend.pipeline.ncaab_archive_feed import NCAAB_BROWSER_HEADERS, NCAABGameRecord
from backend.pipeline.ncaab_venues import (
    NCAAB_D1_TEAMS,
    NCAAB_TEAMS_BY_ESPN_ID,
    NCAAB_TEAMS_BY_TRICODE,
    register_or_resolve_espn_team,
    resolve_ncaab_team,
)

NY_TZ = ZoneInfo("America/New_York")

ESPN_NCAAB_SUMMARY_URL_TEMPLATE = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={game_id}"
)
ESPN_NCAAB_TEAM_ROSTER_URL_TEMPLATE = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams/{espn_id}/roster"
)
ESPN_NCAAB_INJURIES_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries"
)

BOXSCORE_CACHE_FILENAME = "ncaab_boxscores.parquet"
LIVE_ROSTERS_INJURIES_FILENAME = "ncaab_live_rosters_injuries.json"

BOXSCORE_PARQUET_COLUMNS: tuple[str, ...] = (
    "game_id",
    "game_date_et",
    "season",
    "team_tricode",
    "person_id",
    "player_name",
    "raw_jersey_str",
    "pregame_status",
    "minutes_played",
)

BOXSCORE_ARROW_SCHEMA = pa.schema(
    [
        ("game_id", pa.string()),
        ("game_date_et", pa.string()),
        ("season", pa.string()),
        ("team_tricode", pa.string()),
        ("person_id", pa.string()),
        ("player_name", pa.string()),
        ("raw_jersey_str", pa.string()),
        ("pregame_status", pa.string()),
        ("minutes_played", pa.float64()),
    ]
)

_EXTENDED_LATIN_FOLD = str.maketrans(
    {
        "Đ": "D",
        "đ": "d",
        "Ł": "L",
        "ł": "l",
        "Ø": "O",
        "ø": "o",
        "ß": "ss",
        "Æ": "AE",
        "æ": "ae",
        "Œ": "OE",
        "œ": "oe",
    }
)

_ISO_MINUTES_RE = re.compile(
    r"^PT(?:(?P<hours>\d+(?:\.\d+)?)H)?(?:(?P<mins>\d+(?:\.\d+)?)M)?(?:(?P<secs>\d+(?:\.\d+)?)S)?$",
    re.IGNORECASE,
)
_ESPN_PLAYER_ID_HREF_RE = re.compile(r"/id/(\d+)")
_NAME_SUFFIX_RE = re.compile(r"\b(?:jr|sr|ii|iii|iv|v)\b\.?$", re.IGNORECASE)


def normalize_player_name_ascii(raw_name: str | None) -> str:
    """Normalize player name via Unicode `NFKD` to clean standard ASCII Latin characters."""
    if not raw_name:
        return ""
    folded = str(raw_name).translate(_EXTENDED_LATIN_FOLD)
    decomposed = unicodedata.normalize("NFKD", folded)
    ascii_chars = [
        ch
        for ch in decomposed
        if not unicodedata.combining(ch) and 32 <= ord(ch) < 127
    ]
    return " ".join("".join(ascii_chars).split())


def player_name_lookup_key(raw_name: str | None) -> str:
    asc = normalize_player_name_ascii(raw_name).lower()
    if not asc:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", "", asc)
    return " ".join(cleaned.split())


def player_name_base_key(raw_name: str | None) -> str:
    k = player_name_lookup_key(raw_name)
    if not k:
        return ""
    return _NAME_SUFFIX_RE.sub("", k).strip()


def parse_iso_minutes_to_float(raw_minutes: Any) -> float:
    """Convert ESPN `MM`, `MM:SS`, ISO duration (`PT34M12S`), or numeric minutes to decimal minutes."""
    if raw_minutes is None or isinstance(raw_minutes, bool):
        return 0.0
    if isinstance(raw_minutes, (int, float)):
        return round(max(0.0, float(raw_minutes)), 4)
    s = str(raw_minutes).strip()
    if not s or s.upper() in ("", "NONE", "NULL", "DNP", "N/A", "-", "--"):
        return 0.0
    m_iso = _ISO_MINUTES_RE.match(s)
    if m_iso:
        hrs = float(m_iso.group("hours") or 0.0)
        mins = float(m_iso.group("mins") or 0.0)
        secs = float(m_iso.group("secs") or 0.0)
        if hrs == 0.0 and mins == 0.0 and secs == 0.0 and s.upper() == "PT":
            return 0.0
        return round(max(0.0, hrs * 60.0 + mins + secs / 60.0), 4)
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 2:
                return round(max(0.0, float(parts[0]) + float(parts[1]) / 60.0), 4)
            if len(parts) == 3:
                return round(max(0.0, float(parts[0]) * 60.0 + float(parts[1]) + float(parts[2]) / 60.0), 4)
        except ValueError:
            return 0.0
    try:
        return round(max(0.0, float(s)), 4)
    except ValueError:
        return 0.0


def normalize_raw_jersey_str(raw_jersey: Any) -> str:
    """Preserve exact jersey string (`"0"` and `"00"` remain distinct!)."""
    if raw_jersey is None or isinstance(raw_jersey, bool):
        return ""
    s = str(raw_jersey).strip().lstrip("#")
    if not s or s.upper() in ("NONE", "NULL", "N/A", "-"):
        return ""
    if s in ("0", "00"):
        return s
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".", 1)[0]
    return s


def map_espn_team_to_tricode(
    *,
    abbr: Any = None,
    team_id: Any = None,
    display_name: Any = None,
) -> str | None:
    if team_id is not None:
        tid_s = str(team_id).strip()
        if tid_s and tid_s in NCAAB_TEAMS_BY_ESPN_ID:
            return NCAAB_TEAMS_BY_ESPN_ID[tid_s].tricode
    if abbr is not None:
        ab_up = str(abbr).strip().upper()
        if ab_up and ab_up in NCAAB_TEAMS_BY_TRICODE:
            return ab_up
    if display_name is not None or abbr is not None:
        spec = register_or_resolve_espn_team(
            espn_id=str(team_id or "") or None,
            abbreviation=str(abbr or "") or None,
            display_name=str(display_name or abbr or "") or None,
        )
        return spec.tricode
    return None


def is_definite_out_or_suspension(
    status_raw: Any,
    *,
    type_name: Any = None,
    type_abbr: Any = None,
    type_desc: Any = None,
) -> tuple[bool, str]:
    tokens = [
        str(status_raw or "").strip().upper(),
        str(type_name or "").strip().upper(),
        str(type_desc or "").strip().upper(),
    ]
    abbr_up = str(type_abbr or "").strip().upper()
    for tok in tokens:
        if "SUSPEN" in tok:
            return True, "SUSPENSION"
    if abbr_up in ("SUSP", "SUS"):
        return True, "SUSPENSION"
    for tok in tokens:
        if tok in ("OUT", "INJURY_STATUS_OUT", "O", "OUT FOR SEASON", "INACTIVE", "REDSHIRT"):
            return True, "OUT"
    if abbr_up == "O":
        return True, "OUT"
    return False, ""


def _previous_ncaab_season(season_label: str) -> str:
    m = re.match(r"^(\d{4})[-/]", str(season_label or "").strip())
    if not m:
        return ""
    prev_y = int(m.group(1)) - 1
    return f"{prev_y:04d}-{(prev_y + 1) % 100:02d}"


def _extract_espn_athlete_id(athlete_obj: Mapping[str, Any]) -> str:
    raw_id = athlete_obj.get("id")
    if raw_id is not None and str(raw_id).strip():
        return str(raw_id).strip()
    for lnk in athlete_obj.get("links") or []:
        if isinstance(lnk, Mapping):
            href = str(lnk.get("href") or "")
            m = _ESPN_PLAYER_ID_HREF_RE.search(href)
            if m:
                return m.group(1)
    return ""


def extract_boxscore_player_rows(
    payload: Mapping[str, Any],
    *,
    game_id: str,
    game_date_et: str,
    season: str,
    fallback_home_tricode: str = "",
    fallback_away_tricode: str = "",
) -> list[dict[str, Any]]:
    """Extract standardized player rows from ESPN NCAAB `summary?event={game_id}` JSON (or legacy CDN boxscore)."""
    # 1. ESPN NCAAB `summary?event=...` schema (`boxscore.players`)
    box_obj = payload.get("boxscore")
    if isinstance(box_obj, Mapping) and isinstance(box_obj.get("players"), list):
        rows_out: list[dict[str, Any]] = []
        players_teams = box_obj.get("players") or []
        for idx_side, team_blk in enumerate(players_teams):
            if not isinstance(team_blk, Mapping):
                continue
            t_meta = team_blk.get("team") if isinstance(team_blk.get("team"), Mapping) else {}
            fb_tri = (
                fallback_away_tricode
                if idx_side == 0 and fallback_away_tricode
                else (fallback_home_tricode if idx_side == 1 else "")
            )
            tri = (
                map_espn_team_to_tricode(
                    abbr=t_meta.get("abbreviation"),
                    team_id=t_meta.get("id"),
                    display_name=t_meta.get("displayName"),
                )
                or fb_tri
            )
            if not tri:
                continue

            seen_pids: set[str] = set()
            for stat_grp in team_blk.get("statistics") or []:
                if not isinstance(stat_grp, Mapping):
                    continue
                col_names = [str(x or "").strip().upper() for x in (stat_grp.get("names") or stat_grp.get("labels") or [])]
                min_idx = col_names.index("MIN") if "MIN" in col_names else 0
                for ath_entry in stat_grp.get("athletes") or []:
                    if not isinstance(ath_entry, Mapping):
                        continue
                    ath = ath_entry.get("athlete") if isinstance(ath_entry.get("athlete"), Mapping) else {}
                    full_name = str(
                        ath.get("displayName")
                        or ath.get("fullName")
                        or ath.get("shortName")
                        or ""
                    ).strip()
                    if not full_name:
                        continue
                    pid = _extract_espn_athlete_id(ath) or f"NAME:{player_name_lookup_key(full_name)}"
                    if pid in seen_pids:
                        continue
                    seen_pids.add(pid)

                    dnp = bool(ath_entry.get("didNotPlay"))
                    stats_arr = ath_entry.get("stats") if isinstance(ath_entry.get("stats"), list) else []
                    mins_raw = stats_arr[min_idx] if (not dnp and min_idx < len(stats_arr)) else 0.0
                    mins_val = parse_iso_minutes_to_float(mins_raw) if not dnp else 0.0
                    pregame_status = "INACTIVE" if dnp else "ACTIVE"
                    raw_jersey = normalize_raw_jersey_str(ath.get("jersey"))

                    rows_out.append(
                        {
                            "game_id": str(game_id),
                            "game_date_et": str(game_date_et)[:10],
                            "season": str(season),
                            "team_tricode": tri,
                            "person_id": pid,
                            "player_name": full_name,
                            "raw_jersey_str": raw_jersey,
                            "pregame_status": pregame_status,
                            "minutes_played": float(mins_val),
                        }
                    )
        if rows_out:
            return rows_out

    # 2. Fallback support for test fixtures formatted with `game.homeTeam / awayTeam`
    game_obj = payload.get("game")
    if isinstance(game_obj, Mapping):
        rows_compat: list[dict[str, Any]] = []
        for side_key, fb_tri in (("homeTeam", fallback_home_tricode), ("awayTeam", fallback_away_tricode)):
            t_obj = game_obj.get(side_key)
            if not isinstance(t_obj, Mapping):
                continue
            tri = str(t_obj.get("teamTricode") or fb_tri or "").strip().upper()
            if not tri:
                continue
            seen_pids_c: set[str] = set()
            for p in t_obj.get("players") or []:
                if not isinstance(p, Mapping):
                    continue
                full_name = str(p.get("name") or f"{p.get('firstName') or ''} {p.get('familyName') or ''}").strip()
                if not full_name:
                    continue
                pid = str(p.get("personId") or f"NAME:{player_name_lookup_key(full_name)}").strip()
                if pid in seen_pids_c:
                    continue
                seen_pids_c.add(pid)
                raw_status = str(p.get("status") or "ACTIVE").strip().upper()
                pregame_status = "ACTIVE" if raw_status == "ACTIVE" else "INACTIVE"
                stats = p.get("statistics") if isinstance(p.get("statistics"), Mapping) else {}
                mins_val = parse_iso_minutes_to_float(stats.get("minutes")) if pregame_status == "ACTIVE" else 0.0
                rows_compat.append(
                    {
                        "game_id": str(game_id),
                        "game_date_et": str(game_date_et)[:10],
                        "season": str(season),
                        "team_tricode": tri,
                        "person_id": pid,
                        "player_name": full_name,
                        "raw_jersey_str": normalize_raw_jersey_str(p.get("jerseyNum")),
                        "pregame_status": pregame_status,
                        "minutes_played": float(mins_val),
                    }
                )
        return rows_compat

    return []


def load_boxscores_parquet_rows(parquet_path: Path) -> list[dict[str, Any]]:
    """Load all cached player boxscore rows from `/app/data/ncaab_boxscores.parquet`."""
    if not parquet_path.is_file():
        return []
    tbl = pq.read_table(parquet_path)
    cols = {name: tbl.column(name).to_pylist() for name in tbl.column_names}
    n = tbl.num_rows
    out: list[dict[str, Any]] = []
    for i in range(n):
        out.append(
            {
                "game_id": str(cols["game_id"][i] or ""),
                "game_date_et": str(cols["game_date_et"][i] or ""),
                "season": str(cols["season"][i] or ""),
                "team_tricode": str(cols["team_tricode"][i] or ""),
                "person_id": str(cols["person_id"][i] or ""),
                "player_name": str(cols["player_name"][i] or ""),
                "raw_jersey_str": "" if cols["raw_jersey_str"][i] is None else str(cols["raw_jersey_str"][i]),
                "pregame_status": str(cols["pregame_status"][i] or "INACTIVE"),
                "minutes_played": float(cols["minutes_played"][i] or 0.0),
            }
        )
    return out


def save_boxscores_parquet_rows(parquet_path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    """Atomically write deduplicated `(game_id, team_tricode, person_id)` rows to `/app/data/ncaab_boxscores.parquet`."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    dedup: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for r in rows:
        key = (
            str(r.get("game_id") or ""),
            str(r.get("team_tricode") or ""),
            str(r.get("person_id") or ""),
        )
        if key[0] and key[1] and key[2]:
            dedup[key] = r

    ordered = sorted(
        dedup.values(),
        key=lambda r: (
            str(r.get("game_date_et") or ""),
            str(r.get("game_id") or ""),
            str(r.get("team_tricode") or ""),
            str(r.get("person_id") or ""),
        ),
    )
    arrays = [
        pa.array([str(r.get("game_id") or "") for r in ordered], type=pa.string()),
        pa.array([str(r.get("game_date_et") or "") for r in ordered], type=pa.string()),
        pa.array([str(r.get("season") or "") for r in ordered], type=pa.string()),
        pa.array([str(r.get("team_tricode") or "") for r in ordered], type=pa.string()),
        pa.array([str(r.get("person_id") or "") for r in ordered], type=pa.string()),
        pa.array([str(r.get("player_name") or "") for r in ordered], type=pa.string()),
        pa.array(
            ["" if r.get("raw_jersey_str") is None else str(r.get("raw_jersey_str")) for r in ordered],
            type=pa.string(),
        ),
        pa.array([str(r.get("pregame_status") or "INACTIVE") for r in ordered], type=pa.string()),
        pa.array([float(r.get("minutes_played") or 0.0) for r in ordered], type=pa.float64()),
    ]
    tbl = pa.Table.from_arrays(arrays, schema=BOXSCORE_ARROW_SCHEMA)
    tmp = parquet_path.with_suffix(".parquet.tmp")
    pq.write_table(tbl, tmp, compression="zstd")
    tmp.replace(parquet_path)


def _read_cached_boxscore_game_ids(parquet_path: Path) -> set[str]:
    if not parquet_path.is_file():
        return set()
    tbl = pq.read_table(parquet_path, columns=["game_id"])
    return {str(x) for x in tbl.column("game_id").to_pylist() if x}


async def _fetch_json_with_retry_async(
    url: str,
    *,
    curl_session: Any | None,
    httpx_client: Any | None = None,
    headers: dict[str, str],
    timeout: float = 22.0,
    max_attempts: int = 3,
) -> tuple[int, dict[str, Any] | None]:
    for attempt in range(1, max_attempts + 1):
        if curl_session is not None:
            try:
                resp = await curl_session.get(url, headers=headers, timeout=timeout)
                code = int(resp.status_code)
                if code == 200:
                    return 200, resp.json()
                if code == 404:
                    return 404, None
                if code not in (403, 408, 429, 500, 502, 503, 504):
                    return code, None
            except Exception:
                pass
        if httpx_client is not None:
            try:
                h_resp = await httpx_client.get(url, headers=headers, timeout=timeout)
                h_code = int(h_resp.status_code)
                if h_code == 200:
                    return 200, h_resp.json()
                if h_code == 404:
                    return 404, None
                if h_code not in (403, 408, 429, 500, 502, 503, 504):
                    return h_code, None
            except Exception:
                pass
        if attempt < max_attempts:
            await asyncio.sleep(0.55 * attempt)
    return 0, None


async def sync_boxscores_incremental_async(
    games: Sequence[NCAABGameRecord],
    *,
    data_dir: Path | None = None,
    concurrency: int = 44,
    checkpoint_every: int = 1000,
    boxscore_fetcher: Callable[[str], dict[str, Any] | None] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Incrementally download missing `Final` NCAAB boxscores from ESPN `summary?event={id}` into `/app/data/ncaab_boxscores.parquet`."""
    t0 = time.monotonic()
    base_dir = (data_dir or resolve_data_dir()).resolve()
    parquet_path = base_dir / BOXSCORE_CACHE_FILENAME

    final_games = [g for g in games if g.is_final_settled]
    cached_ids = _read_cached_boxscore_game_ids(parquet_path)
    missing_games = [g for g in final_games if g.game_id not in cached_ids]

    if not missing_games:
        total_rows = pq.read_metadata(parquet_path).num_rows if parquet_path.is_file() else 0
        dur = round(time.monotonic() - t0, 3)
        if log_fn:
            log_fn(
                f"  [NCAAB Boxscore Cache] ۱۰۰٪ به‌روز — تمام {len(final_games):,} بازی Final در ncaab_boxscores.parquet کش شده‌اند ({dur:.2f}s)."
            )
        return {
            "parquetPath": str(parquet_path),
            "totalFinalGames": len(final_games),
            "cachedGamesBefore": len(cached_ids),
            "newlyFetchedGames": 0,
            "missingOrUnavailableGames": 0,
            "cachedGamesAfter": len(cached_ids),
            "totalPlayerRows": int(total_rows),
            "durationSec": dur,
        }

    if log_fn:
        log_fn(
            f"  [NCAAB Boxscore Sync] دانلود افزایشی {len(missing_games):,} باکس‌اسکور جدید از ESPN summary "
            f"(از مجموع {len(final_games):,} بازی Final · Semaphore={concurrency})..."
        )

    existing_rows = load_boxscores_parquet_rows(parquet_path)
    new_rows: list[dict[str, Any]] = []
    fetched_games = 0
    failed_games = 0

    if boxscore_fetcher is not None:
        for g in missing_games:
            payload = boxscore_fetcher(g.game_id)
            if isinstance(payload, Mapping):
                extracted = extract_boxscore_player_rows(
                    payload,
                    game_id=g.game_id,
                    game_date_et=g.game_date_et.isoformat(),
                    season=g.season,
                    fallback_home_tricode=g.home_tricode,
                    fallback_away_tricode=g.away_tricode,
                )
                if extracted:
                    new_rows.extend(extracted)
                    fetched_games += 1
                else:
                    failed_games += 1
            else:
                failed_games += 1
    else:
        import httpx
        from backend.pipeline.ncaab_archive_feed import fetch_espn_json_resilient_async

        curl_cls = None
        try:
            from curl_cffi.requests import AsyncSession as _CurlAsyncSession

            curl_cls = _CurlAsyncSession
        except Exception:
            curl_cls = None

        sem = asyncio.Semaphore(max(1, int(concurrency)))
        chunk_sz = max(100, int(checkpoint_every))
        prefer_web_mirror: dict[str, bool] = {"active": True}
        hx_limits = httpx.Limits(max_connections=max(56, concurrency + 12), max_keepalive_connections=concurrency)

        async def _run_boxscore_chunks(c_sess: Any | None, hx_client: Any) -> None:
            nonlocal fetched_games, failed_games

            async def _fetch_one(g: NCAABGameRecord) -> tuple[str, list[dict[str, Any]]]:
                url = ESPN_NCAAB_SUMMARY_URL_TEMPLATE.format(game_id=g.game_id)
                async with sem:
                    code, payload, _err = await fetch_espn_json_resilient_async(
                        url,
                        curl_session=c_sess,
                        httpx_client=hx_client,
                        prefer_web_mirror=prefer_web_mirror,
                        timeout=20.0,
                        max_attempts=3,
                    )
                if code == 200 and isinstance(payload, Mapping):
                    rows_g = extract_boxscore_player_rows(
                        payload,
                        game_id=g.game_id,
                        game_date_et=g.game_date_et.isoformat(),
                        season=g.season,
                        fallback_home_tricode=g.home_tricode,
                        fallback_away_tricode=g.away_tricode,
                    )
                    return g.game_id, rows_g
                return g.game_id, []

            for start_i in range(0, len(missing_games), chunk_sz):
                batch = missing_games[start_i : start_i + chunk_sz]
                results = await asyncio.gather(*(_fetch_one(g) for g in batch))
                batch_added = 0
                for _gid, rows_g in results:
                    if rows_g:
                        new_rows.extend(rows_g)
                        fetched_games += 1
                        batch_added += 1
                    else:
                        failed_games += 1
                if batch_added > 0:
                    save_boxscores_parquet_rows(parquet_path, [*existing_rows, *new_rows])
                if log_fn:
                    log_fn(
                        f"    [ESPN NCAAB Boxscores] پیشرفت Checkpoint: {min(start_i + len(batch), len(missing_games)):,}/{len(missing_games):,} "
                        f"(ذخیره موفق={fetched_games:,})"
                    )

        async with httpx.AsyncClient(limits=hx_limits, follow_redirects=True, timeout=22.0) as hx_client:
            if curl_cls is not None:
                async with curl_cls(impersonate="chrome", max_clients=max(56, concurrency + 12)) as c_sess:
                    await _run_boxscore_chunks(c_sess, hx_client)
            else:
                await _run_boxscore_chunks(None, hx_client)

    if new_rows or not parquet_path.is_file():
        save_boxscores_parquet_rows(parquet_path, [*existing_rows, *new_rows])

    after_ids = _read_cached_boxscore_game_ids(parquet_path)
    total_rows = pq.read_metadata(parquet_path).num_rows if parquet_path.is_file() else 0
    dur = round(time.monotonic() - t0, 3)
    if log_fn:
        log_fn(
            f"  [NCAAB Boxscore Sync] تکمیل در {dur:.2f}s — کش‌شده: {len(after_ids):,}/{len(final_games):,} بازی "
            f"({total_rows:,} ردیف بازیکن-بازی در ncaab_boxscores.parquet)"
        )
    return {
        "parquetPath": str(parquet_path),
        "totalFinalGames": len(final_games),
        "cachedGamesBefore": len(cached_ids),
        "newlyFetchedGames": fetched_games,
        "missingOrUnavailableGames": failed_games,
        "cachedGamesAfter": len(after_ids),
        "totalPlayerRows": int(total_rows),
        "durationSec": dur,
    }


def _append_parsed_team_injury_block(
    by_team: dict[str, list[dict[str, Any]]],
    team_blk: Mapping[str, Any],
) -> None:
    t_meta = team_blk.get("team") if isinstance(team_blk.get("team"), Mapping) else team_blk
    blk_tri = map_espn_team_to_tricode(
        abbr=t_meta.get("abbreviation"),
        team_id=t_meta.get("id"),
        display_name=t_meta.get("displayName"),
    )
    for item in team_blk.get("injuries") or []:
        if not isinstance(item, Mapping):
            continue
        ath = item.get("athlete") if isinstance(item.get("athlete"), Mapping) else {}
        ath_team = ath.get("team") if isinstance(ath.get("team"), Mapping) else {}
        tri = (
            map_espn_team_to_tricode(
                abbr=ath_team.get("abbreviation"),
                team_id=ath_team.get("id"),
                display_name=ath_team.get("displayName"),
            )
            or blk_tri
        )
        if not tri:
            continue
        full_name = str(
            ath.get("fullName")
            or ath.get("displayName")
            or f"{ath.get('firstName') or ''} {ath.get('lastName') or ''}"
        ).strip()
        if not full_name:
            continue
        espn_id = _extract_espn_athlete_id(ath)
        status_str = str(item.get("status") or "").strip()
        tp = item.get("type") if isinstance(item.get("type"), Mapping) else {}
        is_excl, reason = is_definite_out_or_suspension(
            status_str,
            type_name=tp.get("name"),
            type_abbr=tp.get("abbreviation"),
            type_desc=tp.get("description"),
        )
        details = item.get("details") if isinstance(item.get("details"), Mapping) else {}
        pkey = player_name_lookup_key(full_name)
        existing_keys = {x["player_name_key"] for x in by_team.get(tri, [])}
        if pkey in existing_keys:
            continue
        by_team.setdefault(tri, []).append(
            {
                "espn_id": espn_id,
                "player_name": full_name,
                "player_name_key": pkey,
                "raw_jersey_str": normalize_raw_jersey_str(ath.get("jersey")),
                "status": status_str or str(tp.get("description") or ""),
                "type_name": str(tp.get("name") or ""),
                "injury_type": str(details.get("type") or ""),
                "return_date": str(details.get("returnDate") or ""),
                "short_comment": str(item.get("shortComment") or ""),
                "is_excluded": bool(is_excl),
                "exclude_reason": reason,
            }
        )


def parse_espn_injuries_payload(
    injuries_payload: Mapping[str, Any],
    *,
    pending_summaries: Sequence[Mapping[str, Any]] = (),
) -> dict[str, list[dict[str, Any]]]:
    """Parse ESPN `/mens-college-basketball/injuries` + today's `PENDING` `summary?event=...` injury blocks."""
    by_team: dict[str, list[dict[str, Any]]] = {}
    for team_blk in injuries_payload.get("injuries") or []:
        if isinstance(team_blk, Mapping):
            _append_parsed_team_injury_block(by_team, team_blk)
    for summ in pending_summaries:
        if not isinstance(summ, Mapping):
            continue
        for team_blk in summ.get("injuries") or []:
            if isinstance(team_blk, Mapping):
                _append_parsed_team_injury_block(by_team, team_blk)
    return by_team


def parse_espn_team_roster_payload(
    roster_payload: Mapping[str, Any],
    *,
    tricode: str,
    team_injuries: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Parse ESPN `/mens-college-basketball/teams/{id}/roster` and merge `Out`/`Suspension` exclusions."""
    excl_by_id: dict[str, tuple[str, str]] = {}
    excl_by_key: dict[str, tuple[str, str]] = {}
    excl_by_base: dict[str, tuple[str, str]] = {}
    all_status_by_id: dict[str, str] = {}
    all_status_by_key: dict[str, str] = {}

    for inj in team_injuries:
        eid = str(inj.get("espn_id") or "").strip()
        pkey = str(inj.get("player_name_key") or "").strip()
        bkey = player_name_base_key(str(inj.get("player_name") or ""))
        st_txt = str(inj.get("status") or "").strip()
        if eid and st_txt:
            all_status_by_id[eid] = st_txt
        if pkey and st_txt:
            all_status_by_key[pkey] = st_txt
        if inj.get("is_excluded"):
            pair = (str(inj.get("exclude_reason") or "OUT"), st_txt or "Out")
            if eid:
                excl_by_id[eid] = pair
            if pkey:
                excl_by_key[pkey] = pair
            if bkey:
                excl_by_base[bkey] = pair

    raw_athletes = roster_payload.get("athletes") or []
    flat_athletes: list[Mapping[str, Any]] = []
    for item in raw_athletes:
        if not isinstance(item, Mapping):
            continue
        if isinstance(item.get("items"), list):
            for sub in item["items"]:
                if isinstance(sub, Mapping):
                    flat_athletes.append(sub)
        else:
            flat_athletes.append(item)

    players_out: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for ath in flat_athletes:
        full_name = str(
            ath.get("fullName")
            or ath.get("displayName")
            or f"{ath.get('firstName') or ''} {ath.get('lastName') or ''}"
        ).strip()
        if not full_name:
            continue
        espn_id = _extract_espn_athlete_id(ath)
        pkey = player_name_lookup_key(full_name)
        bkey = player_name_base_key(full_name)
        dedup_k = espn_id or pkey
        if not dedup_k or dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)

        jersey_s = normalize_raw_jersey_str(ath.get("jersey"))
        pos_obj = ath.get("position") if isinstance(ath.get("position"), Mapping) else {}
        pos_abbr = str(pos_obj.get("abbreviation") or "")

        is_excl = False
        excl_reason = ""
        inj_status = all_status_by_id.get(espn_id) or all_status_by_key.get(pkey) or ""

        if espn_id and espn_id in excl_by_id:
            is_excl = True
            excl_reason, inj_status = excl_by_id[espn_id]
        elif pkey and pkey in excl_by_key:
            is_excl = True
            excl_reason, inj_status = excl_by_key[pkey]
        elif bkey and bkey in excl_by_base:
            is_excl = True
            excl_reason, inj_status = excl_by_base[bkey]

        if not is_excl:
            for inl_inj in ath.get("injuries") or []:
                if isinstance(inl_inj, Mapping):
                    inl_st = str(inl_inj.get("status") or "").strip()
                    inl_tp = inl_inj.get("type") if isinstance(inl_inj.get("type"), Mapping) else {}
                    flag, rsn = is_definite_out_or_suspension(
                        inl_st,
                        type_name=inl_tp.get("name"),
                        type_abbr=inl_tp.get("abbreviation"),
                        type_desc=inl_tp.get("description"),
                    )
                    if inl_st and not inj_status:
                        inj_status = inl_st
                    if flag:
                        is_excl = True
                        excl_reason = rsn
                        break

        if not is_excl:
            st_obj = ath.get("status") if isinstance(ath.get("status"), Mapping) else {}
            st_type = str(st_obj.get("type") or st_obj.get("name") or "").strip().upper()
            if "SUSPEN" in st_type:
                is_excl = True
                excl_reason = "SUSPENSION"
                inj_status = inj_status or "Suspended"
            elif st_type in ("INACTIVE", "OUT"):
                is_excl = True
                excl_reason = "OUT"
                inj_status = inj_status or "Inactive"

        players_out.append(
            {
                "espn_id": espn_id,
                "player_name": full_name,
                "player_name_key": pkey,
                "raw_jersey_str": jersey_s,
                "position": pos_abbr,
                "injury_status": inj_status,
                "is_excluded": is_excl,
                "exclude_reason": excl_reason,
            }
        )
    return players_out


async def sync_espn_live_rosters_and_injuries_async(
    *,
    games: Sequence[NCAABGameRecord] = (),
    data_dir: Path | None = None,
    espn_roster_fetcher: Callable[[str, str], dict[str, Any]] | None = None,
    espn_injuries_fetcher: Callable[[], dict[str, Any]] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Fetch live NCAAB injuries (`/injuries` + today's `PENDING` game summaries) & active team rosters."""
    t0 = time.monotonic()
    base_dir = (data_dir or resolve_data_dir()).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    cache_path = base_dir / LIVE_ROSTERS_INJURIES_FILENAME

    # Determine teams needing live ESPN roster sync: all KALSHI_D1_MAJOR teams + any team in upcoming PENDING games
    today_et = dt.datetime.now(NY_TZ).date()
    pending_window_end = today_et + dt.timedelta(days=3)
    pending_near_games = [
        g for g in games if (not g.is_final_settled) and (today_et - dt.timedelta(days=1) <= g.game_date_et <= pending_window_end)
    ]
    target_team_specs = {t.tricode: t for t in NCAAB_D1_TEAMS if t.is_kalshi_major}
    for g in games:
        if not g.is_final_settled:
            for tri in (g.home_tricode, g.away_tricode):
                sp = resolve_ncaab_team(tri)
                if sp.espn_id.isdigit():
                    target_team_specs[sp.tricode] = sp

    pending_summaries: list[dict[str, Any]] = []

    if espn_injuries_fetcher is not None and espn_roster_fetcher is not None:
        inj_payload = espn_injuries_fetcher()
        rosters_raw: dict[str, dict[str, Any]] = {
            tri: espn_roster_fetcher(tri, sp.espn_id)
            for tri, sp in target_team_specs.items()
        }
    else:
        import httpx
        from backend.pipeline.ncaab_archive_feed import fetch_espn_json_resilient_async

        curl_cls = None
        try:
            from curl_cffi.requests import AsyncSession as _CurlAsyncSession

            curl_cls = _CurlAsyncSession
        except Exception:
            curl_cls = None

        sem = asyncio.Semaphore(28)
        prefer_web_mirror: dict[str, bool] = {"active": True}
        hx_limits = httpx.Limits(max_connections=40, max_keepalive_connections=28)

        async def _run_live_sync(c_sess: Any | None, hx_client: Any) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[dict[str, Any]]]:
            _ic, inj_res, _ie = await fetch_espn_json_resilient_async(
                ESPN_NCAAB_INJURIES_URL,
                curl_session=c_sess,
                httpx_client=hx_client,
                prefer_web_mirror=prefer_web_mirror,
                timeout=20.0,
            )
            inj_p = inj_res if isinstance(inj_res, dict) else {"injuries": []}

            async def _fetch_pending_sum(gid: str) -> dict[str, Any] | None:
                url = ESPN_NCAAB_SUMMARY_URL_TEMPLATE.format(game_id=gid)
                async with sem:
                    rc, r_json, _re = await fetch_espn_json_resilient_async(
                        url,
                        curl_session=c_sess,
                        httpx_client=hx_client,
                        prefer_web_mirror=prefer_web_mirror,
                        timeout=18.0,
                        max_attempts=2,
                    )
                return r_json if (rc == 200 and isinstance(r_json, dict)) else None

            pend_sums: list[dict[str, Any]] = []
            if pending_near_games:
                sum_res = await asyncio.gather(*(_fetch_pending_sum(g.game_id) for g in pending_near_games[:120]))
                pend_sums = [s for s in sum_res if isinstance(s, dict)]

            async def _fetch_roster(tri: str, eid: str) -> tuple[str, dict[str, Any]]:
                url = ESPN_NCAAB_TEAM_ROSTER_URL_TEMPLATE.format(espn_id=eid)
                async with sem:
                    rc, r_json, _re = await fetch_espn_json_resilient_async(
                        url,
                        curl_session=c_sess,
                        httpx_client=hx_client,
                        prefer_web_mirror=prefer_web_mirror,
                        timeout=20.0,
                        max_attempts=2,
                    )
                return tri, (r_json if (rc == 200 and isinstance(r_json, dict)) else {"athletes": []})

            pairs = await asyncio.gather(
                *(_fetch_roster(tri, sp.espn_id) for tri, sp in target_team_specs.items() if sp.espn_id.isdigit())
            )
            return inj_p, dict(pairs), pend_sums

        async with httpx.AsyncClient(limits=hx_limits, follow_redirects=True, timeout=22.0) as hx_client:
            if curl_cls is not None:
                async with curl_cls(impersonate="chrome", max_clients=40) as c_sess:
                    inj_payload, rosters_raw, pending_summaries = await _run_live_sync(c_sess, hx_client)
            else:
                inj_payload, rosters_raw, pending_summaries = await _run_live_sync(None, hx_client)

    injuries_by_team = parse_espn_injuries_payload(inj_payload, pending_summaries=pending_summaries)
    teams_data: dict[str, dict[str, Any]] = {}
    total_roster_players = 0
    total_active_players = 0
    total_out_players = 0

    for tri in sorted(set(rosters_raw.keys()) | set(injuries_by_team.keys())):
        sp = resolve_ncaab_team(tri)
        t_inj = injuries_by_team.get(tri, [])
        parsed_roster = parse_espn_team_roster_payload(
            rosters_raw.get(tri) or {},
            tricode=tri,
            team_injuries=t_inj,
        )
        act_cnt = sum(1 for p in parsed_roster if not p["is_excluded"])
        out_cnt = sum(1 for p in parsed_roster if p["is_excluded"])
        roster_eids = {p["espn_id"] for p in parsed_roster if p["espn_id"]}
        roster_pkeys = {p["player_name_key"] for p in parsed_roster if p["player_name_key"]}
        extra_inj_out = [
            inj
            for inj in t_inj
            if inj.get("is_excluded")
            and inj.get("espn_id") not in roster_eids
            and inj.get("player_name_key") not in roster_pkeys
        ]
        total_roster_players += len(parsed_roster)
        total_active_players += act_cnt
        total_out_players += out_cnt + len(extra_inj_out)
        teams_data[tri] = {
            "tricode": tri,
            "espn_id": sp.espn_id,
            "total_players": len(parsed_roster),
            "active_players_count": act_cnt,
            "excluded_out_count": out_cnt + len(extra_inj_out),
            "roster": parsed_roster,
            "injuries": t_inj,
        }

    fetched_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    snapshot = {
        "fetchedAt": fetched_at,
        "teamsCount": len(teams_data),
        "pendingSummariesChecked": len(pending_summaries),
        "totalRosterPlayers": total_roster_players,
        "totalActivePlayers": total_active_players,
        "totalOutOrSuspendedPlayers": total_out_players,
        "teams": teams_data,
    }
    tmp = cache_path.with_suffix(".json.tmp")
    tmp.write_text(dumps_safe_json(snapshot, indent=2), encoding="utf-8")
    tmp.replace(cache_path)

    dur = round(time.monotonic() - t0, 3)
    if log_fn:
        log_fn(
            f"  [ESPN NCAAB Live Rosters & Injuries] دریافت {len(teams_data):,} تیم و {len(pending_summaries):,} بازی PENDING در {dur:.2f}s — "
            f"{total_roster_players:,} بازیکن راستر، {total_out_players:,} مصدوم قطعی OUT/Suspension حذف شدند."
        )
    return {
        "cachePath": str(cache_path),
        "fetchedAt": fetched_at,
        "teamsCount": len(teams_data),
        "pendingSummariesChecked": len(pending_summaries),
        "totalRosterPlayers": total_roster_players,
        "totalActivePlayers": total_active_players,
        "totalOutOrSuspendedPlayers": total_out_players,
        "durationSec": dur,
    }


def sync_all_ncaab_rosters_and_injuries(
    games: Sequence[NCAABGameRecord],
    *,
    data_dir: Path | None = None,
    concurrency: int = 44,
    boxscore_fetcher: Callable[[str], dict[str, Any] | None] | None = None,
    espn_roster_fetcher: Callable[[str, str], dict[str, Any]] | None = None,
    espn_injuries_fetcher: Callable[[], dict[str, Any]] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Synchronous entrypoint running incremental 5-season ESPN boxscore sync + live roster/injury sync."""

    async def _runner() -> tuple[dict[str, Any], dict[str, Any]]:
        box_rep = await sync_boxscores_incremental_async(
            games,
            data_dir=data_dir,
            concurrency=concurrency,
            boxscore_fetcher=boxscore_fetcher,
            log_fn=log_fn,
        )
        espn_rep = await sync_espn_live_rosters_and_injuries_async(
            games=games,
            data_dir=data_dir,
            espn_roster_fetcher=espn_roster_fetcher,
            espn_injuries_fetcher=espn_injuries_fetcher,
            log_fn=log_fn,
        )
        return box_rep, espn_rep

    box_report, espn_report = asyncio.run(_runner())
    return {
        "ok": True,
        "syncedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "boxscores": box_report,
        "espnLive": espn_report,
    }


def load_espn_live_cache(data_dir: Path | None = None) -> dict[str, Any] | None:
    base_dir = (data_dir or resolve_data_dir()).resolve()
    p = base_dir / LIVE_ROSTERS_INJURIES_FILENAME
    if not p.is_file():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


@dataclass(frozen=True, slots=True)
class SelectedRosterPlayer:
    rank: int
    person_id: str
    player_name: str
    player_name_ascii: str
    raw_jersey_str: str
    pregame_mpg: float
    prior_games_used: int
    mpg_source: str
    weight: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ExcludedRosterPlayer:
    person_id: str
    player_name: str
    raw_jersey_str: str
    reason: str
    detail: str = ""
    pregame_mpg: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TeamGameRosterSelection:
    team_tricode: str
    roster_source: str
    active_top12: tuple[SelectedRosterPlayer, ...]
    excluded_players: tuple[ExcludedRosterPlayer, ...]


class ZeroLeakagePlayerRosterIndex:
    """High-speed in-memory index enforcing strict `game_date_et < Target_Date_ET` Zero Data Leakage for all 5 NCAAB seasons."""

    def __init__(
        self,
        boxscore_rows: Sequence[Mapping[str, Any]],
        espn_live_snapshot: Mapping[str, Any] | None = None,
    ) -> None:
        self.espn_teams: dict[str, Mapping[str, Any]] = {}
        if isinstance(espn_live_snapshot, Mapping) and isinstance(espn_live_snapshot.get("teams"), Mapping):
            self.espn_teams = dict(espn_live_snapshot["teams"])

        self.by_game_team: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
        raw_hist_by_pid: dict[str, list[tuple[str, str, str, float]]] = {}
        pids_by_name_key: dict[str, dict[str, str]] = {}
        pids_by_base_key: dict[str, dict[str, str]] = {}
        raw_team_recent_active: dict[str, list[tuple[str, str, str, str, str]]] = {}

        for r in boxscore_rows:
            gid = str(r.get("game_id") or "")
            dt_et = str(r.get("game_date_et") or "")[:10]
            season = str(r.get("season") or "")
            tri = str(r.get("team_tricode") or "").upper()
            pid = str(r.get("person_id") or "")
            pname = str(r.get("player_name") or "")
            jersey = "" if r.get("raw_jersey_str") is None else str(r.get("raw_jersey_str"))
            status = str(r.get("pregame_status") or "INACTIVE").upper()
            mins = float(r.get("minutes_played") or 0.0)
            if not gid or not dt_et or not tri or not pname:
                continue

            self.by_game_team.setdefault((gid, tri), []).append(r)

            nkey = player_name_lookup_key(pname)
            bkey = player_name_base_key(pname)
            if nkey and pid:
                pids_by_name_key.setdefault(nkey, {})[pid] = dt_et
            if bkey and pid:
                pids_by_base_key.setdefault(bkey, {})[pid] = dt_et

            if status == "ACTIVE":
                raw_hist_by_pid.setdefault(pid, []).append((dt_et, gid, season, mins))
                raw_team_recent_active.setdefault(tri, []).append((dt_et, gid, pid, pname, jersey))

        self._pid_dates: dict[str, list[str]] = {}
        self._pid_entries: dict[str, list[tuple[str, str, str, float]]] = {}
        for pid, items in raw_hist_by_pid.items():
            items.sort(key=lambda x: (x[0], x[1]))
            self._pid_dates[pid] = [x[0] for x in items]
            self._pid_entries[pid] = items

        self._primary_pid_by_name: dict[str, str] = {
            nk: max(pid_map.items(), key=lambda kv: kv[1])[0]
            for nk, pid_map in pids_by_name_key.items()
        }
        self._primary_pid_by_base: dict[str, str] = {
            bk: max(pid_map.items(), key=lambda kv: kv[1])[0]
            for bk, pid_map in pids_by_base_key.items()
        }

        self._team_dates: dict[str, list[str]] = {}
        self._team_entries: dict[str, list[tuple[str, str, str, str, str]]] = {}
        for tri, t_items in raw_team_recent_active.items():
            t_items.sort(key=lambda x: (x[0], x[1]))
            self._team_dates[tri] = [x[0] for x in t_items]
            self._team_entries[tri] = t_items

    @classmethod
    def from_data_dir(cls, data_dir: Path | None = None) -> "ZeroLeakagePlayerRosterIndex":
        base_dir = (data_dir or resolve_data_dir()).resolve()
        b_rows = load_boxscores_parquet_rows(base_dir / BOXSCORE_CACHE_FILENAME)
        espn_snap = load_espn_live_cache(base_dir)
        return cls(b_rows, espn_snap)

    def _compute_final_game_pregame_mpg(
        self,
        person_id: str,
        target_date_et: str,
        *,
        window: int = 15,
        floor_mpg: float = 1.0,
    ) -> tuple[float, int, str]:
        dates = self._pid_dates.get(person_id)
        if not dates:
            return floor_mpg, 0, "freshman_or_game1_floor_1.0"
        end_idx = bisect.bisect_left(dates, target_date_et)
        if end_idx <= 0:
            return floor_mpg, 0, "freshman_or_game1_floor_1.0"
        start_idx = max(0, end_idx - window)
        prior_slice = self._pid_entries[person_id][start_idx:end_idx]
        avg_min = sum(x[3] for x in prior_slice) / len(prior_slice)
        return round(max(floor_mpg, avg_min), 4), len(prior_slice), f"rolling_last_{len(prior_slice)}_prior_games"

    def _compute_pending_game_pregame_mpg(
        self,
        player_name: str,
        target_season: str,
        target_date_et: str,
        *,
        espn_id: str = "",
        rookie_floor_mpg: float = 5.0,
    ) -> tuple[str, float, int, str]:
        nkey = player_name_lookup_key(player_name)
        bkey = player_name_base_key(player_name)
        pid = (
            (espn_id if espn_id and espn_id in self._pid_dates else "")
            or self._primary_pid_by_name.get(nkey)
            or self._primary_pid_by_base.get(bkey)
            or ""
        )
        if not pid or pid not in self._pid_dates:
            return pid or espn_id or f"ESPN:{nkey}", rookie_floor_mpg, 0, "freshman_floor_5.0"

        dates = self._pid_dates[pid]
        end_idx = bisect.bisect_left(dates, target_date_et)
        if end_idx <= 0:
            return pid, rookie_floor_mpg, 0, "freshman_floor_5.0"

        prior_entries = self._pid_entries[pid][:end_idx]
        cur_season_entries = [x for x in prior_entries if x[2] == target_season]
        cur_played = [x for x in cur_season_entries if x[3] > 0.0]
        if cur_played:
            avg_cur = sum(x[3] for x in cur_season_entries) / len(cur_season_entries)
            return pid, round(max(1.0, avg_cur), 4), len(cur_season_entries), f"current_season_{target_season}"

        prev_season = _previous_ncaab_season(target_season)
        if prev_season:
            prev_entries = [x for x in prior_entries if x[2] == prev_season]
            prev_played = [x for x in prev_entries if x[3] > 0.0]
            if prev_played:
                avg_prev = sum(x[3] for x in prev_entries) / len(prev_entries)
                return pid, round(max(1.0, avg_prev), 4), len(prev_entries), f"prev_season_fallback_{prev_season}"

        if prior_entries and any(x[3] > 0.0 for x in prior_entries):
            recent_15 = prior_entries[-15:]
            avg_rec = sum(x[3] for x in recent_15) / len(recent_15)
            return pid, round(max(1.0, avg_rec), 4), len(recent_15), "prior_career_fallback"

        return pid, rookie_floor_mpg, 0, "freshman_floor_5.0"

    @staticmethod
    def _pid_tiebreak_key(pid: str) -> tuple[int, int, str]:
        return (0, int(pid), pid) if pid.isdigit() else (1, 0, pid)

    def select_team_roster_for_game(
        self,
        *,
        game_id: str,
        team_tricode: str,
        season: str,
        target_date_et: dt.date | str,
        is_settled: bool,
    ) -> TeamGameRosterSelection:
        """Select Top 12 active players + normalized `PreGame_MPG` weights `w_i` with strict `game_date_et < Target_Date_ET`."""
        tri = str(team_tricode or "").strip().upper()
        dt_iso = target_date_et.isoformat() if isinstance(target_date_et, dt.date) else str(target_date_et)[:10]

        box_rows = self.by_game_team.get((str(game_id), tri))
        if is_settled and box_rows:
            active_candidates: list[tuple[float, tuple[int, int, str], str, str, str, int, str]] = []
            excluded: list[ExcludedRosterPlayer] = []

            for r in box_rows:
                pid = str(r.get("person_id") or "")
                pname = str(r.get("player_name") or "")
                jersey = "" if r.get("raw_jersey_str") is None else str(r.get("raw_jersey_str"))
                st_up = str(r.get("pregame_status") or "INACTIVE").upper()
                if st_up != "ACTIVE":
                    excluded.append(
                        ExcludedRosterPlayer(
                            person_id=pid,
                            player_name=pname,
                            raw_jersey_str=jersey,
                            reason="INACTIVE",
                            detail="Did not play / Inactive",
                        )
                    )
                    continue
                mpg, n_used, mpg_src = self._compute_final_game_pregame_mpg(pid, dt_iso, window=15, floor_mpg=1.0)
                active_candidates.append(
                    (
                        mpg,
                        self._pid_tiebreak_key(pid),
                        pid,
                        pname,
                        jersey,
                        n_used,
                        mpg_src,
                    )
                )

            if active_candidates:
                active_candidates.sort(key=lambda item: (-item[0], item[1], normalize_player_name_ascii(item[3])))
                top12_raw = active_candidates[:12]
                for extra in active_candidates[12:]:
                    excluded.append(
                        ExcludedRosterPlayer(
                            person_id=extra[2],
                            player_name=extra[3],
                            raw_jersey_str=extra[4],
                            reason="OUTSIDE_TOP12",
                            detail=f"Active bench #{active_candidates.index(extra) + 1}",
                            pregame_mpg=round(extra[0], 2),
                        )
                    )
                tot_mpg = sum(x[0] for x in top12_raw)
                top12 = tuple(
                    SelectedRosterPlayer(
                        rank=idx + 1,
                        person_id=x[2],
                        player_name=x[3],
                        player_name_ascii=normalize_player_name_ascii(x[3]),
                        raw_jersey_str=x[4],
                        pregame_mpg=round(x[0], 2),
                        prior_games_used=x[5],
                        mpg_source=x[6],
                        weight=round(x[0] / tot_mpg, 6) if tot_mpg > 0 else round(1.0 / len(top12_raw), 6),
                    )
                    for idx, x in enumerate(top12_raw)
                )
                return TeamGameRosterSelection(
                    team_tricode=tri,
                    roster_source="espn_boxscore_pregame_active",
                    active_top12=top12,
                    excluded_players=tuple(excluded),
                )

        # PENDING games: use ESPN live roster minus Out / Suspension
        espn_team = self.espn_teams.get(tri)
        if isinstance(espn_team, Mapping) and espn_team.get("roster"):
            p_candidates: list[tuple[float, str, str, str, str, int, str]] = []
            excluded_p: list[ExcludedRosterPlayer] = []
            seen_excl_keys: set[str] = set()

            for p in espn_team.get("roster") or []:
                if not isinstance(p, Mapping):
                    continue
                pname = str(p.get("player_name") or "").strip()
                if not pname:
                    continue
                espn_id = str(p.get("espn_id") or "")
                jersey = "" if p.get("raw_jersey_str") is None else str(p.get("raw_jersey_str"))
                if p.get("is_excluded"):
                    rsn = str(p.get("exclude_reason") or "OUT")
                    det = str(p.get("injury_status") or "Out")
                    excluded_p.append(
                        ExcludedRosterPlayer(
                            person_id=espn_id or f"ESPN:{player_name_lookup_key(pname)}",
                            player_name=pname,
                            raw_jersey_str=jersey,
                            reason=rsn,
                            detail=det,
                        )
                    )
                    seen_excl_keys.add(player_name_lookup_key(pname))
                    continue

                pid, mpg, n_used, mpg_src = self._compute_pending_game_pregame_mpg(
                    pname,
                    season,
                    dt_iso,
                    espn_id=espn_id,
                    rookie_floor_mpg=5.0,
                )
                p_candidates.append(
                    (
                        mpg,
                        normalize_player_name_ascii(pname),
                        pid,
                        pname,
                        jersey,
                        n_used,
                        mpg_src,
                    )
                )

            for inj in espn_team.get("injuries") or []:
                if isinstance(inj, Mapping) and inj.get("is_excluded"):
                    ikey = str(inj.get("player_name_key") or "")
                    if ikey and ikey not in seen_excl_keys:
                        seen_excl_keys.add(ikey)
                        excluded_p.append(
                            ExcludedRosterPlayer(
                                person_id=str(inj.get("espn_id") or f"ESPN:{ikey}"),
                                player_name=str(inj.get("player_name") or ""),
                                raw_jersey_str=str(inj.get("raw_jersey_str") or ""),
                                reason=str(inj.get("exclude_reason") or "OUT"),
                                detail=str(inj.get("status") or "Out"),
                            )
                        )

            if p_candidates:
                p_candidates.sort(key=lambda item: (-item[0], item[1]))
                top12_p = p_candidates[:12]
                for extra_p in p_candidates[12:]:
                    excluded_p.append(
                        ExcludedRosterPlayer(
                            person_id=extra_p[2],
                            player_name=extra_p[3],
                            raw_jersey_str=extra_p[4],
                            reason="OUTSIDE_TOP12",
                            detail=f"Active depth #{p_candidates.index(extra_p) + 1}",
                            pregame_mpg=round(extra_p[0], 2),
                        )
                    )
                tot_mpg_p = sum(x[0] for x in top12_p)
                top12_sel = tuple(
                    SelectedRosterPlayer(
                        rank=idx + 1,
                        person_id=x[2],
                        player_name=x[3],
                        player_name_ascii=x[1],
                        raw_jersey_str=x[4],
                        pregame_mpg=round(x[0], 2),
                        prior_games_used=x[5],
                        mpg_source=x[6],
                        weight=round(x[0] / tot_mpg_p, 6) if tot_mpg_p > 0 else round(1.0 / max(1, len(top12_p)), 6),
                    )
                    for idx, x in enumerate(top12_p)
                )
                return TeamGameRosterSelection(
                    team_tricode=tri,
                    roster_source="espn_live_active",
                    active_top12=top12_sel,
                    excluded_players=tuple(excluded_p),
                )

        # Clean fallback to most recent prior game `< dt_iso` (excluding any live Out/Suspended players!)
        live_excl_keys = {
            str(inj.get("player_name_key") or "")
            for inj in ((espn_team or {}).get("injuries") or [])
            if isinstance(inj, Mapping) and inj.get("is_excluded")
        }
        t_dates = self._team_dates.get(tri)
        if t_dates:
            end_i = bisect.bisect_left(t_dates, dt_iso)
            if end_i > 0:
                last_gid = self._team_entries[tri][end_i - 1][1]
                scan_i = end_i - 1
                recent_players: list[tuple[str, str, str]] = []
                while scan_i >= 0 and self._team_entries[tri][scan_i][1] == last_gid:
                    _dt, _g, pid, pname, jersey = self._team_entries[tri][scan_i]
                    if player_name_lookup_key(pname) not in live_excl_keys:
                        recent_players.append((pid, pname, jersey))
                    scan_i -= 1
                if recent_players:
                    scored: list[tuple[float, tuple[int, int, str], str, str, str, int, str]] = []
                    for pid, pname, jersey in recent_players:
                        mpg, n_used, mpg_src = self._compute_final_game_pregame_mpg(pid, dt_iso, window=15, floor_mpg=1.0)
                        scored.append((mpg, self._pid_tiebreak_key(pid), pid, pname, jersey, n_used, mpg_src))
                    scored.sort(key=lambda item: (-item[0], item[1], normalize_player_name_ascii(item[3])))
                    top12_fb = scored[:12]
                    tot_fb = sum(x[0] for x in top12_fb)
                    return TeamGameRosterSelection(
                        team_tricode=tri,
                        roster_source="historical_team_fallback",
                        active_top12=tuple(
                            SelectedRosterPlayer(
                                rank=idx + 1,
                                person_id=x[2],
                                player_name=x[3],
                                player_name_ascii=normalize_player_name_ascii(x[3]),
                                raw_jersey_str=x[4],
                                pregame_mpg=round(x[0], 2),
                                prior_games_used=x[5],
                                mpg_source=x[6],
                                weight=round(x[0] / tot_fb, 6) if tot_fb > 0 else round(1.0 / max(1, len(top12_fb)), 6),
                            )
                            for idx, x in enumerate(top12_fb)
                        ),
                        excluded_players=(),
                    )

        # Clean Opening-Game / non-D1 guest fallback -> uses 100% SCENARIO_C club vector without crashing
        return TeamGameRosterSelection(
            team_tricode=tri,
            roster_source="club_fallback_no_roster_cache",
            active_top12=(),
            excluded_players=(),
        )
