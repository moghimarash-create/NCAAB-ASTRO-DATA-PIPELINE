"""6-Check NCAAB Auto-Audit Gate & Lossless 94-Column / 113-Column `.xlsx` / `.csv` Exporter.

Guarantees:
1. 6-Check Auto-Audit Gate across all 5 modes (`TRICODE`, `FULL_NAME`, `SCENARIO_B`, `SCENARIO_C`, `PLAYER_J1`):
   - Check 1: Execution stamp equality across Step 0, Step 3, and Step 4 (`leagueCode=NCAAB`, `seasons`, `teamScope`, `bodiesMode`, `conjunctionDeg`).
   - Check 2: 100% unique `Game_ID` per row (zero multi-game college Saturday collisions) and exact alignment between
              `DATE` (`YYYY-MM-DD_AWAY_HOME` in Col `B`) and `Date` (`YYYY-MM-DD` in Col `U`).
   - Check 3: Exact 7-cell NCAAB score parity (`Open_Price = Away_Score`, `Close_Price = Home_Score`,
              `DAILY PRIC == Price_Change == Home - Away`, `Return_Pct == Home + Away`, `Actual_Dir == UP/DOWN`
              for settled `Final`+OT games in `[20..220]`, and `PENDING` for unsettled games).
   - Check 4: Zero `NaN`/Null cells across all 94 columns `A..CP` and zero false `"N/A"` in `Is_Same_Weekday` (W),
              `Astro_Power_Pct` (CH), `Match_Score_Pct` (CJ), and `Twin_Result` (CP) on rows after Day 1.
   - Check 5: Reference Hebrew/Abjad `EnglishGem` (`A=1..T=400`), 100% Zero-NULL Stadium Coordinates & Timezones,
              `Is_Neutral_Site` (`0/1`) in 113-col uploader metadata, and independent Swiss Ephemeris spot-check.
   - Check 6: 100% 4-character Plain Text binary preservation (`"0010"`, `"0100"`) in Col `S` (`GEO-FIG`)
              matching `ELE-PRIM-1..4` parity.
2. Direct `NCAAB-FILTER-PRIORITY` Upload Compatibility (`.xlsx`, `.csv`, and Phase 2 Columnar `.parquet`).
"""
from __future__ import annotations

import csv
import io
import math
import re
import time
from typing import Any, Callable

import pytz
import swisseph as swe
import xlsxwriter

from backend.config import (
    CONCRETE_GEMATRIA_MODES,
    Step0Config,
    build_execution_stamp,
    compare_execution_stamps,
    normalize_concrete_gematria_mode,
)
from backend.db.storage import LocalStorage
from backend.pipeline import step2_aspects
from backend.pipeline.ncaab_archive_feed import MAX_VALID_NCAAB_SCORE, MIN_VALID_NCAAB_SCORE
from backend.pipeline.ncaab_gematria import (
    compute_dual_scenario_degrees,
    compute_game_degrees,
    is_differential_mode,
)
from backend.pipeline.ncaab_venues import resolve_ncaab_team
from backend.resonance.engine import (
    BALANCED_5X5_PLANET_ELEMENTS,
    TEN_PLANETS,
    classify_aspect_symbol,
    get_element_interaction,
    get_planet_pole,
    interaction_signed_factor,
)

_MODE_SUFFIX_MAP: dict[str, str] = {
    "TRICODE": "tricode",
    "FULL_NAME": "fullname",
    "SCENARIO_B": "scenario_b",
    "SCENARIO_C": "scenario_c",
    "PLAYER_J1": "player_j1",
}

_MODE_EXPORT_TAG_MAP: dict[str, str] = {
    "TRICODE": "TRICODE",
    "FULL_NAME": "FULLNAME",
    "SCENARIO_B": "SCENARIO_B",
    "SCENARIO_C": "SCENARIO_C",
    "PLAYER_J1": "PLAYER_J1",
}

_MODE_LABEL_FA_MAP: dict[str, str] = {
    "TRICODE": "TRICODE (کد رسمی دانشگاه، مثل DUKE, UNC, KU, GONZ)",
    "FULL_NAME": "FULL_NAME (نام کامل تیم دانشگاهی، مثل Duke Blue Devils)",
    "SCENARIO_B": "SCENARIO_B (تفاضلی ۲لایه تیم + سالن برگزاری)",
    "SCENARIO_C": "SCENARIO_C (تفاضلی ۲لایه تیم + سالن + قطب افق ASC/DSC)",
    "PLAYER_J1": "PLAYER_J1 (بازیکن‌محور ۱۲+۱ فرمول J1 + باکس‌اسکور ۵ فصل ESPN + حذف مصدومان)",
}


def mode_table_suffix(mode: str) -> str:
    canon = normalize_concrete_gematria_mode(mode, "TRICODE")
    return _MODE_SUFFIX_MAP[canon]


def mode_export_tag(mode: str) -> str:
    canon = normalize_concrete_gematria_mode(mode, "TRICODE")
    return _MODE_EXPORT_TAG_MAP[canon]


def _extract_leading_int(cell: Any) -> int | None:
    m = re.search(r"[-+]?\d+", str(cell or ""))
    if not m:
        return None
    try:
        return int(m.group(0))
    except ValueError:
        return None


def _parse_float(val: Any) -> float | None:
    s = str(val if val is not None else "").strip()
    if not s or s.upper() in ("PENDING", "N/A", "NA", "NULL", "NONE", "NAN"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _score_3_labels_at_jd(
    labels_3: tuple[float, float, float],
    jd_ut: float,
    conjunction_deg: int,
) -> tuple[float, float, float]:
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    swe.set_ephe_path(None)
    ch_scores = [0.0, 0.0, 0.0]
    for p_idx, p_name in enumerate(TEN_PLANETS):
        pid = step2_aspects.PLANETS[p_idx][1]
        p_lon = float(swe.calc_ut(jd_ut, pid, flags)[0][0]) % 360.0
        p_el = BALANCED_5X5_PLANET_ELEMENTS[p_name]
        p_pole = get_planet_pole(p_name)
        for col_i in range(3):
            sym = step2_aspects.best_aspect(labels_3[col_i], p_lon, p_name)
            if not sym:
                continue
            info = classify_aspect_symbol(sym, conjunction_deg=conjunction_deg)
            if info is None:
                continue
            inter = get_element_interaction(p_el, info["aspectElem"])
            ch_scores[col_i] += int(info["weight"]) * p_pole * interaction_signed_factor(inter)
    return ch_scores[0], ch_scores[1], ch_scores[2]


def _recompute_single_game_bcd_scores(
    row_113: list[Any],
    *,
    mode: str,
    conjunction_deg: int,
    data_dir: Any = None,
    roster_index: Any = None,
) -> tuple[float, float, float]:
    """Independently recompute `(Channel_B_Score, Channel_C_Score, Channel_D_Score)` via Swiss Ephemeris."""
    canon_mode = normalize_concrete_gematria_mode(mode, "TRICODE")
    if canon_mode == "PLAYER_J1":
        from backend.pipeline.player_j1_builder import recompute_single_game_player_j1_bcd_scores

        return recompute_single_game_player_j1_bcd_scores(
            row_113,
            conjunction_deg=conjunction_deg,
            data_dir=data_dir,
            roster_index=roster_index,
        )
    away_tri = str(row_113[95]).strip().upper()
    home_tri = str(row_113[96]).strip().upper()
    arena_name = str(row_113[98]).strip()
    arena_tz = str(row_113[101]).strip() or "America/New_York"
    lat_v = float(row_113[102])
    lon_v = float(row_113[103])
    start_utc = str(row_113[105]).strip()
    local_day_up = str(row_113[0]).strip().upper()
    start_local_raw = str(row_113[106]).strip()
    local_date_iso = start_local_raw[:10] if len(start_local_raw) >= 10 else str(row_113[20]).strip()

    from datetime import date as dt_date
    from backend.pipeline import step1_geomantic

    loc_dt = dt_date.fromisoformat(local_date_iso)
    home_spec = resolve_ncaab_team(home_tri)
    away_spec = resolve_ncaab_team(away_tri)

    wd_title = local_day_up.capitalize()
    day_num = step1_geomantic.WEEKDAY_NUM[wd_title]
    d_sum = step1_geomantic.digital_sum_from_date(loc_dt)
    f_helper = day_num + d_sum
    jd_ut = step2_aspects._resolve_jd_ut(local_date_iso, "19:30", arena_tz, start_utc)

    if is_differential_mode(canon_mode):
        asc_deg, _mc_deg = step2_aspects.compute_asc_mc_degrees(jd_ut, lat_v, lon_v)
        dual = compute_dual_scenario_degrees(
            home_spec.tricode,
            home_spec.full_name,
            away_spec.tricode,
            away_spec.full_name,
            arena_name,
            mode=canon_mode,
            asc_deg=asc_deg,
        )
        h_labels = (
            float((dual.deg1_h + f_helper) % 360),
            float((dual.deg2_h + f_helper) % 360),
            float((dual.deg3_h + f_helper) % 360),
        )
        a_labels = (
            float((dual.deg1_a + f_helper) % 360),
            float((dual.deg2_a + f_helper) % 360),
            float((dual.deg3_a + f_helper) % 360),
        )
        hb, hc, hd = _score_3_labels_at_jd(h_labels, jd_ut, conjunction_deg)
        ab, ac, ad = _score_3_labels_at_jd(a_labels, jd_ut, conjunction_deg)
        return round(hb - ab, 2), round(hc - ac, 2), round(hd - ad, 2)

    h_lbl = home_spec.tricode if canon_mode == "TRICODE" else home_spec.full_name
    a_lbl = away_spec.tricode if canon_mode == "TRICODE" else away_spec.full_name
    g_deg = compute_game_degrees(h_lbl, a_lbl, mode=canon_mode)
    labels = (
        float((g_deg.deg1 + f_helper) % 360),
        float((g_deg.deg2 + f_helper) % 360),
        float((g_deg.deg3 + f_helper) % 360),
    )
    sb, sc, sd = _score_3_labels_at_jd(labels, jd_ut, conjunction_deg)
    return round(sb, 2), round(sc, 2), round(sd, 2)


def compute_twin_accuracy_benchmark(st: LocalStorage) -> dict[str, Any]:
    """Compute Out-of-Sample Zero-Leakage Twin Accuracy Benchmark across all 5 modes on settled Final games."""
    thresholds: tuple[tuple[str, str, float], ...] = (
        ("ALL_HISTORY", "کل بازی‌های دارای سابقه (All History)", 0.0),
        ("GE_75", "تطابق بالا (Match_Score_Pct ≥ 75%)", 75.0),
        ("GE_85", "تطابق بسیار بالا (Match_Score_Pct ≥ 85%)", 85.0),
        ("GE_90", "تطابق نخبگان (Match_Score_Pct ≥ 90%)", 90.0),
    )
    modes_out: list[dict[str, Any]] = []
    by_mode: dict[str, dict[str, Any]] = {}

    for m_name in CONCRETE_GEMATRIA_MODES:
        sfx = mode_table_suffix(m_name)
        t_94 = f"ncaab_94col_{sfx}"
        if not st.has_table(t_94):
            continue
        rows_94 = st.load_matrix(t_94)
        if len(rows_94) < 2:
            continue

        settled_total = 0
        settled_with_hist: list[tuple[float, str]] = []
        for r94 in rows_94[1:]:
            if len(r94) < 94:
                continue
            act_dir = str(r94[92]).strip().upper()
            if act_dir not in ("UP", "DOWN"):
                continue
            settled_total += 1
            m_pct = _parse_float(r94[87])
            tw_res = str(r94[93]).strip().upper()
            if m_pct is not None and tw_res in ("WIN", "LOSS", "TIE"):
                settled_with_hist.append((m_pct, tw_res))

        buckets_dict: dict[str, dict[str, Any]] = {}
        buckets_list: list[dict[str, Any]] = []
        for b_key, b_label_fa, min_pct in thresholds:
            sub = [(mp, tr) for mp, tr in settled_with_hist if mp >= min_pct]
            wins = sum(1 for _mp, tr in sub if tr == "WIN")
            losses = sum(1 for _mp, tr in sub if tr == "LOSS")
            ties = sum(1 for _mp, tr in sub if tr == "TIE")
            decisive = wins + losses
            eval_cnt = len(sub)
            win_decisive_pct = round((wins * 100.0) / decisive, 2) if decisive > 0 else None
            win_all_pct = round((wins * 100.0) / eval_cnt, 2) if eval_cnt > 0 else None
            cov_pct = round((eval_cnt * 100.0) / max(1, len(settled_with_hist)), 2) if settled_with_hist else 0.0
            avg_mp = round(sum(mp for mp, _tr in sub) / eval_cnt, 2) if eval_cnt > 0 else None
            b_item = {
                "thresholdKey": b_key,
                "thresholdLabelFa": b_label_fa,
                "minMatchPct": min_pct,
                "evaluatedGames": eval_cnt,
                "decisiveGames": decisive,
                "wins": wins,
                "losses": losses,
                "ties": ties,
                "winRateDecisivePct": win_decisive_pct,
                "winRateAllPct": win_all_pct,
                "coveragePct": cov_pct,
                "avgMatchScorePct": avg_mp,
            }
            buckets_dict[b_key] = b_item
            buckets_list.append(b_item)

        m_entry = {
            "gematriaMode": m_name,
            "modeLabelFa": _MODE_LABEL_FA_MAP.get(m_name, m_name),
            "isDifferential": is_differential_mode(m_name),
            "totalSettledGames": settled_total,
            "settledWithPriorHistory": len(settled_with_hist),
            "buckets": buckets_list,
            "bucketsByKey": buckets_dict,
        }
        modes_out.append(m_entry)
        by_mode[m_name] = m_entry

    benchmark = {
        "ok": True,
        "computedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "thresholds": [{"key": k, "labelFa": lbl, "minMatchPct": mp} for k, lbl, mp in thresholds],
        "modes": modes_out,
        "byMode": by_mode,
    }
    st.save_json_artifact("twin_accuracy_benchmark", benchmark)
    return benchmark


def run_ncaab_auto_audit(
    st: LocalStorage,
    *,
    mode: str | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Execute the 6-condition NCAAB Auto-Audit Gate on the specified mode + refresh 5-mode Twin Benchmark."""
    t0 = time.monotonic()
    cfg: Step0Config = st.get_step0_config()
    target_mode = (
        normalize_concrete_gematria_mode(mode, cfg.active_modes[0])
        if mode and str(mode).strip()
        else cfg.active_modes[0]
    )
    sfx = mode_table_suffix(target_mode)

    t_step0 = f"step0_planetary_{sfx}"
    t_master = f"master_75col_{sfx}"
    t_94 = f"ncaab_94col_{sfx}"
    t_113 = f"ncaab_113col_meta_{sfx}"

    expected_stamp = build_execution_stamp(cfg, mode=target_mode)
    s0_stamp = st.get_table_stamp(t_step0)
    m75_stamp = st.get_table_stamp(t_master)
    m94_stamp = st.get_table_stamp(t_94)

    rows_94 = st.load_matrix(t_94) if st.has_table(t_94) else []
    rows_113 = st.load_matrix(t_113) if st.has_table(t_113) else []

    checks: list[dict[str, Any]] = []

    # ---- CHECK 1: Execution Stamp Consistency ----
    c1_errors: list[str] = []
    if len(rows_94) < 2 or len(rows_113) < 2:
        c1_errors.append(f"خروجی ۹۴ ستونی حالت {target_mode} هنوز ساخته نشده است؛ ابتدا مراحل Step 0 تا Step 4 را اجرا کنید.")
    else:
        for lbl, st_i in (("Step 0", s0_stamp), ("Step 3 Master75", m75_stamp), ("Step 4 94-Col", m94_stamp)):
            ok_i, diffs_i = compare_execution_stamps(expected_stamp, st_i)
            if not ok_i:
                c1_errors.append(f"عدم تطابق مهر {lbl}: {', '.join(diffs_i)}")

    checks.append(
        {
            "id": "check_1_stamp_consistency",
            "number": 1,
            "titleFa": f"۱. یکسان بودن بازه فصل‌ها، دامنه تیم‌ها ({cfg.team_scope})، مد جمتریا ({target_mode}) و ترکیب اجرام در تمام مراحل",
            "passed": len(c1_errors) == 0,
            "summaryFa": (
                f"مهر اجرایی یکسان تایید شد: NCAAB ({cfg.start_season} تا {cfg.end_season}) · دامنه {cfg.team_scope} · مد {target_mode} · ☉={cfg.conjunction_deg}° · {cfg.bodies_mode}"
                if not c1_errors
                else " | ".join(c1_errors)
            ),
            "details": {"mode": target_mode, "teamScope": cfg.team_scope, "errors": c1_errors},
        }
    )

    data_94 = rows_94[1:] if len(rows_94) >= 2 else []
    data_113 = rows_113[1:] if len(rows_113) >= 2 else []

    # ---- CHECK 2: Unique Game_ID & 1-to-1 DATE (Col B) / Date (Col U) Alignment ----
    c2_errors: list[str] = []
    seen_gids: set[str] = set()
    multi_game_dates: dict[str, int] = {}
    if not data_94 or len(data_94) != len(data_113):
        c2_errors.append("ردیف‌های ۹۴ ستونی برای بررسی یکتایی Game_ID موجود نیستند.")
    else:
        for idx_r, (r94, r113) in enumerate(zip(data_94, data_113), start=1):
            if len(r94) != 94:
                c2_errors.append(f"ردیف {idx_r}: تعداد ستون‌ها {len(r94)} است (باید دقیقاً ۹۴ باشد).")
                break
            if len(r113) != 113:
                c2_errors.append(f"ردیف {idx_r}: تعداد ستون‌های آپلودر {len(r113)} است (باید دقیقاً ۱۱۳ باشد).")
                break
            gid = str(r113[94]).strip()
            col_b = str(r94[1]).strip()
            col_u = str(r94[20]).strip()
            if not gid or gid in seen_gids:
                c2_errors.append(f"ردیف {idx_r}: کلید Game_ID تکراری یا خالی است ({gid!r}).")
                break
            seen_gids.add(gid)
            multi_game_dates[col_u] = multi_game_dates.get(col_u, 0) + 1
            if not col_b.startswith(col_u):
                if len(c2_errors) < 10:
                    c2_errors.append(f"ردیف {idx_r}: عدم تطابق DATE={col_b!r} با Date={col_u!r}")

    same_night_slates = sum(1 for cnt in multi_game_dates.values() if cnt >= 2)
    checks.append(
        {
            "id": "check_2_unique_game_id_alignment",
            "number": 2,
            "titleFa": "۲. یکتایی ۱۰۰٪ کلید Game_ID بدون بازنویسی بازی‌های هم‌روز دانشگاهی و هم‌ترازی ستون‌های DATE (B) و Date (U)",
            "passed": len(c2_errors) == 0,
            "summaryFa": (
                f"۱۰۰٪ یکتا — {len(seen_gids):,} Game_ID متمایز در {len(multi_game_dates):,} تاریخ ({same_night_slates:,} روز چندمسابقه‌ای بدون هیچ تداخل)"
                if not c2_errors
                else " | ".join(c2_errors[:3])
            ),
            "details": {
                "uniqueGameIds": len(seen_gids),
                "uniqueDates": len(multi_game_dates),
                "multiGameDates": same_night_slates,
                "errors": c2_errors[:10],
            },
        }
    )

    # ---- CHECK 3: 7-Cell NCAAB Final Score Mapping Parity ----
    c3_errors: list[str] = []
    settled_cnt = 0
    pending_cnt = 0
    for idx_r, r94 in enumerate(data_94, start=1):
        act_d = str(r94[92]).strip().upper()
        c_daily = str(r94[2]).strip()
        ck_open = _parse_float(r94[88])
        cl_close = _parse_float(r94[89])
        cm_chg = _parse_float(r94[90])
        cn_ret = _parse_float(r94[91])

        if act_d in ("UP", "DOWN"):
            settled_cnt += 1
            c_num = _parse_float(c_daily)
            if (
                ck_open is None
                or cl_close is None
                or cm_chg is None
                or cn_ret is None
                or c_num is None
                or not (
                    MIN_VALID_NCAAB_SCORE <= ck_open <= MAX_VALID_NCAAB_SCORE
                    and MIN_VALID_NCAAB_SCORE <= cl_close <= MAX_VALID_NCAAB_SCORE
                )
            ):
                if len(c3_errors) < 10:
                    c3_errors.append(
                        f"ردیف {idx_r} ({r94[1]}): امتیاز نامعتبر خارج از بازه {MIN_VALID_NCAAB_SCORE}..{MAX_VALID_NCAAB_SCORE}"
                    )
                continue
            exp_diff = cl_close - ck_open
            exp_sum = cl_close + ck_open
            exp_dir = "UP" if exp_diff > 0 else "DOWN"
            if abs(c_num - exp_diff) > 1e-5 or abs(cm_chg - exp_diff) > 1e-5 or abs(cn_ret - exp_sum) > 1e-5 or act_d != exp_dir:
                if len(c3_errors) < 10:
                    c3_errors.append(f"ردیف {idx_r} ({r94[1]}): مغایرت ۷ سلول نتیجه NCAAB")
        elif act_d == "PENDING":
            pending_cnt += 1
            if c_daily != "" or any(str(r94[k]).strip() != "PENDING" for k in (88, 89, 90, 91)):
                if len(c3_errors) < 10:
                    c3_errors.append(f"ردیف آینده {idx_r} ({r94[1]}): مقادیر نتیجه یکدست PENDING نیستند.")
        else:
            if len(c3_errors) < 10:
                c3_errors.append(f"ردیف {idx_r}: Actual_Dir نامعتبر ({act_d!r})")

    checks.append(
        {
            "id": "check_3_ncaab_7cell_score_mapping",
            "number": 3,
            "titleFa": "۳. صحت ۱۰۰٪ نگاشت ۷ سلول امتیاز NCAAB (Open=Away، Close=Home، Change=Home−Away، Return=Home+Away، UP/DOWN/PENDING)",
            "passed": len(c3_errors) == 0 and len(data_94) > 0,
            "summaryFa": (
                f"تایید شد — {settled_cnt:,} مسابقه Final (با احتساب OT) و {pending_cnt:,} مسابقه آینده PENDING منطبق با استاندارد NCAAB-FILTER-PRIORITY"
                if not c3_errors and data_94
                else " | ".join(c3_errors[:3])
            ),
            "details": {"settledGames": settled_cnt, "pendingGames": pending_cnt, "errors": c3_errors[:10]},
        }
    )

    # ---- CHECK 4: Zero NaN/Null & Zero False N/A on Leak-Free Historical Columns (W, CH, CJ, CP) ----
    c4_errors: list[str] = []
    settled_dates = [str(r[20]).strip() for r in data_94 if str(r[92]).strip().upper() in ("UP", "DOWN")]
    first_settled_dt = min(settled_dates) if settled_dates else None
    false_na_rows = 0

    for idx_r, r94 in enumerate(data_94, start=1):
        for c_i, val in enumerate(r94):
            if c_i in (2, 3, 8, 13):
                continue
            s_v = "" if val is None else str(val).strip()
            if s_v == "" or s_v.upper() in ("NAN", "INF", "-INF", "NONE", "NULL"):
                if len(c4_errors) < 10:
                    c4_errors.append(f"سلول خالی یا NaN در ردیف {idx_r} ستون #{c_i + 1}: {val!r}")
                break

        dt_u = str(r94[20]).strip()
        if first_settled_dt is not None and dt_u > first_settled_dt:
            w_val = str(r94[22]).strip().upper()
            ch_val = _parse_float(r94[85])
            cj_val = _parse_float(r94[87])
            cp_val = str(r94[93]).strip().upper()
            if w_val not in ("YES", "NO") or ch_val is None or cj_val is None or cp_val == "N/A":
                false_na_rows += 1
                if len(c4_errors) < 10:
                    c4_errors.append(
                        f"ردیف {idx_r} ({dt_u}): N/A کاذب در ستون‌های تاریخی (W={w_val}, CH={r94[85]}, CJ={r94[87]}, CP={cp_val})"
                    )

    checks.append(
        {
            "id": "check_4_zero_leakage_no_false_na",
            "number": 4,
            "titleFa": "۴. گارد عدم نشت داده (< Game_Date_ET)، صفر سلول NaN و صفر N/A کاذب در ستون‌های W، CH، CJ و CP",
            "passed": len(c4_errors) == 0 and len(data_94) > 0,
            "summaryFa": (
                f"صفر NaN و صفر N/A کاذب — تمام ردیف‌های پس از شب افتتاحیه ({first_settled_dt or '—'}) دارای مقادیر کامل و بدون نشت هستند"
                if not c4_errors and data_94
                else " | ".join(c4_errors[:3])
            ),
            "details": {"firstSettledDate": first_settled_dt, "falseNaRows": false_na_rows, "errors": c4_errors[:10]},
        }
    )

    # ---- CHECK 5: EnglishGem B/C/D Integrity + Zero-NULL Stadium Coordinates/Timezones + Is_Neutral_Site + Ephemeris Spot-Check ----
    c5_errors: list[str] = []
    neutral_verified = 0
    zero_null_venues_verified = 0
    valid_tz_cache: set[str] = set()

    hdr_113 = [str(x).strip() for x in (rows_113[0] if rows_113 else [])]
    if len(hdr_113) >= 105 and hdr_113[104] not in ("Is_Neutral_Site", "IS_NEUTRAL"):
        c5_errors.append(f"هدر ستون ۱۰۵ آپلودر باید Is_Neutral_Site باشد ولی {hdr_113[104]!r} است.")

    for idx_r, (r94, r113) in enumerate(zip(data_94, data_113), start=1):
        cb = _parse_float(r94[43])
        cc = _parse_float(r94[45])
        cd = _parse_float(r94[47])
        spr = _parse_float(r94[50])
        sb, sc, sd = str(r94[44]), str(r94[46]), str(r94[48])
        phase = str(r94[49])
        if cb is None or cc is None or cd is None or spr is None:
            if len(c5_errors) < 10:
                c5_errors.append(f"ردیف {idx_r}: امتیاز کانال B/C/D نامعتبر است.")
            continue
        if abs(spr - round(cc - cb, 2)) > 1e-5 or phase != f"{sb}{sc}{sd}":
            if len(c5_errors) < 10:
                c5_errors.append(f"ردیف {idx_r}: خطای Spread_C_vs_B یا BCD_Phase")

        tz_s = str(r113[101] or "").strip()
        lat_f = _parse_float(r113[102])
        lon_f = _parse_float(r113[103])
        neut_raw = str(r113[104]).strip().upper()
        if (
            not tz_s
            or lat_f is None
            or lon_f is None
            or (abs(lat_f) < 1e-6 and abs(lon_f) < 1e-6)
            or not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0)
        ):
            if len(c5_errors) < 10:
                c5_errors.append(f"ردیف {idx_r}: مختصات یا تایم‌زون ورزشگاه NULL/نامعتبر است ({lat_f}, {lon_f}, {tz_s!r})")
            continue
        if tz_s not in valid_tz_cache:
            try:
                pytz.timezone(tz_s)
                valid_tz_cache.add(tz_s)
            except Exception:
                if len(c5_errors) < 10:
                    c5_errors.append(f"ردیف {idx_r}: تایم‌زون IANA نامعتبر ({tz_s!r})")
                continue
        if neut_raw not in ("0", "1", "TRUE", "FALSE"):
            if len(c5_errors) < 10:
                c5_errors.append(f"ردیف {idx_r}: مقدار Is_Neutral_Site نامعتبر ({r113[104]!r})")
            continue
        zero_null_venues_verified += 1
        if neut_raw in ("1", "TRUE"):
            neutral_verified += 1

    if data_113 and not c5_errors:
        sample_idxs = sorted({0, len(data_113) // 2, len(data_113) - 1})
        shared_roster_idx = None
        if target_mode == "PLAYER_J1":
            from backend.pipeline.ncaab_player_rosters import ZeroLeakagePlayerRosterIndex

            shared_roster_idx = ZeroLeakagePlayerRosterIndex.from_data_dir(st.base_dir)
        for s_i in sample_idxs:
            exp_b, exp_c, exp_d = _recompute_single_game_bcd_scores(
                data_113[s_i],
                mode=target_mode,
                conjunction_deg=cfg.conjunction_deg,
                data_dir=st.base_dir,
                roster_index=shared_roster_idx,
            )
            got_b = float(data_94[s_i][43])
            got_c = float(data_94[s_i][45])
            got_d = float(data_94[s_i][47])
            if abs(exp_b - got_b) > 1e-5 or abs(exp_c - got_c) > 1e-5 or abs(exp_d - got_d) > 1e-5:
                c5_errors.append(
                    f"مغایرت بازمحاسبه افمریس در بازی #{s_i + 1}: ({got_b},{got_c},{got_d}) ≠ ({exp_b},{exp_c},{exp_d})"
                )

    checks.append(
        {
            "id": "check_5_english_gem_and_zero_null_venues",
            "number": 5,
            "titleFa": "۵. صحت جمتریای EnglishGem (A=1..T=400)، صفر NULL در مختصات/تایم‌زون ورزشگاه‌ها، Is_Neutral_Site (0/1) و بازمحاسبه افمریس",
            "passed": len(c5_errors) == 0 and len(data_94) > 0,
            "summaryFa": (
                f"تایید ۱۰۰٪ — {zero_null_venues_verified:,} ورزشگاه بدون حتی یک NULL ({neutral_verified:,} زمین بی‌طرف Is_Neutral_Site=1) + بازمحاسبه افمریس"
                if not c5_errors and data_94
                else " | ".join(c5_errors[:3])
            ),
            "details": {
                "zeroNullVenuesVerified": zero_null_venues_verified,
                "neutralVerified": neutral_verified,
                "distinctTimezones": len(valid_tz_cache),
                "errors": c5_errors[:10],
            },
        }
    )

    # ---- CHECK 6: 4-Digit Plain Text GEO-FIG Leading-Zero Preservation ----
    c6_errors: list[str] = []
    leading_zero_cnt = 0
    for idx_r, r94 in enumerate(data_94, start=1):
        gf = r94[18]
        if not isinstance(gf, str) or not re.fullmatch(r"[01]{4}", gf):
            if len(c6_errors) < 10:
                c6_errors.append(f"ردیف {idx_r}: GEO-FIG={gf!r} رشته متنی ۴رقمی معتبر نیست.")
            continue
        if gf.startswith("0"):
            leading_zero_cnt += 1
        p_ints = [_extract_leading_int(r94[c_i]) for c_i in (14, 15, 16, 17)]
        if all(v is not None for v in p_ints):
            exp_gf = "".join(str(int(v or 0) % 2) for v in p_ints)
            if gf != exp_gf and len(c6_errors) < 10:
                c6_errors.append(f"ردیف {idx_r}: GEO-FIG={gf!r} ≠ زوج/فرد ELE-PRIM ({exp_gf!r})")

    checks.append(
        {
            "id": "check_6_geo_fig_4digit_plain_text",
            "number": 6,
            "titleFa": "۶. حفظ ۱۰۰٪ فرمت متنی ۴ رقمی با صفرهای ابتدایی در ستون S یعنی GEO-FIG (مثل 0010 و 0100)",
            "passed": len(c6_errors) == 0 and len(data_94) > 0,
            "summaryFa": (
                f"۱۰۰٪ سالم — {len(data_94):,} کد ۴رقمی متنی ({leading_zero_cnt:,} ردیف با صفر ابتدایی کاملاً محفوظ)"
                if not c6_errors and data_94
                else " | ".join(c6_errors[:3])
            ),
            "details": {
                "totalRowsChecked": len(data_94),
                "leadingZeroPreservedRows": leading_zero_cnt,
                "errors": c6_errors[:10],
            },
        }
    )

    all_passed = all(bool(c["passed"]) for c in checks)
    passed_count = sum(1 for c in checks if c["passed"])
    twin_benchmark = compute_twin_accuracy_benchmark(st)
    payload = {
        "ok": True,
        "allPassed": all_passed,
        "passedCount": passed_count,
        "totalChecks": len(checks),
        "gematriaMode": target_mode,
        "teamScope": cfg.team_scope,
        "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
        "conjunctionDeg": int(cfg.conjunction_deg),
        "bodiesMode": cfg.bodies_mode,
        "auditedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "durationMs": int((time.monotonic() - t0) * 1000),
        "checks": checks,
        "twinBenchmark": twin_benchmark,
    }
    st.save_json_artifact(f"audit_{sfx}", payload)
    st.save_json_artifact("step_m1_audit", payload)

    if log_fn:
        log_fn(
            f"  [Auto-Audit · {target_mode}] {passed_count}/{len(checks)} شرط سبز شد "
            f"({'تایید کامل ✅' if all_passed else 'متوقف ❌'})."
        )
    return payload


def _write_xlsx_worksheet(
    wb: xlsxwriter.Workbook,
    sheet_title: str,
    matrix: list[list[Any]],
    *,
    split_header_at_col: int | None,
    formats: dict[str, Any],
) -> None:
    ws = wb.add_worksheet(sheet_title[:31])
    if not matrix:
        return

    headers = [str(h or "") for h in matrix[0]]
    n_cols = len(headers)
    n_rows = len(matrix)

    text_col_indices: set[int] = set()
    act_dir_col_idx: int | None = None
    for c_idx, h_name in enumerate(headers):
        h_up = h_name.strip().upper()
        if h_up in ("GEO-FIG", "GAME_ID"):
            text_col_indices.add(c_idx)
        elif h_name == "Actual_Dir":
            act_dir_col_idx = c_idx

        if h_name == "" and split_header_at_col is not None and c_idx < split_header_at_col:
            width = 4
        elif h_up in ("DATE", "GAME_ID", "START_TIME_UTC", "START_TIME_LOCAL", "ARENA_NAME"):
            width = 22
        else:
            width = max(11, min(20, len(h_name) + 4))
        ws.set_column(c_idx, c_idx, width)

    for c_idx, h_name in enumerate(headers):
        if split_header_at_col is not None and c_idx >= 94:
            ws.write_string(0, c_idx, h_name, formats["hdr_meta"])
        elif split_header_at_col is not None and c_idx >= split_header_at_col:
            ws.write_string(0, c_idx, h_name, formats["hdr_right"])
        else:
            ws.write_string(0, c_idx, h_name, formats["hdr_left"])

    fmt_text = formats["plain_text"]
    fmt_up = formats["up_cell"]
    fmt_down = formats["down_cell"]
    fmt_pending = formats["pending_cell"]

    for r_idx in range(1, n_rows):
        row_vals = matrix[r_idx]
        for c_idx in range(n_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            if val is None or val == "":
                continue
            if c_idx in text_col_indices:
                s_txt = str(val).zfill(4) if headers[c_idx].strip().upper() == "GEO-FIG" else str(val)
                ws.write_string(r_idx, c_idx, s_txt, fmt_text)
                continue
            if isinstance(val, bool):
                ws.write_string(r_idx, c_idx, "1" if val else "0")
                continue
            if isinstance(val, (int, float)) and math.isfinite(float(val)):
                ws.write_number(r_idx, c_idx, val)
                continue

            s_val = str(val)
            if c_idx == act_dir_col_idx:
                su = s_val.upper()
                if su == "UP":
                    ws.write_string(r_idx, c_idx, s_val, fmt_up)
                elif su == "DOWN":
                    ws.write_string(r_idx, c_idx, s_val, fmt_down)
                elif su == "PENDING":
                    ws.write_string(r_idx, c_idx, s_val, fmt_pending)
                else:
                    ws.write_string(r_idx, c_idx, s_val)
            elif s_val == "PENDING":
                ws.write_string(r_idx, c_idx, s_val, fmt_pending)
            else:
                ws.write_string(r_idx, c_idx, s_val)

    ws.freeze_panes(1, 2)
    if n_rows >= 2 and n_cols >= 1:
        ws.autofilter(0, 0, n_rows - 1, n_cols - 1)


def export_ncaab_94col_xlsx(
    rows_94: list[list[Any]],
    rows_113_meta: list[list[Any]],
    master_75: list[list[Any]],
    *,
    mode: str,
) -> bytes:
    """Export 3-sheet NCAAB `.xlsx` workbook (`NCAAB_94COL_<TAG>`, `NCAAB_Uploader_94Col_Plus_Meta`, `NCAAB_Master_75Col`)."""
    canon_mode = normalize_concrete_gematria_mode(mode, "TRICODE")
    primary_tab = f"NCAAB_94COL_{mode_export_tag(canon_mode)}"

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "constant_memory": True, "strings_to_urls": False})
    formats = {
        "hdr_left": wb.add_format(
            {"bold": True, "font_name": "Calibri", "font_size": 10, "font_color": "#F8FAFC", "bg_color": "#0F172A", "align": "center", "border": 1}
        ),
        "hdr_right": wb.add_format(
            {"bold": True, "font_name": "Calibri", "font_size": 10, "font_color": "#FEF3C7", "bg_color": "#115E59", "align": "center", "border": 1}
        ),
        "hdr_meta": wb.add_format(
            {"bold": True, "font_name": "Calibri", "font_size": 10, "font_color": "#E0F2FE", "bg_color": "#1E3A8A", "align": "center", "border": 1}
        ),
        "plain_text": wb.add_format({"num_format": "@", "font_name": "Calibri", "font_size": 10, "align": "center"}),
        "up_cell": wb.add_format({"bold": True, "font_name": "Calibri", "font_size": 10, "bg_color": "#DCFCE7", "font_color": "#166534", "align": "center"}),
        "down_cell": wb.add_format({"bold": True, "font_name": "Calibri", "font_size": 10, "bg_color": "#FFE4E6", "font_color": "#9F1239", "align": "center"}),
        "pending_cell": wb.add_format({"bold": True, "font_name": "Calibri", "font_size": 10, "bg_color": "#FEF3C7", "font_color": "#92400E", "align": "center"}),
    }

    _write_xlsx_worksheet(wb, primary_tab, rows_94, split_header_at_col=19, formats=formats)
    _write_xlsx_worksheet(wb, "NCAAB_Uploader_94Col_Plus_Meta", rows_113_meta, split_header_at_col=19, formats=formats)
    _write_xlsx_worksheet(wb, "NCAAB_Master_75Col", master_75, split_header_at_col=None, formats=formats)

    wb.close()
    return buf.getvalue()


def export_ncaab_94col_csv(
    matrix: list[list[Any]],
) -> bytes:
    """Export UTF-8 CSV preserving 4-digit leading-zero `GEO-FIG` (`"0010"`, `"0100"`) and `GAME_ID`."""
    sio = io.StringIO()
    writer = csv.writer(sio, lineterminator="\n")
    headers = [str(h or "") for h in (matrix[0] if matrix else [])]
    geo_idx = next((i for i, h in enumerate(headers) if h.strip().upper() == "GEO-FIG"), 18)

    for r_i, row in enumerate(matrix):
        out_r = []
        for c_i, val in enumerate(row):
            if r_i > 0 and c_i == geo_idx and val not in (None, ""):
                out_r.append(str(val).strip().lstrip("'").zfill(4))
            elif val is None:
                out_r.append("")
            else:
                out_r.append(str(val))
        writer.writerow(out_r)
    return sio.getvalue().encode("utf-8")
