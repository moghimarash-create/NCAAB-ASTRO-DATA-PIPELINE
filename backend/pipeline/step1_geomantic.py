"""Step 1 — Geomantic & 36-Decan Calculator (`Astro_Input` & `Astro_Header_Input`).

100% Verbatim Mathematical Port of read-only reference `ASTRO-DATA-PIPELINE/backend/pipeline/step1_geomantic.py`,
preserving unique `GAME_ID`, `SEASON`, `GAME_DATE_ET`, `SCHEDULED_START_UTC`, `AWAY_TRICODE`, and `HOME_TRICODE`
per game so same-night NBA games never overwrite one another.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Callable

from backend.pipeline.decan import decan_info, deg_to_decan36, summarize_modalities

DEFAULT_TIME = "19:30"
DEFAULT_ZONE = "America/New_York"
DEFAULT_LAT = "40.7505"
DEFAULT_LON = "-73.9934"

WEEKDAY_NUM = {
    "Monday": 9,
    "Tuesday": 5,
    "Wednesday": 8,
    "Thursday": 4,
    "Friday": 7,
    "Saturday": 6,
    "Sunday": 3,
}

SHEETS_EPOCH = datetime(1899, 12, 30)

ASTRO_INPUT_HEADERS = [
    "DATE",
    "F",
    "F2",
    "F3",
    "E",
    "Time",
    "Zone",
    "Lat",
    "Lon",
    "F_MOD360",
    "F2_MOD360",
    "F3_MOD360",
    "DEC_F",
    "DEC_F2",
    "DEC_F3",
    "DEC_CARD_F",
    "DEC_CARD_F2",
    "DEC_CARD_F3",
    "DEC_MOD_F",
    "DEC_MOD_F2",
    "DEC_MOD_F3",
    "GAME_ID",
    "SEASON",
    "GAME_DATE_ET",
    "SCHEDULED_START_UTC",
    "AWAY_TRICODE",
    "HOME_TRICODE",
]

ASTRO_HEADER_HEADERS = [
    "DATE",
    "PRIC",
    "WEEKDAY",
    "EL1",
    "EL2",
    "DEC_EL1",
    "DEC_EL2",
    "DEC_RULER_EL1",
    "DEC_RULER_EL2",
    "DEC_F_TRIO",
    "DEC_MOD_NET",
    "GAME_ID",
    "SEASON",
    "GAME_DATE_ET",
    "AWAY_TRICODE",
    "HOME_TRICODE",
]


def serial_to_date(serial):
    return (SHEETS_EPOCH + timedelta(days=int(serial))).date()


def normalize_date(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return serial_to_date(value)
    s = str(value).strip()
    parts = s.split("/")
    if len(parts) == 3:
        m, d, y = int(parts[0]), int(parts[1]), int(parts[2])
        return datetime(y, m, d).date()
    dash_parts = s.split("-")
    if len(dash_parts) == 3 and len(dash_parts[0]) == 4:
        y, m, d = int(dash_parts[0]), int(dash_parts[1]), int(dash_parts[2])
        return datetime(y, m, d).date()
    raise ValueError(f"Bad date format: {value!r}")


def digital_sum_from_date(dt):
    return sum(int(c) for c in f"{dt.year:04d}{dt.month:02d}{dt.day:02d}")


def format_time_value(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        frac = float(value) % 1.0
        total_minutes = int(round(frac * 24 * 60))
        hours_24, minutes = divmod(total_minutes, 60)
        hours_24 %= 24
        suffix = "AM" if hours_24 < 12 else "PM"
        hours_12 = hours_24 % 12 or 12
        return f"{hours_12}:{minutes:02d} {suffix}"
    return str(value).strip()


def calc_from_date(dt, weekday, deg1, deg2, deg3):
    weekday = weekday.strip()
    actual_wd = dt.strftime("%A")
    if actual_wd != weekday:
        raise ValueError(
            f"weekday mismatch: {dt.month}/{dt.day}/{dt.year} is {actual_wd}, "
            f"sheet says {weekday}"
        )
    day_num = WEEKDAY_NUM[weekday]
    d_sum = digital_sum_from_date(dt)
    f_helper = day_num + d_sum
    p1 = int(float(deg1)) + f_helper
    p2 = int(float(deg2)) + f_helper
    p3 = int(float(deg3)) + f_helper
    return f"{dt.month}/{dt.day}/{dt.year}", p1, p2, p3


ARCANUM_TO_CARD = {
    1: "Scorpio - [Water]",
    2: "Leo - [Fire]",
    3: "Gemini - [Air]",
    4: "Aries - [Fire]",
    5: "Gemini - [Air]",
    6: "Gemini - [Air]",
    7: "Capricorn - [Earth]",
    8: "Libra - [Air]",
    9: "Capricorn - [Earth]",
    10: "Gemini - [Air]",
    11: "Taurus - [Earth]",
    12: "Cancer - [Water]",
    13: "Gemini - [Air]",
    14: "Leo - [Fire]",
    15: "Aries - [Fire]",
    16: "Gemini - [Air]",
    17: "Taurus - [Earth]",
    18: "Scorpio - [Water]",
    19: "Capricorn - [Earth]",
    20: "Leo - [Fire]",
    21: "Aquarius - [Air]",
    22: "Virgo - [Earth]",
}

ELEMENT_QUALITIES = {
    "Fire": ("HOT", "DRY"),
    "Earth": ("COLD", "DRY"),
    "Air": ("HOT", "MOIST"),
    "Water": ("COLD", "MOIST"),
}

_ELEM_RE = re.compile(r"\[(\w+)\]")


def _arcanum(value):
    r = value % 22
    return 22 if r == 0 else r


def _element(arcanum):
    card = ARCANUM_TO_CARD.get(arcanum, "")
    m = _ELEM_RE.search(card)
    return m.group(1) if m else ""


def _net(values, positive_label, negative_label):
    pos = sum(n for n, t in values if t == positive_label)
    neg = sum(n for n, t in values if t == negative_label)
    diff = pos - neg
    if diff > 0:
        return f"{diff} {positive_label}"
    if diff < 0:
        return f"{abs(diff)} {negative_label}"
    return "0 NEUTRAL"


def calc_el1_el2(p_digs):
    main_pairs, sub_pairs = [], []
    for p in p_digs:
        arc = _arcanum(int(p))
        elem = _element(arc)
        if not elem:
            continue
        primary, secondary = ELEMENT_QUALITIES[elem]
        main_pairs.append((arc, primary))
        sub_pairs.append((arc, secondary))
    return (
        _net(main_pairs, "HOT", "COLD"),
        _net(sub_pairs, "MOIST", "DRY"),
    )


def calc_decan_el1_el2(p_digs, use_ruler=False):
    main_pairs, sub_pairs = [], []
    for p in p_digs:
        d = deg_to_decan36(p)
        info = decan_info(d)
        elem = info["rulerElement"] if use_ruler else info["element"]
        primary, secondary = ELEMENT_QUALITIES[elem]
        main_pairs.append((d, primary))
        sub_pairs.append((d, secondary))
    return (
        _net(main_pairs, "HOT", "COLD"),
        _net(sub_pairs, "MOIST", "DRY"),
    )


def compute_step1(
    input_rows: list[list[Any]],
    *,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[list[Any]], list[list[Any]], dict[str, int]]:
    """Run exact Step 1 geomantic + decan calculations keyed uniquely by `Game_ID`."""
    if not input_rows:
        raise RuntimeError("Step 0 input table is empty")

    header_row = [str(c).strip().upper() for c in (input_rows[0] if input_rows else [])]

    def col_idx(*aliases: str) -> int | None:
        for a in aliases:
            a_up = a.upper()
            if a_up in header_row:
                return header_row.index(a_up)
        return None

    weekday_aliases = {
        "MON": "Monday",
        "MONDAY": "Monday",
        "TUE": "Tuesday",
        "TUES": "Tuesday",
        "TUESDAY": "Tuesday",
        "WED": "Wednesday",
        "WEDNESDAY": "Wednesday",
        "THU": "Thursday",
        "THUR": "Thursday",
        "THURS": "Thursday",
        "THURSDAY": "Thursday",
        "FRI": "Friday",
        "FRIDAY": "Friday",
        "SAT": "Saturday",
        "SATURDAY": "Saturday",
        "SUN": "Sunday",
        "SUNDAY": "Sunday",
    }

    idx_date = col_idx("DATE")
    idx_pric = col_idx("PRIC-CH", "PRIC_CH", "PRIC", "PRICE", "CHANGE", "CHG")
    idx_weekday = col_idx("WEEKDAY", "DAY", "DOW")
    idx_deg1 = col_idx("DEG1", "F", "F1")
    idx_deg2 = col_idx("DEG2", "F2")
    idx_deg3 = col_idx("DEG3", "F3")
    idx_time = col_idx("TIME")
    idx_zone = col_idx("ZONE", "TZ", "TIMEZONE")
    idx_lat = col_idx("LAT", "LATITUDE")
    idx_lon = col_idx("LON", "LNG", "LONGITUDE")
    idx_gid = col_idx("GAME_ID", "GAMEID")
    idx_season = col_idx("SEASON")
    idx_date_et = col_idx("GAME_DATE_ET", "DATE_ET")
    idx_start_utc = col_idx("SCHEDULED_START_UTC", "START_TIME_UTC")
    idx_away_tri = col_idx("AWAY_TRICODE", "AWAY")
    idx_home_tri = col_idx("HOME_TRICODE", "HOME")

    if idx_date is None:
        idx_date = 0
    if idx_pric is None:
        idx_pric = 1
    if idx_weekday is None:
        idx_weekday = 2
    if idx_deg1 is None:
        idx_deg1 = 3
    if idx_deg2 is None:
        idx_deg2 = 4
    if idx_deg3 is None:
        idx_deg3 = 5
    if idx_time is None:
        idx_time = 6
    if idx_zone is None:
        idx_zone = 7
    if idx_lat is None:
        idx_lat = 8
    if idx_lon is None:
        idx_lon = 9

    if log_fn:
        log_fn(f"=== Step 1: Geomantic & Decan Calculator ({len(input_rows) - 1:,} games) ===")

    astro_rows: list[list[Any]] = []
    header_rows: list[list[Any]] = []
    errors = 0
    needed_len = max(idx_date, idx_weekday, idx_deg1, idx_deg2, idx_deg3) + 1

    for i, row in enumerate(input_rows):
        if i == 0:
            continue
        if not row or len(row) < needed_len:
            continue

        weekday_raw = str(row[idx_weekday]).strip()
        weekday = weekday_aliases.get(
            weekday_raw.upper(),
            weekday_raw if weekday_raw in WEEKDAY_NUM else weekday_raw.capitalize(),
        )
        date_value = row[idx_date]
        if weekday not in WEEKDAY_NUM:
            continue

        try:
            dt_local = normalize_date(date_value)
            date_str, p1, p2, p3 = calc_from_date(
                dt_local, weekday, row[idx_deg1], row[idx_deg2], row[idx_deg3]
            )
        except Exception as e:
            errors += 1
            if errors <= 5 and log_fn:
                log_fn(f"  Error row {i + 1} ({date_value!r}): {type(e).__name__}: {e or repr(e)}")
            continue

        def _cell(idx: int | None, default: str = "") -> str:
            if idx is not None and len(row) > idx and row[idx] not in ("", None):
                return str(row[idx]).strip()
            return default

        if idx_time is not None and len(row) > idx_time and row[idx_time] not in ("", None):
            time_v = format_time_value(row[idx_time])
        else:
            time_v = DEFAULT_TIME
        zone_v = _cell(idx_zone, DEFAULT_ZONE)
        lat_v = _cell(idx_lat, DEFAULT_LAT)
        lon_v = _cell(idx_lon, DEFAULT_LON)
        pric_ch = row[idx_pric] if (idx_pric is not None and len(row) > idx_pric and row[idx_pric] is not None) else ""

        game_id_v = _cell(idx_gid, f"{dt_local.isoformat()}_ROW{i:05d}")
        season_v = _cell(idx_season, "")
        date_et_v = _cell(idx_date_et, dt_local.isoformat())
        start_utc_v = _cell(idx_start_utc, "")
        away_tri_v = _cell(idx_away_tri, "")
        home_tri_v = _cell(idx_home_tri, "")

        d1, d2, d3 = deg_to_decan36(p1), deg_to_decan36(p2), deg_to_decan36(p3)
        i1, i2, i3 = decan_info(d1), decan_info(d2), decan_info(d3)

        astro_rows.append(
            [
                date_str,
                p1,
                p2,
                p3,
                "",
                time_v,
                zone_v,
                lat_v,
                lon_v,
                p1 % 360,
                p2 % 360,
                p3 % 360,
                d1,
                d2,
                d3,
                i1["label"],
                i2["label"],
                i3["label"],
                i1["modality"],
                i2["modality"],
                i3["modality"],
                game_id_v,
                season_v,
                date_et_v,
                start_utc_v,
                away_tri_v,
                home_tri_v,
            ]
        )

        el1, el2 = calc_el1_el2((p1, p2, p3))
        dec_el1, dec_el2 = calc_decan_el1_el2((p1, p2, p3), use_ruler=False)
        rul_el1, rul_el2 = calc_decan_el1_el2((p1, p2, p3), use_ruler=True)
        dec_trio = (
            f"D{d1}/D{d2}/D{d3} "
            f"({i1['tarotCard']}-{i1['ruler']} | {i2['tarotCard']}-{i2['ruler']} | {i3['tarotCard']}-{i3['ruler']})"
        )
        dec_mod_net = summarize_modalities([d1, d2, d3])

        header_rows.append(
            [
                date_str,
                pric_ch,
                weekday,
                el1,
                el2,
                dec_el1,
                dec_el2,
                rul_el1,
                rul_el2,
                dec_trio,
                dec_mod_net,
                game_id_v,
                season_v,
                date_et_v,
                away_tri_v,
                home_tri_v,
            ]
        )

        if i % 2000 == 0 and log_fn:
            log_fn(f"  Processed {i:,}/{len(input_rows) - 1:,} games...")

    if log_fn:
        log_fn(f"  Calculated {len(astro_rows):,} game rows ({errors} errors)")

    return (
        [ASTRO_INPUT_HEADERS] + astro_rows,
        [ASTRO_HEADER_HEADERS] + header_rows,
        {"rowsWritten": len(astro_rows), "errors": errors},
    )
