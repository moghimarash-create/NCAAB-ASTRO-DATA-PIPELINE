"""Authoritative Reference VBA `EnglishGem` (19 Hebrew/Abjad Numeric Steps `A=1..T=400`) & Zodiac Degree Normalizer.

Locked VBA `EnglishGem` Mapping (19 Hebrew/Abjad numeric steps from `A=1` to `T=400` on ASCII `A..Z`/`a..z`; `Else=0`):
  A=1, B=2, G=3, D=4, E=5, U/V/W=6, Z=7, H=8,
  I/J/Y=10, C/K=20, L=30, M=40, N=50,
  S=60, O/X=70, F/P=80, Q=100, R=200, T=400,
  all other characters (digits, spaces, punctuation, non-ASCII) = 0.

1. Single-Profile Modes (`TRICODE`, `FULL_NAME`):
  - `DEG1` (Channel B · Home Team) = `english_gem(Home) % 360`
  - `DEG2` (Channel C · Away Team) = `english_gem(Away) % 360`
  - `DEG3` (Channel D · Combined)  = `(english_gem(Home) + english_gem(Away)) % 360`

2. Dual Differential Mode `SCENARIO_B` (2-Layer Team Identity + Match Arena Gematria):
  - Home 3-point profile:
    * `DEG1_H = english_gem(Home_Tricode) % 360`
    * `DEG2_H = english_gem(Home_Full_Name) % 360`
    * `DEG3_H = (english_gem(Home_Tricode) + english_gem(Match_Arena_Name)) % 360`
  - Away 3-point profile:
    * `DEG1_A = english_gem(Away_Tricode) % 360`
    * `DEG2_A = english_gem(Away_Full_Name) % 360`
    * `DEG3_A = (english_gem(Away_Tricode) + english_gem(Match_Arena_Name)) % 360`

3. Dual Differential Mode `SCENARIO_C` (2-Layer Team Identity + Match Arena + Horizon Polarity `ASC / DSC`):
  - Home 3-point profile (`ASC` pole):
    * `DEG1_H = english_gem(Home_Tricode) % 360`
    * `DEG2_H = english_gem(Home_Full_Name) % 360`
    * `DEG3_H = (english_gem(Home_Tricode) + english_gem(Match_Arena_Name) + int(round(ASC_deg))) % 360`
  - Away 3-point profile (`DSC = (ASC_deg + 180.0) % 360.0` pole):
    * `DEG1_A = english_gem(Away_Tricode) % 360`
    * `DEG2_A = english_gem(Away_Full_Name) % 360`
    * `DEG3_A = (english_gem(Away_Tricode) + english_gem(Match_Arena_Name) + int(round((ASC_deg + 180.0) % 360.0))) % 360`
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ENGLISH_GEM_TABLE: dict[str, int] = {
    "A": 1,
    "B": 2,
    "G": 3,
    "D": 4,
    "E": 5,
    "U": 6,
    "V": 6,
    "W": 6,
    "Z": 7,
    "H": 8,
    "I": 10,
    "J": 10,
    "Y": 10,
    "C": 20,
    "K": 20,
    "L": 30,
    "M": 40,
    "N": 50,
    "S": 60,
    "O": 70,
    "X": 70,
    "F": 80,
    "P": 80,
    "Q": 100,
    "R": 200,
    "T": 400,
}

assert len(set(ENGLISH_GEM_TABLE.values())) == 19, "ENGLISH_GEM_TABLE must map ASCII A..Z across 19 Hebrew/Abjad steps"
assert set(ENGLISH_GEM_TABLE.keys()) == {chr(c) for c in range(ord("A"), ord("Z") + 1)}

DIFFERENTIAL_MODES: frozenset[str] = frozenset({"SCENARIO_B", "SCENARIO_C", "PLAYER_J1"})


def is_differential_mode(mode: str | None) -> bool:
    return str(mode or "").strip().upper() in DIFFERENTIAL_MODES


def english_gem(text: str | None) -> int:
    """Compute exact reference VBA `EnglishGem` value of `text` (19 Hebrew/Abjad steps `A=1..T=400` on ASCII letters; `Else=0`)."""
    if not text:
        return 0
    total = 0
    for ch in str(text):
        code = ord(ch)
        if 97 <= code <= 122:  # 'a'..'z' -> ASCII 'A'..'Z'
            ch = chr(code - 32)
            code -= 32
        if 65 <= code <= 90:  # 'A'..'Z'
            total += ENGLISH_GEM_TABLE[ch]
    return total


def normalize_zodiac_deg(raw_gem: int) -> int:
    """Normalize raw gematria integer to zodiac degree `[0, 359]` (`mod 360`)."""
    return int(raw_gem) % 360


@dataclass(frozen=True)
class GameGematriaDegrees:
    mode: str
    home_label: str
    away_label: str
    home_gem: int
    away_gem: int
    combined_gem: int
    deg1: int  # Home mod 360 (Channel B)
    deg2: int  # Away mod 360 (Channel C)
    deg3: int  # (Home + Away) mod 360 (Channel D)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "home_label": self.home_label,
            "away_label": self.away_label,
            "home_gem": self.home_gem,
            "away_gem": self.away_gem,
            "combined_gem": self.combined_gem,
            "deg1": self.deg1,
            "deg2": self.deg2,
            "deg3": self.deg3,
        }


@dataclass(frozen=True)
class DualScenarioDegrees:
    """Locked dual 3-point degree profiles (`Home` & `Away`) for `SCENARIO_B` and `SCENARIO_C`."""

    mode: str  # "SCENARIO_B" | "SCENARIO_C"
    home_tricode: str
    home_full_name: str
    away_tricode: str
    away_full_name: str
    arena_name: str
    asc_deg: float
    dsc_deg: float
    asc_int: int
    dsc_int: int
    home_tricode_gem: int
    home_full_gem: int
    away_tricode_gem: int
    away_full_gem: int
    arena_gem: int
    deg1_h: int
    deg2_h: int
    deg3_h: int
    deg1_a: int
    deg2_a: int
    deg3_a: int

    @property
    def home_degrees(self) -> tuple[int, int, int]:
        return (self.deg1_h, self.deg2_h, self.deg3_h)

    @property
    def away_degrees(self) -> tuple[int, int, int]:
        return (self.deg1_a, self.deg2_a, self.deg3_a)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "home_tricode": self.home_tricode,
            "home_full_name": self.home_full_name,
            "away_tricode": self.away_tricode,
            "away_full_name": self.away_full_name,
            "arena_name": self.arena_name,
            "asc_deg": self.asc_deg,
            "dsc_deg": self.dsc_deg,
            "asc_int": self.asc_int,
            "dsc_int": self.dsc_int,
            "home_tricode_gem": self.home_tricode_gem,
            "home_full_gem": self.home_full_gem,
            "away_tricode_gem": self.away_tricode_gem,
            "away_full_gem": self.away_full_gem,
            "arena_gem": self.arena_gem,
            "deg1_h": self.deg1_h,
            "deg2_h": self.deg2_h,
            "deg3_h": self.deg3_h,
            "deg1_a": self.deg1_a,
            "deg2_a": self.deg2_a,
            "deg3_a": self.deg3_a,
        }


def compute_game_degrees(
    home_label: str,
    away_label: str,
    *,
    mode: str = "FULL_NAME",
) -> GameGematriaDegrees:
    """Compute `(DEG1, DEG2, DEG3)` for `(Home, Away)` in either `TRICODE` or `FULL_NAME` mode."""
    h_clean = str(home_label or "").strip()
    a_clean = str(away_label or "").strip()
    h_gem = english_gem(h_clean)
    a_gem = english_gem(a_clean)
    c_gem = h_gem + a_gem
    return GameGematriaDegrees(
        mode=str(mode or "FULL_NAME").strip().upper(),
        home_label=h_clean,
        away_label=a_clean,
        home_gem=h_gem,
        away_gem=a_gem,
        combined_gem=c_gem,
        deg1=normalize_zodiac_deg(h_gem),
        deg2=normalize_zodiac_deg(a_gem),
        deg3=normalize_zodiac_deg(c_gem),
    )


def compute_dual_scenario_degrees(
    home_tricode: str,
    home_full_name: str,
    away_tricode: str,
    away_full_name: str,
    match_arena_name: str,
    *,
    mode: str = "SCENARIO_B",
    asc_deg: float = 0.0,
) -> DualScenarioDegrees:
    """Compute locked 6-degree (`Home` 3-point + `Away` 3-point) profiles for `SCENARIO_B` or `SCENARIO_C`."""
    raw_up = str(mode or "").strip().upper()
    canon_mode = "SCENARIO_C" if raw_up in ("SCENARIO_C", "PLAYER_J1") else "SCENARIO_B"
    h_tri = str(home_tricode or "").strip().upper()
    h_full = str(home_full_name or "").strip()
    a_tri = str(away_tricode or "").strip().upper()
    a_full = str(away_full_name or "").strip()
    arena_clean = str(match_arena_name or "").strip()

    asc_norm = float(asc_deg) % 360.0
    dsc_norm = (asc_norm + 180.0) % 360.0
    asc_i = int(round(asc_norm))
    dsc_i = int(round(dsc_norm))

    h_tri_gem = english_gem(h_tri)
    h_full_gem = english_gem(h_full)
    a_tri_gem = english_gem(a_tri)
    a_full_gem = english_gem(a_full)
    arena_gem = english_gem(arena_clean)

    deg1_h = normalize_zodiac_deg(h_tri_gem)
    deg2_h = normalize_zodiac_deg(h_full_gem)
    deg1_a = normalize_zodiac_deg(a_tri_gem)
    deg2_a = normalize_zodiac_deg(a_full_gem)

    if canon_mode == "SCENARIO_C":
        deg3_h = normalize_zodiac_deg(h_tri_gem + arena_gem + asc_i)
        deg3_a = normalize_zodiac_deg(a_tri_gem + arena_gem + dsc_i)
    else:
        deg3_h = normalize_zodiac_deg(h_tri_gem + arena_gem)
        deg3_a = normalize_zodiac_deg(a_tri_gem + arena_gem)

    return DualScenarioDegrees(
        mode=canon_mode,
        home_tricode=h_tri,
        home_full_name=h_full,
        away_tricode=a_tri,
        away_full_name=a_full,
        arena_name=arena_clean,
        asc_deg=round(asc_norm, 2),
        dsc_deg=round(dsc_norm, 2),
        asc_int=asc_i,
        dsc_int=dsc_i,
        home_tricode_gem=h_tri_gem,
        home_full_gem=h_full_gem,
        away_tricode_gem=a_tri_gem,
        away_full_gem=a_full_gem,
        arena_gem=arena_gem,
        deg1_h=deg1_h,
        deg2_h=deg2_h,
        deg3_h=deg3_h,
        deg1_a=deg1_a,
        deg2_a=deg2_a,
        deg3_a=deg3_a,
    )
