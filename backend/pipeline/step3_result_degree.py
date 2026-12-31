"""Step 3 (Part A) — 4-Phase Result Degree Processor (54 cols) & 58-Column `Node_Output` (`A..BF`).

100% Verbatim Mathematical Port of read-only reference `ASTRO-DATA-PIPELINE/backend/pipeline/step3_result_degree.py`,
keyed uniquely per NBA `Game_ID` block (pure single-game funnel without synthetic WEEKLY pseudo-rows).
Columns `0..57` (`A..BF`) of `Node_Output` match `NODE_HEADERS_58` cell-for-cell; columns `58..59` (`BG..BH`)
carry `GAME_ID` and `SEASON` for 1-to-1 `Game_ID` joins and season-scoped Google Sheets syncing.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from backend.pipeline.decan import get_decan_card, mod_decan36, summarize_modalities

PLANET_NAMES = (
    "sun",
    "moon",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
    "uranus",
    "neptune",
    "pluto",
    "chiron",
    "north node",
    "south node",
)

DATE_PATTERN = re.compile(r"^\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}$")

NODE_HEADERS_58 = [
    "DAY",
    "DATE",
    "DEG_SUM_1 (G)",
    "DEG_SUM_2 (H)",
    "DEG_SUM_3 (I)",
    "BLANK_F",
    "TOTAL_DEG (K)",
    "ASPECT_EL_1",
    "ASPECT_EL_2",
    "ASPECT_EL_3",
    "TAROT22_1",
    "TAROT22_2",
    "TAROT22_3",
    "ZODIAC22_1",
    "ZODIAC22_2",
    "ZODIAC22_3",
    "T22_HC_1",
    "T22_HC_2",
    "T22_HC_3",
    "T22_MD_1",
    "T22_MD_2",
    "T22_MD_3",
    "T22_S3_HC (W)",
    "T22_S3_MD (X)",
    "T22_S1_EL1 (Y)",
    "T22_S1_EL2 (Z)",
    "T22_FINAL_HC (AA)",
    "T22_FINAL_MD (AB)",
    "NUMBER_AG_22 (AC)",
    "PRIC_CH (AD)",
    "DECAN36_1 (AE)",
    "DECAN36_2 (AF)",
    "DECAN36_3 (AG)",
    "DECAN_CARD_1 (AH)",
    "DECAN_CARD_2 (AI)",
    "DECAN_CARD_3 (AJ)",
    "DEC_HC_1 (AK)",
    "DEC_HC_2 (AL)",
    "DEC_HC_3 (AM)",
    "DEC_MD_1 (AN)",
    "DEC_MD_2 (AO)",
    "DEC_MD_3 (AP)",
    "DEC_S3_HC (AQ)",
    "DEC_S3_MD (AR)",
    "DEC_S1_EL1 (AS)",
    "DEC_S1_EL2 (AT)",
    "DEC_FINAL_HC (AU)",
    "DEC_FINAL_MD (AV)",
    "DEC_NUMBER_AG (AW)",
    "DEC_MODALITY_SUMMARY (AX)",
    "GD_CARD_HC (AY)",
    "GD_CARD_MD (AZ)",
    "GD_NUMBER_AG (BA)",
    "DEC_ELE_P (BB)",
    "DEC_GEO_FIG (BC)",
    "RULER_HC (BD)",
    "RULER_MD (BE)",
    "RULER_GEO_FIG (BF)",
]

NODE_HEADERS_NBA = [*NODE_HEADERS_58, "GAME_ID", "SEASON"]


def is_date_row(cell: Any) -> bool:
    if not cell:
        return False
    s = str(cell).strip()
    if DATE_PATTERN.match(s):
        return True
    return "/" in s or "-" in s


def is_planet_row(cell: Any) -> bool:
    if not cell:
        return False
    s = str(cell).strip().lower()
    return any(p in s for p in PLANET_NAMES)


def extract_nature(col_d: Any, col_e: Any) -> str:
    d = str(col_d or "").strip().lower()
    e = str(col_e or "").strip().lower()
    temp = "Hot" if "hot" in d else ("Cold" if "cold" in d else "")
    moist = "Dry" if "dry" in e else ("Moist" if "moist" in e else "")
    return f"{temp} & {moist}" if temp and moist else ""


def quality_to_element(q: str) -> str:
    if not q:
        return ""
    s = str(q).lower()
    if "hot" in s and "dry" in s:
        return "Fire"
    if "cold" in s and "dry" in s:
        return "Earth"
    if "hot" in s and "moist" in s:
        return "Air"
    if "cold" in s and "moist" in s:
        return "Water"
    return ""


def mod_arcanum(n):
    return ((int(n) - 1) % 22) + 1


_ZODIAC_MAP = {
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


def get_zodiac_card(n: Any) -> str:
    if n is None or n == "":
        return ""
    try:
        f = float(n)
    except (TypeError, ValueError):
        return ""
    if f != int(f):
        return ""
    return _ZODIAC_MAP.get(int(f), "")


def get_qualities(sign: str) -> str:
    if not sign:
        return ""
    s = str(sign).lower()
    table = [
        ("aries", "Hot-Dry"),
        ("taurus", "Cold-Dry"),
        ("gemini", "Hot-Moist"),
        ("cancer", "Cold-Moist"),
        ("leo", "Hot-Dry"),
        ("virgo", "Cold-Dry"),
        ("libra", "Hot-Moist"),
        ("scorpio", "Cold-Moist"),
        ("sagittarius", "Hot-Dry"),
        ("capricorn", "Cold-Dry"),
        ("aquarius", "Hot-Moist"),
        ("pisces", "Cold-Moist"),
    ]
    for key, val in table:
        if key in s:
            return val
    return ""


def elem_main(sign: Any, num: Any) -> str:
    if not sign or num is None or num == "":
        return ""
    q = get_qualities(sign)
    return f"{num}{q.split('-')[0]}" if q else ""


def elem_sub(sign: Any, num: Any) -> str:
    if not sign or num is None or num == "":
        return ""
    q = get_qualities(sign)
    return f"{num}{q.split('-')[1]}" if q else ""


_LEADING_NUM_RE = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)")


def _js_parse_float(s: str):
    m = _LEADING_NUM_RE.match(s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _fmt_num(n: float) -> str:
    return str(int(n)) if n == int(n) else str(n)


def _net_pair(values: list, pos_label: str, neg_label: str) -> str:
    pos = neg = 0.0
    for txt in values:
        if not txt:
            continue
        s = str(txt).strip().upper()
        if not s:
            continue
        n = _js_parse_float(s)
        if n is None:
            continue
        if s.endswith(pos_label):
            pos += n
        elif s.endswith(neg_label):
            neg += n
    net = pos - neg
    if net > 0:
        return f"{_fmt_num(net)} {pos_label}"
    if net < 0:
        return f"{_fmt_num(abs(net))} {neg_label}"
    return "0 NEUTRAL"


def hot_cold_net(*vals: Any) -> str:
    return _net_pair(list(vals), "HOT", "COLD")


def moist_dry_net(*vals: Any) -> str:
    return _net_pair(list(vals), "MOIST", "DRY")


def normalize_conjunction_deg(conjunction_deg: Any) -> int:
    if conjunction_deg is None or conjunction_deg == "":
        return 0
    if isinstance(conjunction_deg, bool):
        raise ValueError("conjunction_deg must be 0 or 360")
    iv = int(conjunction_deg)
    if iv not in (0, 360):
        raise ValueError(f"conjunction_deg must be 0 or 360, got {conjunction_deg!r}")
    return iv


STEP2_24_ASPECT_SYMBOLS = (
    "\u2609",
    "\u26ba",
    "U",
    "D",
    "N",
    "\u2220",
    "S",
    "\u2217",
    "U2",
    "Q",
    "N2",
    "\u25a1",
    "U3",
    "S2",
    "D3",
    "\u25b3",
    "U4",
    "\u26bc",
    "bQ",
    "\u26bb",
    "S3",
    "N4",
    "U5",
    "\u260d",
)


def zod_aspect_deg(aspect: Any, conjunction_deg: int = 0) -> int | float | None:
    if aspect is None or aspect == "" or isinstance(aspect, bool):
        return None
    raw = str(aspect).strip()
    if not raw:
        return None
    cdeg = normalize_conjunction_deg(conjunction_deg)
    s = raw.upper()
    code = re.sub(r"\s", "", s)
    first = ord(raw[0])

    if first in (9737, 9740) or "\u2609" in raw or "\u260c" in raw:
        return cdeg
    if first == 9741 or "\u260d" in raw:
        return 180
    if first == 9651 or "\u25b3" in raw:
        return 120
    if first == 9633 or "\u25a1" in raw:
        return 90
    if "\u2220" in raw:
        return 45
    if "\u26ba" in raw.lower():
        return 30
    if "\u26bb" in raw.lower():
        return 150
    if "\u26bc" in raw.lower():
        return 135
    sextile_chars = (
        "*",
        "\u2217",
        "\u2731",
        "\u2733",
        "\u2734",
        "\u2736",
        "\u274b",
        "\u2606",
        "\u066d",
        "\u204e",
        "\uff0a",
    )
    if any(c in raw for c in sextile_chars):
        return 60

    code_map = {
        "S": 51,
        "S2": 103,
        "S3": 154,
        "N": 40,
        "N2": 80,
        "N4": 160,
        "U": 33,
        "U2": 65,
        "U3": 98,
        "U4": 131,
        "U5": 164,
        "Q": 72,
        "Q2": 144,
        "BQ": 144,
        "D": 36,
        "D3": 108,
    }
    if code in code_map:
        return code_map[code]

    try:
        f = float(raw)
        return int(f) if f == int(f) else f
    except ValueError:
        return None


_NEAREST_TARGETS = [
    0, 30, 33, 36, 40, 45, 51, 60, 65, 72, 80, 90, 98, 103, 108,
    120, 131, 135, 144, 150, 154, 160, 164, 180, 360,
]


def nearest_angle(deg: Any) -> int | None:
    if deg is None or isinstance(deg, bool) or not isinstance(deg, (int, float)):
        return None
    best = _NEAREST_TARGETS[0]
    best_diff = abs(deg - best)
    for t in _NEAREST_TARGETS[1:]:
        d = abs(deg - t)
        if d < best_diff:
            best_diff = d
            best = t
    return best


def aspect_element(angle_val: Any) -> str:
    if angle_val is None or isinstance(angle_val, bool) or not isinstance(angle_val, (int, float)):
        return ""
    a = nearest_angle(angle_val)
    if a is None:
        return ""
    if a in (0, 360, 36, 72, 108, 120, 144):
        return "Fire"
    if a in (33, 51, 60, 65, 98, 103, 131, 154, 164):
        return "Air"
    if a in (40, 80, 160):
        return "Water"
    if a in (30, 45, 90, 135, 150, 180):
        return "Earth"
    return ""


_HIGHLIGHT_POS = [0, 360, 30, 36, 40, 60, 65, 72, 80, 120, 144, 160]
_HIGHLIGHT_NEG = [45, 51, 90, 98, 103, 108, 131, 135, 150, 154, 163, 164, 180]


def get_aspect_highlight(degree: Any) -> str:
    if degree is None or isinstance(degree, bool) or not isinstance(degree, (int, float)):
        return ""
    for t in _HIGHLIGHT_POS:
        if abs(degree - t) <= 3:
            return "blue"
    for t in _HIGHLIGHT_NEG:
        if abs(degree - t) <= 3:
            return "red"
    return ""


def format_serial_date_f(serial: Any) -> str:
    if serial is None or serial == "":
        return ""
    if isinstance(serial, str):
        trimmed = serial.strip()
        if not trimmed:
            return ""
        try:
            serial = float(trimmed)
        except ValueError:
            return trimmed
    if not isinstance(serial, (int, float)) or isinstance(serial, bool):
        return ""
    epoch = datetime(1899, 12, 30, tzinfo=timezone.utc)
    d = epoch + timedelta(milliseconds=round(float(serial) * 86400000))
    return f"{d.month}/{d.day}/{d.year}"


def weekday_upper_from_date_str(serial: Any) -> str:
    if serial is None or serial == "":
        return ""
    trimmed = str(serial).strip()
    if not trimmed:
        return ""
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(trimmed, fmt).date().strftime("%A").upper()
        except ValueError:
            continue
    return ""


_ELEMENT_TO_QUALITY = {
    "Fire": ("Hot", "Dry"),
    "Earth": ("Cold", "Dry"),
    "Air": ("Hot", "Moist"),
    "Water": ("Cold", "Moist"),
}
_SIGNS_36 = [
    ("Aries", "Fire", "Cardinal", "Wands"),
    ("Taurus", "Earth", "Fixed", "Pentacles"),
    ("Gemini", "Air", "Mutable", "Swords"),
    ("Cancer", "Water", "Cardinal", "Cups"),
    ("Leo", "Fire", "Fixed", "Wands"),
    ("Virgo", "Earth", "Mutable", "Pentacles"),
    ("Libra", "Air", "Cardinal", "Swords"),
    ("Scorpio", "Water", "Fixed", "Cups"),
    ("Sagittarius", "Fire", "Mutable", "Wands"),
    ("Capricorn", "Earth", "Cardinal", "Pentacles"),
    ("Aquarius", "Air", "Fixed", "Swords"),
    ("Pisces", "Water", "Mutable", "Cups"),
]
_RULERS_7 = ["Mars", "Sun", "Venus", "Mercury", "Moon", "Saturn", "Jupiter"]
_RULER_EL = {
    "Mars": "Fire",
    "Sun": "Fire",
    "Venus": "Water",
    "Mercury": "Earth",
    "Moon": "Water",
    "Saturn": "Earth",
    "Jupiter": "Air",
}
_GEO_BITS = {
    0: [0, 0, 0, 0],
    1: [0, 0, 0, 1],
    2: [0, 0, 1, 0],
    3: [0, 0, 1, 1],
    4: [0, 1, 0, 0],
    5: [0, 1, 0, 1],
    6: [0, 1, 1, 0],
    7: [0, 1, 1, 1],
    8: [1, 0, 0, 0],
    9: [1, 0, 0, 1],
    10: [1, 0, 1, 0],
    11: [1, 0, 1, 1],
    12: [1, 1, 0, 0],
    13: [1, 1, 0, 1],
    14: [1, 1, 1, 0],
    15: [1, 1, 1, 1],
}


def get_decan_by_number(dn: int) -> dict[str, str]:
    d = ((int(dn) - 1) % 36) + 1
    s_idx, face = (d - 1) // 3, ((d - 1) % 3) + 1
    _, elem, mod, suit = _SIGNS_36[s_idx]
    cnum = (1 if mod == "Cardinal" else (4 if mod == "Fixed" else 7)) + face
    return {
        "element": elem,
        "tarot_card": f"{cnum} of {suit}",
        "chaldean_ruler": _RULERS_7[(d - 1) % 7],
    }


def _hc_md_geo(hc_v: float, md_v: float) -> tuple[str, str]:
    ih, im = abs(int(round(hc_v))), abs(int(round(md_v)))
    digits = [ih // 10, ih % 10, im // 10, im % 10]
    f = a = w = e = 0
    for x in digits:
        b = _GEO_BITS.get(min(15, max(0, x)), [0, 0, 0, 0])
        f += b[0]
        a += b[1]
        w += b[2]
        e += b[3]
    return f"{f},{a},{w},{e}", f"{f % 2}{a % 2}{w % 2}{e % 2}"


def _fmt_net(v: float, pos: str, neg: str) -> str:
    iv = int(round(v))
    return f"{iv} {pos}" if iv > 0 else (f"{abs(iv)} {neg}" if iv < 0 else "0 NEUTRAL")


def _decan_weights(dn: int) -> tuple[int, int, int, int]:
    info = get_decan_by_number(dn)
    cw = int(info["tarot_card"].split()[0])
    se = info["element"]
    re_el = _RULER_EL.get(info["chaldean_ruler"], se)
    s_hc = 1 if _ELEMENT_TO_QUALITY[se][0] == "Hot" else -1
    s_md = 1 if _ELEMENT_TO_QUALITY[se][1] == "Moist" else -1
    r_hc = 1 if _ELEMENT_TO_QUALITY[re_el][0] == "Hot" else -1
    r_md = 1 if _ELEMENT_TO_QUALITY[re_el][1] == "Moist" else -1
    return cw * s_hc, cw * s_md, cw * r_hc, cw * r_md


def compute_step3(
    aspect_rows: list[list[Any]],
    *,
    conjunction_deg: int = 0,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[list[Any]], list[list[Any]]]:
    """Run exact 4-phase Step 3 Result Degree (54 cols + GAME_ID/SEASON) and 58-col `Node_Output` (`A:BF` + GAME_ID/SEASON)."""
    cdeg = normalize_conjunction_deg(conjunction_deg)
    if log_fn:
        log_fn(f"=== Step 3: Result Degree & 58-Col Node_Output ({len(aspect_rows):,} aspect rows | ☉={cdeg}°) ===")

    trimmed = list(aspect_rows)
    if trimmed and str((trimmed[0][0] if trimmed[0] else "")).strip().lower() == "planet":
        trimmed.pop(0)

    output: list[dict[str, Any]] = []
    current_date_nature = ""
    current_game_id = ""
    current_season = ""

    # Phase 1
    for row in trimmed:
        row = row or []
        first_cell = row[0] if row else ""
        is_hdr = not is_planet_row(first_cell) and str(first_cell or "").strip().lower() != "node" and is_date_row(first_cell)
        if is_hdr:
            d3 = row[3] if len(row) > 3 else ""
            d4 = row[4] if len(row) > 4 else ""
            current_date_nature = extract_nature(d3, d4)
            current_game_id = str(row[10]).strip() if len(row) > 10 and row[10] is not None else ""
            current_season = str(row[11]).strip() if len(row) > 11 and row[11] is not None else ""

        col_b = row[1] if len(row) > 1 else ""
        col_c = row[2] if len(row) > 2 else ""
        col_d = row[3] if len(row) > 3 else ""

        deg_b = zod_aspect_deg(col_b, conjunction_deg=cdeg)
        deg_c = zod_aspect_deg(col_c, conjunction_deg=cdeg)
        deg_d = zod_aspect_deg(col_d, conjunction_deg=cdeg)
        deg_e = zod_aspect_deg(row[4] if len(row) > 4 else "", conjunction_deg=cdeg)

        nums = [v for v in (deg_b, deg_c, deg_d) if v is not None]
        s = sum(nums) if len(nums) > 0 else None

        elem_g = aspect_element(deg_b) if deg_b is not None else ""
        elem_h = aspect_element(deg_c) if deg_c is not None else ""
        elem_i = aspect_element(deg_d) if deg_d is not None else ""

        em_l = em_m = em_n = False
        if is_planet_row(first_cell) and current_date_nature:
            date_element = quality_to_element(current_date_nature)
            if date_element:
                em_l = elem_g == date_element
                em_m = elem_h == date_element
                em_n = elem_i == date_element

        base_hl_g = get_aspect_highlight(deg_b) if deg_b is not None else ""
        base_hl_h = get_aspect_highlight(deg_c) if deg_c is not None else ""
        base_hl_i = get_aspect_highlight(deg_d) if deg_d is not None else ""

        first_lower = str(first_cell or "").strip().lower()
        is_node = first_lower == "node"
        formatted_date_f = format_serial_date_f(row[5] if len(row) > 5 else "") if is_node else ""

        output.append(
            {
                "rowData": row,
                "isHeader": is_hdr,
                "gameId": current_game_id,
                "season": current_season,
                "degrees": [deg_b, deg_c, deg_d, deg_e],
                "sum": s,
                "elements": [elem_g, elem_h, elem_i],
                "elementMatchL": em_l,
                "elementMatchM": em_m,
                "elementMatchN": em_n,
                "highlightG": base_hl_g if em_l else "",
                "highlightH": base_hl_h if em_m else "",
                "highlightI": base_hl_i if em_n else "",
                "modG": mod_arcanum(deg_b) if deg_b is not None else "",
                "modH": mod_arcanum(deg_c) if deg_c is not None else "",
                "modI": mod_arcanum(deg_d) if deg_d is not None else "",
                "decanG": mod_decan36(deg_b) if deg_b is not None else "",
                "decanH": mod_decan36(deg_c) if deg_c is not None else "",
                "decanI": mod_decan36(deg_d) if deg_d is not None else "",
                "isNodeRow": is_node,
                "formattedDateF": formatted_date_f,
                "isStrongestAspect": False,
            }
        )

    def _populate_game_summary(target: dict[str, Any], ds_row: list[Any], sum_g: Any, sum_h: Any, sum_i: Any) -> None:
        target["degrees"][0] = sum_g
        target["degrees"][1] = sum_h
        target["degrees"][2] = sum_i
        target["sum"] = sum_g + sum_h + sum_i
        target["isNodeRow"] = True
        target["modG"] = mod_arcanum(sum_g)
        target["modH"] = mod_arcanum(sum_h)
        target["modI"] = mod_arcanum(sum_i)
        target["zodiacR"] = get_zodiac_card(target["modG"])
        target["zodiacS"] = get_zodiac_card(target["modH"])
        target["zodiacT"] = get_zodiac_card(target["modI"])
        target["elemU"] = elem_main(target["zodiacR"], target["modG"])
        target["elemV"] = elem_main(target["zodiacS"], target["modH"])
        target["elemW"] = elem_main(target["zodiacT"], target["modI"])
        target["elemX"] = elem_sub(target["zodiacR"], target["modG"])
        target["elemY"] = elem_sub(target["zodiacS"], target["modH"])
        target["elemZ"] = elem_sub(target["zodiacT"], target["modI"])
        target["hotColdNetAA"] = hot_cold_net(target["elemU"], target["elemV"], target["elemW"])
        target["moistDryNetAB"] = moist_dry_net(target["elemX"], target["elemY"], target["elemZ"])
        target["dateDforAC"] = ds_row[3] if len(ds_row) > 3 else ""
        target["dateEforAD"] = ds_row[4] if len(ds_row) > 4 else ""
        target["hotColdNet4AE"] = hot_cold_net(
            target["hotColdNetAA"], target["moistDryNetAB"], target["dateDforAC"], target["dateEforAD"]
        )
        target["moistDryNet4AF"] = moist_dry_net(
            target["hotColdNetAA"], target["moistDryNetAB"], target["dateDforAC"], target["dateEforAD"]
        )

        def _abs_int_str(v):
            try:
                f = float(str(v).split()[0]) if v not in ("", None) else 0.0
            except (ValueError, IndexError):
                f = 0.0
            return str(abs(int(f)))

        ae_str = _abs_int_str(target["hotColdNet4AE"])
        af_str = _abs_int_str(target["moistDryNet4AF"])
        try:
            target["numberAG"] = int(af_str + ae_str)
        except ValueError:
            target["numberAG"] = ""
        target["dateBforAH"] = ds_row[1] if len(ds_row) > 1 else ""

        target["decanG"] = mod_decan36(sum_g)
        target["decanH"] = mod_decan36(sum_h)
        target["decanI"] = mod_decan36(sum_i)
        target["decanCardR"] = get_decan_card(target["decanG"])
        target["decanCardS"] = get_decan_card(target["decanH"])
        target["decanCardT"] = get_decan_card(target["decanI"])
        target["decanElemU"] = elem_main(target["decanCardR"], target["decanG"])
        target["decanElemV"] = elem_main(target["decanCardS"], target["decanH"])
        target["decanElemW"] = elem_main(target["decanCardT"], target["decanI"])
        target["decanElemX"] = elem_sub(target["decanCardR"], target["decanG"])
        target["decanElemY"] = elem_sub(target["decanCardS"], target["decanH"])
        target["decanElemZ"] = elem_sub(target["decanCardT"], target["decanI"])
        target["decanHotColdAA"] = hot_cold_net(target["decanElemU"], target["decanElemV"], target["decanElemW"])
        target["decanMoistDryAB"] = moist_dry_net(target["decanElemX"], target["decanElemY"], target["decanElemZ"])
        target["decanDateAC"] = ds_row[6] if len(ds_row) > 6 else ""
        target["decanDateAD"] = ds_row[7] if len(ds_row) > 7 else ""
        target["decanHotCold4AE"] = hot_cold_net(
            target["decanHotColdAA"], target["decanMoistDryAB"], target["decanDateAC"], target["decanDateAD"]
        )
        target["decanMoistDry4AF"] = moist_dry_net(
            target["decanHotColdAA"], target["decanMoistDryAB"], target["decanDateAC"], target["decanDateAD"]
        )
        dae_str = _abs_int_str(target["decanHotCold4AE"])
        daf_str = _abs_int_str(target["decanMoistDry4AF"])
        try:
            target["decanNumberAG"] = int(daf_str + dae_str)
        except ValueError:
            target["decanNumberAG"] = ""
        f_trio = ds_row[8] if len(ds_row) > 8 else ""
        mod_sum = summarize_modalities([target["decanG"], target["decanH"], target["decanI"]])
        target["decanModSummary"] = f"{mod_sum} | {f_trio}" if f_trio else mod_sum

    # Phase 2 & Phase 3 — Per-Game strongest aspect & per-game Node aggregation
    synthetic_node_by_last_idx: dict[int, dict[str, Any]] = {}
    block_start = -1
    for i in range(len(output) + 1):
        is_hdr_i = i < len(output) and bool(output[i]["isHeader"])
        is_end_i = i == len(output)
        if (is_hdr_i or is_end_i) and block_start >= 0:
            best_idx = -1
            best_sum = -1.0
            node_idx = -1
            for j in range(block_start, i):
                item = output[j]
                fc_low = str(item["rowData"][0] if item["rowData"] else "").strip().lower()
                if "node" in fc_low and node_idx < 0:
                    node_idx = j
                if is_planet_row(fc_low) and (item["elementMatchL"] or item["elementMatchM"] or item["elementMatchN"]):
                    s_val = item["sum"] if isinstance(item["sum"], (int, float)) and not isinstance(item["sum"], bool) else -1
                    if s_val > best_sum:
                        best_sum = s_val
                        best_idx = j
            if best_idx >= 0:
                output[best_idx]["isStrongestAspect"] = True

            ds_row = output[block_start]["rowData"] or []
            if node_idx >= 0:
                sum_g = sum_h = sum_i = 0
                for j in range(block_start + 1, node_idx):
                    dg = output[j]["degrees"]
                    if isinstance(dg[0], (int, float)) and not isinstance(dg[0], bool):
                        sum_g += dg[0]
                    if isinstance(dg[1], (int, float)) and not isinstance(dg[1], bool):
                        sum_h += dg[1]
                    if isinstance(dg[2], (int, float)) and not isinstance(dg[2], bool):
                        sum_i += dg[2]
                _populate_game_summary(output[node_idx], ds_row, sum_g, sum_h, sum_i)
            elif i > block_start + 1:
                sum_g = sum_h = sum_i = 0
                for j in range(block_start + 1, i):
                    dg = output[j]["degrees"]
                    if isinstance(dg[0], (int, float)) and not isinstance(dg[0], bool):
                        sum_g += dg[0]
                    if isinstance(dg[1], (int, float)) and not isinstance(dg[1], bool):
                        sum_h += dg[1]
                    if isinstance(dg[2], (int, float)) and not isinstance(dg[2], bool):
                        sum_i += dg[2]
                first_p = output[block_start + 1]["rowData"] or []
                raw_date_ref = (
                    first_p[5]
                    if len(first_p) > 5 and first_p[5] not in ("", None)
                    else (ds_row[0] if ds_row else "")
                )
                synth_item: dict[str, Any] = {
                    "rowData": ["Node", "", "", "", "", raw_date_ref],
                    "isHeader": False,
                    "gameId": output[block_start]["gameId"],
                    "season": output[block_start]["season"],
                    "degrees": [0, 0, 0, None],
                    "sum": 0,
                    "elements": ["", "", ""],
                    "modG": "",
                    "modH": "",
                    "modI": "",
                    "decanG": "",
                    "decanH": "",
                    "decanI": "",
                    "isNodeRow": True,
                    "formattedDateF": format_serial_date_f(raw_date_ref),
                    "isStrongestAspect": False,
                }
                _populate_game_summary(synth_item, ds_row, sum_g, sum_h, sum_i)
                synthetic_node_by_last_idx[i - 1] = synth_item
        if is_hdr_i:
            block_start = i

    def _item_to_54col_row(it: dict[str, Any]) -> list[Any]:
        r_src = it["rowData"] or []
        out_r = [""] * 56
        for c in range(6):
            v = r_src[c] if c < len(r_src) else ""
            out_r[c] = v if v is not None else ""
        for c in range(4):
            v = it["degrees"][c] if c < len(it["degrees"]) else ""
            out_r[6 + c] = "" if v is None else v
        out_r[10] = "" if it["sum"] is None else it["sum"]
        for c in range(3):
            out_r[11 + c] = it["elements"][c] or ""
        out_r[14] = it["modG"] if it["modG"] != "" else ""
        out_r[15] = it["modH"] if it["modH"] != "" else ""
        out_r[16] = it["modI"] if it["modI"] != "" else ""
        out_r[34] = it.get("decanG", "")
        out_r[35] = it.get("decanH", "")
        out_r[36] = it.get("decanI", "")
        if it["isNodeRow"]:
            out_r[17] = it.get("zodiacR", "")
            out_r[18] = it.get("zodiacS", "")
            out_r[19] = it.get("zodiacT", "")
            out_r[20] = it.get("elemU", "")
            out_r[21] = it.get("elemV", "")
            out_r[22] = it.get("elemW", "")
            out_r[23] = it.get("elemX", "")
            out_r[24] = it.get("elemY", "")
            out_r[25] = it.get("elemZ", "")
            out_r[26] = it.get("hotColdNetAA", "")
            out_r[27] = it.get("moistDryNetAB", "")
            out_r[28] = it.get("dateDforAC", "")
            out_r[29] = it.get("dateEforAD", "")
            out_r[30] = it.get("hotColdNet4AE", "")
            out_r[31] = it.get("moistDryNet4AF", "")
            ag = it.get("numberAG", "")
            out_r[32] = "" if ag == "" or ag is None else str(ag)
            out_r[33] = it.get("dateBforAH", "")
            out_r[37] = it.get("decanCardR", "")
            out_r[38] = it.get("decanCardS", "")
            out_r[39] = it.get("decanCardT", "")
            out_r[40] = it.get("decanElemU", "")
            out_r[41] = it.get("decanElemV", "")
            out_r[42] = it.get("decanElemW", "")
            out_r[43] = it.get("decanElemX", "")
            out_r[44] = it.get("decanElemY", "")
            out_r[45] = it.get("decanElemZ", "")
            out_r[46] = it.get("decanHotColdAA", "")
            out_r[47] = it.get("decanMoistDryAB", "")
            out_r[48] = it.get("decanDateAC", "")
            out_r[49] = it.get("decanDateAD", "")
            out_r[50] = it.get("decanHotCold4AE", "")
            out_r[51] = it.get("decanMoistDry4AF", "")
            dag = it.get("decanNumberAG", "")
            out_r[52] = "" if dag == "" or dag is None else str(dag)
            out_r[53] = it.get("decanModSummary", "")
        out_r[54] = it.get("gameId", "")
        out_r[55] = it.get("season", "")
        return out_r

    result_degree_headers = [*(f"COL_{idx + 1}" for idx in range(54)), "GAME_ID", "SEASON"]
    result_degree_rows: list[list[Any]] = [result_degree_headers]
    final_node_rows: list[list[Any]] = [list(NODE_HEADERS_NBA)]

    def _emit_node_58_row(it: dict[str, Any], row_56: list[Any]) -> None:
        r_src = it["rowData"] or []
        node_row = list(row_56[:54])
        node_row[5] = it.get("formattedDateF", "")
        wd_name = weekday_upper_from_date_str(r_src[5] if len(r_src) > 5 else "")
        if wd_name:
            node_row[4] = wd_name

        r50 = list(node_row[4:54])
        while len(r50) < 50:
            r50.append("")

        m_trio = re.search(r"D(\d+)/D(\d+)/D(\d+)", str(r50[49]))
        s1_decs = [int(m_trio.group(1)), int(m_trio.group(2)), int(m_trio.group(3))] if m_trio else [1, 1, 1]

        d_g = int(r50[30]) if str(r50[30]).strip().isdigit() else 1
        d_h = int(r50[31]) if str(r50[31]).strip().isdigit() else 1
        d_i = int(r50[32]) if str(r50[32]).strip().isdigit() else 1
        gd_hc = gd_md = rl_hc = rl_md = 0
        for dn in (d_g, d_h, d_i, s1_decs[0], s1_decs[1], s1_decs[2]):
            gh, gm, rh, rm = _decan_weights(dn)
            gd_hc += gh
            gd_md += gm
            rl_hc += rh
            rl_md += rm
        vec_gd, code_gd = _hc_md_geo(gd_hc, gd_md)
        _, code_rl = _hc_md_geo(rl_hc, rl_md)
        ba_s = str(int(f"{abs(int(gd_md))}{abs(int(gd_hc))}"))
        r50.extend(
            [
                _fmt_net(gd_hc, "HOT", "COLD"),
                _fmt_net(gd_md, "MOIST", "DRY"),
                ba_s,
                vec_gd,
                chr(39) + code_gd,
                _fmt_net(rl_hc, "HOT", "COLD"),
                _fmt_net(rl_md, "MOIST", "DRY"),
                chr(39) + code_rl,
                it.get("gameId", ""),
                it.get("season", ""),
            ]
        )
        final_node_rows.append(r50)

    for i, item in enumerate(output):
        row_56 = _item_to_54col_row(item)
        result_degree_rows.append(row_56)
        if item["isNodeRow"]:
            _emit_node_58_row(item, row_56)
        elif i in synthetic_node_by_last_idx:
            synth_it = synthetic_node_by_last_idx[i]
            _emit_node_58_row(synth_it, _item_to_54col_row(synth_it))

    if log_fn:
        log_fn(
            f"  Built {len(result_degree_rows) - 1:,} Result_Degree rows and "
            f"{len(final_node_rows) - 1:,} single-game Node_Output rows (58 cols A:BF + GAME_ID)"
        )
    return result_degree_rows, final_node_rows
