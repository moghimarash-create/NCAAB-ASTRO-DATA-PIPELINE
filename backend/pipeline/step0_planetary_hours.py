"""Step 0 — NCAAB Stadium Coordinates, Local Tip-Off Planetary Hours & EnglishGem `DEG1/DEG2/DEG3`.

100% Verbatim Planetary Hours & Gematria Math from reference `NBA-ASTRO-DATA-PIPELINE/backend/pipeline/step0_planetary_hours.py`:
- Extracts Zero-NULL host stadium `(lat, lon, tz)` across all 365+ Division I schools and neutral-site venues
  (Las Vegas, NYC, Bahamas, Hawaii, Cancun, Puerto Rico, Virgin Islands, Europe, etc.).
- Converts `Scheduled_Start_UTC` to local stadium time (`local_dt`).
- Computes local stadium `Sunrise`, `Sunset`, and `DayHourLen` via `pyswisseph` (`swe.rise_trans`).
- Computes true Chaldean `Day_Ruler` and local tip-off planetary `Hour_Ruler` (`0..23` hour index from local sunrise/sunset).
- Computes reference Hebrew/Abjad `EnglishGem` (`A=1..T=400`) degrees `DEG1`, `DEG2`, `DEG3`.
- Keyed uniquely by `Game_ID` so multi-game college basketball Saturdays (150+ games/day) never collide.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo

import pytz
import swisseph as swe

from backend.config import normalize_concrete_gematria_mode
from backend.pipeline.ncaab_archive_feed import NCAABGameRecord
from backend.pipeline.ncaab_gematria import (
    compute_dual_scenario_degrees,
    compute_game_degrees,
    is_differential_mode,
)
from backend.pipeline.ncaab_venues import resolve_game_venue, resolve_ncaab_team

CHALDEAN_ORDER: tuple[str, ...] = (
    "Saturn",
    "Jupiter",
    "Mars",
    "Sun",
    "Venus",
    "Mercury",
    "Moon",
)

WEEKDAY_RULERS: dict[str, str] = {
    "SUNDAY": "Sun",
    "SUN": "Sun",
    "MONDAY": "Moon",
    "MON": "Moon",
    "TUESDAY": "Mars",
    "TUE": "Mars",
    "WEDNESDAY": "Mercury",
    "WED": "Mercury",
    "THURSDAY": "Jupiter",
    "THU": "Jupiter",
    "FRIDAY": "Venus",
    "FRI": "Venus",
    "SATURDAY": "Saturn",
    "SAT": "Saturn",
}

STEP0_NCAAB_HEADERS: list[str] = [
    "Date",
    "Change",
    "Day",
    "DEG1",
    "DEG2",
    "DEG3",
    "Time",
    "Zone",
    "Lat",
    "Lon",
    "Sunrise",
    "Sunset",
    "DayHourLen",
    "Game_ID",
    "Season",
    "Game_Date_ET",
    "Scheduled_Start_UTC",
    "Away_Tricode",
    "Home_Tricode",
    "Away_Full_Name",
    "Home_Full_Name",
    "Arena_Name",
    "Arena_City",
    "Arena_State",
    "Is_Neutral",
    "Venue_Source",
    "Day_Ruler",
    "Hour_Ruler",
    "Hour_Index",
    "Game_Status",
    "Away_Score",
    "Home_Score",
    "Home_Gem",
    "Away_Gem",
    "Combined_Gem",
]


def jd_to_iso_utc(jd_val: float) -> str:
    y, m, d, ut = swe.revjul(jd_val)
    total_sec = int(round(ut * 3600.0))
    if total_sec >= 86400:
        total_sec = 86399
    hh = total_sec // 3600
    mm = (total_sec % 3600) // 60
    ss = total_sec % 60
    return f"{y:04d}-{m:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}Z"


def sun_rise_set(year: int, month: int, day: int, lat: float, lon: float) -> tuple[str, str, float]:
    """Exact port of reference `step0_planetary_hours.sun_rise_set` at host stadium `(lat, lon)`."""
    swe.set_ephe_path(None)
    jd0 = swe.julday(year, month, day, 0.0)
    geopos = (lon, lat, 0.0)
    sr_res = swe.rise_trans(jd0, swe.SUN, swe.CALC_RISE, geopos)
    ss_res = swe.rise_trans(jd0, swe.SUN, swe.CALC_SET, geopos)
    sr_jd = sr_res[1][0]
    ss_jd = ss_res[1][0]
    if ss_jd < sr_jd:
        ss_res2 = swe.rise_trans(sr_jd, swe.SUN, swe.CALC_SET, geopos)
        ss_jd = ss_res2[1][0]
    day_hour_len_min = ((ss_jd - sr_jd) * 24.0 * 60.0) / 12.0
    return jd_to_iso_utc(sr_jd), jd_to_iso_utc(ss_jd), round(day_hour_len_min, 4)


def compute_local_planetary_hour_rulers(
    local_date: dt.date,
    day_upper: str,
    local_hms: tuple[int, int, int],
    tz_iana: str,
    lat: float,
    lon: float,
    *,
    sunrise_iso: str = "",
    sunset_iso: str = "",
) -> tuple[str, str, int]:
    """Exact port of reference `compute_day_and_hour_rulers` at host stadium local tip-off time."""
    day_ruler = WEEKDAY_RULERS.get(day_upper.upper()) or WEEKDAY_RULERS[local_date.strftime("%A").upper()]
    tz_obj = pytz.timezone(tz_iana)
    hh, mm, ss = local_hms

    try:
        sr_str = sunrise_iso
        ss_str = sunset_iso
        if not sr_str or not ss_str:
            sr_str, ss_str, _ = sun_rise_set(local_date.year, local_date.month, local_date.day, lat, lon)
        sr_dt = dt.datetime.fromisoformat(sr_str[:-1] + "+00:00").astimezone(tz_obj)
        ss_dt = dt.datetime.fromisoformat(ss_str[:-1] + "+00:00").astimezone(tz_obj)
    except Exception:
        ch_idx = (CHALDEAN_ORDER.index(day_ruler) + 10) % 7
        return day_ruler, CHALDEAN_ORDER[ch_idx], 10

    if ss_dt <= sr_dt:
        ss_dt = ss_dt + dt.timedelta(days=1)

    day_seconds = (ss_dt - sr_dt).total_seconds()
    if day_seconds <= 60.0 or day_seconds >= 86340.0:
        ch_idx = (CHALDEAN_ORDER.index(day_ruler) + 10) % 7
        return day_ruler, CHALDEAN_ORDER[ch_idx], 10

    t_local = tz_obj.localize(dt.datetime(local_date.year, local_date.month, local_date.day, hh, mm, ss))
    while (sr_dt - t_local).total_seconds() > 86400.0 - day_seconds:
        sr_dt -= dt.timedelta(days=1)
        ss_dt -= dt.timedelta(days=1)
    while (t_local - ss_dt).total_seconds() >= 86400.0 - day_seconds:
        sr_dt += dt.timedelta(days=1)
        ss_dt += dt.timedelta(days=1)

    if sr_dt <= t_local < ss_dt:
        day_hour_seconds = day_seconds / 12.0
        hour_index = min(11, max(0, int((t_local - sr_dt).total_seconds() // day_hour_seconds)))
    else:
        night_seconds = max(1.0, 86400.0 - day_seconds)
        night_hour_seconds = night_seconds / 12.0
        if t_local >= ss_dt:
            elapsed_night = (t_local - ss_dt).total_seconds()
        else:
            elapsed_night = max(0.0, night_seconds - (sr_dt - t_local).total_seconds())
        hour_index = 12 + min(11, max(0, int(elapsed_night // night_hour_seconds)))

    ch_idx = (CHALDEAN_ORDER.index(day_ruler) + hour_index) % 7
    return day_ruler, CHALDEAN_ORDER[ch_idx], hour_index


def compute_step0_for_games(
    games: Sequence[NCAABGameRecord],
    *,
    gematria_mode: str = "TRICODE",
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[list[Any]], dict[str, Any]]:
    """Build Step 0 Planetary Hours, Zero-NULL Stadium Coordinates & `DEG1/DEG2/DEG3` table keyed by `Game_ID`."""
    swe.set_ephe_path(None)
    canon_mode = normalize_concrete_gematria_mode(gematria_mode, "TRICODE")
    is_diff = is_differential_mode(canon_mode)
    ordered = sorted(
        games,
        key=lambda g: (g.game_date_et.isoformat(), g.scheduled_start_utc.isoformat(), g.game_id),
    )

    if log_fn:
        log_fn(f"=== Step 0 ({canon_mode}): NCAAB Planetary Hours & Zero-NULL Venues ({len(ordered):,} games) ===")

    rows_out: list[list[Any]] = [list(STEP0_NCAAB_HEADERS)]
    sun_cache: dict[tuple[int, int, int, float, float], tuple[str, str, float]] = {}

    settled_cnt = 0
    pending_cnt = 0
    neutral_cnt = 0
    null_coords_cnt = 0
    last_settled_date: str | None = None

    for idx, g in enumerate(ordered, start=1):
        home_spec = resolve_ncaab_team(g.home_tricode)
        away_spec = resolve_ncaab_team(g.away_tricode)
        venue = resolve_game_venue(
            home_spec.tricode,
            season=g.season,
            game_date_et=g.game_date_et,
            is_neutral=g.is_neutral,
            arena_name=g.arena_name,
            arena_city=g.arena_city,
            arena_state=g.arena_state,
            arena_country=g.arena_country,
            neutral_venue_override=g.neutral_venue_override or None,
        )

        if not (
            venue.tz
            and math.isfinite(venue.lat)
            and math.isfinite(venue.lon)
            and (venue.lat != 0.0 or venue.lon != 0.0)
        ):
            null_coords_cnt += 1

        if venue.is_neutral:
            neutral_cnt += 1

        start_utc = (
            g.scheduled_start_utc.replace(tzinfo=dt.timezone.utc)
            if g.scheduled_start_utc.tzinfo is None
            else g.scheduled_start_utc.astimezone(dt.timezone.utc)
        )
        local_dt = start_utc.astimezone(ZoneInfo(venue.tz))
        local_date = local_dt.date()
        local_weekday = local_date.strftime("%A")
        local_time_hm = local_dt.strftime("%H:%M")

        sun_key = (local_date.year, local_date.month, local_date.day, round(venue.lat, 4), round(venue.lon, 4))
        if sun_key not in sun_cache:
            try:
                sun_cache[sun_key] = sun_rise_set(
                    local_date.year, local_date.month, local_date.day, venue.lat, venue.lon
                )
            except Exception:
                sun_cache[sun_key] = ("", "", 60.0)
        sr_iso, ss_iso, day_hr_len = sun_cache[sun_key]

        day_ruler, hour_ruler, hour_idx = compute_local_planetary_hour_rulers(
            local_date=local_date,
            day_upper=local_weekday.upper(),
            local_hms=(local_dt.hour, local_dt.minute, local_dt.second),
            tz_iana=venue.tz,
            lat=venue.lat,
            lon=venue.lon,
            sunrise_iso=sr_iso,
            sunset_iso=ss_iso,
        )

        if is_diff:
            asc_tipoff = 0.0
            if canon_mode in ("SCENARIO_C", "PLAYER_J1"):
                jd_ut = swe.julday(
                    start_utc.year,
                    start_utc.month,
                    start_utc.day,
                    start_utc.hour + start_utc.minute / 60.0 + start_utc.second / 3600.0,
                )
                _cusps, ascmc = swe.houses(jd_ut, float(venue.lat), float(venue.lon), b"P")
                asc_tipoff = round(float(ascmc[0]) % 360.0, 2)
            dual_deg = compute_dual_scenario_degrees(
                home_spec.tricode,
                home_spec.full_name,
                away_spec.tricode,
                away_spec.full_name,
                venue.arena_name,
                mode=canon_mode,
                asc_deg=asc_tipoff,
            )
            deg1_cell = dual_deg.deg1_h
            deg2_cell = dual_deg.deg2_h
            deg3_cell = dual_deg.deg3_h
            home_gem_cell = dual_deg.home_tricode_gem
            away_gem_cell = dual_deg.away_tricode_gem
            comb_gem_cell = dual_deg.arena_gem
        else:
            home_lbl = home_spec.tricode if canon_mode == "TRICODE" else home_spec.full_name
            away_lbl = away_spec.tricode if canon_mode == "TRICODE" else away_spec.full_name
            gem_deg = compute_game_degrees(home_lbl, away_lbl, mode=canon_mode)
            deg1_cell = gem_deg.deg1
            deg2_cell = gem_deg.deg2
            deg3_cell = gem_deg.deg3
            home_gem_cell = gem_deg.home_gem
            away_gem_cell = gem_deg.away_gem
            comb_gem_cell = gem_deg.combined_gem

        if g.is_final_settled and g.home_score is not None and g.away_score is not None:
            settled_cnt += 1
            score_diff: Any = int(g.home_score) - int(g.away_score)
            away_sc_cell: Any = int(g.away_score)
            home_sc_cell: Any = int(g.home_score)
            last_settled_date = g.game_date_et.isoformat()
        else:
            pending_cnt += 1
            score_diff = ""
            away_sc_cell = ""
            home_sc_cell = ""

        rows_out.append(
            [
                local_date.isoformat(),
                score_diff,
                local_weekday,
                deg1_cell,
                deg2_cell,
                deg3_cell,
                local_time_hm,
                venue.tz,
                venue.lat,
                venue.lon,
                sr_iso,
                ss_iso,
                day_hr_len,
                g.game_id,
                g.season,
                g.game_date_et.isoformat(),
                start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                away_spec.tricode,
                home_spec.tricode,
                away_spec.full_name,
                home_spec.full_name,
                venue.arena_name,
                venue.arena_city,
                venue.arena_state,
                "TRUE" if venue.is_neutral else "FALSE",
                venue.source,
                day_ruler,
                hour_ruler,
                hour_idx,
                g.status_label_for_sheet,
                away_sc_cell,
                home_sc_cell,
                home_gem_cell,
                away_gem_cell,
                comb_gem_cell,
            ]
        )

        if idx % 3000 == 0 and log_fn:
            log_fn(f"  [Step 0 · {canon_mode}] پردازش {idx:,}/{len(ordered):,} مسابقه...")

    stats = {
        "gematriaMode": canon_mode,
        "totalRows": len(ordered),
        "settledRows": settled_cnt,
        "forwardRows": pending_cnt,
        "neutralGames": neutral_cnt,
        "nullCoordsCount": null_coords_cnt,
        "firstDate": ordered[0].game_date_et.isoformat() if ordered else None,
        "lastDate": ordered[-1].game_date_et.isoformat() if ordered else None,
        "lastSettledDate": last_settled_date,
    }
    if log_fn:
        log_fn(
            f"  [Step 0 · {canon_mode}] تکمیل شد: {len(ordered):,} بازی "
            f"({settled_cnt:,} Final + {pending_cnt:,} PENDING | Neutral={neutral_cnt:,} | NULL Coords={null_coords_cnt})"
        )
    return rows_out, stats
