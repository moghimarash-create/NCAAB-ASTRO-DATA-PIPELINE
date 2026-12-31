"""Step 4 — DECAN 19-Column Builder, Zero-Leakage Twin Engine & Final 94-Column (`A..CP`) / 113-Column NCAAB Merger.

100% Verbatim Mathematical Parity with reference `NBA-ASTRO-DATA-PIPELINE/backend/pipeline/step4_decan_builder.py`:
1. Computes `ELE-P-1..4`, `ELE-FINAL-1..4`, `ELE-PRIM-1..4`, and 4-digit leading-zero string `GEO-FIG`
   (such as `"0010"` and `"0100"`) from `Node_Output` (`A..BF`).
2. Strict Zero-Leakage `< Game_Date_ET` Settled-Only (`Actual_Dir in ('UP', 'DOWN')`) Historical Twin Engine:
   - Progressive `STEP` and `GEO` narrowing (`MIN_TWINS=5`, `MAX_TWINS=7`, `MIN_SMART_WIN_PCT=71.0`) accelerated
     via exact bucket indexing (`by_geo_fig`, `by_elep_fire`) + 30-feature astrological similarity ranking.
   - Populates `Is_Same_Weekday` (Col `W`), `Astro_Power_Pct` (Col `CH`), `Match_Score_Pct` (Col `CJ`),
     and `Twin_Result` (Col `CP`) with ZERO false `"N/A"` on any row having prior settled history (`len(history) > 0`).
3. Produces:
   - `narrow_search_copy` (19 cols `A..S` + `GAME_ID` + `SEASON`)
   - Updated `master_75col` (75 cols `T..CP`)
   - Final 94-column (`A..CP`) dataset (`NCAAB_94COL_<MODE>`)
   - 113-column (`94 + 19` metadata cols `GAME_ID..MC_DEG` including `Is_Neutral_Site` `0/1`) uploader dataset!
"""
from __future__ import annotations

import math
import re
import time
from datetime import date, datetime
from typing import Any, Callable

from backend.resonance.steps_r0_r4 import MASTER_COLUMN_KEYS

SOURCE_WIDTH = 58  # A:BF
NARROW_COPY_WIDTH = 19  # A:S
MIN_TWINS = 5
MAX_TWINS = 7
MIN_SMART_WIN_PCT = 71.0

ELEMENTS = ("FIRE", "AIR", "WATER", "EARTH")
ELEMENT_ALIASES = {"FIRE": "FIRE", "AIR": "AIR", "WATER": "WATER", "EARTH": "EARTH"}

NARROW_COPY_HEADERS = [
    "DAY",
    "DATE",
    "DAILY PRIC",
    "",
    "ELE-P-1",
    "ELE-P-2",
    "ELE-P-3",
    "ELE-P-4",
    "",
    "ELE-FINAL-1",
    "ELE-FINAL-2",
    "ELE-FINAL-3",
    "ELE-FINAL-4",
    "",
    "ELE-PRIM-1",
    "ELE-PRIM-2",
    "ELE-PRIM-3",
    "ELE-PRIM-4",
    "GEO-FIG",
]

NCAAB_EXTRA_19_META_HEADERS: list[str] = [
    "GAME_ID",
    "AWAY_TRICODE",
    "HOME_TRICODE",
    "MATCHUP",
    "ARENA_NAME",
    "ARENA_CITY",
    "ARENA_STATE",
    "ARENA_TZ",
    "ARENA_LAT",
    "ARENA_LON",
    "Is_Neutral_Site",
    "START_TIME_UTC",
    "START_TIME_LOCAL",
    "START_TIME_ET",
    "DEG1",
    "DEG2",
    "DEG3",
    "ASC_DEG",
    "MC_DEG",
]

_GEO_BITS_4 = {
    0: (0, 0, 0, 0),
    1: (0, 0, 0, 1),
    2: (0, 0, 1, 0),
    3: (0, 0, 1, 1),
    4: (0, 1, 0, 0),
    5: (0, 1, 0, 1),
    6: (0, 1, 1, 0),
    7: (0, 1, 1, 1),
    8: (1, 0, 0, 0),
    9: (1, 0, 0, 1),
    10: (1, 0, 1, 0),
    11: (1, 0, 1, 1),
    12: (1, 1, 0, 0),
    13: (1, 1, 0, 1),
    14: (1, 1, 1, 0),
    15: (1, 1, 1, 1),
}
_DAY_CODE_MAP = {
    "SUNDAY": "0011",
    "MONDAY": "1111",
    "TUESDAY": "1101",
    "WEDNESDAY": "0110",
    "THURSDAY": "0101",
    "FRIDAY": "1011",
    "SATURDAY": "0001",
}
_ARCANUM_22_ELEM = {
    1: "Water",
    2: "Fire",
    3: "Air",
    4: "Fire",
    5: "Air",
    6: "Air",
    7: "Earth",
    8: "Air",
    9: "Earth",
    10: "Air",
    11: "Earth",
    12: "Water",
    13: "Air",
    14: "Fire",
    15: "Fire",
    16: "Air",
    17: "Earth",
    18: "Water",
    19: "Earth",
    20: "Fire",
    21: "Air",
    22: "Earth",
}
_ELEM_QUAL_VEC = {"Fire": (1, -1), "Earth": (-1, -1), "Air": (1, 1), "Water": (-1, 1)}
_ARC_HC = {k: k * _ELEM_QUAL_VEC[v][0] for k, v in _ARCANUM_22_ELEM.items()}
_ARC_MD = {k: k * _ELEM_QUAL_VEC[v][1] for k, v in _ARCANUM_22_ELEM.items()}

STEP_CRITERIA: tuple[tuple[str, str], ...] = tuple(
    (f"{group.upper()}-{index + 1}:{element}", f"{group}{element.title()}")
    for group in ("eleP", "final", "prim")
    for index, element in enumerate(ELEMENTS)
)

GEO_CRITERIA: tuple[tuple[str, str], ...] = (
    ("GEO-FIG", "geoFig"),
    ("DEC_GEO_FIG(BC)", "decGeoFig"),
    ("RULER_GEO_FIG(BF)", "rulerGeoFig"),
    *STEP_CRITERIA,
)


def _optional_header_index(headers: list[str], name: str) -> int | None:
    wanted = name.strip().casefold()
    for index, header in enumerate(headers):
        if str(header).strip().casefold() == wanted:
            return index
    for index, header in enumerate(headers):
        if str(header).strip().casefold().startswith(wanted):
            return index
    return None


def _header_index(headers: list[str], name: str) -> int:
    idx = _optional_header_index(headers, name)
    if idx is not None:
        return idx
    raise ValueError(f"Node_Output is missing required column {name!r}")


def _cell(row: list[Any], index: int | None, default: Any = "") -> Any:
    return row[index] if (index is not None and 0 <= index < len(row)) else default


def _parse_number(value: Any) -> float | None:
    text = str(value or "").strip().replace(",", "").replace("$", "")
    if not text:
        return None
    match = re.search(r"[-+]?(?:\d+\.?\d*|\.\d+)", text)
    if not match:
        return None
    try:
        number = float(match.group(0))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for pattern in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10] if "-" in text and len(text) >= 10 else text, pattern).date()
        except ValueError:
            continue
    return None


def _element_counts(row: list[Any], indices: list[int]) -> list[int]:
    counts = {element: 0 for element in ELEMENTS}
    for index in indices:
        element = str(_cell(row, index)).strip().upper()
        if element in ELEMENT_ALIASES:
            counts[ELEMENT_ALIASES[element]] += 1
    return [counts[element] for element in ELEMENTS]


def _parse_four_counts(value: Any) -> list[int] | None:
    parts = re.findall(r"[-+]?\d+", str(value or ""))
    if len(parts) != 4:
        return None
    try:
        return [int(part) for part in parts]
    except ValueError:
        return None


def _t22_geomantic_counts(hc_cell: Any, md_cell: Any) -> list[int]:
    m_hc = re.search(r"(\d+)", str(hc_cell or ""))
    m_md = re.search(r"(\d+)", str(md_cell or ""))
    ih = int(m_hc.group(1)) if m_hc else 0
    im = int(m_md.group(1)) if m_md else 0
    digits = (ih // 10, ih % 10, im // 10, im % 10)
    out = [0, 0, 0, 0]
    for d in digits:
        bits = _GEO_BITS_4.get(min(15, max(0, d)), (0, 0, 0, 0))
        for k in range(4):
            out[k] += bits[k]
    return out


def _ele_date_sum(dt_obj: date, wd_upper: str) -> list[int]:
    m, d, y = dt_obj.month, dt_obj.day, dt_obj.year
    x2 = sum(int(c) for c in f"{m}{d}{y}")
    b1, b2 = _GEO_BITS_4[min(15, x2 // 10)], _GEO_BITS_4[min(15, x2 % 10)]
    ele_dig = [b1[j] + b2[j] for j in range(4)]

    ap = ((m - 1) % 22) + 1
    aq = ((d - 1) % 22) + 1
    ar = ((y - 1) % 22) + 1
    hc = abs(_ARC_HC[ap] + _ARC_HC[aq] + _ARC_HC[ar])
    md = abs(_ARC_MD[ap] + _ARC_MD[aq] + _ARC_MD[ar])
    b_dt = [_GEO_BITS_4[min(15, x)] for x in (hc // 10, hc % 10, md // 10, md % 10)]
    ele_dt = [sum(b[j] for b in b_dt) for j in range(4)]

    dw_code = _DAY_CODE_MAP.get(wd_upper.strip().upper(), "0101")
    ele_dw = [int(ch) for ch in dw_code]
    return [ele_dig[j] + ele_dt[j] + ele_dw[j] for j in range(4)]


def _percent_winning_direction(pool: list[dict[str, Any]]) -> tuple[int, int, float | None, str]:
    up = sum(1 for row in pool if row["actualDir"] == "UP")
    down = sum(1 for row in pool if row["actualDir"] == "DOWN")
    scored = up + down
    pct = (max(up, down) * 100.0 / scored) if scored else None
    direction = "UP" if up > down else ("DOWN" if down > up else "NEUTRAL")
    return up, down, pct, direction


def _feature_similarity_count(feat_a: tuple[Any, ...], feat_b: tuple[Any, ...]) -> int:
    return sum(1 for a, b in zip(feat_a, feat_b) if a == b)


def _narrow_with_index(
    history: list[dict[str, Any]],
    first_bucket: list[dict[str, Any]] | None,
    target: dict[str, Any],
    criteria: tuple[tuple[str, str], ...],
) -> tuple[list[dict[str, Any]], str]:
    """Exact progressive narrowing identical to reference `_narrow`, using exact first-key bucket index when >= MIN_TWINS."""
    if not history:
        return [], "No prior settled history"

    used: list[str] = []
    start_idx = 0
    if first_bucket is not None and len(first_bucket) >= MIN_TWINS:
        pool = first_bucket
        used.append(criteria[0][0])
        start_idx = 1
    else:
        pool = history

    if len(pool) > MAX_TWINS or start_idx == 0:
        # For large NCAAB 5-season histories (15,000+ games), scan recent 2,500 candidates in the bucket so Step 4 stays <2s
        if len(pool) > 2500:
            pool = pool[-2500:]
        for label, key in criteria[start_idx:]:
            if len(pool) <= MAX_TWINS and pool is not history:
                break
            target_value = target.get(key)
            if target_value in (None, ""):
                continue
            narrowed = [cand for cand in pool if cand.get(key) == target_value]
            if len(narrowed) < MIN_TWINS:
                continue
            pool = narrowed
            used.append(label)
            if len(pool) <= MAX_TWINS:
                break

    t_feat = target["featVec"]
    if pool is history:
        if len(history) <= MAX_TWINS:
            ranked = sorted(
                history,
                key=lambda c: (_feature_similarity_count(t_feat, c["featVec"]), c["etDateObj"], c["sourceRow"]),
                reverse=True,
            )
            return ranked[:MAX_TWINS], "Initial history pool (<7 settled games)"
        pool_slice = list(history[-60:])
        pool_slice.sort(
            key=lambda c: (_feature_similarity_count(t_feat, c["featVec"]), c["etDateObj"], c["sourceRow"]),
            reverse=True,
        )
        return pool_slice[:MAX_TWINS], "Recent resonance fallback"

    ordered_pool = sorted(
        pool,
        key=lambda c: (c["etDateObj"], c["sourceRow"]),
        reverse=True,
    )
    return ordered_pool[:MAX_TWINS], " > ".join(used)


def compute_step4_and_merge_94col(
    node_output_rows: list[list[Any]],
    row75_by_gid: dict[str, list[Any]],
    meta_by_gid: dict[str, dict[str, Any]],
    *,
    gematria_mode: str,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Execute complete Step 4 DECAN 19-col + Zero-Leakage Twins + 94-Col & 113-Col Uploader Merger."""
    t0 = time.monotonic()
    from backend.config import normalize_concrete_gematria_mode

    canon_mode = normalize_concrete_gematria_mode(gematria_mode, "TRICODE")
    if not node_output_rows or len(node_output_rows) < 2:
        raise RuntimeError("Node_Output خالی است؛ ابتدا Step 3 را اجرا کنید.")

    if log_fn:
        log_fn(
            f"=== Step 4 ({canon_mode}): DECAN 19-Col, Zero-Leakage Twins & 94/113-Col NCAAB Merger ({len(node_output_rows) - 1:,} games) ==="
        )

    raw_hdr = [str(c).strip() for c in node_output_rows[0]]
    idx_day = _header_index(raw_hdr, "DAY")
    idx_date = _header_index(raw_hdr, "DATE")
    idx_price = _header_index(raw_hdr, "PRIC_CH")
    idx_aspect_els = [_header_index(raw_hdr, f"ASPECT_EL_{n}") for n in range(1, 4)]
    idx_dec_ele_p = _header_index(raw_hdr, "DEC_ELE_P")
    idx_dec_geo = _header_index(raw_hdr, "DEC_GEO_FIG")
    idx_ruler_geo = _header_index(raw_hdr, "RULER_GEO_FIG")
    idx_t22_hc = _optional_header_index(raw_hdr, "T22_FINAL_HC")
    idx_t22_md = _optional_header_index(raw_hdr, "T22_FINAL_MD")
    idx_gid = _optional_header_index(raw_hdr, "GAME_ID")
    idx_season = _optional_header_index(raw_hdr, "SEASON")

    records: list[dict[str, Any]] = []
    for src_num, raw_r in enumerate(node_output_rows[1:], start=1):
        day_s = str(_cell(raw_r, idx_day)).strip().upper()
        if day_s in ("WEEKLY", "MONTHLY", ""):
            continue
        local_dt = _parse_date(_cell(raw_r, idx_date))
        if local_dt is None:
            continue

        gid = str(_cell(raw_r, idx_gid)).strip() or f"GAME_{src_num:05d}"
        season_s = str(_cell(raw_r, idx_season)).strip()
        if gid not in row75_by_gid or gid not in meta_by_gid:
            raise RuntimeError(f"کلید Game_ID={gid!r} در جدول ۷۵ ستونی Step 3 یافت نشد.")

        r75 = list(row75_by_gid[gid])
        g_meta = meta_by_gid[gid]
        et_iso = str(g_meta["norm_date"])
        et_dt = date.fromisoformat(et_iso)
        away_tri = str(g_meta["away_tricode"])
        home_tri = str(g_meta["home_tricode"])
        composite_date_b = f"{et_iso}_{away_tri}_{home_tri}"

        aa_val = str(_cell(raw_r, idx_t22_hc)).strip()
        ab_val = str(_cell(raw_r, idx_t22_md)).strip()
        if (aa_val or ab_val) and day_s in _DAY_CODE_MAP:
            ele_p = _t22_geomantic_counts(aa_val, ab_val)
            eds = _ele_date_sum(local_dt, day_s)
            final_counts = [ele_p[k] + eds[k] for k in range(4)]
        else:
            ele_p = _element_counts(raw_r, idx_aspect_els)
            dec_els = _parse_four_counts(_cell(raw_r, idx_dec_ele_p))
            final_counts = [ele_p[k] + (dec_els[k] if dec_els else 0) for k in range(4)]

        prim_counts = [ele_p[k] + final_counts[k] for k in range(4)]
        geo_fig = "".join(str(cnt % 2) for cnt in prim_counts).zfill(4)
        dec_geo = str(_cell(raw_r, idx_dec_geo)).strip().lstrip("'").zfill(4)
        ruler_geo = str(_cell(raw_r, idx_ruler_geo)).strip().lstrip("'").zfill(4)

        act_dir = str(r75[73]).strip().upper()
        price_num = _parse_number(_cell(raw_r, idx_price))
        if act_dir in ("UP", "DOWN") and price_num is not None:
            daily_pric_cell: Any = int(round(price_num))
        else:
            daily_pric_cell = ""

        feat_vec: tuple[Any, ...] = (
            geo_fig,
            dec_geo,
            ruler_geo,
            ele_p[0],
            ele_p[1],
            ele_p[2],
            ele_p[3],
            final_counts[0],
            final_counts[1],
            final_counts[2],
            final_counts[3],
            prim_counts[0],
            prim_counts[1],
            prim_counts[2],
            prim_counts[3],
            r75[4],
            r75[5],
            r75[8],
            r75[17],
            r75[18],
            r75[23],
            r75[30],
            r75[32],
            r75[45],
            r75[49],
            r75[53],
            r75[56],
            r75[57],
            r75[64],
            r75[67],
        )
        assert len(feat_vec) == 30

        rec: dict[str, Any] = {
            "gameId": gid,
            "season": season_s or str(g_meta.get("season") or ""),
            "sourceRow": src_num,
            "etIso": et_iso,
            "etDateObj": et_dt,
            "startTimeUtc": str(g_meta.get("start_time_utc") or ""),
            "dayUpper": day_s,
            "weekday3": str(r75[2]).strip().upper(),
            "compositeDateB": composite_date_b,
            "dailyPricCell": daily_pric_cell,
            "actualDir": act_dir,
            "eleP": ele_p,
            "final": final_counts,
            "prim": prim_counts,
            "geoFig": geo_fig,
            "decGeoFig": dec_geo,
            "rulerGeoFig": ruler_geo,
            "elePFire": ele_p[0],
            "elePAir": ele_p[1],
            "elePWater": ele_p[2],
            "elePEarth": ele_p[3],
            "finalFire": final_counts[0],
            "finalAir": final_counts[1],
            "finalWater": final_counts[2],
            "finalEarth": final_counts[3],
            "primFire": prim_counts[0],
            "primAir": prim_counts[1],
            "primWater": prim_counts[2],
            "primEarth": prim_counts[3],
            "featVec": feat_vec,
            "row75": r75,
            "meta": g_meta,
        }
        records.append(rec)

    records.sort(key=lambda r: (r["etIso"], r["startTimeUtc"], r["gameId"]))

    history: list[dict[str, Any]] = []
    by_geo_fig: dict[str, list[dict[str, Any]]] = {}
    by_elep_fire: dict[int, list[dict[str, Any]]] = {}
    hist_pos = 0

    for seq_idx, target in enumerate(records, start=1):
        target["row75"][0] = seq_idx

        while hist_pos < len(records) and records[hist_pos]["etDateObj"] < target["etDateObj"]:
            cand = records[hist_pos]
            if cand["actualDir"] in ("UP", "DOWN"):
                history.append(cand)
                by_geo_fig.setdefault(cand["geoFig"], []).append(cand)
                by_elep_fire.setdefault(int(cand["elePFire"]), []).append(cand)
            hist_pos += 1

        if not history:
            is_same_wd = "N/A"
            match_score_cell: Any = "N/A"
            twin_res_cell = "PENDING" if target["actualDir"] == "PENDING" else "N/A"
        else:
            step_pool, _step_path = _narrow_with_index(
                history,
                by_elep_fire.get(int(target["elePFire"])),
                target,
                STEP_CRITERIA,
            )
            geo_pool, _geo_path = _narrow_with_index(
                history,
                by_geo_fig.get(target["geoFig"]),
                target,
                GEO_CRITERIA,
            )
            _s_up, _s_dn, s_pct, _s_dir = _percent_winning_direction(step_pool)
            _g_up, _g_dn, g_pct, _g_dir = _percent_winning_direction(geo_pool)

            t_feat = target["featVec"]
            s_sim = (
                sum((_feature_similarity_count(t_feat, tw["featVec"]) * 100.0) / 30.0 for tw in step_pool) / len(step_pool)
                if step_pool
                else 0.0
            )
            g_sim = (
                sum((_feature_similarity_count(t_feat, tw["featVec"]) * 100.0) / 30.0 for tw in geo_pool) / len(geo_pool)
                if geo_pool
                else 0.0
            )

            smart_candidates: list[tuple[float, bool, list[dict[str, Any]], float]] = []
            if MIN_TWINS <= len(step_pool) <= MAX_TWINS and s_pct is not None and s_pct >= MIN_SMART_WIN_PCT:
                smart_candidates.append((s_pct, True, step_pool, s_sim))
            if MIN_TWINS <= len(geo_pool) <= MAX_TWINS and g_pct is not None and g_pct >= MIN_SMART_WIN_PCT:
                smart_candidates.append((g_pct, False, geo_pool, g_sim))

            if smart_candidates:
                smart_candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
                chosen_pool = smart_candidates[0][2]
                chosen_sim = smart_candidates[0][3]
            else:
                if geo_pool and (g_sim >= s_sim or not step_pool):
                    chosen_pool = geo_pool
                    chosen_sim = g_sim
                else:
                    chosen_pool = step_pool if step_pool else history[-min(len(history), MAX_TWINS):]
                    chosen_sim = (
                        s_sim
                        if step_pool
                        else sum((_feature_similarity_count(t_feat, tw["featVec"]) * 100.0) / 30.0 for tw in chosen_pool)
                        / len(chosen_pool)
                    )

            primary_twin = chosen_pool[0]
            is_same_wd = "YES" if primary_twin["weekday3"] == target["weekday3"] else "NO"
            match_score_cell = round(chosen_sim, 2)

            _, _, _, twin_dir = _percent_winning_direction(chosen_pool)
            if target["actualDir"] in ("UP", "DOWN"):
                if twin_dir == "NEUTRAL":
                    twin_res_cell = "TIE"
                elif twin_dir == target["actualDir"]:
                    twin_res_cell = "WIN"
                else:
                    twin_res_cell = "LOSS"
            else:
                twin_res_cell = "PENDING"

        target["row75"][3] = is_same_wd
        target["row75"][68] = match_score_cell
        target["row75"][74] = twin_res_cell

    narrow_headers_21 = [*NARROW_COPY_HEADERS, "GAME_ID", "SEASON"]
    master_headers_77 = [*MASTER_COLUMN_KEYS, "GAME_ID", "SEASON"]
    header_94 = [*NARROW_COPY_HEADERS, *MASTER_COLUMN_KEYS]
    assert len(header_94) == 94
    header_113 = [*header_94, *NCAAB_EXTRA_19_META_HEADERS]
    assert len(header_113) == 113

    narrow_rows_21: list[list[Any]] = [narrow_headers_21]
    master_rows_77: list[list[Any]] = [master_headers_77]
    master_rows_75_pure: list[list[Any]] = [list(MASTER_COLUMN_KEYS)]
    rows_94: list[list[Any]] = [header_94]
    rows_113_meta: list[list[Any]] = [header_113]

    settled_cnt = 0
    pending_cnt = 0
    false_na_cnt = 0

    for rec in records:
        elep_cols = [f"{int(rec['eleP'][k])} {ELEMENTS[k]}" for k in range(4)]
        final_cols = [f"{int(rec['final'][k])} {ELEMENTS[k]}" for k in range(4)]
        prim_cols = [f"{int(rec['prim'][k])} {ELEMENTS[k]}" for k in range(4)]
        left_19: list[Any] = [
            rec["dayUpper"],
            rec["compositeDateB"],
            rec["dailyPricCell"],
            "",
            *elep_cols,
            "",
            *final_cols,
            "",
            *prim_cols,
            str(rec["geoFig"]).zfill(4),
        ]
        assert len(left_19) == 19

        right_75 = list(rec["row75"])
        assert len(right_75) == 75

        row_94 = [*left_19, *right_75]
        m = rec["meta"]
        extra_19 = [
            str(m["game_id"]),
            str(m["away_tricode"]),
            str(m["home_tricode"]),
            str(m["matchup"]),
            str(m["arena_name"]),
            str(m["arena_city"]),
            str(m["arena_state"]),
            str(m["arena_tz"]),
            float(m["arena_lat"]),
            float(m["arena_lon"]),
            1 if m.get("is_neutral") else 0,
            str(m["start_time_utc"]),
            str(m["start_time_local"]),
            str(m["start_time_et"]),
            int(m["deg1"]),
            int(m["deg2"]),
            int(m["deg3"]),
            float(m["asc_deg"]),
            float(m["mc_deg"]),
        ]
        assert len(extra_19) == 19

        narrow_rows_21.append([*left_19, rec["gameId"], rec["season"]])
        master_rows_77.append([*right_75, rec["gameId"], rec["season"]])
        master_rows_75_pure.append(right_75)
        rows_94.append(row_94)
        rows_113_meta.append([*row_94, *extra_19])

        if rec["actualDir"] in ("UP", "DOWN"):
            settled_cnt += 1
        else:
            pending_cnt += 1

    first_et = records[0]["etIso"] if records else ""
    for rec in records:
        if rec["etIso"] > first_et and settled_cnt > 0:
            if str(rec["row75"][3]) == "N/A" or str(rec["row75"][68]) == "N/A" or str(rec["row75"][74]) == "N/A":
                false_na_cnt += 1

    dur = round(time.monotonic() - t0, 3)
    if log_fn:
        log_fn(
            f"  [Step 4 · {canon_mode}] تکمیل در {dur:.2f}s: {len(rows_94) - 1:,} بازی × ۹۴ و ۱۱۳ ستون "
            f"({settled_cnt:,} Final + {pending_cnt:,} PENDING | N/A کاذب={false_na_cnt})"
        )

    return {
        "gematriaMode": canon_mode,
        "totalGames": len(records),
        "settledGames": settled_cnt,
        "pendingGames": pending_cnt,
        "falseNaCount": false_na_cnt,
        "durationSec": dur,
        "narrowRows21": narrow_rows_21,
        "masterRows77": master_rows_77,
        "masterRows75Pure": master_rows_75_pure,
        "rows94": rows_94,
        "rows113Meta": rows_113_meta,
    }
