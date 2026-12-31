"""Shared 36-Decan (Chaldean + Golden Dawn Tarot + Triplicity/Modality) helpers.

100% verbatim port from read-only reference ASTRO-DATA-PIPELINE/backend/pipeline/decan.py.
"""
from __future__ import annotations

SIGNS_36 = [
    ("Aries",       "Fire",  "Hot-Dry",    "Cardinal", "Wands"),
    ("Taurus",      "Earth", "Cold-Dry",   "Fixed",    "Pentacles"),
    ("Gemini",      "Air",   "Hot-Moist",  "Mutable",  "Swords"),
    ("Cancer",      "Water", "Cold-Moist", "Cardinal", "Cups"),
    ("Leo",         "Fire",  "Hot-Dry",    "Fixed",    "Wands"),
    ("Virgo",       "Earth", "Cold-Dry",   "Mutable",  "Pentacles"),
    ("Libra",       "Air",   "Hot-Moist",  "Cardinal", "Swords"),
    ("Scorpio",     "Water", "Cold-Moist", "Fixed",    "Cups"),
    ("Sagittarius", "Fire",  "Hot-Dry",    "Mutable",  "Wands"),
    ("Capricorn",   "Earth", "Cold-Dry",   "Cardinal", "Pentacles"),
    ("Aquarius",    "Air",   "Hot-Moist",  "Fixed",    "Swords"),
    ("Pisces",      "Water", "Cold-Moist", "Mutable",  "Cups"),
]

CHALDEAN_RULERS = ["Mars", "Sun", "Venus", "Mercury", "Moon", "Saturn", "Jupiter"]

RULER_ELEMENT = {
    "Mars":    "Fire",
    "Sun":     "Fire",
    "Venus":   "Water",
    "Mercury": "Earth",
    "Moon":    "Water",
    "Saturn":  "Earth",
    "Jupiter": "Air",
}

ELEMENT_QUALITIES = {
    "Fire":  ("HOT",  "DRY"),
    "Earth": ("COLD", "DRY"),
    "Air":   ("HOT",  "MOIST"),
    "Water": ("COLD", "MOIST"),
}


def deg_to_decan36(deg_val) -> int:
    """Map a zodiac degree (0..360+) to its 10-degree decan index 1..36."""
    lon = float(deg_val) % 360.0
    d = int(lon // 10.0) + 1
    if d < 1:
        d = 1
    elif d > 36:
        d = 36
    return d


def mod_decan36(n) -> int:
    """Map an integer/float total to 1..36 via 1-based modulo 36 (analogous to mod_arcanum)."""
    val = int(float(n))
    return ((val - 1) % 36) + 1


def decan_info(decan_no: int) -> dict:
    """Return full structural metadata for decan 1..36."""
    d = ((int(decan_no) - 1) % 36) + 1
    s_idx = (d - 1) // 3
    face = ((d - 1) % 3) + 1
    sign, s_elem, s_qual, modality, suit = SIGNS_36[s_idx]
    base_num = 1 if modality == "Cardinal" else (4 if modality == "Fixed" else 7)
    card_num = base_num + face
    tarot_card = f"{card_num} of {suit}"
    ruler = CHALDEAN_RULERS[(d - 1) % 7]
    r_elem = RULER_ELEMENT[ruler]
    card_label = f"{sign} D{face} ({tarot_card} - {ruler}) - [{s_elem}]"
    return {
        "decan": d,
        "sign": sign,
        "face": face,
        "element": s_elem,
        "quality": s_qual,
        "modality": modality,
        "suit": suit,
        "cardNum": card_num,
        "tarotCard": tarot_card,
        "ruler": ruler,
        "rulerElement": r_elem,
        "label": card_label,
    }


def get_decan_card(n) -> str:
    if n is None or n == "":
        return ""
    try:
        f = float(n)
    except (TypeError, ValueError):
        return ""
    if f != int(f):
        return ""
    return decan_info(int(f))["label"]


def summarize_modalities(decan_nums: list) -> str:
    mods = []
    for d in decan_nums:
        if d is None or d == "":
            continue
        try:
            info = decan_info(int(float(d)))
            mods.append(info["modality"])
        except (TypeError, ValueError):
            continue
    if not mods:
        return ""
    counts = {m: mods.count(m) for m in ("Cardinal", "Fixed", "Mutable")}
    best_m = max(("Cardinal", "Fixed", "Mutable"), key=lambda m: counts[m])
    dom = best_m.upper() if counts[best_m] >= 2 else "BALANCED"
    return f"{'/'.join(mods)} [{dom}]"
