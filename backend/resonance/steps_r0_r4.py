"""Step 3 (Part B) — 75-Column Master Resonance Feature Matrix Builder (`T..CP`) for NBA Games.

Supports both Single-Profile modes (`TRICODE`, `FULL_NAME` — 100% verbatim reference math) and
Dual Differential modes (`SCENARIO_B`, `SCENARIO_C` — `Home − Away` with 3 strict guards):
- Guard 1 (Ambient Sky Invariance): `Day_Ruler`, `Hour17_Ruler`, `Ruler_Elem`, `Ruler_Polarity`,
  `Ruler_Sync`, `Retro_Count`, `Velocity_Regime`, and `Is_Same_Weekday` preserve exact match sky values
  and are NEVER subtracted from themselves.
- Guard 2 (Pure Numeric Differential `Home − Away` & Standard Categorical Re-derivation):
  All degree-dependent numeric features (`Fire..Water_Score/Count`, `Yang/Yin/Net_Polarity`,
  `Channel_B/C/D_Score`, `Spread_C_vs_B`, `Same..Opposite_Count/Weight/Pct`, `Harmony_Ratio`,
  `Hard/Soft_Aspect_Count`, `Hard_Aspect_Pct`, `Fast5_Yang/Yin/Net`, `Outer5_Net`, `Astro_Power_Raw`)
  are computed as `Net = Home_Val − Away_Val`, and categorical regimes are derived in the exact
  standard vocabulary of `MASTER_COLUMNS_META` (`100%` compatible with `NBA-FILTER-PRIORITY`).
- Guard 3 (Strict Zero-Leakage `< Game_Date_ET` Settled-Only Percentile):
  `Astro_Power_Pct` (Col `CH`) & `Astro_Power_Tier` (Col `CI`) are evaluated AFTER forming the
  differential `Astro_Power_Raw`, strictly against settled Final games with `Game_Date_ET < target.Game_Date_ET`.
"""
from __future__ import annotations

import bisect
from datetime import date
from typing import Any, Sequence

from backend.resonance.engine import (
    BALANCED_5X5_PLANET_ELEMENTS,
    ELEMENTS_4,
    TEN_PLANETS,
    ParsedGameBlock,
    classify_aspect_symbol,
    get_element_interaction,
    get_element_pole,
    get_planet_pole,
    interaction_multiplier,
    interaction_signed_factor,
)

WEEKDAYS_7: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
CHALDEAN_7_RULERS: tuple[str, ...] = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn")
POLES_2: tuple[str, ...] = ("YANG", "YIN")
RULER_SYNCS_2: tuple[str, ...] = ("SAME_POLE", "CROSS_POLE")
POLARITY_LOCKS_3: tuple[str, ...] = ("YANG_LOCK", "BALANCED", "YIN_LOCK")
SPREAD_REGIMES_3: tuple[str, ...] = ("ASSET_DOMINANT", "NEUTRAL_SPREAD", "USD_DOMINANT")
BCD_PHASES_8: tuple[str, ...] = ("+++", "++-", "+-+", "+--", "-++", "-+-", "--+", "---")
ELEM_PAIRS_12: tuple[str, ...] = tuple(
    f"{e1}+{e2}" for e1 in ELEMENTS_4 for e2 in ELEMENTS_4 if e1 != e2
)
INTERACTION_REGIMES_3: tuple[str, ...] = ("HARMONIC", "MIXED", "CLASH")
HARD_SOFT_REGIMES_3: tuple[str, ...] = ("HARD_DOMINANT", "BALANCED", "SOFT_DOMINANT")
SUB_POLARITIES_3: tuple[str, ...] = ("YANG", "BALANCED", "YIN")
FAST_OUTER_SYNCS_2: tuple[str, ...] = ("ALIGNED", "DIVERGENT")
PLANET_POL_SIGNS_3: tuple[str, ...] = ("+", "-", "0")
VELOCITY_REGIMES_3: tuple[str, ...] = ("FAST_DIRECT", "NORMAL", "RETRO_HEAVY")
ASTRO_POWER_TIERS_4: tuple[str, ...] = ("LOW", "MEDIUM", "HIGH", "EXTREME")
TWIN_RESULTS_3: tuple[str, ...] = ("WIN", "LOSS", "TIE")

MASTER_COLUMNS_META: tuple[dict[str, Any], ...] = (
    {"key": "Row", "step": "R0", "stage": 1, "labelFa": "ردیف بازی", "type": "number"},
    {"key": "Date", "step": "R0", "stage": 1, "labelFa": "تاریخ مسابقه (Game_Date_ET)", "type": "string"},
    {"key": "Weekday", "step": "R0", "stage": 1, "labelFa": "روز هفته استادیوم", "type": "string", "options": list(WEEKDAYS_7)},
    {"key": "Is_Same_Weekday", "step": "R0", "stage": 1, "labelFa": "هم‌روز با همزاد اول", "type": "string"},
    {"key": "Day_Ruler", "step": "R0", "stage": 1, "labelFa": "حاکم روز استادیوم", "type": "string", "options": list(CHALDEAN_7_RULERS)},
    {"key": "Hour17_Ruler", "step": "R0", "stage": 1, "labelFa": "حاکم ساعت شروع استادیوم", "type": "string", "options": list(CHALDEAN_7_RULERS)},
    {"key": "Ruler_Elem", "step": "R0", "stage": 1, "labelFa": "عنصر حاکم ساعت", "type": "string", "options": list(ELEMENTS_4)},
    {"key": "Ruler_Polarity", "step": "R0", "stage": 1, "labelFa": "قطب حاکم ساعت", "type": "string", "options": list(POLES_2)},
    {"key": "Ruler_Sync", "step": "R0", "stage": 1, "labelFa": "هم‌فازی حاکم روز/ساعت", "type": "string", "options": list(RULER_SYNCS_2)},
    {"key": "Fire_Score", "step": "R1", "stage": 2, "labelFa": "انرژی آتش", "type": "number"},
    {"key": "Earth_Score", "step": "R1", "stage": 2, "labelFa": "انرژی خاک", "type": "number"},
    {"key": "Air_Score", "step": "R1", "stage": 2, "labelFa": "انرژی هوا", "type": "number"},
    {"key": "Water_Score", "step": "R1", "stage": 2, "labelFa": "انرژی آب", "type": "number"},
    {"key": "Fire_Count", "step": "R1", "stage": 2, "labelFa": "تعداد آتش", "type": "number"},
    {"key": "Earth_Count", "step": "R1", "stage": 2, "labelFa": "تعداد خاک", "type": "number"},
    {"key": "Air_Count", "step": "R1", "stage": 2, "labelFa": "تعداد هوا", "type": "number"},
    {"key": "Water_Count", "step": "R1", "stage": 2, "labelFa": "تعداد آب", "type": "number"},
    {"key": "Dom_Elem_1", "step": "R1", "stage": 2, "labelFa": "عنصر غالب اول", "type": "string", "options": list(ELEMENTS_4)},
    {"key": "Dom_Elem_2", "step": "R1", "stage": 2, "labelFa": "عنصر غالب دوم", "type": "string", "options": list(ELEMENTS_4)},
    {"key": "Elem_Pair", "step": "R1", "stage": 2, "labelFa": "جفت عنصر غالب", "type": "string", "options": list(ELEM_PAIRS_12)},
    {"key": "Yang_Score", "step": "R1", "stage": 2, "labelFa": "امتیاز یانگ (+)", "type": "number"},
    {"key": "Yin_Score", "step": "R1", "stage": 2, "labelFa": "امتیاز یین (−)", "type": "number"},
    {"key": "Net_Polarity", "step": "R1", "stage": 2, "labelFa": "خالص قطبیت (Yang−Yin)", "type": "number"},
    {"key": "Polarity_Lock", "step": "R1", "stage": 2, "labelFa": "قفل قطبیت ۵×۵", "type": "string", "options": list(POLARITY_LOCKS_3)},
    {"key": "Channel_B_Score", "step": "R1", "stage": 2, "labelFa": "امتیاز کانال B (DEG1)", "type": "number"},
    {"key": "Channel_B_Sign", "step": "R1", "stage": 2, "labelFa": "علامت کانال B", "type": "string", "options": ["+", "-"]},
    {"key": "Channel_C_Score", "step": "R1", "stage": 2, "labelFa": "امتیاز کانال C (DEG2)", "type": "number"},
    {"key": "Channel_C_Sign", "step": "R1", "stage": 2, "labelFa": "علامت کانال C", "type": "string", "options": ["+", "-"]},
    {"key": "Channel_D_Score", "step": "R1", "stage": 2, "labelFa": "امتیاز کانال D (DEG3)", "type": "number"},
    {"key": "Channel_D_Sign", "step": "R1", "stage": 2, "labelFa": "علامت کانال D", "type": "string", "options": ["+", "-"]},
    {"key": "BCD_Phase", "step": "R1", "stage": 2, "labelFa": "فاز ۸گانه BCD", "type": "string", "options": list(BCD_PHASES_8)},
    {"key": "Spread_C_vs_B", "step": "R1", "stage": 2, "labelFa": "اسپرد C به B", "type": "number"},
    {"key": "Spread_Regime", "step": "R1", "stage": 2, "labelFa": "رژیم اسپرد", "type": "string", "options": list(SPREAD_REGIMES_3)},
    {"key": "Same_Count", "step": "R2", "stage": 3, "labelFa": "تعداد هم‌عنصر (SAME)", "type": "number"},
    {"key": "Friend_Count", "step": "R2", "stage": 3, "labelFa": "تعداد دوست (FRIEND)", "type": "number"},
    {"key": "Neutral_Count", "step": "R2", "stage": 3, "labelFa": "تعداد خنثی (NEUTRAL)", "type": "number"},
    {"key": "Opposite_Count", "step": "R2", "stage": 3, "labelFa": "تعداد متضاد (OPPOSITE)", "type": "number"},
    {"key": "Same_Weight", "step": "R2", "stage": 3, "labelFa": "وزن هم‌عنصر", "type": "number"},
    {"key": "Friend_Weight", "step": "R2", "stage": 3, "labelFa": "وزن دوست", "type": "number"},
    {"key": "Neutral_Weight", "step": "R2", "stage": 3, "labelFa": "وزن خنثی", "type": "number"},
    {"key": "Opposite_Weight", "step": "R2", "stage": 3, "labelFa": "وزن متضاد", "type": "number"},
    {"key": "Same_Pct", "step": "R2", "stage": 3, "labelFa": "درصد هم‌عنصر %", "type": "number"},
    {"key": "Friend_Pct", "step": "R2", "stage": 3, "labelFa": "درصد دوست %", "type": "number"},
    {"key": "Opposite_Pct", "step": "R2", "stage": 3, "labelFa": "درصد تضاد %", "type": "number"},
    {"key": "Harmony_Ratio", "step": "R2", "stage": 3, "labelFa": "نسبت هماهنگی (Harmony)", "type": "number"},
    {"key": "Interaction_Regime", "step": "R2", "stage": 3, "labelFa": "رژیم برهم‌کنش ۴حالته", "type": "string", "options": list(INTERACTION_REGIMES_3)},
    {"key": "Hard_Aspect_Count", "step": "R2", "stage": 3, "labelFa": "تعداد اسپکت سخت", "type": "number"},
    {"key": "Soft_Aspect_Count", "step": "R2", "stage": 3, "labelFa": "تعداد اسپکت نرم", "type": "number"},
    {"key": "Hard_Aspect_Pct", "step": "R2", "stage": 3, "labelFa": "درصد اسپکت سخت %", "type": "number"},
    {"key": "Hard_Soft_Regime", "step": "R2", "stage": 3, "labelFa": "رژیم سخت/نرم اسپکت", "type": "string", "options": list(HARD_SOFT_REGIMES_3)},
    {"key": "Fast5_Yang", "step": "R3", "stage": 4, "labelFa": "یانگ ۵ سیاره سریع", "type": "number"},
    {"key": "Fast5_Yin", "step": "R3", "stage": 4, "labelFa": "یین ۵ سیاره سریع", "type": "number"},
    {"key": "Fast5_Net", "step": "R3", "stage": 4, "labelFa": "خالص ۵ سیاره سریع", "type": "number"},
    {"key": "Fast5_Polarity", "step": "R3", "stage": 4, "labelFa": "قطبیت ۵ سیاره سریع", "type": "string", "options": list(SUB_POLARITIES_3)},
    {"key": "Fast5_Dom_Elem", "step": "R3", "stage": 4, "labelFa": "عنصر غالب ۵ سریع", "type": "string", "options": list(ELEMENTS_4)},
    {"key": "Outer5_Net", "step": "R3", "stage": 4, "labelFa": "خالص ۵ سیاره بیرونی", "type": "number"},
    {"key": "Outer5_Polarity", "step": "R3", "stage": 4, "labelFa": "قطبیت ۵ بیرونی", "type": "string", "options": list(SUB_POLARITIES_3)},
    {"key": "Fast_Outer_Sync", "step": "R3", "stage": 4, "labelFa": "هم‌جهتی سریع/بیرونی", "type": "string", "options": list(FAST_OUTER_SYNCS_2)},
    {"key": "Sun_Pol", "step": "R3", "stage": 4, "labelFa": "قطب خورشید ☉", "type": "string", "options": list(PLANET_POL_SIGNS_3)},
    {"key": "Moon_Pol", "step": "R3", "stage": 4, "labelFa": "قطب ماه ☽", "type": "string", "options": list(PLANET_POL_SIGNS_3)},
    {"key": "Mercury_Pol", "step": "R3", "stage": 4, "labelFa": "قطب عطارد ☿", "type": "string", "options": list(PLANET_POL_SIGNS_3)},
    {"key": "Venus_Pol", "step": "R3", "stage": 4, "labelFa": "قطب زهره ♀", "type": "string", "options": list(PLANET_POL_SIGNS_3)},
    {"key": "Mars_Pol", "step": "R3", "stage": 4, "labelFa": "قطب مریخ ♂", "type": "string", "options": list(PLANET_POL_SIGNS_3)},
    {"key": "Retro_Count", "step": "R3", "stage": 4, "labelFa": "تعداد سیارات راجع", "type": "number"},
    {"key": "Velocity_Regime", "step": "R3", "stage": 4, "labelFa": "رژیم سرعت سیارات", "type": "string", "options": list(VELOCITY_REGIMES_3)},
    {"key": "Astro_Power_Raw", "step": "R3", "stage": 4, "labelFa": "قدرت خام نجومی", "type": "number"},
    {"key": "Astro_Power_Pct", "step": "R3", "stage": 4, "labelFa": "صدک قدرت نجومی (<Game_Date_ET)", "type": "number"},
    {"key": "Astro_Power_Tier", "step": "R3", "stage": 4, "labelFa": "سطح قدرت نجومی", "type": "string", "options": list(ASTRO_POWER_TIERS_4)},
    {"key": "Match_Score_Pct", "step": "R0", "stage": 5, "labelFa": "درصد تطابق همزاد (<Game_Date_ET) %", "type": "number"},
    {"key": "Open_Price", "step": "R0", "stage": 5, "labelFa": "امتیاز میهمان (Away_Score)", "type": "number"},
    {"key": "Close_Price", "step": "R0", "stage": 5, "labelFa": "امتیاز میزبان (Home_Score)", "type": "number"},
    {"key": "Price_Change", "step": "R0", "stage": 5, "labelFa": "تفاضل امتیاز (Home − Away)", "type": "number"},
    {"key": "Return_Pct", "step": "R0", "stage": 5, "labelFa": "مجموع امتیاز دو تیم (Home + Away)", "type": "number"},
    {"key": "Actual_Dir", "step": "R0", "stage": 5, "labelFa": "برنده واقعی (UP=میزبان / DOWN=میهمان)", "type": "string", "options": ["UP", "DOWN", "PENDING"]},
    {"key": "Twin_Result", "step": "R0", "stage": 5, "labelFa": "نتیجه همزاد (WIN/LOSS/TIE)", "type": "string"},
)

MASTER_COLUMN_KEYS: tuple[str, ...] = tuple(c["key"] for c in MASTER_COLUMNS_META)
assert len(MASTER_COLUMN_KEYS) == 75


def _build_cell_lookup_for_blocks(
    blocks: Sequence[ParsedGameBlock],
    conjunction_deg: int,
) -> tuple[
    list[tuple[tuple[int, int, int], ...]],
    list[tuple[tuple[int, int, int], ...] | None],
    list[list[tuple[int, int, int, bool, float, float, float] | None]],
    list[int],
]:
    cdeg = 360 if int(conjunction_deg) == 360 else 0
    el_to_idx = {"Fire": 0, "Earth": 1, "Air": 2, "Water": 3}
    inter_to_id = {"SAME": 0, "FRIEND": 1, "NEUTRAL": 2, "OPPOSITE": 3}

    sym_to_id: dict[str, int] = {"": 0}
    distinct_syms: list[str] = [""]

    def _intern(s: str) -> int:
        sid = sym_to_id.get(s)
        if sid is not None:
            return sid
        nid = len(distinct_syms)
        sym_to_id[s] = nid
        distinct_syms.append(s)
        return nid

    block_home_ids: list[tuple[tuple[int, int, int], ...]] = []
    block_away_ids: list[tuple[tuple[int, int, int], ...] | None] = []
    for blk in blocks:
        h_grid = tuple((_intern(sb), _intern(sc), _intern(sd)) for sb, sc, sd in blk.planet_syms)
        block_home_ids.append(h_grid)
        if blk.is_differential and len(blk.away_planet_syms) == 10:
            a_grid = tuple((_intern(sb), _intern(sc), _intern(sd)) for sb, sc, sd in blk.away_planet_syms)
            block_away_ids.append(a_grid)
        else:
            block_away_ids.append(None)

    n_syms = len(distinct_syms)
    cell_lut: list[list[tuple[int, int, int, bool, float, float, float] | None]] = [
        [None] * n_syms for _ in range(10)
    ]
    p_el_indices = [el_to_idx[BALANCED_5X5_PLANET_ELEMENTS[p]] for p in TEN_PLANETS]
    p_poles = [get_planet_pole(p) for p in TEN_PLANETS]

    for sym_id in range(1, n_syms):
        info = classify_aspect_symbol(distinct_syms[sym_id], conjunction_deg=cdeg)
        if info is None:
            continue
        a_el = info["aspectElem"]
        a_idx = el_to_idx[a_el]
        w = int(info["weight"])
        nat = info["nature"]
        for p_idx, p_name in enumerate(TEN_PLANETS):
            p_el = BALANCED_5X5_PLANET_ELEMENTS[p_name]
            inter = get_element_interaction(p_el, a_el)
            i_id = inter_to_id[inter]
            mult = interaction_multiplier(inter)
            p_sc = 0.60 * w * mult
            a_sc = 0.40 * w * mult
            signed_c = w * p_poles[p_idx] * interaction_signed_factor(inter)
            is_hard = (inter not in ("SAME", "FRIEND")) if nat in ("CONJ", "MINOR") else (nat == "HARD")
            cell_lut[p_idx][sym_id] = (a_idx, i_id, w, is_hard, p_sc, a_sc, signed_c)

    return block_home_ids, block_away_ids, cell_lut, p_el_indices


def _evaluate_profile_30_cell_stats(
    sym_grid: tuple[tuple[int, int, int], ...],
    cell_lut: list[list[tuple[int, int, int, bool, float, float, float] | None]],
    p_el_indices: list[int],
) -> dict[str, Any]:
    """Compute exact single-profile 30-cell resonance accumulators & ratios."""
    el_scores = [0.0, 0.0, 0.0, 0.0]
    el_counts = [0, 0, 0, 0]
    ch_scores = [0.0, 0.0, 0.0]
    ch_yang_cnt = [0, 0, 0]
    ch_yin_cnt = [0, 0, 0]

    inter_cnt = [0, 0, 0, 0]
    inter_wt = [0, 0, 0, 0]
    hard_cnt = 0
    soft_cnt = 0

    fast_el_scores = [0.0, 0.0, 0.0, 0.0]
    fast_yang = 0.0
    fast_yin = 0.0
    outer_yang = 0.0
    outer_yin = 0.0
    fast_planet_pol = ["0", "0", "0", "0", "0"]
    fast_planet_signed = [0.0, 0.0, 0.0, 0.0, 0.0]
    active_fast_cells = 0

    for p_idx in range(10):
        p_e_idx = p_el_indices[p_idx]
        lut_p = cell_lut[p_idx]
        row_ids = sym_grid[p_idx]
        p_active = 0
        p_signed_sum = 0.0

        for col_i in range(3):
            sid = row_ids[col_i]
            if not sid:
                continue
            entry = lut_p[sid]
            if entry is None:
                continue
            a_idx, i_id, w, is_hard, p_sc, a_sc, signed_c = entry

            el_scores[p_e_idx] += p_sc
            el_scores[a_idx] += a_sc
            el_counts[p_e_idx] += 1
            el_counts[a_idx] += 1

            ch_scores[col_i] += signed_c
            if signed_c >= 0:
                ch_yang_cnt[col_i] += 1
            else:
                ch_yin_cnt[col_i] += 1

            inter_cnt[i_id] += 1
            inter_wt[i_id] += w
            if is_hard:
                hard_cnt += 1
            else:
                soft_cnt += 1

            p_active += 1
            p_signed_sum += signed_c
            if p_idx < 5:
                active_fast_cells += 1
                fast_el_scores[p_e_idx] += p_sc
                fast_el_scores[a_idx] += a_sc
                if p_e_idx in (0, 2):
                    fast_yang += p_sc
                else:
                    fast_yin += p_sc
                if a_idx in (0, 2):
                    fast_yang += a_sc
                else:
                    fast_yin += a_sc
            else:
                if p_e_idx in (0, 2):
                    outer_yang += p_sc
                else:
                    outer_yin += p_sc
                if a_idx in (0, 2):
                    outer_yang += a_sc
                else:
                    outer_yin += a_sc

        if p_idx < 5:
            fast_planet_signed[p_idx] = p_signed_sum
            fast_planet_pol[p_idx] = "0" if p_active == 0 else ("+" if p_signed_sum >= 0 else "-")

    fire_sc = round(el_scores[0], 2)
    earth_sc = round(el_scores[1], 2)
    air_sc = round(el_scores[2], 2)
    water_sc = round(el_scores[3], 2)
    yang_sc = round(fire_sc + air_sc, 2)
    yin_sc = round(earth_sc + water_sc, 2)
    net_pol = round(yang_sc - yin_sc, 2)

    ch_b_sc = round(ch_scores[0], 2)
    ch_c_sc = round(ch_scores[1], 2)
    ch_d_sc = round(ch_scores[2], 2)

    same_w, friend_w, neutral_w, opp_w = inter_wt
    tot_inter_w = max(1, same_w + friend_w + neutral_w + opp_w)
    same_pct = round((same_w * 100.0) / tot_inter_w, 2)
    friend_pct = round((friend_w * 100.0) / tot_inter_w, 2)
    opp_pct = round((opp_w * 100.0) / tot_inter_w, 2)
    harm_denom = max(1, same_w + friend_w + opp_w)
    harmony_ratio = round((same_w + friend_w) / float(harm_denom), 4)

    tot_hs = max(1, hard_cnt + soft_cnt)
    hard_pct = round((hard_cnt * 100.0) / tot_hs, 2)

    f5_yang = round(fast_yang, 2)
    f5_yin = round(fast_yin, 2)
    f5_net = round(f5_yang - f5_yin, 2)
    o5_net = round(outer_yang - outer_yin, 2)

    astro_power_raw = round(
        same_w * 1.35 + friend_w * 1.10 + opp_w * 1.25 + neutral_w * 0.75 + 2.0 * active_fast_cells,
        2,
    )

    return {
        "el_scores": el_scores,
        "fire_sc": fire_sc,
        "earth_sc": earth_sc,
        "air_sc": air_sc,
        "water_sc": water_sc,
        "el_counts": el_counts,
        "yang_sc": yang_sc,
        "yin_sc": yin_sc,
        "net_pol": net_pol,
        "ch_b_sc": ch_b_sc,
        "ch_c_sc": ch_c_sc,
        "ch_d_sc": ch_d_sc,
        "ch_yang_cnt": ch_yang_cnt,
        "ch_yin_cnt": ch_yin_cnt,
        "inter_cnt": inter_cnt,
        "inter_wt": inter_wt,
        "same_pct": same_pct,
        "friend_pct": friend_pct,
        "opp_pct": opp_pct,
        "harmony_ratio": harmony_ratio,
        "hard_cnt": hard_cnt,
        "soft_cnt": soft_cnt,
        "hard_pct": hard_pct,
        "fast_el_scores": fast_el_scores,
        "f5_yang": f5_yang,
        "f5_yin": f5_yin,
        "f5_net": f5_net,
        "o5_net": o5_net,
        "fast_planet_pol": fast_planet_pol,
        "fast_planet_signed": fast_planet_signed,
        "astro_power_raw": astro_power_raw,
    }


def build_master_75col_for_games(
    blocks: Sequence[ParsedGameBlock],
    *,
    conjunction_deg: int = 0,
    data_dir: Any = None,
) -> tuple[list[list[Any]], dict[str, list[Any]], dict[str, dict[str, Any]]]:
    """Compute the 75-column Master Resonance matrix (`T..CP`) + per-`Game_ID` lookup dictionaries.

    Enforces strict Zero-Leakage `< Game_Date_ET` AND settled-only (`is_settled == True`, `actual_dir in ('UP','DOWN')`)
    historical pool on `Astro_Power_Pct` (Col `CH`).
    Returns `(master_77col_with_game_id_and_season, row75_by_game_id, meta_by_game_id)`.
    """
    if blocks and blocks[0].gematria_mode == "PLAYER_J1":
        from backend.pipeline.player_j1_builder import build_master_75col_player_j1_for_games

        return build_master_75col_player_j1_for_games(
            blocks,
            conjunction_deg=conjunction_deg,
            data_dir=data_dir,
        )

    ordered_blocks = sorted(
        blocks,
        key=lambda b: (b.et_iso, b.start_time_utc, b.game_id),
    )
    block_home_ids, block_away_ids, cell_lut, p_el_indices = _build_cell_lookup_for_blocks(
        ordered_blocks,
        conjunction_deg,
    )

    out_rows_77: list[list[Any]] = [[*MASTER_COLUMN_KEYS, "GAME_ID", "SEASON"]]
    row75_by_gid: dict[str, list[Any]] = {}
    meta_by_gid: dict[str, dict[str, Any]] = {}

    prior_settled_powers_sorted: list[float] = []
    pending_same_day_settled_powers: list[float] = []
    prev_et_date: date | None = None

    for i, blk in enumerate(ordered_blocks):
        if prev_et_date is not None and blk.game_date_et > prev_et_date:
            for pw in pending_same_day_settled_powers:
                bisect.insort(prior_settled_powers_sorted, pw)
            pending_same_day_settled_powers.clear()
        prev_et_date = blk.game_date_et

        # Guard 1: Ambient Sky & Planetary Hour Rulers stay 100% invariant (never subtracted!)
        day_r = blk.day_ruler
        hr_r = blk.hour_ruler
        r_elem = BALANCED_5X5_PLANET_ELEMENTS[hr_r]
        r_pol = get_element_pole(r_elem)
        day_r_pol = get_element_pole(BALANCED_5X5_PLANET_ELEMENTS[day_r])
        r_sync = "SAME_POLE" if r_pol == day_r_pol else "CROSS_POLE"

        h_stats = _evaluate_profile_30_cell_stats(block_home_ids[i], cell_lut, p_el_indices)
        away_grid = block_away_ids[i]

        if not blk.is_differential or away_grid is None:
            # ---- Single-Profile Modes (TRICODE, FULL_NAME): 100% Verbatim Reference Math ----
            fire_sc = h_stats["fire_sc"]
            earth_sc = h_stats["earth_sc"]
            air_sc = h_stats["air_sc"]
            water_sc = h_stats["water_sc"]
            el_scores_cmp = h_stats["el_scores"]
            el_counts = h_stats["el_counts"]

            ranked_elems = sorted(range(4), key=lambda k: (el_scores_cmp[k], el_counts[k], -k), reverse=True)
            dom_el_1 = ELEMENTS_4[ranked_elems[0]]
            dom_el_2 = ELEMENTS_4[ranked_elems[1]]
            elem_pair = f"{dom_el_1}+{dom_el_2}"

            yang_sc = h_stats["yang_sc"]
            yin_sc = h_stats["yin_sc"]
            net_pol = h_stats["net_pol"]
            tot_pol = yang_sc + yin_sc
            yang_share = (yang_sc / tot_pol) if tot_pol > 1e-6 else 0.50
            if yang_share >= 0.55:
                pol_lock = "YANG_LOCK"
            elif yang_share <= 0.45:
                pol_lock = "YIN_LOCK"
            else:
                pol_lock = "BALANCED"

            ch_b_sc = h_stats["ch_b_sc"]
            ch_c_sc = h_stats["ch_c_sc"]
            ch_d_sc = h_stats["ch_d_sc"]
            ch_yang_cnt = h_stats["ch_yang_cnt"]
            ch_yin_cnt = h_stats["ch_yin_cnt"]
            ch_b_sign = "+" if (ch_b_sc > 0 or (ch_b_sc == 0 and ch_yang_cnt[0] >= ch_yin_cnt[0])) else "-"
            ch_c_sign = "+" if (ch_c_sc > 0 or (ch_c_sc == 0 and ch_yang_cnt[1] >= ch_yin_cnt[1])) else "-"
            ch_d_sign = "+" if (ch_d_sc > 0 or (ch_d_sc == 0 and ch_yang_cnt[2] >= ch_yin_cnt[2])) else "-"
            bcd_phase = f"{ch_b_sign}{ch_c_sign}{ch_d_sign}"

            spread_cb = round(ch_c_sc - ch_b_sc, 2)
            if spread_cb > 4.0:
                spread_reg = "ASSET_DOMINANT"
            elif spread_cb < -4.0:
                spread_reg = "USD_DOMINANT"
            else:
                spread_reg = "NEUTRAL_SPREAD"

            inter_cnt = h_stats["inter_cnt"]
            same_w, friend_w, neutral_w, opp_w = h_stats["inter_wt"]
            same_pct = h_stats["same_pct"]
            friend_pct = h_stats["friend_pct"]
            opp_pct = h_stats["opp_pct"]
            harmony_ratio = h_stats["harmony_ratio"]

            if harmony_ratio >= 0.62 and opp_pct <= 25.0:
                inter_regime = "HARMONIC"
            elif opp_pct >= 34.0 or harmony_ratio <= 0.42:
                inter_regime = "CLASH"
            else:
                inter_regime = "MIXED"

            hard_cnt = h_stats["hard_cnt"]
            soft_cnt = h_stats["soft_cnt"]
            hard_pct = h_stats["hard_pct"]
            if hard_pct >= 58.0:
                hs_regime = "HARD_DOMINANT"
            elif hard_pct <= 42.0:
                hs_regime = "SOFT_DOMINANT"
            else:
                hs_regime = "BALANCED"

            f5_yang = h_stats["f5_yang"]
            f5_yin = h_stats["f5_yin"]
            f5_net = h_stats["f5_net"]
            f5_pol = "YANG" if f5_net > 2.5 else ("YIN" if f5_net < -2.5 else "BALANCED")
            f5_dom_idx = max(range(4), key=lambda k: (h_stats["fast_el_scores"][k], -k))
            f5_dom_el = ELEMENTS_4[f5_dom_idx]

            o5_net = h_stats["o5_net"]
            o5_pol = "YANG" if o5_net > 2.5 else ("YIN" if o5_net < -2.5 else "BALANCED")
            fo_sync = (
                "ALIGNED"
                if (f5_net * o5_net > 0) or (f5_pol == o5_pol and f5_pol != "BALANCED")
                else "DIVERGENT"
            )
            fast_planet_pol = h_stats["fast_planet_pol"]
            astro_power_raw = h_stats["astro_power_raw"]
        else:
            # ---- Dual Differential Modes (SCENARIO_B, SCENARIO_C): Net = Home_Val - Away_Val (Guard 2) ----
            a_stats = _evaluate_profile_30_cell_stats(away_grid, cell_lut, p_el_indices)

            fire_sc = round(h_stats["fire_sc"] - a_stats["fire_sc"], 2)
            earth_sc = round(h_stats["earth_sc"] - a_stats["earth_sc"], 2)
            air_sc = round(h_stats["air_sc"] - a_stats["air_sc"], 2)
            water_sc = round(h_stats["water_sc"] - a_stats["water_sc"], 2)
            net_el_scores = [fire_sc, earth_sc, air_sc, water_sc]
            el_counts = [h_stats["el_counts"][k] - a_stats["el_counts"][k] for k in range(4)]

            ranked_elems = sorted(range(4), key=lambda k: (net_el_scores[k], el_counts[k], -k), reverse=True)
            dom_el_1 = ELEMENTS_4[ranked_elems[0]]
            dom_el_2 = ELEMENTS_4[ranked_elems[1]]
            elem_pair = f"{dom_el_1}+{dom_el_2}"

            yang_sc = round(h_stats["yang_sc"] - a_stats["yang_sc"], 2)
            yin_sc = round(h_stats["yin_sc"] - a_stats["yin_sc"], 2)
            net_pol = round(yang_sc - yin_sc, 2)
            pol_mag = abs(yang_sc) + abs(yin_sc)
            pol_thresh = 0.10 * pol_mag
            if pol_mag > 1e-6 and net_pol >= pol_thresh:
                pol_lock = "YANG_LOCK"
            elif pol_mag > 1e-6 and net_pol <= -pol_thresh:
                pol_lock = "YIN_LOCK"
            else:
                pol_lock = "BALANCED"

            ch_b_sc = round(h_stats["ch_b_sc"] - a_stats["ch_b_sc"], 2)
            ch_c_sc = round(h_stats["ch_c_sc"] - a_stats["ch_c_sc"], 2)
            ch_d_sc = round(h_stats["ch_d_sc"] - a_stats["ch_d_sc"], 2)
            net_yang_cnt = [h_stats["ch_yang_cnt"][k] - a_stats["ch_yang_cnt"][k] for k in range(3)]
            net_yin_cnt = [h_stats["ch_yin_cnt"][k] - a_stats["ch_yin_cnt"][k] for k in range(3)]
            ch_b_sign = "+" if (ch_b_sc > 0 or (ch_b_sc == 0 and net_yang_cnt[0] >= net_yin_cnt[0])) else "-"
            ch_c_sign = "+" if (ch_c_sc > 0 or (ch_c_sc == 0 and net_yang_cnt[1] >= net_yin_cnt[1])) else "-"
            ch_d_sign = "+" if (ch_d_sc > 0 or (ch_d_sc == 0 and net_yang_cnt[2] >= net_yin_cnt[2])) else "-"
            bcd_phase = f"{ch_b_sign}{ch_c_sign}{ch_d_sign}"

            spread_cb = round(ch_c_sc - ch_b_sc, 2)
            if spread_cb > 4.0:
                spread_reg = "ASSET_DOMINANT"
            elif spread_cb < -4.0:
                spread_reg = "USD_DOMINANT"
            else:
                spread_reg = "NEUTRAL_SPREAD"

            inter_cnt = [h_stats["inter_cnt"][k] - a_stats["inter_cnt"][k] for k in range(4)]
            inter_wt_net = [h_stats["inter_wt"][k] - a_stats["inter_wt"][k] for k in range(4)]
            same_w, friend_w, neutral_w, opp_w = inter_wt_net
            same_pct = round(h_stats["same_pct"] - a_stats["same_pct"], 2)
            friend_pct = round(h_stats["friend_pct"] - a_stats["friend_pct"], 2)
            opp_pct = round(h_stats["opp_pct"] - a_stats["opp_pct"], 2)
            harmony_ratio = round(h_stats["harmony_ratio"] - a_stats["harmony_ratio"], 4)

            if harmony_ratio >= 0.08 and opp_pct <= 5.0:
                inter_regime = "HARMONIC"
            elif harmony_ratio <= -0.08 or opp_pct >= 10.0:
                inter_regime = "CLASH"
            else:
                inter_regime = "MIXED"

            hard_cnt = h_stats["hard_cnt"] - a_stats["hard_cnt"]
            soft_cnt = h_stats["soft_cnt"] - a_stats["soft_cnt"]
            hard_pct = round(h_stats["hard_pct"] - a_stats["hard_pct"], 2)
            if hard_pct >= 8.0:
                hs_regime = "HARD_DOMINANT"
            elif hard_pct <= -8.0:
                hs_regime = "SOFT_DOMINANT"
            else:
                hs_regime = "BALANCED"

            f5_yang = round(h_stats["f5_yang"] - a_stats["f5_yang"], 2)
            f5_yin = round(h_stats["f5_yin"] - a_stats["f5_yin"], 2)
            f5_net = round(h_stats["f5_net"] - a_stats["f5_net"], 2)
            f5_pol = "YANG" if f5_net > 2.5 else ("YIN" if f5_net < -2.5 else "BALANCED")
            net_fast_el = [h_stats["fast_el_scores"][k] - a_stats["fast_el_scores"][k] for k in range(4)]
            f5_dom_idx = max(range(4), key=lambda k: (net_fast_el[k], -k))
            f5_dom_el = ELEMENTS_4[f5_dom_idx]

            o5_net = round(h_stats["o5_net"] - a_stats["o5_net"], 2)
            o5_pol = "YANG" if o5_net > 2.5 else ("YIN" if o5_net < -2.5 else "BALANCED")
            fo_sync = (
                "ALIGNED"
                if (f5_net * o5_net > 0) or (f5_pol == o5_pol and f5_pol != "BALANCED")
                else "DIVERGENT"
            )

            fast_planet_pol = []
            for p_idx in range(5):
                net_p = round(h_stats["fast_planet_signed"][p_idx] - a_stats["fast_planet_signed"][p_idx], 2)
                fast_planet_pol.append("0" if abs(net_p) < 1e-9 else ("+" if net_p > 0 else "-"))

            astro_power_raw = round(h_stats["astro_power_raw"] - a_stats["astro_power_raw"], 2)

        # Guard 3: Strict Zero-Leakage < Game_Date_ET Settled-Only percentile AFTER differential feature vector!
        if prior_settled_powers_sorted:
            pos_lt = bisect.bisect_left(prior_settled_powers_sorted, astro_power_raw)
            pos_le = bisect.bisect_right(prior_settled_powers_sorted, astro_power_raw)
            astro_power_pct = round(((pos_lt + pos_le) * 50.0) / len(prior_settled_powers_sorted), 2)
        else:
            astro_power_pct = 50.0

        if blk.is_settled and blk.actual_dir in ("UP", "DOWN"):
            pending_same_day_settled_powers.append(astro_power_raw)

        if astro_power_pct >= 85.0:
            power_tier = "EXTREME"
        elif astro_power_pct >= 60.0:
            power_tier = "HIGH"
        elif astro_power_pct >= 25.0:
            power_tier = "MEDIUM"
        else:
            power_tier = "LOW"

        if blk.is_settled and blk.away_score is not None and blk.home_score is not None and blk.score_diff is not None and blk.total_points is not None:
            op_cell: Any = int(blk.away_score)
            cl_cell: Any = int(blk.home_score)
            ch_cell: Any = int(blk.score_diff)
            ret_cell: Any = int(blk.total_points)
            dir_cell = blk.actual_dir
        else:
            op_cell = "PENDING"
            cl_cell = "PENDING"
            ch_cell = "PENDING"
            ret_cell = "PENDING"
            dir_cell = "PENDING"

        row_75: list[Any] = [
            i + 1,
            blk.et_iso,
            blk.weekday_short,
            "N/A",  # Populated in Step 4 by leak-free twin matcher (Guard 1 & Guard 3)
            day_r,
            hr_r,
            r_elem,
            r_pol,
            r_sync,
            fire_sc,
            earth_sc,
            air_sc,
            water_sc,
            el_counts[0],
            el_counts[1],
            el_counts[2],
            el_counts[3],
            dom_el_1,
            dom_el_2,
            elem_pair,
            yang_sc,
            yin_sc,
            net_pol,
            pol_lock,
            ch_b_sc,
            ch_b_sign,
            ch_c_sc,
            ch_c_sign,
            ch_d_sc,
            ch_d_sign,
            bcd_phase,
            spread_cb,
            spread_reg,
            inter_cnt[0],
            inter_cnt[1],
            inter_cnt[2],
            inter_cnt[3],
            same_w,
            friend_w,
            neutral_w,
            opp_w,
            same_pct,
            friend_pct,
            opp_pct,
            harmony_ratio,
            inter_regime,
            hard_cnt,
            soft_cnt,
            hard_pct,
            hs_regime,
            f5_yang,
            f5_yin,
            f5_net,
            f5_pol,
            f5_dom_el,
            o5_net,
            o5_pol,
            fo_sync,
            fast_planet_pol[0],
            fast_planet_pol[1],
            fast_planet_pol[2],
            fast_planet_pol[3],
            fast_planet_pol[4],
            blk.retro_count,      # Guard 1: Ambient sky Retro_Count (never subtracted!)
            blk.velocity_regime,  # Guard 1: Ambient sky Velocity_Regime (never subtracted!)
            astro_power_raw,
            astro_power_pct,
            power_tier,
            "N/A",  # Match_Score_Pct populated in Step 4 by leak-free twin matcher (Guard 3)
            op_cell,
            cl_cell,
            ch_cell,
            ret_cell,
            dir_cell,
            "N/A",  # Twin_Result populated in Step 4 by leak-free twin matcher (Guard 3)
        ]
        assert len(row_75) == 75

        row75_by_gid[blk.game_id] = row_75
        out_rows_77.append([*row_75, blk.game_id, blk.season])
        meta_by_gid[blk.game_id] = {
            "game_id": blk.game_id,
            "season": blk.season,
            "norm_date": blk.et_iso,
            "away_tricode": blk.away_tricode,
            "home_tricode": blk.home_tricode,
            "away_full_name": blk.away_full_name,
            "home_full_name": blk.home_full_name,
            "matchup": f"{blk.away_tricode} @ {blk.home_tricode}",
            "arena_name": blk.arena_name,
            "arena_city": blk.arena_city,
            "arena_state": blk.arena_state,
            "arena_tz": blk.arena_tz,
            "arena_lat": blk.arena_lat,
            "arena_lon": blk.arena_lon,
            "is_neutral": blk.is_neutral,
            "start_time_utc": blk.start_time_utc,
            "start_time_local": blk.start_time_local,
            "start_time_et": blk.start_time_et,
            "deg1": blk.deg1,
            "deg2": blk.deg2,
            "deg3": blk.deg3,
            "away_deg1": blk.away_deg1,
            "away_deg2": blk.away_deg2,
            "away_deg3": blk.away_deg3,
            "home_gem": blk.home_gem,
            "away_gem": blk.away_gem,
            "combined_gem": blk.combined_gem,
            "asc_deg": blk.asc_deg,
            "dsc_deg": blk.dsc_deg,
            "mc_deg": blk.mc_deg,
            "game_status": 3 if blk.is_settled else 1,
            "game_status_text": blk.game_status_text,
        }

    return out_rows_77, row75_by_gid, meta_by_gid
