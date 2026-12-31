"""Locked `PLAYER_J1` (`12+1` Player-Centric Resonance Engine with `360° Sky LUT` & Single-Player Non-Linear Guard).

Mathematical Specification (100% Locked):
1. Player Name Normalization & Effective Jersey Mapping:
   - `Player_Name_ASCII = normalize_player_name_ascii(player_name)` (Unicode `NFKD` -> standard ASCII Latin,
     e.g. `Nikola Jokić -> Nikola Jokic`, `Luka Dončić -> Luka Doncic`).
   - `Name_Gem = english_gem(Player_Name_ASCII)` (19-step Hebrew/Abjad VBA table `A=1..T=400`).
   - `Effective_Jersey`:
     * `"0"`       -> `10`
     * `"00"`      -> `20`
     * `"1".."99"` -> `int(raw_jersey_str)`
     * empty/other -> `10` (fallback)
2. Winning `J1` 3-Degree Zodiac Formula per Player:
   - `DEG1_p = 53` (`english_gem("NBA") % 360 == 53`)
   - `DEG2_p = Name_Gem % 360`
   - `DEG3_p = (Name_Gem + Effective_Jersey) % 360`
3. Ultra-Fast `360° Sky LUT` + Mandatory Single-Player Non-Linear Guard:
   - At exact `Scheduled_Start_UTC` (`jd_ut`) and host stadium `(lat, lon)`, planetary longitudes and `ASC/MC`
     are evaluated ONCE per game via `pyswisseph`, constructing `LUT[0..359]` for that game.
   - All numeric resonance features—including 4 element scores/counts, `Yang/Yin/Net_Polarity`, `Channel_B/C/D_Score`,
     per-player `Spread_C_vs_B` relative to the `53°` anchor, `Same/Friend/Neutral/Opposite` counts/weights/percentages,
     non-linear `Harmony_Ratio`, non-linear `Hard_Aspect_Pct`, `Fast5_Yang/Yin/Net`, `Outer5_Net`, and `Astro_Power_Raw`—
     are computed INDEPENDENTLY for each single player BEFORE `PreGame_MPG` weighted averaging into `Home_12_Vec` & `Away_12_Vec`.
4. `12+1` Combination with `SCENARIO_C` Stadium/Horizon Core & `Home − Away` Differential:
   - `Home_Club_Vec`: `SCENARIO_C` Home 3-point vector (`+ round(ASC_deg)`).
   - `Away_Club_Vec`: `SCENARIO_C` Away 3-point vector (`+ round(DSC_deg)`).
   - `Home_Total = (12.0 / 13.0) * Home_12_Vec + (1.0 / 13.0) * Home_Club_Vec`
   - `Away_Total = (12.0 / 13.0) * Away_12_Vec + (1.0 / 13.0) * Away_Club_Vec`
   - `Net_Vec = Home_Total - Away_Total`
   - Schema Invariance Guards:
     * First 19 columns (`A..S`, including 4-digit Plain Text `GEO-FIG`) and ambient sky columns
       (`Is_Same_Weekday`, `Day_Ruler..Ruler_Sync`, `Sun_Pol..Velocity_Regime`) preserve exact match sky values
       and are NEVER subtracted from themselves.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Sequence

import swisseph as swe

from backend.pipeline import step1_geomantic, step2_aspects
from backend.pipeline.ncaab_gematria import compute_dual_scenario_degrees, english_gem, normalize_zodiac_deg
from backend.pipeline.ncaab_player_rosters import (
    TeamGameRosterSelection,
    ZeroLeakagePlayerRosterIndex,
    normalize_player_name_ascii,
    normalize_raw_jersey_str,
)
from backend.pipeline.ncaab_venues import resolve_ncaab_team as resolve_nba_team
from backend.resonance.engine import (
    BALANCED_5X5_PLANET_ELEMENTS,
    ELEMENTS_4,
    FAST_5_PLANETS,
    PLANET_META,
    TEN_PLANETS,
    ParsedGameBlock,
    classify_aspect_symbol,
    get_element_interaction,
    get_element_pole,
    get_planet_pole,
    interaction_multiplier,
    interaction_signed_factor,
)

NBA_ANCHOR_DEG1: int = 53
assert english_gem("NBA") % 360 == NBA_ANCHOR_DEG1

ROSTER_SHARE_12_13: float = 12.0 / 13.0
CLUB_SHARE_1_13: float = 1.0 / 13.0

_EL_TO_IDX: dict[str, int] = {"Fire": 0, "Earth": 1, "Air": 2, "Water": 3}
_INTER_TO_ID: dict[str, int] = {"SAME": 0, "FRIEND": 1, "NEUTRAL": 2, "OPPOSITE": 3}
_PLANET_EL_IDX: tuple[int, ...] = tuple(_EL_TO_IDX[BALANCED_5X5_PLANET_ELEMENTS[p]] for p in TEN_PLANETS)
_PLANET_POLES: tuple[int, ...] = tuple(get_planet_pole(p) for p in TEN_PLANETS)
_TEN_PLANET_IDS: tuple[int, ...] = tuple(pid for _nm, pid in step2_aspects.PLANETS[:10])

# Fixed vector index slots (36 numeric components per single entity)
_VEC_LEN = 36
(
    _V_FIRE_SC,
    _V_EARTH_SC,
    _V_AIR_SC,
    _V_WATER_SC,
    _V_FIRE_CNT,
    _V_EARTH_CNT,
    _V_AIR_CNT,
    _V_WATER_CNT,
    _V_YANG_SC,
    _V_YIN_SC,
    _V_NET_POL,
    _V_CH_B_SC,
    _V_CH_C_SC,
    _V_CH_D_SC,
    _V_SPREAD_CB,
    _V_CH_YANG_0,
    _V_CH_YANG_1,
    _V_CH_YANG_2,
    _V_CH_YIN_0,
    _V_CH_YIN_1,
    _V_CH_YIN_2,
    _V_SAME_CNT,
    _V_FRIEND_CNT,
    _V_NEUTRAL_CNT,
    _V_OPP_CNT,
    _V_SAME_W,
    _V_FRIEND_W,
    _V_NEUTRAL_W,
    _V_OPP_W,
    _V_SAME_PCT,
    _V_FRIEND_PCT,
    _V_OPP_PCT,
    _V_HARMONY_RATIO,
    _V_HARD_CNT,
    _V_SOFT_CNT,
    _V_HARD_PCT,
) = range(36)
# Additional fast/outer/power vector slots (8 components -> total 44)
(
    _V_FAST_EL_0,
    _V_FAST_EL_1,
    _V_FAST_EL_2,
    _V_FAST_EL_3,
    _V_F5_YANG,
    _V_F5_YIN,
    _V_F5_NET,
    _V_O5_NET,
    _V_ASTRO_POWER_RAW,
) = range(36, 45)
_FULL_VEC_LEN = 45


def compute_effective_jersey(raw_jersey_str: Any) -> tuple[str, int]:
    """Map raw NBA jersey string to `(clean_raw_str, effective_jersey_int)`.

    Locked Mapping:
      - `"0"`       -> `10`
      - `"00"`      -> `20`
      - `"1".."99"` -> `int(raw_jersey_str)`
      - fallback    -> `10`
    """
    s = normalize_raw_jersey_str(raw_jersey_str)
    if s == "0":
        return "0", 10
    if s == "00":
        return "00", 20
    if s.isdigit():
        val = int(s)
        if 1 <= val <= 99:
            return s, val
    return s, 10


@dataclass(frozen=True, slots=True)
class PlayerJ1Degrees:
    player_name: str
    player_name_ascii: str
    name_gem: int
    raw_jersey_str: str
    effective_jersey: int
    deg1: int  # Always 53
    deg2: int  # english_gem(Player_Name_ASCII) % 360
    deg3: int  # (english_gem(Player_Name_ASCII) + Effective_Jersey) % 360

    @property
    def degrees(self) -> tuple[int, int, int]:
        return (self.deg1, self.deg2, self.deg3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_name": self.player_name,
            "player_name_ascii": self.player_name_ascii,
            "name_gem": self.name_gem,
            "raw_jersey_str": self.raw_jersey_str,
            "effective_jersey": self.effective_jersey,
            "deg1": self.deg1,
            "deg2": self.deg2,
            "deg3": self.deg3,
        }


def compute_player_j1_degrees(player_name: str, raw_jersey_str: Any) -> PlayerJ1Degrees:
    """Compute locked `J1` 3-degree zodiac profile `(53, DEG2_p, DEG3_p)` for one NBA player."""
    clean_orig = str(player_name or "").strip()
    name_ascii = normalize_player_name_ascii(clean_orig)
    gem = english_gem(name_ascii)
    raw_j, eff_j = compute_effective_jersey(raw_jersey_str)
    return PlayerJ1Degrees(
        player_name=clean_orig,
        player_name_ascii=name_ascii,
        name_gem=gem,
        raw_jersey_str=raw_j,
        effective_jersey=eff_j,
        deg1=NBA_ANCHOR_DEG1,
        deg2=normalize_zodiac_deg(gem),
        deg3=normalize_zodiac_deg(gem + eff_j),
    )


# Precompute `(10 planets × distinct aspect symbols)` cell physics cache keyed by `conjunction_deg` (0 or 360)
_ASPECT_CELL_PHYSICS_CACHE: dict[int, dict[tuple[int, str], tuple[int, int, int, bool, float, float, float, str, int]]] = {}


def _get_aspect_cell_physics(conjunction_deg: int) -> dict[tuple[int, str], tuple[int, int, int, bool, float, float, float, str, int]]:
    cdeg = 360 if int(conjunction_deg) == 360 else 0
    cached = _ASPECT_CELL_PHYSICS_CACHE.get(cdeg)
    if cached is not None:
        return cached

    table: dict[tuple[int, str], tuple[int, int, int, bool, float, float, float, str, int]] = {}
    for sym, _ang, _orb in step2_aspects.ASPECTS:
        info = classify_aspect_symbol(sym, conjunction_deg=cdeg)
        if info is None:
            continue
        a_el = info["aspectElem"]
        a_idx = _EL_TO_IDX[a_el]
        w = int(info["weight"])
        nat = info["nature"]
        deg_i = int(info["degree"])
        for p_idx, p_name in enumerate(TEN_PLANETS):
            p_el = BALANCED_5X5_PLANET_ELEMENTS[p_name]
            inter = get_element_interaction(p_el, a_el)
            i_id = _INTER_TO_ID[inter]
            mult = interaction_multiplier(inter)
            p_sc = 0.60 * w * mult
            a_sc = 0.40 * w * mult
            signed_c = w * _PLANET_POLES[p_idx] * interaction_signed_factor(inter)
            is_hard = (inter not in ("SAME", "FRIEND")) if nat in ("CONJ", "MINOR") else (nat == "HARD")
            table[(p_idx, sym)] = (a_idx, i_id, w, is_hard, p_sc, a_sc, signed_c, inter, deg_i)

    _ASPECT_CELL_PHYSICS_CACHE[cdeg] = table
    return table


@dataclass(slots=True)
class SkyDegreeChannelEntry:
    """Pre-evaluated 10-planet resonance contribution for a single zodiac degree `d in 0..359` in one NBA game."""

    deg: int
    el_sc_0: float
    el_sc_1: float
    el_sc_2: float
    el_sc_3: float
    el_cnt_0: int
    el_cnt_1: int
    el_cnt_2: int
    el_cnt_3: int
    ch_sc: float
    ch_yang_cnt: int
    ch_yin_cnt: int
    inter_cnt_0: int
    inter_cnt_1: int
    inter_cnt_2: int
    inter_cnt_3: int
    inter_wt_0: int
    inter_wt_1: int
    inter_wt_2: int
    inter_wt_3: int
    hard_cnt: int
    soft_cnt: int
    fast_el_0: float
    fast_el_1: float
    fast_el_2: float
    fast_el_3: float
    fast_yang: float
    fast_yin: float
    outer_yang: float
    outer_yin: float
    active_fast_cells: int
    syms_10: tuple[str, ...]
    signed_10: tuple[float, ...]
    fast5_signed: tuple[float, float, float, float, float]
    fast5_active: tuple[int, int, int, int, int]


def _build_360_best_aspects_for_planet(p_lon: float, is_sun_or_moon: bool) -> list[str]:
    """Evaluate `[best_aspect(float(s), p_lon, p_name) or '' for s in range(360)]` with 100% exact IEEE-754 parity."""
    orb_bonus = 1.0 if is_sun_or_moon else 0.0
    best_syms = [""] * 360
    best_dists = [999.0] * 360
    p_norm = float(p_lon) % 360.0

    for sym, ang, orb in step2_aspects.ASPECTS:
        eff_orb = orb + orb_bonus
        centers = (p_norm + ang,) if ang in (0, 180) else (p_norm + ang, p_norm - ang)
        for c in centers:
            k_min = math.ceil(c - eff_orb - 1e-12)
            k_max = math.floor(c + eff_orb + 1e-12)
            for k in range(k_min, k_max + 1):
                s = k % 360
                diff = abs(float(s) - p_norm)
                if diff > 180.0:
                    diff = 360.0 - diff
                d = abs(diff - ang)
                if d <= eff_orb and d < best_dists[s]:
                    best_dists[s] = d
                    best_syms[s] = sym
    return best_syms


def build_game_360_sky_lut(
    planet_lons_10: Sequence[float],
    local_date_obj: date,
    *,
    conjunction_deg: int = 0,
) -> list[SkyDegreeChannelEntry]:
    """Build the `360° Sky LUT` (`LUT[0..359]`) for a single NBA game (`1` ephemeris pass per game)."""
    wd_title = local_date_obj.strftime("%A")
    f_helper = step1_geomantic.WEEKDAY_NUM[wd_title] + step1_geomantic.digital_sum_from_date(local_date_obj)
    physics = _get_aspect_cell_physics(conjunction_deg)

    # First build shifted-degree aspect symbols `planet_syms_360[p_idx][s_deg]` for s_deg in 0..359
    planet_syms_360: list[list[str]] = [
        _build_360_best_aspects_for_planet(planet_lons_10[p_idx], p_idx < 2)
        for p_idx in range(10)
    ]

    shifted_entries: list[SkyDegreeChannelEntry] = []
    for s_deg in range(360):
        el_sc = [0.0, 0.0, 0.0, 0.0]
        el_cnt = [0, 0, 0, 0]
        ch_sc = 0.0
        ch_yang = 0
        ch_yin = 0
        inter_cnt = [0, 0, 0, 0]
        inter_wt = [0, 0, 0, 0]
        hard_cnt = 0
        soft_cnt = 0
        fast_el = [0.0, 0.0, 0.0, 0.0]
        f_yang = 0.0
        f_yin = 0.0
        o_yang = 0.0
        o_yin = 0.0
        act_fast = 0
        syms_list: list[str] = [""] * 10
        signed_list: list[float] = [0.0] * 10
        f5_signed = [0.0, 0.0, 0.0, 0.0, 0.0]
        f5_act = [0, 0, 0, 0, 0]

        for p_idx in range(10):
            sym = planet_syms_360[p_idx][s_deg]
            if not sym:
                continue
            cell = physics.get((p_idx, sym))
            if cell is None:
                continue
            a_idx, i_id, w, is_hard, p_sc, a_sc, signed_c, _inter, _deg_i = cell
            p_e_idx = _PLANET_EL_IDX[p_idx]

            syms_list[p_idx] = sym
            signed_list[p_idx] = round(signed_c, 2)

            el_sc[p_e_idx] += p_sc
            el_sc[a_idx] += a_sc
            el_cnt[p_e_idx] += 1
            el_cnt[a_idx] += 1

            ch_sc += signed_c
            if signed_c >= 0:
                ch_yang += 1
            else:
                ch_yin += 1

            inter_cnt[i_id] += 1
            inter_wt[i_id] += w
            if is_hard:
                hard_cnt += 1
            else:
                soft_cnt += 1

            if p_idx < 5:
                act_fast += 1
                f5_signed[p_idx] = signed_c
                f5_act[p_idx] = 1
                fast_el[p_e_idx] += p_sc
                fast_el[a_idx] += a_sc
                if p_e_idx in (0, 2):
                    f_yang += p_sc
                else:
                    f_yin += p_sc
                if a_idx in (0, 2):
                    f_yang += a_sc
                else:
                    f_yin += a_sc
            else:
                if p_e_idx in (0, 2):
                    o_yang += p_sc
                else:
                    o_yin += p_sc
                if a_idx in (0, 2):
                    o_yang += a_sc
                else:
                    o_yin += a_sc

        shifted_entries.append(
            SkyDegreeChannelEntry(
                deg=s_deg,
                el_sc_0=el_sc[0],
                el_sc_1=el_sc[1],
                el_sc_2=el_sc[2],
                el_sc_3=el_sc[3],
                el_cnt_0=el_cnt[0],
                el_cnt_1=el_cnt[1],
                el_cnt_2=el_cnt[2],
                el_cnt_3=el_cnt[3],
                ch_sc=ch_sc,
                ch_yang_cnt=ch_yang,
                ch_yin_cnt=ch_yin,
                inter_cnt_0=inter_cnt[0],
                inter_cnt_1=inter_cnt[1],
                inter_cnt_2=inter_cnt[2],
                inter_cnt_3=inter_cnt[3],
                inter_wt_0=inter_wt[0],
                inter_wt_1=inter_wt[1],
                inter_wt_2=inter_wt[2],
                inter_wt_3=inter_wt[3],
                hard_cnt=hard_cnt,
                soft_cnt=soft_cnt,
                fast_el_0=fast_el[0],
                fast_el_1=fast_el[1],
                fast_el_2=fast_el[2],
                fast_el_3=fast_el[3],
                fast_yang=f_yang,
                fast_yin=f_yin,
                outer_yang=o_yang,
                outer_yin=o_yin,
                active_fast_cells=act_fast,
                syms_10=tuple(syms_list),
                signed_10=tuple(signed_list),
                fast5_signed=(f5_signed[0], f5_signed[1], f5_signed[2], f5_signed[3], f5_signed[4]),
                fast5_active=(f5_act[0], f5_act[1], f5_act[2], f5_act[3], f5_act[4]),
            )
        )

    # Index `LUT[raw_deg]` directly by unshifted zodiac degree `0..359` -> `shifted = (raw_deg + f_helper) % 360`
    return [shifted_entries[(raw_d + f_helper) % 360] for raw_d in range(360)]


def evaluate_single_entity_vector_from_lut(
    degrees_3: tuple[int, int, int],
    lut_360: Sequence[SkyDegreeChannelEntry],
) -> tuple[list[float], list[str]]:
    """Compute the full 45-component numeric resonance vector + `fast_planet_pol` for ONE entity (player or club).

    MANDATORY SINGLE-PLAYER NON-LINEAR GUARD:
    Non-linear ratios & percentages (`Same_Pct`, `Friend_Pct`, `Opposite_Pct`, `Harmony_Ratio`, `Hard_Aspect_Pct`,
    and per-player `Spread_C_vs_B` relative to `53°` anchor) are computed HERE on the individual entity BEFORE
    any team-level `PreGame_MPG` weighted averaging!
    """
    b = lut_360[int(degrees_3[0]) % 360]
    c = lut_360[int(degrees_3[1]) % 360]
    d = lut_360[int(degrees_3[2]) % 360]

    fire_sc = round(b.el_sc_0 + c.el_sc_0 + d.el_sc_0, 2)
    earth_sc = round(b.el_sc_1 + c.el_sc_1 + d.el_sc_1, 2)
    air_sc = round(b.el_sc_2 + c.el_sc_2 + d.el_sc_2, 2)
    water_sc = round(b.el_sc_3 + c.el_sc_3 + d.el_sc_3, 2)

    fire_cnt = float(b.el_cnt_0 + c.el_cnt_0 + d.el_cnt_0)
    earth_cnt = float(b.el_cnt_1 + c.el_cnt_1 + d.el_cnt_1)
    air_cnt = float(b.el_cnt_2 + c.el_cnt_2 + d.el_cnt_2)
    water_cnt = float(b.el_cnt_3 + c.el_cnt_3 + d.el_cnt_3)

    yang_sc = round(fire_sc + air_sc, 2)
    yin_sc = round(earth_sc + water_sc, 2)
    net_pol = round(yang_sc - yin_sc, 2)

    ch_b_sc = round(b.ch_sc, 2)
    ch_c_sc = round(c.ch_sc, 2)
    ch_d_sc = round(d.ch_sc, 2)
    spread_cb = round(ch_c_sc - ch_b_sc, 2)

    same_cnt = float(b.inter_cnt_0 + c.inter_cnt_0 + d.inter_cnt_0)
    friend_cnt = float(b.inter_cnt_1 + c.inter_cnt_1 + d.inter_cnt_1)
    neutral_cnt = float(b.inter_cnt_2 + c.inter_cnt_2 + d.inter_cnt_2)
    opp_cnt = float(b.inter_cnt_3 + c.inter_cnt_3 + d.inter_cnt_3)

    same_w = b.inter_wt_0 + c.inter_wt_0 + d.inter_wt_0
    friend_w = b.inter_wt_1 + c.inter_wt_1 + d.inter_wt_1
    neutral_w = b.inter_wt_2 + c.inter_wt_2 + d.inter_wt_2
    opp_w = b.inter_wt_3 + c.inter_wt_3 + d.inter_wt_3

    tot_inter_w = max(1, same_w + friend_w + neutral_w + opp_w)
    same_pct = round((same_w * 100.0) / tot_inter_w, 2)
    friend_pct = round((friend_w * 100.0) / tot_inter_w, 2)
    opp_pct = round((opp_w * 100.0) / tot_inter_w, 2)
    harm_denom = max(1, same_w + friend_w + opp_w)
    harmony_ratio = round((same_w + friend_w) / float(harm_denom), 4)

    hard_cnt = b.hard_cnt + c.hard_cnt + d.hard_cnt
    soft_cnt = b.soft_cnt + c.soft_cnt + d.soft_cnt
    tot_hs = max(1, hard_cnt + soft_cnt)
    hard_pct = round((hard_cnt * 100.0) / tot_hs, 2)

    f_el_0 = b.fast_el_0 + c.fast_el_0 + d.fast_el_0
    f_el_1 = b.fast_el_1 + c.fast_el_1 + d.fast_el_1
    f_el_2 = b.fast_el_2 + c.fast_el_2 + d.fast_el_2
    f_el_3 = b.fast_el_3 + c.fast_el_3 + d.fast_el_3

    f5_yang = round(b.fast_yang + c.fast_yang + d.fast_yang, 2)
    f5_yin = round(b.fast_yin + c.fast_yin + d.fast_yin, 2)
    f5_net = round(f5_yang - f5_yin, 2)

    o_yang = b.outer_yang + c.outer_yang + d.outer_yang
    o_yin = b.outer_yin + c.outer_yin + d.outer_yin
    o5_net = round(o_yang - o_yin, 2)

    act_fast = b.active_fast_cells + c.active_fast_cells + d.active_fast_cells
    astro_power_raw = round(
        same_w * 1.35 + friend_w * 1.10 + opp_w * 1.25 + neutral_w * 0.75 + 2.0 * act_fast,
        2,
    )

    fast_pol: list[str] = []
    for p_i in range(5):
        p_act = b.fast5_active[p_i] + c.fast5_active[p_i] + d.fast5_active[p_i]
        p_sum = b.fast5_signed[p_i] + c.fast5_signed[p_i] + d.fast5_signed[p_i]
        fast_pol.append("0" if p_act == 0 else ("+" if p_sum >= 0 else "-"))

    vec: list[float] = [
        fire_sc,
        earth_sc,
        air_sc,
        water_sc,
        fire_cnt,
        earth_cnt,
        air_cnt,
        water_cnt,
        yang_sc,
        yin_sc,
        net_pol,
        ch_b_sc,
        ch_c_sc,
        ch_d_sc,
        spread_cb,
        float(b.ch_yang_cnt),
        float(c.ch_yang_cnt),
        float(d.ch_yang_cnt),
        float(b.ch_yin_cnt),
        float(c.ch_yin_cnt),
        float(d.ch_yin_cnt),
        same_cnt,
        friend_cnt,
        neutral_cnt,
        opp_cnt,
        float(same_w),
        float(friend_w),
        float(neutral_w),
        float(opp_w),
        same_pct,
        friend_pct,
        opp_pct,
        harmony_ratio,
        float(hard_cnt),
        float(soft_cnt),
        hard_pct,
        f_el_0,
        f_el_1,
        f_el_2,
        f_el_3,
        f5_yang,
        f5_yin,
        f5_net,
        o5_net,
        astro_power_raw,
    ]
    assert len(vec) == _FULL_VEC_LEN
    return vec, fast_pol


def _weighted_average_vectors(vectors: Sequence[Sequence[float]], weights: Sequence[float]) -> list[float]:
    tot_w = sum(weights)
    norm_w = [w / tot_w for w in weights] if tot_w > 0 else [1.0 / len(vectors)] * len(vectors)
    acc = [0.0] * _FULL_VEC_LEN
    for vec, w in zip(vectors, norm_w):
        for k in range(_FULL_VEC_LEN):
            acc[k] += w * vec[k]
    return acc


def _combine_12_plus_1_vector(roster_12_vec: Sequence[float] | None, club_vec: Sequence[float]) -> list[float]:
    if roster_12_vec is None:
        return list(club_vec)
    return [
        ROSTER_SHARE_12_13 * roster_12_vec[k] + CLUB_SHARE_1_13 * club_vec[k]
        for k in range(_FULL_VEC_LEN)
    ]


def compute_player_j1_net_vector_for_game(
    *,
    home_roster: TeamGameRosterSelection,
    away_roster: TeamGameRosterSelection,
    home_club_degrees: tuple[int, int, int],
    away_club_degrees: tuple[int, int, int],
    lut_360: Sequence[SkyDegreeChannelEntry],
) -> dict[str, Any]:
    """Compute `(Home_12_Vec, Away_12_Vec, Home_Club_Vec, Away_Club_Vec, Home_Total, Away_Total, Net_Vec)` for one game."""
    home_club_vec, match_sky_fast_pol = evaluate_single_entity_vector_from_lut(home_club_degrees, lut_360)
    away_club_vec, _away_club_pol = evaluate_single_entity_vector_from_lut(away_club_degrees, lut_360)

    home_player_vecs: list[list[float]] = []
    home_weights: list[float] = []
    home_player_profiles: list[PlayerJ1Degrees] = []
    for p in home_roster.active_top12:
        prof = compute_player_j1_degrees(p.player_name, p.raw_jersey_str)
        p_vec, _ = evaluate_single_entity_vector_from_lut(prof.degrees, lut_360)
        home_player_profiles.append(prof)
        home_player_vecs.append(p_vec)
        home_weights.append(float(p.weight))

    away_player_vecs: list[list[float]] = []
    away_weights: list[float] = []
    away_player_profiles: list[PlayerJ1Degrees] = []
    for p in away_roster.active_top12:
        prof = compute_player_j1_degrees(p.player_name, p.raw_jersey_str)
        p_vec, _ = evaluate_single_entity_vector_from_lut(prof.degrees, lut_360)
        away_player_profiles.append(prof)
        away_player_vecs.append(p_vec)
        away_weights.append(float(p.weight))

    home_12_vec = _weighted_average_vectors(home_player_vecs, home_weights) if home_player_vecs else None
    away_12_vec = _weighted_average_vectors(away_player_vecs, away_weights) if away_player_vecs else None

    home_total = _combine_12_plus_1_vector(home_12_vec, home_club_vec)
    away_total = _combine_12_plus_1_vector(away_12_vec, away_club_vec)
    net_vec = [home_total[k] - away_total[k] for k in range(_FULL_VEC_LEN)]

    return {
        "home_12_vec": home_12_vec,
        "away_12_vec": away_12_vec,
        "home_club_vec": home_club_vec,
        "away_club_vec": away_club_vec,
        "home_total": home_total,
        "away_total": away_total,
        "net_vec": net_vec,
        "match_sky_fast_pol": match_sky_fast_pol,
        "home_player_profiles": home_player_profiles,
        "away_player_profiles": away_player_profiles,
        "home_player_vecs": home_player_vecs,
        "away_player_vecs": away_player_vecs,
    }


def derive_row75_from_player_j1_net_vec(
    seq_index: int,
    blk: ParsedGameBlock,
    net_vec: Sequence[float],
    match_sky_fast_pol: Sequence[str],
    *,
    prior_settled_powers_sorted: list[float],
) -> tuple[list[Any], float]:
    """Derive exact 75-column `Master_75Col` row from `PLAYER_J1` `Net_Vec` with standard `steps_r0_r4.py` regimes.

    Enforces all Schema Guards:
    - Ambient Sky Invariance: `Day_Ruler..Ruler_Sync`, `Sun_Pol..Mars_Pol`, `Retro_Count`, `Velocity_Regime`,
      and `Is_Same_Weekday` preserve exact match sky values and are NEVER subtracted from themselves.
    - Standard Categorical Re-derivation: identical thresholds & vocabulary to `steps_r0_r4.py`.
    - Zero-Leakage Settled-Only `Astro_Power_Pct` (`< Game_Date_ET`).
    """
    day_r = blk.day_ruler
    hr_r = blk.hour_ruler
    r_elem = BALANCED_5X5_PLANET_ELEMENTS[hr_r]
    r_pol = get_element_pole(r_elem)
    day_r_pol = get_element_pole(BALANCED_5X5_PLANET_ELEMENTS[day_r])
    r_sync = "SAME_POLE" if r_pol == day_r_pol else "CROSS_POLE"

    fire_sc = round(net_vec[_V_FIRE_SC], 2)
    earth_sc = round(net_vec[_V_EARTH_SC], 2)
    air_sc = round(net_vec[_V_AIR_SC], 2)
    water_sc = round(net_vec[_V_WATER_SC], 2)
    net_el_scores = [fire_sc, earth_sc, air_sc, water_sc]

    el_counts = [
        round(net_vec[_V_FIRE_CNT], 2),
        round(net_vec[_V_EARTH_CNT], 2),
        round(net_vec[_V_AIR_CNT], 2),
        round(net_vec[_V_WATER_CNT], 2),
    ]
    ranked_elems = sorted(range(4), key=lambda k: (net_el_scores[k], el_counts[k], -k), reverse=True)
    dom_el_1 = ELEMENTS_4[ranked_elems[0]]
    dom_el_2 = ELEMENTS_4[ranked_elems[1]]
    elem_pair = f"{dom_el_1}+{dom_el_2}"

    yang_sc = round(fire_sc + air_sc, 2)
    yin_sc = round(earth_sc + water_sc, 2)
    net_pol = round(yang_sc - yin_sc, 2)
    pol_mag = abs(yang_sc) + abs(yin_sc)
    pol_thresh = 0.10 * pol_mag
    if pol_mag > 1e-6 and net_pol >= pol_thresh:
        pol_lock = "YANG_LOCK"
    elif pol_mag > 1e-6 and net_pol <= -pol_thresh:
        pol_lock = "YIN_LOCK"
    else:
        pol_lock = "BALANCED"

    ch_b_sc = round(net_vec[_V_CH_B_SC], 2)
    ch_c_sc = round(net_vec[_V_CH_C_SC], 2)
    ch_d_sc = round(net_vec[_V_CH_D_SC], 2)
    net_yang_cnt = [net_vec[_V_CH_YANG_0 + k] for k in range(3)]
    net_yin_cnt = [net_vec[_V_CH_YIN_0 + k] for k in range(3)]
    ch_b_sign = "+" if (ch_b_sc > 0 or (ch_b_sc == 0 and net_yang_cnt[0] >= net_yin_cnt[0])) else "-"
    ch_c_sign = "+" if (ch_c_sc > 0 or (ch_c_sc == 0 and net_yang_cnt[1] >= net_yin_cnt[1])) else "-"
    ch_d_sign = "+" if (ch_d_sc > 0 or (ch_d_sc == 0 and net_yang_cnt[2] >= net_yin_cnt[2])) else "-"
    bcd_phase = f"{ch_b_sign}{ch_c_sign}{ch_d_sign}"

    # Guarantee exact 2-decimal equality `Spread_C_vs_B == round(Channel_C_Score - Channel_B_Score, 2)` for Audit Check 5
    spread_cb = round(ch_c_sc - ch_b_sc, 2)
    if spread_cb > 4.0:
        spread_reg = "ASSET_DOMINANT"
    elif spread_cb < -4.0:
        spread_reg = "USD_DOMINANT"
    else:
        spread_reg = "NEUTRAL_SPREAD"

    inter_cnt = [
        round(net_vec[_V_SAME_CNT], 2),
        round(net_vec[_V_FRIEND_CNT], 2),
        round(net_vec[_V_NEUTRAL_CNT], 2),
        round(net_vec[_V_OPP_CNT], 2),
    ]
    same_w = round(net_vec[_V_SAME_W], 2)
    friend_w = round(net_vec[_V_FRIEND_W], 2)
    neutral_w = round(net_vec[_V_NEUTRAL_W], 2)
    opp_w = round(net_vec[_V_OPP_W], 2)

    same_pct = round(net_vec[_V_SAME_PCT], 2)
    friend_pct = round(net_vec[_V_FRIEND_PCT], 2)
    opp_pct = round(net_vec[_V_OPP_PCT], 2)
    harmony_ratio = round(net_vec[_V_HARMONY_RATIO], 4)

    if harmony_ratio >= 0.08 and opp_pct <= 5.0:
        inter_regime = "HARMONIC"
    elif harmony_ratio <= -0.08 or opp_pct >= 10.0:
        inter_regime = "CLASH"
    else:
        inter_regime = "MIXED"

    hard_cnt = round(net_vec[_V_HARD_CNT], 2)
    soft_cnt = round(net_vec[_V_SOFT_CNT], 2)
    hard_pct = round(net_vec[_V_HARD_PCT], 2)
    if hard_pct >= 8.0:
        hs_regime = "HARD_DOMINANT"
    elif hard_pct <= -8.0:
        hs_regime = "SOFT_DOMINANT"
    else:
        hs_regime = "BALANCED"

    f5_yang = round(net_vec[_V_F5_YANG], 2)
    f5_yin = round(net_vec[_V_F5_YIN], 2)
    f5_net = round(f5_yang - f5_yin, 2)
    f5_pol = "YANG" if f5_net > 2.5 else ("YIN" if f5_net < -2.5 else "BALANCED")
    net_fast_el = [net_vec[_V_FAST_EL_0 + k] for k in range(4)]
    f5_dom_idx = max(range(4), key=lambda k: (net_fast_el[k], -k))
    f5_dom_el = ELEMENTS_4[f5_dom_idx]

    o5_net = round(net_vec[_V_O5_NET], 2)
    o5_pol = "YANG" if o5_net > 2.5 else ("YIN" if o5_net < -2.5 else "BALANCED")
    fo_sync = (
        "ALIGNED"
        if (f5_net * o5_net > 0) or (f5_pol == o5_pol and f5_pol != "BALANCED")
        else "DIVERGENT"
    )

    astro_power_raw = round(net_vec[_V_ASTRO_POWER_RAW], 2)

    if prior_settled_powers_sorted:
        pos_lt = bisect.bisect_left(prior_settled_powers_sorted, astro_power_raw)
        pos_le = bisect.bisect_right(prior_settled_powers_sorted, astro_power_raw)
        astro_power_pct = round(((pos_lt + pos_le) * 50.0) / len(prior_settled_powers_sorted), 2)
    else:
        astro_power_pct = 50.0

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
        seq_index,
        blk.et_iso,
        blk.weekday_short,
        "N/A",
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
        match_sky_fast_pol[0],  # Ambient Match Sky Sun_Pol (never subtracted!)
        match_sky_fast_pol[1],  # Ambient Match Sky Moon_Pol (never subtracted!)
        match_sky_fast_pol[2],  # Ambient Match Sky Mercury_Pol (never subtracted!)
        match_sky_fast_pol[3],  # Ambient Match Sky Venus_Pol (never subtracted!)
        match_sky_fast_pol[4],  # Ambient Match Sky Mars_Pol (never subtracted!)
        blk.retro_count,        # Ambient Match Sky Retro_Count (never subtracted!)
        blk.velocity_regime,    # Ambient Match Sky Velocity_Regime (never subtracted!)
        astro_power_raw,
        astro_power_pct,
        power_tier,
        "N/A",
        op_cell,
        cl_cell,
        ch_cell,
        ret_cell,
        dir_cell,
        "N/A",
    ]
    assert len(row_75) == 75
    return row_75, astro_power_raw


def _compute_ten_planet_lons_at_jd(jd_ut: float, lons_cache: dict[float, tuple[float, ...]]) -> tuple[float, ...]:
    k = round(jd_ut, 7)
    cached = lons_cache.get(k)
    if cached is not None:
        return cached
    swe.set_ephe_path(None)
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    lons: list[float] = []
    for pid in _TEN_PLANET_IDS:
        res, _ = swe.calc_ut(jd_ut, pid, flags)
        lons.append(float(res[0]) % 360.0)
    tup = tuple(lons)
    lons_cache[k] = tup
    return tup


def build_master_75col_player_j1_for_games(
    blocks: Sequence[ParsedGameBlock],
    *,
    conjunction_deg: int = 0,
    data_dir: Path | None = None,
    roster_index: ZeroLeakagePlayerRosterIndex | None = None,
) -> tuple[list[list[Any]], dict[str, list[Any]], dict[str, dict[str, Any]]]:
    """Compute the 75-column Master Resonance matrix (`T..CP`) across all games in `PLAYER_J1` (`12+1`) mode."""
    from backend.resonance.steps_r0_r4 import MASTER_COLUMN_KEYS

    r_idx = roster_index or ZeroLeakagePlayerRosterIndex.from_data_dir(data_dir)
    ordered_blocks = sorted(
        blocks,
        key=lambda b: (b.et_iso, b.start_time_utc, b.game_id),
    )

    out_rows_77: list[list[Any]] = [[*MASTER_COLUMN_KEYS, "GAME_ID", "SEASON"]]
    row75_by_gid: dict[str, list[Any]] = {}
    meta_by_gid: dict[str, dict[str, Any]] = {}

    lons_cache: dict[float, tuple[float, ...]] = {}
    lut_cache: dict[tuple[float, str, int], list[SkyDegreeChannelEntry]] = {}

    prior_settled_powers_sorted: list[float] = []
    pending_same_day_settled_powers: list[float] = []
    prev_et_date: date | None = None

    for i, blk in enumerate(ordered_blocks):
        if prev_et_date is not None and blk.game_date_et > prev_et_date:
            for pw in pending_same_day_settled_powers:
                bisect.insort(prior_settled_powers_sorted, pw)
            pending_same_day_settled_powers.clear()
        prev_et_date = blk.game_date_et

        jd_ut = step2_aspects._resolve_jd_ut(
            blk.local_date.isoformat(),
            "19:30",
            blk.arena_tz,
            blk.start_time_utc,
        )
        lut_key = (round(jd_ut, 7), blk.local_date.isoformat(), int(conjunction_deg))
        lut_360 = lut_cache.get(lut_key)
        if lut_360 is None:
            ten_lons = _compute_ten_planet_lons_at_jd(jd_ut, lons_cache)
            lut_360 = build_game_360_sky_lut(ten_lons, blk.local_date, conjunction_deg=conjunction_deg)
            lut_cache[lut_key] = lut_360

        dual_club = compute_dual_scenario_degrees(
            blk.home_tricode,
            blk.home_full_name,
            blk.away_tricode,
            blk.away_full_name,
            blk.arena_name,
            mode="SCENARIO_C",
            asc_deg=blk.asc_deg,
        )

        home_sel = r_idx.select_team_roster_for_game(
            game_id=blk.game_id,
            team_tricode=blk.home_tricode,
            season=blk.season,
            target_date_et=blk.et_iso,
            is_settled=blk.is_settled,
        )
        away_sel = r_idx.select_team_roster_for_game(
            game_id=blk.game_id,
            team_tricode=blk.away_tricode,
            season=blk.season,
            target_date_et=blk.et_iso,
            is_settled=blk.is_settled,
        )

        bundle = compute_player_j1_net_vector_for_game(
            home_roster=home_sel,
            away_roster=away_sel,
            home_club_degrees=dual_club.home_degrees,
            away_club_degrees=dual_club.away_degrees,
            lut_360=lut_360,
        )

        row_75, astro_power_raw = derive_row75_from_player_j1_net_vec(
            i + 1,
            blk,
            bundle["net_vec"],
            bundle["match_sky_fast_pol"],
            prior_settled_powers_sorted=prior_settled_powers_sorted,
        )

        if blk.is_settled and blk.actual_dir in ("UP", "DOWN"):
            pending_same_day_settled_powers.append(astro_power_raw)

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
            "deg1": dual_club.deg1_h,
            "deg2": dual_club.deg2_h,
            "deg3": dual_club.deg3_h,
            "away_deg1": dual_club.deg1_a,
            "away_deg2": dual_club.deg2_a,
            "away_deg3": dual_club.deg3_a,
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


def recompute_single_game_player_j1_bcd_scores(
    row_113: Sequence[Any],
    *,
    conjunction_deg: int = 0,
    data_dir: Path | None = None,
    roster_index: ZeroLeakagePlayerRosterIndex | None = None,
) -> tuple[float, float, float]:
    """Independently recompute `(Channel_B_Score, Channel_C_Score, Channel_D_Score)` for Audit Check 5 spot-checks."""
    gid = str(row_113[94]).strip()
    away_tri = str(row_113[95]).strip().upper()
    home_tri = str(row_113[96]).strip().upper()
    arena_name = str(row_113[98]).strip()
    arena_tz = str(row_113[101]).strip() or "America/New_York"
    lat_v = float(row_113[102])
    lon_v = float(row_113[103])
    start_utc = str(row_113[105]).strip()
    start_local_raw = str(row_113[106]).strip()
    et_iso = str(row_113[20]).strip()
    local_date_iso = start_local_raw[:10] if len(start_local_raw) >= 10 else et_iso
    act_dir = str(row_113[92]).strip().upper()
    is_settled = act_dir in ("UP", "DOWN")

    # Infer season from Game_ID or Game_Date_ET
    from backend.pipeline.ncaab_archive_feed import _infer_season_from_game_id_or_date

    et_dt = date.fromisoformat(et_iso)
    loc_dt = date.fromisoformat(local_date_iso)
    season_s = _infer_season_from_game_id_or_date(gid, et_dt)

    home_spec = resolve_nba_team(home_tri)
    away_spec = resolve_nba_team(away_tri)

    jd_ut = step2_aspects._resolve_jd_ut(local_date_iso, "19:30", arena_tz, start_utc)
    asc_deg, _mc_deg = step2_aspects.compute_asc_mc_degrees(jd_ut, lat_v, lon_v)
    ten_lons = _compute_ten_planet_lons_at_jd(jd_ut, {})
    lut_360 = build_game_360_sky_lut(ten_lons, loc_dt, conjunction_deg=conjunction_deg)

    dual_club = compute_dual_scenario_degrees(
        home_spec.tricode,
        home_spec.full_name,
        away_spec.tricode,
        away_spec.full_name,
        arena_name,
        mode="SCENARIO_C",
        asc_deg=asc_deg,
    )
    r_idx = roster_index or ZeroLeakagePlayerRosterIndex.from_data_dir(data_dir)
    home_sel = r_idx.select_team_roster_for_game(
        game_id=gid,
        team_tricode=home_spec.tricode,
        season=season_s,
        target_date_et=et_iso,
        is_settled=is_settled,
    )
    away_sel = r_idx.select_team_roster_for_game(
        game_id=gid,
        team_tricode=away_spec.tricode,
        season=season_s,
        target_date_et=et_iso,
        is_settled=is_settled,
    )
    bundle = compute_player_j1_net_vector_for_game(
        home_roster=home_sel,
        away_roster=away_sel,
        home_club_degrees=dual_club.home_degrees,
        away_club_degrees=dual_club.away_degrees,
        lut_360=lut_360,
    )
    net_vec = bundle["net_vec"]
    return (
        round(net_vec[_V_CH_B_SC], 2),
        round(net_vec[_V_CH_C_SC], 2),
        round(net_vec[_V_CH_D_SC], 2),
    )


def build_player_j1_inspection_and_matrices(
    blk: ParsedGameBlock,
    *,
    conjunction_deg: int = 0,
    data_dir: Path | None = None,
    roster_index: ZeroLeakagePlayerRosterIndex | None = None,
) -> dict[str, Any]:
    """Build transparent `12+1` roster inspection tables + weighted 30-cell `Home`, `Away`, and `Home−Away` matrices."""
    r_idx = roster_index or ZeroLeakagePlayerRosterIndex.from_data_dir(data_dir)
    jd_ut = step2_aspects._resolve_jd_ut(
        blk.local_date.isoformat(),
        "19:30",
        blk.arena_tz,
        blk.start_time_utc,
    )
    ten_lons = _compute_ten_planet_lons_at_jd(jd_ut, {})
    lut_360 = build_game_360_sky_lut(ten_lons, blk.local_date, conjunction_deg=conjunction_deg)

    dual_club = compute_dual_scenario_degrees(
        blk.home_tricode,
        blk.home_full_name,
        blk.away_tricode,
        blk.away_full_name,
        blk.arena_name,
        mode="SCENARIO_C",
        asc_deg=blk.asc_deg,
    )
    home_sel = r_idx.select_team_roster_for_game(
        game_id=blk.game_id,
        team_tricode=blk.home_tricode,
        season=blk.season,
        target_date_et=blk.et_iso,
        is_settled=blk.is_settled,
    )
    away_sel = r_idx.select_team_roster_for_game(
        game_id=blk.game_id,
        team_tricode=blk.away_tricode,
        season=blk.season,
        target_date_et=blk.et_iso,
        is_settled=blk.is_settled,
    )
    bundle = compute_player_j1_net_vector_for_game(
        home_roster=home_sel,
        away_roster=away_sel,
        home_club_degrees=dual_club.home_degrees,
        away_club_degrees=dual_club.away_degrees,
        lut_360=lut_360,
    )

    def _side_weighted_10x3_contribs(
        sel: TeamGameRosterSelection,
        profiles: list[PlayerJ1Degrees],
        club_degs: tuple[int, int, int],
    ) -> tuple[list[list[float]], list[list[str]]]:
        club_entries = (lut_360[club_degs[0]], lut_360[club_degs[1]], lut_360[club_degs[2]])
        club_grid = [[club_entries[col_i].signed_10[p_i] for col_i in range(3)] for p_i in range(10)]
        club_syms = [[club_entries[col_i].syms_10[p_i] for col_i in range(3)] for p_i in range(10)]

        if not sel.active_top12:
            return club_grid, club_syms

        tot_w = sum(float(p.weight) for p in sel.active_top12)
        norm_w = [float(p.weight) / tot_w for p in sel.active_top12] if tot_w > 0 else [1.0 / len(sel.active_top12)] * len(sel.active_top12)

        p_grid = [[0.0, 0.0, 0.0] for _ in range(10)]
        top_prof = profiles[0]
        top_entries = (lut_360[top_prof.deg1], lut_360[top_prof.deg2], lut_360[top_prof.deg3])
        rep_syms = [[top_entries[col_i].syms_10[p_i] for col_i in range(3)] for p_i in range(10)]

        for prof, w_i in zip(profiles, norm_w):
            ents = (lut_360[prof.deg1], lut_360[prof.deg2], lut_360[prof.deg3])
            for p_i in range(10):
                for col_i in range(3):
                    p_grid[p_i][col_i] += w_i * ents[col_i].signed_10[p_i]

        comb_grid = [
            [
                round(ROSTER_SHARE_12_13 * p_grid[p_i][col_i] + CLUB_SHARE_1_13 * club_grid[p_i][col_i], 2)
                for col_i in range(3)
            ]
            for p_i in range(10)
        ]
        return comb_grid, rep_syms

    h_grid, h_rep_syms = _side_weighted_10x3_contribs(home_sel, bundle["home_player_profiles"], dual_club.home_degrees)
    a_grid, a_rep_syms = _side_weighted_10x3_contribs(away_sel, bundle["away_player_profiles"], dual_club.away_degrees)

    ch_names = ("B", "C", "D")
    home_mat: list[dict[str, Any]] = []
    away_mat: list[dict[str, Any]] = []
    diff_mat: list[dict[str, Any]] = []

    for p_idx, p_name in enumerate(TEN_PLANETS):
        p_elem = BALANCED_5X5_PLANET_ELEMENTS[p_name]
        p_pole_str = get_element_pole(p_elem)
        p_pole_num = get_planet_pole(p_name)
        is_fast = p_name in FAST_5_PLANETS

        h_cells: list[dict[str, Any]] = []
        a_cells: list[dict[str, Any]] = []
        d_cells: list[dict[str, Any]] = []
        h_row_sc = 0.0
        a_row_sc = 0.0
        d_row_sc = 0.0
        h_act_cnt = 0
        a_act_cnt = 0
        d_act_cnt = 0

        for col_i in range(3):
            hv = round(h_grid[p_idx][col_i], 2)
            av = round(a_grid[p_idx][col_i], 2)
            dv = round(hv - av, 2)
            hs = h_rep_syms[p_idx][col_i]
            as_ = a_rep_syms[p_idx][col_i]

            h_act = abs(hv) > 1e-6 or bool(hs)
            a_act = abs(av) > 1e-6 or bool(as_)
            d_act = abs(dv) > 1e-6 or h_act or a_act

            if h_act:
                h_act_cnt += 1
            if a_act:
                a_act_cnt += 1
            if d_act:
                d_act_cnt += 1

            h_row_sc += hv
            a_row_sc += av
            d_row_sc += dv

            h_cells.append(
                {
                    "channel": ch_names[col_i],
                    "gematriaValue": NBA_ANCHOR_DEG1 if col_i == 0 else dual_club.home_degrees[col_i],
                    "roleFa": f"کانال {ch_names[col_i]} میزبان (۱۲+۱ وزنی)",
                    "active": h_act,
                    "rawSymbol": hs or "∑12+1",
                    "symbol": hs or ("∑" if h_act else ""),
                    "aspectName": f"12+1 Weighted ({hv:+.2f})" if h_act else "",
                    "aspectDeg": None,
                    "aspectElem": p_elem,
                    "interaction": "WEIGHTED_12_1" if h_act else "EMPTY",
                    "weight": 1,
                    "nature": "SOFT" if hv > 0 else ("HARD" if hv < 0 else "EMPTY"),
                    "signedContribution": hv,
                }
            )
            a_cells.append(
                {
                    "channel": ch_names[col_i],
                    "gematriaValue": NBA_ANCHOR_DEG1 if col_i == 0 else dual_club.away_degrees[col_i],
                    "roleFa": f"کانال {ch_names[col_i]} میهمان (۱۲+۱ وزنی)",
                    "active": a_act,
                    "rawSymbol": as_ or "∑12+1",
                    "symbol": as_ or ("∑" if a_act else ""),
                    "aspectName": f"12+1 Weighted ({av:+.2f})" if a_act else "",
                    "aspectDeg": None,
                    "aspectElem": p_elem,
                    "interaction": "WEIGHTED_12_1" if a_act else "EMPTY",
                    "weight": 1,
                    "nature": "SOFT" if av > 0 else ("HARD" if av < 0 else "EMPTY"),
                    "signedContribution": av,
                }
            )
            d_cells.append(
                {
                    "channel": ch_names[col_i],
                    "gematriaValue": NBA_ANCHOR_DEG1 if col_i == 0 else dual_club.home_degrees[col_i],
                    "awayGematriaValue": NBA_ANCHOR_DEG1 if col_i == 0 else dual_club.away_degrees[col_i],
                    "roleFa": f"تفاضل ۱۲+۱ کانال {ch_names[col_i]} (Home − Away)",
                    "active": d_act,
                    "rawSymbol": f"{hs or '·'}/{as_ or '·'}" if d_act else "",
                    "symbol": f"{hs or '·'}/{as_ or '·'}" if d_act else "",
                    "aspectName": f"H({hv:+.2f}) − A({av:+.2f})" if d_act else "",
                    "aspectDeg": None,
                    "aspectElem": p_elem,
                    "interaction": "DIFF_12_1" if d_act else "EMPTY",
                    "weight": 0,
                    "nature": "SOFT" if dv > 0 else ("HARD" if dv < 0 else "EMPTY"),
                    "homeActive": h_act,
                    "awayActive": a_act,
                    "homeSymbol": hs,
                    "awaySymbol": as_,
                    "homeAspectName": f"H 12+1 ({hv:+.2f})",
                    "awayAspectName": f"A 12+1 ({av:+.2f})",
                    "homeContribution": hv,
                    "awayContribution": av,
                    "signedContribution": dv,
                }
            )

        base_meta = {
            "planetIndex": p_idx + 1,
            "planet": p_name,
            "planetFa": PLANET_META[p_name]["fa"],
            "planetSymbol": PLANET_META[p_name]["symbol"],
            "planetElement": p_elem,
            "planetPole": p_pole_num,
            "planetPoleLabel": p_pole_str,
            "group": "FAST_5" if is_fast else "OUTER_5",
        }
        home_mat.append(
            {
                **base_meta,
                "activeCells": h_act_cnt,
                "rowSignedScore": round(h_row_sc, 2),
                "planetTotalScore": round(h_row_sc, 2),
                "cells": h_cells,
            }
        )
        away_mat.append(
            {
                **base_meta,
                "activeCells": a_act_cnt,
                "rowSignedScore": round(a_row_sc, 2),
                "planetTotalScore": round(a_row_sc, 2),
                "cells": a_cells,
            }
        )
        diff_mat.append(
            {
                **base_meta,
                "activeCells": d_act_cnt,
                "homeRowScore": round(h_row_sc, 2),
                "awayRowScore": round(a_row_sc, 2),
                "rowSignedScore": round(d_row_sc, 2),
                "planetTotalScore": round(d_row_sc, 2),
                "cells": d_cells,
            }
        )

    def _serialize_side_roster(
        tricode: str,
        full_name: str,
        sel: TeamGameRosterSelection,
        profiles: list[PlayerJ1Degrees],
        p_vecs: list[list[float]],
        club_degs: tuple[int, int, int],
        club_vec: list[float],
        horizon_label: str,
        horizon_deg: float,
    ) -> dict[str, Any]:
        tot_w = sum(float(p.weight) for p in sel.active_top12)
        players_table: list[dict[str, Any]] = []
        for sel_p, prof, pv in zip(sel.active_top12, profiles, p_vecs):
            w_norm = (float(sel_p.weight) / tot_w) if tot_w > 0 else (1.0 / max(1, len(sel.active_top12)))
            players_table.append(
                {
                    "rank": sel_p.rank,
                    "personId": sel_p.person_id,
                    "playerName": sel_p.player_name,
                    "playerNameAscii": prof.player_name_ascii,
                    "nameGem": prof.name_gem,
                    "rawJersey": prof.raw_jersey_str,
                    "effectiveJersey": prof.effective_jersey,
                    "deg1": prof.deg1,
                    "deg2": prof.deg2,
                    "deg3": prof.deg3,
                    "degrees": [prof.deg1, prof.deg2, prof.deg3],
                    "pregameMpg": sel_p.pregame_mpg,
                    "priorGamesUsed": sel_p.prior_games_used,
                    "mpgSource": sel_p.mpg_source,
                    "weightWithin12": round(w_norm, 4),
                    "weightIn12Plus1": round(ROSTER_SHARE_12_13 * w_norm, 4),
                    "channelBScore": round(pv[_V_CH_B_SC], 2),
                    "channelCScore": round(pv[_V_CH_C_SC], 2),
                    "channelDScore": round(pv[_V_CH_D_SC], 2),
                    "spreadCvsB": round(pv[_V_SPREAD_CB], 2),
                    "harmonyRatio": round(pv[_V_HARMONY_RATIO], 4),
                    "astroPowerRaw": round(pv[_V_ASTRO_POWER_RAW], 2),
                }
            )

        excluded_out_inactive = [
            {
                "personId": ex.person_id,
                "playerName": ex.player_name,
                "rawJersey": ex.raw_jersey_str,
                "reason": ex.reason,
                "detail": ex.detail,
                "pregameMpg": ex.pregame_mpg,
            }
            for ex in sel.excluded_players
        ]
        return {
            "tricode": tricode,
            "fullName": full_name,
            "rosterSource": sel.roster_source,
            "activeCount": len(players_table),
            "rosterShareWeight": round(ROSTER_SHARE_12_13, 4),
            "clubAnchor": {
                "mode": "SCENARIO_C",
                "shareWeight": round(CLUB_SHARE_1_13, 4),
                "horizonPole": horizon_label,
                "horizonDeg": horizon_deg,
                "degrees": list(club_degs),
                "channelBScore": round(club_vec[_V_CH_B_SC], 2),
                "channelCScore": round(club_vec[_V_CH_C_SC], 2),
                "channelDScore": round(club_vec[_V_CH_D_SC], 2),
                "astroPowerRaw": round(club_vec[_V_ASTRO_POWER_RAW], 2),
            },
            "activeTop12": players_table,
            "excludedPlayers": excluded_out_inactive,
        }

    home_total = bundle["home_total"]
    away_total = bundle["away_total"]
    net_vec = bundle["net_vec"]

    roster_payload = {
        "ok": True,
        "gameId": blk.game_id,
        "season": blk.season,
        "gameDateEt": blk.et_iso,
        "scheduledStartUtc": blk.start_time_utc,
        "matchup": f"{blk.away_tricode} @ {blk.home_tricode}",
        "arenaName": blk.arena_name,
        "isSettled": blk.is_settled,
        "gameStatusText": blk.game_status_text,
        "ascDeg": blk.asc_deg,
        "dscDeg": blk.dsc_deg,
        "formula": "PLAYER_J1 (12/13 Weighted Top-12 Roster [53, Name%360, (Name+EffJersey)%360] + 1/13 SCENARIO_C Arena/Horizon)",
        "home": _serialize_side_roster(
            blk.home_tricode,
            blk.home_full_name,
            home_sel,
            bundle["home_player_profiles"],
            bundle["home_player_vecs"],
            dual_club.home_degrees,
            bundle["home_club_vec"],
            "ASC",
            blk.asc_deg,
        ),
        "away": _serialize_side_roster(
            blk.away_tricode,
            blk.away_full_name,
            away_sel,
            bundle["away_player_profiles"],
            bundle["away_player_vecs"],
            dual_club.away_degrees,
            bundle["away_club_vec"],
            "DSC",
            blk.dsc_deg,
        ),
    }

    return {
        "homeMatrix30": home_mat,
        "awayMatrix30": away_mat,
        "diffMatrix30": diff_mat,
        "homeChannelScores": {
            "B": round(home_total[_V_CH_B_SC], 2),
            "C": round(home_total[_V_CH_C_SC], 2),
            "D": round(home_total[_V_CH_D_SC], 2),
        },
        "awayChannelScores": {
            "B": round(away_total[_V_CH_B_SC], 2),
            "C": round(away_total[_V_CH_C_SC], 2),
            "D": round(away_total[_V_CH_D_SC], 2),
        },
        "netChannelScores": {
            "B": round(net_vec[_V_CH_B_SC], 2),
            "C": round(net_vec[_V_CH_C_SC], 2),
            "D": round(net_vec[_V_CH_D_SC], 2),
        },
        "homeClubDegrees": list(dual_club.home_degrees),
        "awayClubDegrees": list(dual_club.away_degrees),
        "gameRoster": roster_payload,
    }
