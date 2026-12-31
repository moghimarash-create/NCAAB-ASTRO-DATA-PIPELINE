"""Step 2 — Swiss Ephemeris Planetary Positions, `ASC`, `MC`, `Retro_Count`, `Velocity_Regime` & 24-Aspect Grid.

100% Verbatim Mathematical Port of read-only reference `ASTRO-DATA-PIPELINE/backend/pipeline/step2_aspects.py`
and `backend/resonance/engine.py`, enhanced for multi-game NBA nights:
- Keyed uniquely by `GAME_ID` (never overwrites or merges same-night games!).
- Evaluates planetary longitudes at the exact `Scheduled_Start_UTC` Julian Day `jd_ut` (or local stadium `Time` + `Zone`).
- Computes host stadium Ascendant `ASC` and Midheaven `MC` (`swe.houses(jd_ut, lat, lon, b'P')`).
- Computes tip-off `Retro_Count` (`0..8`) and `Velocity_Regime` (`FAST_DIRECT | NORMAL | RETRO_HEAVY`).
- Supports `12B_LEGACY` (`10 planets + Node + Chiron`, 13 rows/game, default) and `10P_PURE` (11 rows/game).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pytz
import requests
import swisseph as swe

from backend.config import EPHE_DIR

EPHE_URL = "https://raw.githubusercontent.com/aloistr/swisseph/master/ephe/seas_18.se1"


def init_ephe(log_fn: Callable[[str], None] | None = None) -> str:
    EPHE_DIR.mkdir(parents=True, exist_ok=True)
    ephe_file = EPHE_DIR / "seas_18.se1"
    tmp_ephe_file = Path("/tmp/seas_18.se1")

    if ephe_file.exists():
        swe.set_ephe_path(str(EPHE_DIR))
        return str(EPHE_DIR)
    if tmp_ephe_file.exists():
        swe.set_ephe_path("/tmp")
        return "/tmp"

    target = ephe_file if os.access(EPHE_DIR, os.W_OK) else tmp_ephe_file
    if log_fn:
        log_fn("Downloading swisseph ephemeris file seas_18.se1...")
    r = requests.get(EPHE_URL, timeout=30)
    r.raise_for_status()
    target.write_bytes(r.content)
    swe.set_ephe_path(str(target.parent))
    return str(target.parent)


ASPECTS = [
    ("\u2609", 0,          9),
    ("\u260D", 180,        9),
    ("\u25B3", 120,        9),
    ("\u25A1", 90,         9),
    ("\u2217", 60,         6),
    ("\u26BB", 150,        3),
    ("\u26BA", 30,         2),
    ("\u2220", 45,         2.5),
    ("\u26BC", 135,        2.5),
    ("Q",      72,         2.5),
    ("bQ",     144,        2.5),
    ("D",      36,         2),
    ("D3",     108,        2),
    ("S",      51.428571,  2),
    ("S2",     102.857143, 2),
    ("S3",     154.285714, 2),
    ("N",      40,         2),
    ("N2",     80,         2),
    ("N4",     160,        2),
    ("U",      32.727273,  2),
    ("U2",     65.454545,  2),
    ("U3",     98.181818,  2),
    ("U4",     130.909091, 2),
    ("U5",     163.636363, 2),
]

PLANETS = [
    ("Sun",     swe.SUN),
    ("Moon",    swe.MOON),
    ("Mercury", swe.MERCURY),
    ("Venus",   swe.VENUS),
    ("Mars",    swe.MARS),
    ("Jupiter", swe.JUPITER),
    ("Saturn",  swe.SATURN),
    ("Uranus",  swe.URANUS),
    ("Neptune", swe.NEPTUNE),
    ("Pluto",   swe.PLUTO),
    ("Node",    swe.TRUE_NODE),
    ("Chiron",  swe.CHIRON),
]

_SWE_RETRO_PLANETS: tuple[int, ...] = (
    swe.MERCURY,
    swe.VENUS,
    swe.MARS,
    swe.JUPITER,
    swe.SATURN,
    swe.URANUS,
    swe.NEPTUNE,
    swe.PLUTO,
)

_FAST_MEAN_SPEEDS: tuple[tuple[int, float], ...] = (
    (swe.MOON, 13.176),
    (swe.MERCURY, 1.200),
    (swe.VENUS, 1.100),
    (swe.MARS, 0.524),
)

TZ_MAP = {
    "EST": "US/Eastern",
    "EDT": "US/Eastern",
    "PST": "US/Pacific",
    "PDT": "US/Pacific",
    "CST": "US/Central",
    "UTC": "UTC",
}

SUN_MOON = {"Sun", "Moon"}

STEP2_ASPECTS_HEADERS: list[str] = [
    "Planet",
    "Aspect_F",
    "Aspect_F2",
    "Aspect_F3",
    "EL2",
    "Local_Date",
    "DEC_EL2",
    "DEC_RULER_EL1",
    "DEC_RULER_EL2",
    "DEC_F_TRIO",
    "GAME_ID",
    "SEASON",
    "GAME_DATE_ET",
    "ASC_DEG",
    "MC_DEG",
    "RETRO_COUNT",
    "VELOCITY_REGIME",
]


def best_aspect(label_deg: float, planet_deg: float, planet_name: str) -> str | None:
    orb_bonus = 1.0 if planet_name in SUN_MOON else 0.0
    diff = abs(label_deg - planet_deg)
    if diff > 180.0:
        diff = 360.0 - diff
    best_sym = None
    best_d = None
    for sym, ang, orb in ASPECTS:
        d = abs(diff - ang)
        if d <= orb + orb_bonus:
            if best_d is None or d < best_d:
                best_d = d
                best_sym = sym
    return best_sym


def compute_asc_mc_degrees(jd_ut: float, lat: float, lon: float) -> tuple[float, float]:
    """Compute host stadium Ascendant (`ASC`) and Midheaven (`MC`) degrees (`0..360`) via `pyswisseph`."""
    _cusps, ascmc = swe.houses(jd_ut, float(lat), float(lon), b"P")
    return round(float(ascmc[0]) % 360.0, 2), round(float(ascmc[1]) % 360.0, 2)


def compute_retro_and_velocity_from_speeds(planet_speeds: dict[int, float]) -> tuple[int, float, str]:
    """Exact port of reference `compute_daily_retro_and_velocity` evaluated at tip-off `jd_ut`."""
    retro_count = 0
    inner_retro = 0
    for idx_p, ipl in enumerate(_SWE_RETRO_PLANETS):
        if float(planet_speeds.get(ipl, 0.0)) < 0.0:
            retro_count += 1
            if idx_p < 3:
                inner_retro += 1

    ratios = [abs(float(planet_speeds.get(ipl, 0.0))) / mean_spd for ipl, mean_spd in _FAST_MEAN_SPEEDS]
    speed_ratio = round(sum(ratios) / len(ratios), 3)

    if retro_count >= 4 or (retro_count >= 3 and inner_retro >= 1):
        vel_regime = "RETRO_HEAVY"
    elif retro_count <= 1 and speed_ratio >= 0.98:
        vel_regime = "FAST_DIRECT"
    else:
        vel_regime = "NORMAL"
    return retro_count, speed_ratio, vel_regime


def _resolve_jd_ut(
    date_str: str,
    time_str: str,
    tz_str: str,
    scheduled_start_utc: str,
) -> float:
    utc_clean = str(scheduled_start_utc or "").strip()
    if utc_clean:
        iso_u = utc_clean[:-1] + "+00:00" if utc_clean.endswith(("Z", "z")) else utc_clean
        try:
            utc_dt = datetime.fromisoformat(iso_u).astimezone(timezone.utc)
            return swe.julday(
                utc_dt.year,
                utc_dt.month,
                utc_dt.day,
                utc_dt.hour + utc_dt.minute / 60.0 + utc_dt.second / 3600.0,
            )
        except ValueError:
            pass

    tz_name = TZ_MAP.get(tz_str.strip(), tz_str.strip()) or "America/New_York"
    tz = pytz.timezone(tz_name)
    time_clean = time_str.strip() or "19:30"
    if "AM" in time_clean.upper() or "PM" in time_clean.upper():
        _t = datetime.strptime(time_clean.upper().replace(".", ""), "%I:%M %p")
        hour, minute = _t.hour, _t.minute
    else:
        time_parts = time_clean.split(":")
        hour = int(time_parts[0])
        minute = int(time_parts[1]) if len(time_parts) > 1 else 0

    date_parts = date_str.strip().split("/")
    if len(date_parts) == 3:
        m, d, y = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])
    else:
        date_parts = date_str.strip().split("-")
        y, m, d = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])

    local_dt = tz.localize(datetime(y, m, d, hour, minute, 0))
    utc_dt = local_dt.astimezone(pytz.utc)
    return swe.julday(
        utc_dt.year,
        utc_dt.month,
        utc_dt.day,
        utc_dt.hour + utc_dt.minute / 60.0,
    )


def compute(
    rows_main: list[list[Any]],
    rows_headers: list[list[Any]],
    *,
    include_node: bool = True,
    include_chiron: bool = True,
    exclude_chiron: bool | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[list[Any]], int, list[str], dict[str, dict[str, Any]]]:
    """Run Step 2 aspect, ASC/MC, and Retrograde/Velocity calculations keyed uniquely by `GAME_ID`.

    Returns:
      `(aspect_output_rows, processed_games_count, errors, per_game_ephemeris_meta)`
    """
    if exclude_chiron is not None:
        include_chiron = not bool(exclude_chiron)

    if include_chiron:
        init_ephe(log_fn)
    else:
        swe.set_ephe_path(None)

    active_planets = [
        (pname, pid)
        for pname, pid in PLANETS
        if (pname != "Node" or include_node) and (pname != "Chiron" or include_chiron)
    ]

    # Map header rows uniquely by GAME_ID (col 11), with positional fallback
    headers_by_gid: dict[str, list[str]] = {}
    headers_positional: list[list[str]] = []
    for idx_h, r_h in enumerate(rows_headers):
        if not r_h:
            continue
        if idx_h == 0 and str(r_h[0]).strip().upper() == "DATE":
            continue
        clean_h = ["" if c is None else str(c) for c in r_h]
        headers_positional.append(clean_h)
        gid_h = clean_h[11].strip() if len(clean_h) > 11 else ""
        if gid_h:
            headers_by_gid[gid_h] = clean_h

    errors: list[str] = []
    output_rows: list[list[Any]] = [list(STEP2_ASPECTS_HEADERS)]
    per_game_ephem: dict[str, dict[str, Any]] = {}
    processed_games = 0
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED

    # Cache swisseph calculations by rounded jd_ut across same-minute tip-offs
    ephem_cache: dict[float, tuple[dict[str, float], dict[int, float]]] = {}

    data_row_idx = -1
    for r in rows_main:
        if len(r) < 9:
            continue
        r0 = str(r[0]) if r[0] is not None else ""
        if r0.strip().lower() == "date":
            continue
        data_row_idx += 1

        try:
            date_str = str(r[0]).strip()
            f1 = r[1]
            f2 = r[2]
            f3 = r[3] if len(r) > 3 else None
            col_e = r[4] if len(r) > 4 else None
            time_str = str(r[5])
            tz_str = str(r[6])
            lat_f = float(r[7]) if r[7] not in ("", None) else 40.7505
            lon_f = float(r[8]) if r[8] not in ("", None) else -73.9934

            game_id = str(r[21]).strip() if len(r) > 21 and r[21] not in ("", None) else f"GAME_{data_row_idx + 1:05d}"
            season_v = str(r[22]).strip() if len(r) > 22 and r[22] is not None else ""
            date_et_v = str(r[23]).strip() if len(r) > 23 and r[23] is not None else ""
            start_utc_v = str(r[24]).strip() if len(r) > 24 and r[24] is not None else ""
            away_tri_v = str(r[25]).strip() if len(r) > 25 and r[25] is not None else ""
            home_tri_v = str(r[26]).strip() if len(r) > 26 and r[26] is not None else ""

            jd_ut = _resolve_jd_ut(date_str, time_str, tz_str, start_utc_v)
            jd_key = round(jd_ut, 7)

            if jd_key not in ephem_cache:
                p_lons: dict[str, float] = {}
                p_speeds: dict[int, float] = {}
                for pname, pid in PLANETS:
                    if pname == "Chiron" and not include_chiron:
                        continue
                    if pname == "Node" and not include_node:
                        continue
                    calc_res, _ = swe.calc_ut(jd_ut, pid, flags)
                    p_lons[pname] = float(calc_res[0]) % 360.0
                    p_speeds[pid] = float(calc_res[3])
                ephem_cache[jd_key] = (p_lons, p_speeds)
            else:
                p_lons, p_speeds = ephem_cache[jd_key]

            asc_deg, mc_deg = compute_asc_mc_degrees(jd_ut, lat_f, lon_f)
            retro_cnt, spd_ratio, vel_regime = compute_retro_and_velocity_from_speeds(p_speeds)

            # Resolve corresponding Astro_Header_Input row uniquely by GAME_ID
            hr = headers_by_gid.get(game_id)
            if hr is None and data_row_idx < len(headers_positional):
                hr = headers_positional[data_row_idx]
            hr_list = list(hr or [date_str, "", "", "", "", "", "", "", "", "", ""])
            while len(hr_list) < 16:
                hr_list.append("")

            # Emit per-game header block row (Cols 0..9 match reference Step 2/3 layout verbatim; Cols 10..17 carry NBA Game_ID & ASC/MC)
            output_rows.append(
                [
                    hr_list[0],
                    hr_list[1],
                    hr_list[2],
                    hr_list[3],
                    hr_list[4],
                    "",
                    hr_list[5],
                    hr_list[6],
                    hr_list[9],
                    hr_list[10],
                    game_id,
                    season_v or hr_list[12],
                    date_et_v or hr_list[13],
                    asc_deg,
                    mc_deg,
                    retro_cnt,
                    vel_regime,
                    f"{away_tri_v}@{home_tri_v}" if (away_tri_v and home_tri_v) else "",
                ]
            )

            labels = [f1, f2, f3 if f3 is not None else "", col_e if col_e is not None else ""]
            ten_planet_syms: list[tuple[str, str, str]] = []

            for pname, _pid in active_planets:
                p_deg = p_lons[pname]
                row_out: list[Any] = [pname]
                syms_for_planet: list[str] = []
                for label_val in labels:
                    lv = str(label_val).strip() if label_val is not None else ""
                    if lv == "":
                        row_out.append("")
                        syms_for_planet.append("")
                    else:
                        try:
                            label_deg = float(lv) % 360.0
                        except (ValueError, TypeError):
                            row_out.append("")
                            syms_for_planet.append("")
                            continue
                        sym = best_aspect(label_deg, p_deg, pname)
                        s_clean = sym if sym is not None else ""
                        row_out.append(s_clean)
                        syms_for_planet.append(s_clean)

                if pname not in ("Node", "Chiron"):
                    ten_planet_syms.append((syms_for_planet[0], syms_for_planet[1], syms_for_planet[2]))

                # Cols 5..9 match reference Step 2/3 layout verbatim; Cols 10..11 carry GAME_ID & SEASON for season-scoped Sheets sync
                row_out.extend([date_str, "", "", "", "", game_id, season_v or hr_list[12]])
                output_rows.append(row_out)

            per_game_ephem[game_id] = {
                "gameId": game_id,
                "season": season_v or hr_list[12],
                "ascDeg": asc_deg,
                "mcDeg": mc_deg,
                "retroCount": retro_cnt,
                "fastSpeedRatio": spd_ratio,
                "velocityRegime": vel_regime,
                "planetLongitudes": {k: round(v, 4) for k, v in p_lons.items()},
                "tenPlanetSyms": tuple(ten_planet_syms),
            }

            processed_games += 1
            if processed_games % 2000 == 0 and log_fn:
                log_fn(f"  [Step 2] Processed {processed_games:,} NBA games...")

        except Exception as e:
            errors.append(f"row {r[0] if r else '?'}: {type(e).__name__}: {e or repr(e)}")

    return output_rows, processed_games, errors, per_game_ephem
