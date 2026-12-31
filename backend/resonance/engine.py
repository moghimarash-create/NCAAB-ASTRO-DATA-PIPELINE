"""30-Cell (`10 Canonical Planets × 3 Gematria Channels B/C/D`) & Dual Differential (`Home − Away`) NBA Resonance Engine.

100% Verbatim Mathematical Port from read-only reference `ASTRO-DATA-PIPELINE/backend/resonance/engine.py`:
1. STRICT CHIRON & NODE EXCLUSION in 30-Cell Matrix: Only the 10 canonical planets (`Sun`..`Pluto`)
   enter the 30-cell (`10 planets × 3 channels`) resonance matrix (`Chiron = 0`, `Node = 0`).
2. Single-Profile Modes (`TRICODE`, `FULL_NAME`):
   - `Channel B` = `DEG1` (`english_gem(Home) % 360`)
   - `Channel C` = `DEG2` (`english_gem(Away) % 360`)
   - `Channel D` = `DEG3` (`(english_gem(Home) + english_gem(Away)) % 360`)
3. Dual Differential Modes (`SCENARIO_B`, `SCENARIO_C`):
   - Evaluates one 30-cell matrix for Home's 3-point profile `(DEG1_H, DEG2_H, DEG3_H)` and one 30-cell matrix
     for Away's 3-point profile `(DEG1_A, DEG2_A, DEG3_A)` at the exact same tip-off `jd_ut` and `Step 1` date shift,
     plus the pure differential matrix (`Home − Away`).
4. Keyed strictly by unique `Game_ID`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import swisseph as swe

from backend.config import normalize_concrete_gematria_mode
from backend.pipeline import step1_geomantic, step2_aspects, step3_result_degree
from backend.pipeline.ncaab_gematria import compute_dual_scenario_degrees, is_differential_mode

NY_TZ = ZoneInfo("America/New_York")

TEN_PLANETS: tuple[str, ...] = (
    "Sun",
    "Moon",
    "Mercury",
    "Venus",
    "Mars",
    "Jupiter",
    "Saturn",
    "Uranus",
    "Neptune",
    "Pluto",
)

FAST_5_PLANETS: tuple[str, ...] = ("Sun", "Moon", "Mercury", "Venus", "Mars")
OUTER_5_PLANETS: tuple[str, ...] = ("Jupiter", "Saturn", "Uranus", "Neptune", "Pluto")

PLANET_META: dict[str, dict[str, str]] = {
    "Sun": {"fa": "خورشید", "symbol": "☉"},
    "Moon": {"fa": "ماه", "symbol": "☽"},
    "Mercury": {"fa": "عطارد", "symbol": "☿"},
    "Venus": {"fa": "زهره", "symbol": "♀"},
    "Mars": {"fa": "مریخ", "symbol": "♂"},
    "Jupiter": {"fa": "مشتری", "symbol": "♃"},
    "Saturn": {"fa": "زحل", "symbol": "♄"},
    "Uranus": {"fa": "اورانوس", "symbol": "♅"},
    "Neptune": {"fa": "نپتون", "symbol": "♆"},
    "Pluto": {"fa": "پلوتو", "symbol": "♇"},
}

CANONICAL_10_BY_LOWER: dict[str, int] = {p.lower(): idx for idx, p in enumerate(TEN_PLANETS)}

ELEMENTS_4: tuple[str, ...] = ("Fire", "Earth", "Air", "Water")

BALANCED_5X5_PLANET_ELEMENTS: dict[str, str] = {
    "Sun": "Fire",
    "Moon": "Water",
    "Mercury": "Air",
    "Venus": "Earth",
    "Mars": "Fire",
    "Jupiter": "Fire",
    "Saturn": "Earth",
    "Uranus": "Air",
    "Neptune": "Water",
    "Pluto": "Water",
}

YANG_ELEMENTS: frozenset[str] = frozenset({"Fire", "Air"})
YIN_ELEMENTS: frozenset[str] = frozenset({"Earth", "Water"})

YANG_PLANETS_5: frozenset[str] = frozenset({"Sun", "Mars", "Jupiter", "Mercury", "Uranus"})
YIN_PLANETS_5: frozenset[str] = frozenset({"Venus", "Saturn", "Moon", "Neptune", "Pluto"})

WEEKDAY_FULL_TO_3: dict[str, str] = {
    "MONDAY": "MON",
    "MON": "MON",
    "TUESDAY": "TUE",
    "TUE": "TUE",
    "WEDNESDAY": "WED",
    "WED": "WED",
    "THURSDAY": "THU",
    "THU": "THU",
    "FRIDAY": "FRI",
    "FRI": "FRI",
    "SATURDAY": "SAT",
    "SAT": "SAT",
    "SUNDAY": "SUN",
    "SUN": "SUN",
}

ASPECT_ANGLE_WEIGHTS: dict[int, int] = {
    0: 8,
    360: 8,
    180: 8,
    120: 6,
    90: 6,
    60: 4,
    150: 4,
    72: 4,
    144: 4,
    45: 3,
    135: 3,
    30: 3,
    36: 3,
    108: 3,
    40: 3,
    80: 3,
    160: 3,
    51: 2,
    103: 2,
    154: 2,
    33: 2,
    65: 2,
    98: 2,
    131: 2,
    164: 2,
}

HARD_ASPECT_ANGLES: frozenset[int] = frozenset({45, 90, 135, 150, 180, 51, 103, 154, 33, 65, 98, 131, 164})
SOFT_ASPECT_ANGLES: frozenset[int] = frozenset({30, 60, 120, 72, 144, 36, 108, 40, 80, 160})


def get_element_pole(elem: str) -> str:
    return "YANG" if elem in YANG_ELEMENTS else "YIN"


def get_planet_pole(planet_name: str) -> int:
    return 1 if planet_name in YANG_PLANETS_5 else -1


def get_element_interaction(planet_elem: str, aspect_elem: str) -> str:
    if not planet_elem or not aspect_elem:
        return "NEUTRAL"
    if planet_elem == aspect_elem:
        return "SAME"
    pair = {planet_elem, aspect_elem}
    if pair in ({"Fire", "Air"}, {"Earth", "Water"}):
        return "FRIEND"
    if pair in ({"Fire", "Water"}, {"Air", "Earth"}):
        return "OPPOSITE"
    return "NEUTRAL"


def interaction_multiplier(inter: str) -> float:
    if inter == "SAME":
        return 1.50
    if inter == "FRIEND":
        return 1.20
    if inter == "OPPOSITE":
        return 0.65
    return 0.85


def interaction_signed_factor(inter: str) -> float:
    if inter == "SAME":
        return 1.50
    if inter == "FRIEND":
        return 1.00
    if inter == "OPPOSITE":
        return -1.25
    return 0.25


def is_conjunction_symbol(raw_sym: str) -> bool:
    s = (raw_sym or "").strip()
    if not s:
        return False
    return "\u2609" in s or "\u260c" in s or ord(s[0]) in (9737, 9740) or s.upper() == "CONJ"


def classify_aspect_symbol(raw_sym: str, *, conjunction_deg: int = 0) -> dict[str, Any] | None:
    s = (raw_sym or "").strip()
    if not s:
        return None
    raw_deg = step3_result_degree.zod_aspect_deg(s, conjunction_deg=conjunction_deg)
    if raw_deg is None:
        return None
    deg_int = int(round(float(raw_deg)))
    near_ang = step3_result_degree.nearest_angle(float(raw_deg))
    lookup_ang = near_ang if near_ang is not None else deg_int
    asp_elem = step3_result_degree.aspect_element(deg_int)
    if asp_elem not in ELEMENTS_4:
        return None
    weight = int(ASPECT_ANGLE_WEIGHTS.get(lookup_ang, ASPECT_ANGLE_WEIGHTS.get(deg_int, 2)))
    is_conj = is_conjunction_symbol(s) or lookup_ang in (0, 360)
    if is_conj:
        nature = "CONJ"
    elif lookup_ang in HARD_ASPECT_ANGLES:
        nature = "HARD"
    elif lookup_ang in SOFT_ASPECT_ANGLES:
        nature = "SOFT"
    else:
        nature = "MINOR"
    return {
        "symbol": s,
        "degree": deg_int,
        "angle": lookup_ang,
        "aspectElem": asp_elem,
        "weight": weight,
        "isConjunction": is_conj,
        "nature": nature,
    }


def evaluate_10_planet_aspect_syms_for_degrees(
    degrees_3: tuple[int, int, int],
    local_date_obj: date,
    planet_lons: tuple[float, ...],
) -> tuple[tuple[str, str, str], ...]:
    """Evaluate 10×3 canonical planetary aspect symbols for `(D1, D2, D3)` with Step 1 date shift `f_helper`."""
    wd_title = local_date_obj.strftime("%A")
    f_helper = step1_geomantic.WEEKDAY_NUM[wd_title] + step1_geomantic.digital_sum_from_date(local_date_obj)
    shifted = (
        float((int(degrees_3[0]) + f_helper) % 360),
        float((int(degrees_3[1]) + f_helper) % 360),
        float((int(degrees_3[2]) + f_helper) % 360),
    )
    out: list[tuple[str, str, str]] = []
    for p_idx, p_name in enumerate(TEN_PLANETS):
        p_lon = planet_lons[p_idx]
        s0 = step2_aspects.best_aspect(shifted[0], p_lon, p_name) or ""
        s1 = step2_aspects.best_aspect(shifted[1], p_lon, p_name) or ""
        s2 = step2_aspects.best_aspect(shifted[2], p_lon, p_name) or ""
        out.append((s0, s1, s2))
    return tuple(out)


@dataclass(slots=True)
class ParsedGameBlock:
    seq_row: int
    game_id: str
    season: str
    game_date_et: date
    et_iso: str
    local_date: date
    local_day_upper: str
    weekday_short: str
    away_tricode: str
    home_tricode: str
    away_full_name: str
    home_full_name: str
    arena_name: str
    arena_city: str
    arena_state: str
    arena_tz: str
    arena_lat: float
    arena_lon: float
    is_neutral: bool
    start_time_utc: str
    start_time_local: str
    start_time_et: str
    deg1: int
    deg2: int
    deg3: int
    home_gem: int
    away_gem: int
    combined_gem: int
    asc_deg: float
    mc_deg: float
    is_settled: bool
    game_status_text: str
    away_score: int | None
    home_score: int | None
    score_diff: int | None
    total_points: int | None
    actual_dir: str
    planet_syms: tuple[tuple[str, str, str], ...]
    day_ruler: str
    hour_ruler: str
    hour_index: int
    retro_count: int
    velocity_regime: str
    gematria_mode: str = "TRICODE"
    is_differential: bool = False
    dsc_deg: float = 180.0
    away_deg1: int = 0
    away_deg2: int = 0
    away_deg3: int = 0
    away_planet_syms: tuple[tuple[str, str, str], ...] = ()


def extract_game_blocks_from_step0_and_step2(
    step0_rows: list[list[Any]],
    aspect_rows: list[list[Any]],
    *,
    gematria_mode: str = "TRICODE",
) -> list[ParsedGameBlock]:
    """Join Step 0 per-game rows and Step 2 per-game aspect blocks 1-to-1 by unique `Game_ID`.

    For `SCENARIO_B` and `SCENARIO_C`, attaches both Home `(deg1, deg2, deg3)` + `planet_syms`
    and Away `(away_deg1, away_deg2, away_deg3)` + `away_planet_syms` at the exact tip-off `jd_ut`.
    """
    if len(step0_rows) < 2:
        raise RuntimeError("جدول Step 0 خالی است؛ ابتدا Step 0 را اجرا کنید.")

    canon_mode = normalize_concrete_gematria_mode(gematria_mode, "TRICODE")
    is_diff = is_differential_mode(canon_mode)

    planet_syms_by_gid: dict[str, tuple[tuple[str, str, str], ...]] = {}
    ephem_by_gid: dict[str, tuple[float, float, int, str]] = {}

    trimmed = list(aspect_rows)
    if trimmed and str((trimmed[0][0] if trimmed[0] else "")).strip().lower() == "planet":
        trimmed.pop(0)

    hdr_indices: list[int] = []
    for idx, r in enumerate(trimmed):
        fc = r[0] if r else ""
        fc_low = str(fc or "").strip().lower()
        if fc_low and fc_low != "node" and not step3_result_degree.is_planet_row(fc) and step3_result_degree.is_date_row(fc):
            hdr_indices.append(idx)

    n_rows = len(trimmed)
    for b_i, s_i in enumerate(hdr_indices):
        e_i = hdr_indices[b_i + 1] if (b_i + 1) < len(hdr_indices) else n_rows
        hdr_r = trimmed[s_i] or []
        gid = str(hdr_r[10]).strip() if len(hdr_r) > 10 and hdr_r[10] is not None else ""
        asc_v = float(hdr_r[13]) if len(hdr_r) > 13 and hdr_r[13] not in ("", None) else 0.0
        mc_v = float(hdr_r[14]) if len(hdr_r) > 14 and hdr_r[14] not in ("", None) else 0.0
        ret_v = int(float(hdr_r[15])) if len(hdr_r) > 15 and hdr_r[15] not in ("", None) else 0
        vel_v = str(hdr_r[16]).strip() if len(hdr_r) > 16 and hdr_r[16] not in ("", None) else "NORMAL"

        p_list: list[tuple[str, str, str]] = [("", "", "")] * 10
        for j in range(s_i + 1, e_i):
            rj = trimmed[j] or []
            if not rj:
                continue
            nm_low = str(rj[0] or "").strip().lower()
            if not nm_low or "chiron" in nm_low or "node" in nm_low:
                continue
            p_idx = CANONICAL_10_BY_LOWER.get(nm_low)
            if p_idx is None:
                continue
            sb = str(rj[1] if len(rj) > 1 and rj[1] is not None else "").strip()
            sc = str(rj[2] if len(rj) > 2 and rj[2] is not None else "").strip()
            sd = str(rj[3] if len(rj) > 3 and rj[3] is not None else "").strip()
            p_list[p_idx] = (sb, sc, sd)

        if gid:
            planet_syms_by_gid[gid] = tuple(p_list)
            ephem_by_gid[gid] = (asc_v, mc_v, ret_v, vel_v)

    swe.set_ephe_path(None)
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    ten_pids = tuple(pid for _nm, pid in step2_aspects.PLANETS[:10])
    lons_cache: dict[float, tuple[tuple[float, ...], dict[int, float]]] = {}

    def _get_ten_lons_and_speeds(jd_val: float) -> tuple[tuple[float, ...], dict[int, float]]:
        k = round(jd_val, 7)
        cached = lons_cache.get(k)
        if cached is not None:
            return cached
        lons: list[float] = []
        spds: dict[int, float] = {}
        for pid in ten_pids:
            res, _ = swe.calc_ut(jd_val, pid, flags)
            lons.append(float(res[0]) % 360.0)
            spds[pid] = float(res[3])
        pair = (tuple(lons), spds)
        lons_cache[k] = pair
        return pair

    empty_syms = tuple([("", "", "")] * 10)
    blocks: list[ParsedGameBlock] = []

    for seq_idx, r in enumerate(step0_rows[1:], start=1):
        if not r or len(r) < 32:
            continue
        local_dt_obj = date.fromisoformat(str(r[0]).strip()[:10])
        local_day_up = str(r[2]).strip().upper()
        wd_3 = WEEKDAY_FULL_TO_3.get(local_day_up, local_dt_obj.strftime("%a").upper()[:3])
        deg1 = int(float(r[3]))
        deg2 = int(float(r[4]))
        deg3 = int(float(r[5]))
        time_hm_s = str(r[6]).strip()
        tz_iana = str(r[7]).strip() or "America/New_York"
        lat_f = float(r[8])
        lon_f = float(r[9])
        gid = str(r[13]).strip()
        season = str(r[14]).strip()
        et_iso = str(r[15]).strip()[:10]
        et_date = date.fromisoformat(et_iso)
        start_utc_s = str(r[16]).strip()
        away_tri = str(r[17]).strip().upper()
        home_tri = str(r[18]).strip().upper()
        away_full = str(r[19]).strip()
        home_full = str(r[20]).strip()
        arena_name = str(r[21]).strip()
        arena_city = str(r[22]).strip()
        arena_state = str(r[23]).strip()
        is_neutral = str(r[24]).strip().upper() == "TRUE"
        day_ruler = str(r[26]).strip()
        hour_ruler = str(r[27]).strip()
        hour_idx = int(float(r[28])) if str(r[28]).strip() != "" else 0
        status_txt = str(r[29]).strip()

        raw_away_sc = str(r[30]).strip()
        raw_home_sc = str(r[31]).strip()
        home_gem = int(float(r[32])) if len(r) > 32 and str(r[32]).strip() else 0
        away_gem = int(float(r[33])) if len(r) > 33 and str(r[33]).strip() else 0
        comb_gem = int(float(r[34])) if len(r) > 34 and str(r[34]).strip() else 0

        if raw_away_sc.isdigit() and raw_home_sc.isdigit() and int(raw_away_sc) != int(raw_home_sc):
            a_sc: int | None = int(raw_away_sc)
            h_sc: int | None = int(raw_home_sc)
            diff_sc: int | None = h_sc - a_sc
            tot_pts: int | None = h_sc + a_sc
            act_dir = "UP" if h_sc > a_sc else "DOWN"
            is_settled = True
        else:
            a_sc = None
            h_sc = None
            diff_sc = None
            tot_pts = None
            act_dir = "PENDING"
            is_settled = False

        start_local_s = f"{local_dt_obj.isoformat()} {time_hm_s} {tz_iana}"
        start_et_s = ""
        if start_utc_s:
            try:
                iso_u = start_utc_s[:-1] + "+00:00" if start_utc_s.endswith(("Z", "z")) else start_utc_s
                dt_u = datetime.fromisoformat(iso_u).astimezone(timezone.utc)
                dt_loc = dt_u.astimezone(ZoneInfo(tz_iana))
                dt_et = dt_u.astimezone(NY_TZ)
                start_local_s = dt_loc.strftime("%Y-%m-%d %H:%M ") + (dt_loc.tzname() or tz_iana)
                start_et_s = dt_et.strftime("%H:%M ET")
            except Exception:
                pass

        jd_ut: float | None = None
        if gid in ephem_by_gid:
            asc_v, mc_v, ret_v, vel_v = ephem_by_gid[gid]
        else:
            jd_ut = step2_aspects._resolve_jd_ut(local_dt_obj.isoformat(), time_hm_s, tz_iana, start_utc_s)
            asc_v, mc_v = step2_aspects.compute_asc_mc_degrees(jd_ut, lat_f, lon_f)
            _, spds = _get_ten_lons_and_speeds(jd_ut)
            ret_v, _, vel_v = step2_aspects.compute_retro_and_velocity_from_speeds(spds)

        dsc_v = round((asc_v + 180.0) % 360.0, 2)
        home_syms = planet_syms_by_gid.get(gid, empty_syms)
        away_d1, away_d2, away_d3 = 0, 0, 0
        away_syms: tuple[tuple[str, str, str], ...] = ()

        if is_diff:
            dual_deg = compute_dual_scenario_degrees(
                home_tri,
                home_full,
                away_tri,
                away_full,
                arena_name,
                mode=canon_mode,
                asc_deg=asc_v,
            )
            deg1, deg2, deg3 = dual_deg.home_degrees
            away_d1, away_d2, away_d3 = dual_deg.away_degrees
            if jd_ut is None:
                jd_ut = step2_aspects._resolve_jd_ut(local_dt_obj.isoformat(), time_hm_s, tz_iana, start_utc_s)
            ten_lons, _ = _get_ten_lons_and_speeds(jd_ut)
            if gid not in planet_syms_by_gid:
                home_syms = evaluate_10_planet_aspect_syms_for_degrees((deg1, deg2, deg3), local_dt_obj, ten_lons)
            away_syms = evaluate_10_planet_aspect_syms_for_degrees(
                (away_d1, away_d2, away_d3),
                local_dt_obj,
                ten_lons,
            )
        elif gid not in planet_syms_by_gid:
            if jd_ut is None:
                jd_ut = step2_aspects._resolve_jd_ut(local_dt_obj.isoformat(), time_hm_s, tz_iana, start_utc_s)
            ten_lons, _ = _get_ten_lons_and_speeds(jd_ut)
            home_syms = evaluate_10_planet_aspect_syms_for_degrees((deg1, deg2, deg3), local_dt_obj, ten_lons)

        blocks.append(
            ParsedGameBlock(
                seq_row=seq_idx,
                game_id=gid,
                season=season,
                game_date_et=et_date,
                et_iso=et_iso,
                local_date=local_dt_obj,
                local_day_upper=local_day_up,
                weekday_short=wd_3,
                away_tricode=away_tri,
                home_tricode=home_tri,
                away_full_name=away_full,
                home_full_name=home_full,
                arena_name=arena_name,
                arena_city=arena_city,
                arena_state=arena_state,
                arena_tz=tz_iana,
                arena_lat=lat_f,
                arena_lon=lon_f,
                is_neutral=is_neutral,
                start_time_utc=start_utc_s,
                start_time_local=start_local_s,
                start_time_et=start_et_s,
                deg1=deg1,
                deg2=deg2,
                deg3=deg3,
                home_gem=home_gem,
                away_gem=away_gem,
                combined_gem=comb_gem,
                asc_deg=asc_v,
                mc_deg=mc_v,
                is_settled=is_settled,
                game_status_text=status_txt,
                away_score=a_sc,
                home_score=h_sc,
                score_diff=diff_sc,
                total_points=tot_pts,
                actual_dir=act_dir,
                planet_syms=home_syms,
                day_ruler=day_ruler,
                hour_ruler=hour_ruler,
                hour_index=hour_idx,
                retro_count=ret_v,
                velocity_regime=vel_v,
                gematria_mode=canon_mode,
                is_differential=is_diff,
                dsc_deg=dsc_v,
                away_deg1=away_d1,
                away_deg2=away_d2,
                away_deg3=away_d3,
                away_planet_syms=away_syms,
            )
        )

    return blocks


def build_30_cell_matrix_for_profile(
    ch_degs: tuple[int, int, int],
    planet_syms: tuple[tuple[str, str, str], ...],
    ch_roles_fa: tuple[str, str, str],
    *,
    conjunction_deg: int = 0,
) -> list[dict[str, Any]]:
    """Build a 30-cell (`10 planets × 3 channels B, C, D`) matrix for a specific 3-degree profile."""
    rows_out: list[dict[str, Any]] = []
    ch_names = ("B", "C", "D")

    for p_idx, p_name in enumerate(TEN_PLANETS):
        p_elem = BALANCED_5X5_PLANET_ELEMENTS[p_name]
        p_pole_str = get_element_pole(p_elem)
        p_pole_num = get_planet_pole(p_name)
        is_fast = p_name in FAST_5_PLANETS
        syms_bcd = planet_syms[p_idx] if p_idx < len(planet_syms) else ("", "", "")

        cells: list[dict[str, Any]] = []
        row_signed = 0.0
        active_cnt = 0
        for col_i in range(3):
            raw_sym = syms_bcd[col_i]
            info = classify_aspect_symbol(raw_sym, conjunction_deg=conjunction_deg)
            if info is None:
                cells.append(
                    {
                        "channel": ch_names[col_i],
                        "gematriaValue": ch_degs[col_i],
                        "roleFa": ch_roles_fa[col_i],
                        "active": False,
                        "rawSymbol": "",
                        "symbol": "",
                        "aspectName": "",
                        "aspectDeg": None,
                        "aspectElem": "",
                        "interaction": "EMPTY",
                        "weight": 0,
                        "nature": "EMPTY",
                        "signedContribution": 0.0,
                    }
                )
                continue

            active_cnt += 1
            asp_el = info["aspectElem"]
            inter = get_element_interaction(p_elem, asp_el)
            w = int(info["weight"])
            nat = info["nature"]
            eff_nat = ("SOFT" if inter in ("SAME", "FRIEND") else "HARD") if nat in ("CONJ", "MINOR") else nat
            contrib = round(w * p_pole_num * interaction_signed_factor(inter), 2)
            row_signed += contrib
            cells.append(
                {
                    "channel": ch_names[col_i],
                    "gematriaValue": ch_degs[col_i],
                    "roleFa": ch_roles_fa[col_i],
                    "active": True,
                    "rawSymbol": info["symbol"],
                    "symbol": info["symbol"],
                    "aspectName": f"{info['degree']}° {asp_el}",
                    "aspectDeg": info["degree"],
                    "aspectElem": asp_el,
                    "interaction": inter,
                    "weight": w,
                    "nature": eff_nat,
                    "signedContribution": contrib,
                }
            )

        rounded_row = round(row_signed, 2)
        rows_out.append(
            {
                "planetIndex": p_idx + 1,
                "planet": p_name,
                "planetFa": PLANET_META[p_name]["fa"],
                "planetSymbol": PLANET_META[p_name]["symbol"],
                "planetElement": p_elem,
                "planetPole": p_pole_num,
                "planetPoleLabel": p_pole_str,
                "group": "FAST_5" if is_fast else "OUTER_5",
                "activeCells": active_cnt,
                "rowSignedScore": rounded_row,
                "planetTotalScore": rounded_row,
                "cells": cells,
            }
        )
    return rows_out


def build_30_cell_matrix_for_game(
    blk: ParsedGameBlock,
    *,
    conjunction_deg: int = 0,
) -> list[dict[str, Any]]:
    """Build the 30-cell (`10 planets × 3 channels B, C, D`) transparent astrology matrix for NBA game `blk`."""
    if blk.is_differential:
        _home_m, _away_m, diff_m = build_differential_30_cell_matrices_for_game(
            blk,
            conjunction_deg=conjunction_deg,
        )
        return diff_m

    ch_degs = (blk.deg1, blk.deg2, blk.deg3)
    ch_roles_fa = (
        f"کانال B · میزبان ({blk.home_tricode} · DEG1={blk.deg1}°)",
        f"کانال C · میهمان ({blk.away_tricode} · DEG2={blk.deg2}°)",
        f"کانال D · مجموع ({blk.away_tricode}+{blk.home_tricode} · DEG3={blk.deg3}°)",
    )
    return build_30_cell_matrix_for_profile(
        ch_degs,
        blk.planet_syms,
        ch_roles_fa,
        conjunction_deg=conjunction_deg,
    )


def build_differential_30_cell_matrices_for_game(
    blk: ParsedGameBlock,
    *,
    conjunction_deg: int = 0,
    data_dir: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Build `(home_matrix_30, away_matrix_30, diff_matrix_30)` (`Home − Away`) for `SCENARIO_B`, `SCENARIO_C`, or `PLAYER_J1`."""
    if blk.gematria_mode == "PLAYER_J1":
        from backend.pipeline.player_j1_builder import build_player_j1_inspection_and_matrices

        res_j1 = build_player_j1_inspection_and_matrices(
            blk,
            conjunction_deg=conjunction_deg,
            data_dir=data_dir,
        )
        return res_j1["homeMatrix30"], res_j1["awayMatrix30"], res_j1["diffMatrix30"]

    is_scen_c = blk.gematria_mode == "SCENARIO_C"
    home_degs = (blk.deg1, blk.deg2, blk.deg3)
    away_degs = (blk.away_deg1, blk.away_deg2, blk.away_deg3)

    home_roles_fa = (
        f"کانال B میزبان · کد ۳حرفی ({blk.home_tricode} · DEG1_H={blk.deg1}°)",
        f"کانال C میزبان · نام کامل ({blk.home_full_name} · DEG2_H={blk.deg2}°)",
        (
            f"کانال D میزبان · استادیوم + طالع ASC ({blk.arena_name} + ASC {int(round(blk.asc_deg))}° · DEG3_H={blk.deg3}°)"
            if is_scen_c
            else f"کانال D میزبان · کد + استادیوم ({blk.home_tricode} + {blk.arena_name} · DEG3_H={blk.deg3}°)"
        ),
    )
    away_roles_fa = (
        f"کانال B میهمان · کد ۳حرفی ({blk.away_tricode} · DEG1_A={blk.away_deg1}°)",
        f"کانال C میهمان · نام کامل ({blk.away_full_name} · DEG2_A={blk.away_deg2}°)",
        (
            f"کانال D میهمان · استادیوم + غارب DSC ({blk.arena_name} + DSC {int(round(blk.dsc_deg))}° · DEG3_A={blk.away_deg3}°)"
            if is_scen_c
            else f"کانال D میهمان · کد + استادیوم ({blk.away_tricode} + {blk.arena_name} · DEG3_A={blk.away_deg3}°)"
        ),
    )

    home_mat = build_30_cell_matrix_for_profile(
        home_degs,
        blk.planet_syms,
        home_roles_fa,
        conjunction_deg=conjunction_deg,
    )
    away_mat = build_30_cell_matrix_for_profile(
        away_degs,
        blk.away_planet_syms,
        away_roles_fa,
        conjunction_deg=conjunction_deg,
    )

    diff_mat: list[dict[str, Any]] = []
    ch_names = ("B", "C", "D")
    for p_idx in range(len(TEN_PLANETS)):
        h_row = home_mat[p_idx]
        a_row = away_mat[p_idx]
        diff_cells: list[dict[str, Any]] = []
        active_cnt = 0
        row_net = 0.0
        for col_i in range(3):
            hc = h_row["cells"][col_i]
            ac = a_row["cells"][col_i]
            net_c = round(float(hc["signedContribution"]) - float(ac["signedContribution"]), 2)
            is_act = bool(hc["active"] or ac["active"])
            if is_act:
                active_cnt += 1
            row_net += net_c

            h_part = f"H:{hc['symbol'] or '—'}({hc['signedContribution']:+.2f})" if hc["active"] else "H:—(0)"
            a_part = f"A:{ac['symbol'] or '—'}({ac['signedContribution']:+.2f})" if ac["active"] else "A:—(0)"
            sym_comb = (
                f"{hc['symbol'] or '·'} / {ac['symbol'] or '·'}"
                if is_act
                else ""
            )
            diff_cells.append(
                {
                    "channel": ch_names[col_i],
                    "gematriaValue": home_degs[col_i],
                    "awayGematriaValue": away_degs[col_i],
                    "roleFa": f"تفاضل کانال {ch_names[col_i]} (Home {home_degs[col_i]}° − Away {away_degs[col_i]}°)",
                    "active": is_act,
                    "rawSymbol": sym_comb,
                    "symbol": sym_comb,
                    "aspectName": f"{h_part} − {a_part}" if is_act else "",
                    "aspectDeg": hc["aspectDeg"] if hc["active"] else ac["aspectDeg"],
                    "aspectElem": hc["aspectElem"] if hc["active"] else ac["aspectElem"],
                    "interaction": (
                        f"{hc['interaction']}/{ac['interaction']}"
                        if (hc["active"] and ac["active"])
                        else (hc["interaction"] if hc["active"] else ac["interaction"])
                    ),
                    "weight": int(hc["weight"]) - int(ac["weight"]),
                    "nature": "SOFT" if net_c > 0 else ("HARD" if net_c < 0 else "EMPTY"),
                    "homeActive": bool(hc["active"]),
                    "awayActive": bool(ac["active"]),
                    "homeSymbol": hc["symbol"],
                    "awaySymbol": ac["symbol"],
                    "homeAspectName": hc["aspectName"],
                    "awayAspectName": ac["aspectName"],
                    "homeContribution": float(hc["signedContribution"]),
                    "awayContribution": float(ac["signedContribution"]),
                    "signedContribution": net_c,
                }
            )

        rounded_net = round(row_net, 2)
        diff_mat.append(
            {
                **h_row,
                "activeCells": active_cnt,
                "homeRowScore": float(h_row["rowSignedScore"]),
                "awayRowScore": float(a_row["rowSignedScore"]),
                "rowSignedScore": rounded_net,
                "planetTotalScore": rounded_net,
                "cells": diff_cells,
            }
        )

    return home_mat, away_mat, diff_mat
