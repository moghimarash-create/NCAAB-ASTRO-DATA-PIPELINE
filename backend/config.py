"""Central Configuration, Execution Stamp, Scope Selector & Safe Google Sheets Settings for NCAAB-ASTRO-DATA-PIPELINE.

Red Rule #0 Guarantees:
- 100% isolated from NBA-ASTRO-DATA-PIPELINE, NBA-FILTER-PRIORITY, NCAAB-FUSION-SIGNAL, and all other live services.
- Zero hardcoded or default SPREADSHEET_ID / NBA sheet IDs: on a fresh `/app/data` volume,
  every spreadsheet ID defaults strictly to `""` and `export_to_sheets` defaults to `False` (Parquet Safe Mode).
- Placeholder values such as `PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE` resolve strictly to `""`.
- Supports 5-season NCAAB Division I schedules (`2022-23` through `2026-27`, Nov 1..Apr 10),
  2-mode Scope Selector (`KALSHI_D1_MAJOR` default ~150 teams vs `FULL_D1_ALL` 365+ D1 teams),
  all 5 gematria/resonance modes (`TRICODE`, `FULL_NAME`, `SCENARIO_B`, `SCENARIO_C`, `PLAYER_J1`),
  `10P_PURE` (default) and `12B_LEGACY` (with Chiron `seas_18.se1`) celestial body modes,
  and an automatic 8.5M-cell Google Sheets ceiling guard.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"


def resolve_data_dir() -> Path:
    raw = os.environ.get("DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    app_dir = Path("/app")
    if app_dir.exists() and os.access(app_dir, os.W_OK):
        return (app_dir / "data").resolve()
    return (BACKEND_DIR / "data").resolve()


DATA_DIR = resolve_data_dir()
EPHE_DIR = Path(os.environ.get("EPHE_DIR", "").strip() or str(BACKEND_DIR / "ephe")).expanduser().resolve()
PORT = int(os.environ.get("PORT", "").strip() or "8080")

AVAILABLE_NCAAB_SEASONS: tuple[str, ...] = (
    "2022-23",
    "2023-24",
    "2024-25",
    "2025-26",
    "2026-27",
)
DEFAULT_START_SEASON = "2022-23"
DEFAULT_END_SEASON = "2026-27"
CURRENT_SEASON_BOUNDARY_ISO = "2026-11-01"

VALID_TEAM_SCOPES: tuple[str, ...] = (
    "KALSHI_D1_MAJOR",
    "FULL_D1_ALL",
)
DEFAULT_TEAM_SCOPE = "KALSHI_D1_MAJOR"

GOOGLE_SHEETS_HARD_CELL_LIMIT: int = 10_000_000
GOOGLE_SHEETS_SAFE_CELL_CEILING: int = 8_500_000

CONCRETE_GEMATRIA_MODES: tuple[str, ...] = (
    "TRICODE",
    "FULL_NAME",
    "SCENARIO_B",
    "SCENARIO_C",
    "PLAYER_J1",
)
DIFFERENTIAL_GEMATRIA_MODES: frozenset[str] = frozenset({"SCENARIO_B", "SCENARIO_C", "PLAYER_J1"})
VALID_GEMATRIA_MODES: tuple[str, ...] = (
    "TRICODE",
    "FULL_NAME",
    "SCENARIO_B",
    "SCENARIO_C",
    "PLAYER_J1",
    "BOTH",
    "ALL",
)

_PLACEHOLDER_SHEET_MARKERS: frozenset[str] = frozenset(
    {
        "",
        "NONE",
        "NULL",
        "PARQUET_SAFE_MODE",
        "PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE",
        "PASTE_SHEET_ID_HERE",
    }
)

_DIGIT_TRANSLATION_TABLE = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫−",
    "01234567890123456789.-",
)


def normalize_ascii_digits(val: Any) -> str:
    """Convert Persian (`۰-۹`), Arabic-Indic (`٠-٩`), decimal `٫`, and minus `−` to standard ASCII."""
    return str(val if val is not None else "").translate(_DIGIT_TRANSLATION_TABLE).strip()


def normalize_ncaab_season(raw: Any, default: str = DEFAULT_START_SEASON) -> str:
    """Normalize season label into `YYYY-YY` (e.g. `2022-23`)."""
    s = normalize_ascii_digits(raw)
    m = re.match(r"^(\d{4})[-/](\d{2}|\d{4})$", s)
    if m:
        y1 = int(m.group(1))
        y2_str = m.group(2)
        y2_short = int(y2_str[-2:])
        if (y1 + 1) % 100 == y2_short:
            return f"{y1:04d}-{y2_short:02d}"
    if s in AVAILABLE_NCAAB_SEASONS:
        return s
    return default


def expand_season_range(start_season: str, end_season: str) -> list[str]:
    """Return ordered list of NCAAB seasons `YYYY-YY` from `start_season` through `end_season` inclusive."""
    s_norm = normalize_ncaab_season(start_season, DEFAULT_START_SEASON)
    e_norm = normalize_ncaab_season(end_season, DEFAULT_END_SEASON)
    y_start = int(s_norm[:4])
    y_end = int(e_norm[:4])
    if y_end < y_start:
        y_start, y_end = y_end, y_start
    if y_end - y_start > 15:
        y_end = y_start + 15
    return [f"{yr:04d}-{(yr + 1) % 100:02d}" for yr in range(y_start, y_end + 1)]


def normalize_team_scope(raw: Any, default: str = DEFAULT_TEAM_SCOPE) -> str:
    """Normalize NCAAB team scope into `KALSHI_D1_MAJOR` or `FULL_D1_ALL`."""
    s = normalize_ascii_digits(raw).upper().replace("-", "_").replace(" ", "_")
    if s in ("FULL_D1_ALL", "FULL_D1", "ALL_D1", "D1_ALL", "FULL", "ALL_362", "ALL_365"):
        return "FULL_D1_ALL"
    if s in ("KALSHI_D1_MAJOR", "KALSHI_MAJOR", "D1_MAJOR", "MAJOR", "KALSHI"):
        return "KALSHI_D1_MAJOR"
    return default


def team_scope_label_fa(scope: str) -> str:
    sc = normalize_team_scope(scope)
    if sc == "FULL_D1_ALL":
        return "FULL_D1_ALL — تمامی ۳۶۵ تیم Division I (~۳۰٬۰۰۰+ بازی ۵ فصل در Parquet داخلی)"
    return "KALSHI_D1_MAJOR — ۱۵۰ تیم کنفرانس‌های اصلی و رنکینگ/کالشی (پیش‌فرض بهینه)"


def normalize_concrete_gematria_mode(raw: Any, default: str = "TRICODE") -> str:
    s = normalize_ascii_digits(raw).upper().replace("-", "_").replace(" ", "_")
    if s in ("TRICODE", "TRI", "3LETTER", "CODE"):
        return "TRICODE"
    if s in ("FULL_NAME", "FULLNAME", "FULL"):
        return "FULL_NAME"
    if s in ("SCENARIO_B", "SCENARIOB", "SCEN_B", "DUAL_ARENA"):
        return "SCENARIO_B"
    if s in ("SCENARIO_C", "SCENARIOC", "SCEN_C", "DUAL_ARENA_ASC", "DUAL_ASC_DSC"):
        return "SCENARIO_C"
    if s in ("PLAYER_J1", "PLAYERJ1", "J1", "ROSTER_J1", "PLAYER_12_1"):
        return "PLAYER_J1"
    return default


def normalize_gematria_run_mode(raw: Any, default: str = "ALL") -> str:
    s = normalize_ascii_digits(raw).upper().replace("-", "_").replace(" ", "_")
    if s in ("TRICODE", "TRI", "3LETTER", "CODE"):
        return "TRICODE"
    if s in ("FULL_NAME", "FULLNAME", "FULL"):
        return "FULL_NAME"
    if s in ("SCENARIO_B", "SCENARIOB", "SCEN_B", "DUAL_ARENA"):
        return "SCENARIO_B"
    if s in ("SCENARIO_C", "SCENARIOC", "SCEN_C", "DUAL_ARENA_ASC", "DUAL_ASC_DSC"):
        return "SCENARIO_C"
    if s in ("PLAYER_J1", "PLAYERJ1", "J1", "ROSTER_J1", "PLAYER_12_1"):
        return "PLAYER_J1"
    if s in ("BOTH", "DUAL"):
        return "BOTH"
    if s in ("ALL", "ALL_4", "ALL4", "FOUR", "QUAD", "ALL_5", "ALL5", "FIVE"):
        return "ALL"
    return default


def expand_active_modes(gematria_mode: str) -> tuple[str, ...]:
    """Expand `TRICODE | FULL_NAME | SCENARIO_B | SCENARIO_C | PLAYER_J1 | BOTH | ALL` into active concrete mode tuple."""
    m = normalize_gematria_run_mode(gematria_mode, "ALL")
    if m == "TRICODE":
        return ("TRICODE",)
    if m == "FULL_NAME":
        return ("FULL_NAME",)
    if m == "SCENARIO_B":
        return ("SCENARIO_B",)
    if m == "SCENARIO_C":
        return ("SCENARIO_C",)
    if m == "PLAYER_J1":
        return ("PLAYER_J1",)
    if m == "BOTH":
        return ("TRICODE", "FULL_NAME")
    return ("TRICODE", "FULL_NAME", "SCENARIO_B", "SCENARIO_C", "PLAYER_J1")


def resolve_bodies_mode(include_node: bool, include_chiron: bool) -> str:
    """Return canonical celestial bodies mode identifier for Step 2..3 stamps & filenames."""
    if include_node and include_chiron:
        return "12B_LEGACY"
    if not include_node and not include_chiron:
        return "10P_PURE"
    if include_node and not include_chiron:
        return "11B_NODE_ONLY"
    return "11B_CHIRON_ONLY"


def bodies_mode_label_fa(mode: str) -> str:
    mapping = {
        "10P_PURE": "۱۰ سیاره خالص پیش‌فرض (بدون Node و Chiron · ۱۱ ردیف/بازی)",
        "12B_LEGACY": "۱۲ جرم کامل (۱۰ سیاره + Node + Chiron · ۱۳ ردیف/بازی)",
        "11B_NODE_ONLY": "۱۱ جرم (۱۰ سیاره + Node بدون Chiron · ۱۲ ردیف/بازی)",
        "11B_CHIRON_ONLY": "۱۱ جرم (۱۰ سیاره + Chiron بدون Node · ۱۲ ردیف/بازی)",
    }
    return mapping.get(mode, mode)


def normalize_conjunction_deg(val: Any, *, strict: bool = False) -> int:
    """Normalize conjunction degree option to 0 (default reference) or 360 (full circle)."""
    if val is None or val == "":
        return 0
    if isinstance(val, bool):
        if strict:
            raise ValueError("conjunctionDeg فقط مقادیر 0 یا 360 را می‌پذیرد.")
        return 0
    try:
        iv = int(float(normalize_ascii_digits(val)))
    except (TypeError, ValueError) as exc:
        if strict:
            raise ValueError(f"conjunctionDeg نامعتبر است ({val!r})؛ فقط 0 یا 360 مجاز است.") from exc
        return 0
    if iv not in (0, 360):
        if strict:
            raise ValueError(f"conjunctionDeg نامعتبر است ({iv})؛ فقط 0 یا 360 مجاز است.")
        return 0
    return iv


@dataclass
class Step0Config:
    """Single source-of-truth locked NCAAB pipeline configuration set at Step 0."""

    start_season: str = DEFAULT_START_SEASON
    end_season: str = DEFAULT_END_SEASON
    team_scope: str = DEFAULT_TEAM_SCOPE  # "KALSHI_D1_MAJOR" | "FULL_D1_ALL"
    include_playoffs: bool = False  # NCAA Tournament (March Madness) & NIT
    gematria_mode: str = "ALL"  # "TRICODE" | "FULL_NAME" | "SCENARIO_B" | "SCENARIO_C" | "PLAYER_J1" | "BOTH" | "ALL"
    conjunction_deg: int = 0
    include_node: bool = False  # 10P_PURE default for NCAAB; 12B_LEGACY supported
    include_chiron: bool = False
    input_source_mode: str = "ncaab_official"  # "ncaab_official" | "google_sheets" | "uploaded"
    schema_version: int = 3

    @property
    def bodies_mode(self) -> str:
        return resolve_bodies_mode(bool(self.include_node), bool(self.include_chiron))

    @property
    def exclude_chiron(self) -> bool:
        return not bool(self.include_chiron)

    @property
    def seasons_list(self) -> list[str]:
        return expand_season_range(self.start_season, self.end_season)

    @property
    def active_modes(self) -> tuple[str, ...]:
        return expand_active_modes(self.gematria_mode)

    def to_dict(self) -> dict[str, Any]:
        seasons = self.seasons_list
        sc = normalize_team_scope(self.team_scope)
        return {
            "schemaVersion": 3,
            "leagueCode": "NCAAB",
            "currentSeasonBoundary": CURRENT_SEASON_BOUNDARY_ISO,
            "startSeason": seasons[0],
            "endSeason": seasons[-1],
            "seasons": seasons,
            "teamScope": sc,
            "teamScopeLabelFa": team_scope_label_fa(sc),
            "includePlayoffs": bool(self.include_playoffs),
            "gematriaMode": normalize_gematria_run_mode(self.gematria_mode),
            "activeModes": list(self.active_modes),
            "conjunctionDeg": int(self.conjunction_deg),
            "includeNode": bool(self.include_node),
            "includeChiron": bool(self.include_chiron),
            "bodiesMode": self.bodies_mode,
            "bodiesModeLabelFa": bodies_mode_label_fa(self.bodies_mode),
            "excludeChiron": not bool(self.include_chiron),
            "inputSourceMode": self.input_source_mode,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None, base: "Step0Config | None" = None) -> "Step0Config":
        b = base or cls()
        if not isinstance(raw, dict):
            return b

        def _get(camel: str, snake: str, default: Any) -> Any:
            if camel in raw and raw[camel] is not None:
                return raw[camel]
            if snake in raw and raw[snake] is not None:
                return raw[snake]
            return default

        s_season = normalize_ncaab_season(_get("startSeason", "start_season", b.start_season), b.start_season)
        e_season = normalize_ncaab_season(_get("endSeason", "end_season", b.end_season), b.end_season)
        seasons_expanded = expand_season_range(s_season, e_season)
        s_season, e_season = seasons_expanded[0], seasons_expanded[-1]

        t_scope = normalize_team_scope(_get("teamScope", "team_scope", b.team_scope), b.team_scope)
        inc_playoffs = bool(_get("includePlayoffs", "include_playoffs", b.include_playoffs))
        g_mode = normalize_gematria_run_mode(_get("gematriaMode", "gematria_mode", b.gematria_mode), b.gematria_mode)
        cdeg = normalize_conjunction_deg(_get("conjunctionDeg", "conjunction_deg", b.conjunction_deg), strict=True)

        src_mode = str(_get("inputSourceMode", "input_source_mode", b.input_source_mode)).strip().lower()
        if src_mode in ("nba_official", "espn_official"):
            src_mode = "ncaab_official"
        if src_mode not in ("ncaab_official", "google_sheets", "uploaded"):
            src_mode = "ncaab_official"

        has_inc_node = "includeNode" in raw or "include_node" in raw
        has_inc_chiron = "includeChiron" in raw or "include_chiron" in raw
        bm_raw = str(_get("bodiesMode", "bodies_mode", "")).strip().upper()

        if bm_raw in ("12B_LEGACY", "12B"):
            inc_node, inc_chiron = True, True
        elif bm_raw in ("10P_PURE", "10P"):
            inc_node, inc_chiron = False, False
        elif bm_raw == "11B_NODE_ONLY":
            inc_node, inc_chiron = True, False
        elif bm_raw == "11B_CHIRON_ONLY":
            inc_node, inc_chiron = False, True
        elif has_inc_node or has_inc_chiron:
            inc_node = bool(_get("includeNode", "include_node", b.include_node))
            inc_chiron = bool(_get("includeChiron", "include_chiron", b.include_chiron))
        else:
            inc_node = bool(b.include_node)
            inc_chiron = bool(b.include_chiron)

        return cls(
            start_season=s_season,
            end_season=e_season,
            team_scope=t_scope,
            include_playoffs=inc_playoffs,
            gematria_mode=g_mode,
            conjunction_deg=cdeg,
            include_node=inc_node,
            include_chiron=inc_chiron,
            input_source_mode=src_mode,
            schema_version=3,
        )


def build_execution_stamp(
    cfg: Step0Config,
    *,
    mode: str | None = None,
    total_games: int | None = None,
    settled_games: int | None = None,
    pending_games: int | None = None,
    last_settled_date: str | None = None,
) -> dict[str, Any]:
    """Create an immutable execution stamp saved onto every step's Parquet output for Auto-Audit Gate."""
    seasons = cfg.seasons_list
    resolved_mode = normalize_gematria_run_mode(mode or cfg.gematria_mode)
    return {
        "leagueCode": "NCAAB",
        "startSeason": seasons[0],
        "endSeason": seasons[-1],
        "seasonsLabel": f"{seasons[0]}..{seasons[-1]}",
        "teamScope": normalize_team_scope(cfg.team_scope),
        "includePlayoffs": bool(cfg.include_playoffs),
        "gematriaMode": resolved_mode,
        "conjunctionDeg": int(cfg.conjunction_deg),
        "includeNode": bool(cfg.include_node),
        "includeChiron": bool(cfg.include_chiron),
        "bodiesMode": cfg.bodies_mode,
        "totalGames": total_games,
        "settledGames": settled_games,
        "pendingGames": pending_games,
        "lastSettledDate": last_settled_date,
        "stampedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


STAMP_LOCK_KEYS: tuple[str, ...] = (
    "leagueCode",
    "startSeason",
    "endSeason",
    "teamScope",
    "includePlayoffs",
    "conjunctionDeg",
    "includeNode",
    "includeChiron",
    "bodiesMode",
)


def compare_execution_stamps(
    stamp_a: dict[str, Any] | None,
    stamp_b: dict[str, Any] | None,
    *,
    require_same_mode: bool = False,
) -> tuple[bool, list[str]]:
    """Compare two execution stamps across all locked mathematical parameters."""
    if not isinstance(stamp_a, dict) or not isinstance(stamp_b, dict):
        return False, ["مهر اجرایی یکی از مراحل یافت نشد (نیاز به اجرای کامل مرحله)."]
    diffs: list[str] = []
    keys = (*STAMP_LOCK_KEYS, "gematriaMode") if require_same_mode else STAMP_LOCK_KEYS
    for k in keys:
        va = stamp_a.get(k)
        vb = stamp_b.get(k)
        if va != vb:
            diffs.append(f"{k}: {va!r} ≠ {vb!r}")
    return len(diffs) == 0, diffs


# Ordered 21-tab NCAAB_ prefixed standard workbench
ORDERED_WORKBENCH_TAB_SPECS: tuple[dict[str, Any], ...] = (
    {
        "order": 1,
        "key": "astro_workbench",
        "tab": "NCAAB_ASTRO_WORKBENCH",
        "stage": "Workbench Overview",
        "scope": "INDEX",
        "description": "داشبورد وضعیت پایپ‌لاین NCAAB، فهرست ۲۱ تب استاندارد، گارد سقف ۸.۵M سلول و خلاصه ممیزی ۶/۶ هر ۵ مدل",
    },
    {
        "order": 2,
        "key": "ncaab_games_input",
        "tab": "NCAAB_Games_Input",
        "stage": "Step 0 Input",
        "scope": "ALL_SEASONS",
        "description": "ورودی ۱۰ ستونی مسابقات و نتایج ۵ فصل بسکتبال دانشگاهی NCAAB (Final + OT + PENDING + Neutral_Venue_Override)",
    },
    {
        "order": 3,
        "key": "step0",
        "tab": "NCAAB_Step0_Geomantic_Input",
        "stage": "Step 0",
        "scope": "INTERMEDIATE",
        "description": "ورزشگاه‌های ۳۶۵ تیم D1 و زمین‌های بی‌طرف، تبدیل UTC به وقت محلی، طلوع/غروب، ساعات سیاره‌ای و DEG1/DEG2/DEG3",
    },
    {
        "order": 4,
        "key": "step1_astro",
        "tab": "NCAAB_Astro_Input",
        "stage": "Step 1",
        "scope": "INTERMEDIATE",
        "description": "ماشین‌حساب رمل Geomantic (F/F2/F3)، ۲۲ آرکانا و ۳۶ دکان به ازای کلید یکتای Game_ID",
    },
    {
        "order": 5,
        "key": "step1_header",
        "tab": "NCAAB_Astro_Header_Input",
        "stage": "Step 1",
        "scope": "INTERMEDIATE",
        "description": "هدر مزاج و عناصر EL1/EL2، حاکمان دکان DEC_RULER و DEC_F_TRIO",
    },
    {
        "order": 6,
        "key": "step2",
        "tab": "NCAAB_Step2_Aspects",
        "stage": "Step 2",
        "scope": "INTERMEDIATE",
        "description": "طول دایره‌البروجی سیارات، طالع ASC، وسط‌السماء MC، Retro_Count، Velocity_Regime و ۲۴ زاویه نجومی",
    },
    {
        "order": 7,
        "key": "step3_result",
        "tab": "NCAAB_Step3_Result_Degree",
        "stage": "Step 3",
        "scope": "INTERMEDIATE",
        "description": "پردازش ۴ فازی درجات زوایا و جدول ۵۴ ستونی Result_Degree (+ GAME_ID/SEASON)",
    },
    {
        "order": 8,
        "key": "step3_node",
        "tab": "NCAAB_Node_Output",
        "stage": "Step 3",
        "scope": "INTERMEDIATE",
        "description": "اسکیمای استاندارد ۵۸ ستونی Node_Output (A:BF + GAME_ID/SEASON) با حفظ صفرهای ابتدایی کدهای دکان",
    },
    {
        "order": 9,
        "key": "step4_narrow",
        "tab": "NCAAB_Step4_Narrow_Search_Copy",
        "stage": "Step 4",
        "scope": "INTERMEDIATE",
        "description": "۱۹ ستون اول دکان/رمل (ELE-P، ELE-FINAL، ELE-PRIM و GEO-FIG متنی ۴رقمی در ستون S)",
    },
    {
        "order": 10,
        "key": "step_r4",
        "tab": "NCAAB_Master_75Col",
        "stage": "Step 3..4 Master",
        "scope": "INTERMEDIATE",
        "description": "شیت مادر ۷۵ ستونی رزونانس، کانال‌های B/C/D، هارمونی زوایا و همزادهای بدون نشت داده",
    },
    {
        "order": 11,
        "key": "ncaab_94col_tricode",
        "tab": "NCAAB_94COL_TRICODE",
        "stage": "Step 4 Final (94-Col)",
        "scope": "ALL_SEASONS",
        "description": "خروجی نهایی استاندارد ۹۴ ستونی A تا CP (حالت TRICODE مثل DUKE, UNC, KU, GONZ با GEO-FIG متنی)",
    },
    {
        "order": 12,
        "key": "ncaab_113col_tricode",
        "tab": "NCAAB_113COL_UPLOADER_TRICODE",
        "stage": "Step 4 Final (113-Col Uploader)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتای ورزشگاه، Is_Neutral_Site، ASC/MC و Game_ID · TRICODE)",
    },
    {
        "order": 13,
        "key": "ncaab_94col_fullname",
        "tab": "NCAAB_94COL_FULLNAME",
        "stage": "Step 4 Final (94-Col)",
        "scope": "ALL_SEASONS",
        "description": "خروجی نهایی استاندارد ۹۴ ستونی A تا CP (حالت FULL_NAME مثل Duke Blue Devils, UConn Huskies با GEO-FIG متنی)",
    },
    {
        "order": 14,
        "key": "ncaab_113col_fullname",
        "tab": "NCAAB_113COL_UPLOADER_FULLNAME",
        "stage": "Step 4 Final (113-Col Uploader)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتای ورزشگاه، Is_Neutral_Site، ASC/MC و Game_ID · FULL_NAME)",
    },
    {
        "order": 15,
        "key": "ncaab_94col_scenario_b",
        "tab": "NCAAB_94COL_SCENARIO_B",
        "stage": "Step 4 Final (94-Col Differential)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۹۴ ستونی A تا CP مدل تفاضلی دوگانه SCENARIO_B (هویت دو لایه تیم + سالن برگزاری · Home − Away)",
    },
    {
        "order": 16,
        "key": "ncaab_113col_scenario_b",
        "tab": "NCAAB_113COL_UPLOADER_SCENARIO_B",
        "stage": "Step 4 Final (113-Col Uploader)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY برای مدل تفاضلی دوگانه SCENARIO_B",
    },
    {
        "order": 17,
        "key": "ncaab_94col_scenario_c",
        "tab": "NCAAB_94COL_SCENARIO_C",
        "stage": "Step 4 Final (94-Col Differential)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۹۴ ستونی A تا CP مدل تفاضلی دوگانه SCENARIO_C (هویت دو لایه + سالن + قطب افق ASC/DSC · Home − Away)",
    },
    {
        "order": 18,
        "key": "ncaab_113col_scenario_c",
        "tab": "NCAAB_113COL_UPLOADER_SCENARIO_C",
        "stage": "Step 4 Final (113-Col Uploader)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY برای مدل تفاضلی دوگانه SCENARIO_C",
    },
    {
        "order": 19,
        "key": "ncaab_94col_player_j1",
        "tab": "NCAAB_94COL_PLAYER_J1",
        "stage": "Step 4 Final (94-Col Player 12+1)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۹۴ ستونی A تا CP مدل بازیکن‌محور ۱۲+۱ PLAYER_J1 (باکس‌اسکور ۵ فصل ESPN + حذف مصدومان زنده + هسته SCENARIO_C · Home − Away)",
    },
    {
        "order": 20,
        "key": "ncaab_113col_player_j1",
        "tab": "NCAAB_113COL_UPLOADER_PLAYER_J1",
        "stage": "Step 4 Final (113-Col Uploader)",
        "scope": "ALL_SEASONS",
        "description": "خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY برای مدل بازیکن‌محور ۱۲+۱ PLAYER_J1 (با Plain Text روی GEO-FIG و GAME_ID)",
    },
    {
        "order": 21,
        "key": "run_log",
        "tab": "NCAAB_Run_Log",
        "stage": "Audit & Sync Log",
        "scope": "LOG",
        "description": "لاگ استاندارد تاریخچه اجرا، گارد سقف سلول و همگام‌سازی پایپ‌لاین NCAAB",
    },
)

WORKBENCH_TAB_NAMES: dict[str, str] = {
    spec["key"]: spec["tab"] for spec in ORDERED_WORKBENCH_TAB_SPECS
}
WORKBENCH_TAB_NAMES["step4_master75"] = "NCAAB_Master_75Col"
WORKBENCH_TAB_NAMES["step4_log"] = "NCAAB_Run_Log"

INTERMEDIATE_SHEET_TARGETS: frozenset[str] = frozenset(
    {
        "step0",
        "step1_astro",
        "step1_header",
        "step2",
        "step3_result",
        "step3_node",
        "step4_narrow",
        "step_r4",
        "step4_master75",
    }
)

COMPACT_5_UPLOADER_TARGETS: tuple[str, ...] = (
    "ncaab_113col_tricode",
    "ncaab_113col_fullname",
    "ncaab_113col_scenario_b",
    "ncaab_113col_scenario_c",
    "ncaab_113col_player_j1",
)

FULL_HISTORY_SHEET_TARGETS: frozenset[str] = frozenset(
    {
        "ncaab_games_input",
        "ncaab_94col_tricode",
        "ncaab_113col_tricode",
        "ncaab_94col_fullname",
        "ncaab_113col_fullname",
        "ncaab_94col_scenario_b",
        "ncaab_113col_scenario_b",
        "ncaab_94col_scenario_c",
        "ncaab_113col_scenario_c",
        "ncaab_94col_player_j1",
        "ncaab_113col_player_j1",
    }
)


def extract_spreadsheet_id(raw: Any) -> str:
    """Extract clean Spreadsheet ID while rejecting placeholder markers (Red Rule #0)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s_up = s.upper()
    if s_up in _PLACEHOLDER_SHEET_MARKERS or s_up.startswith("PASTE_NEW_NCAAB"):
        return ""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", s)
    if m:
        cand = m.group(1).strip()
    else:
        cand = s.split("/")[0].split("?")[0].strip()
    if cand.upper() in _PLACEHOLDER_SHEET_MARKERS or cand.upper().startswith("PASTE_NEW_NCAAB"):
        return ""
    return cand


@dataclass
class SheetsSettings:
    """Two-mode Google Sheets Configuration (`workbench` single-sheet vs `separate` per-step IDs).

    RED RULE #0:
    - Persisted exclusively in `/app/data/sheets_config.json` on the isolated `ncaab-astro-data-pipeline` volume.
    - All spreadsheet IDs default strictly to `""` (empty) in source code/GitHub and `export_to_sheets` defaults
      to `False` (Parquet Safe Mode) so zero external/NBA sheets can ever be overwritten.
    - Pre-sync 8.5M-cell ceiling guard automatically switches to 5-tab `NCAAB_113COL_UPLOADER_*` / recent-season
      compact sync whenever projected workbook cells exceed `8,500,000`.
    """

    mode: str = "workbench"  # "workbench" | "separate"
    export_to_sheets: bool = False
    intermediate_sync_scope: str = "SELECTED_SEASON"  # "SELECTED_SEASON" | "ALL_SEASONS"
    intermediate_sync_season: str = DEFAULT_END_SEASON
    workbench_sheet_id: str = ""
    # Mode 2: Separate Spreadsheet IDs & Tab Names per stage (all IDs empty by default!)
    astro_workbench_id: str = ""
    astro_workbench_tab: str = "NCAAB_ASTRO_WORKBENCH"
    ncaab_games_input_id: str = ""
    ncaab_games_input_tab: str = "NCAAB_Games_Input"
    geomantic_input_id: str = ""
    geomantic_input_tab: str = "NCAAB_Step0_Geomantic_Input"
    step0_planetary_id: str = ""
    step0_planetary_tab: str = "NCAAB_Step0_Geomantic_Input"
    astro_input_id: str = ""
    astro_input_tab: str = "NCAAB_Astro_Input"
    astro_header_id: str = ""
    astro_header_tab: str = "NCAAB_Astro_Header_Input"
    aspects_id: str = ""
    aspects_tab: str = "NCAAB_Step2_Aspects"
    result_degree_id: str = ""
    result_degree_tab: str = "NCAAB_Step3_Result_Degree"
    node_output_tab: str = "NCAAB_Node_Output"
    decan_calc_id: str = ""
    narrow_copy_tab: str = "NCAAB_Step4_Narrow_Search_Copy"
    run_log_tab: str = "NCAAB_Run_Log"
    master_75col_id: str = ""
    master_75col_tab: str = "NCAAB_Master_75Col"
    step_r4_id: str = ""
    ncaab_94col_tricode_id: str = ""
    ncaab_94col_tricode_tab: str = "NCAAB_94COL_TRICODE"
    ncaab_113col_tricode_id: str = ""
    ncaab_113col_tricode_tab: str = "NCAAB_113COL_UPLOADER_TRICODE"
    ncaab_94col_fullname_id: str = ""
    ncaab_94col_fullname_tab: str = "NCAAB_94COL_FULLNAME"
    ncaab_113col_fullname_id: str = ""
    ncaab_113col_fullname_tab: str = "NCAAB_113COL_UPLOADER_FULLNAME"
    ncaab_94col_scenario_b_id: str = ""
    ncaab_94col_scenario_b_tab: str = "NCAAB_94COL_SCENARIO_B"
    ncaab_113col_scenario_b_id: str = ""
    ncaab_113col_scenario_b_tab: str = "NCAAB_113COL_UPLOADER_SCENARIO_B"
    ncaab_94col_scenario_c_id: str = ""
    ncaab_94col_scenario_c_tab: str = "NCAAB_94COL_SCENARIO_C"
    ncaab_113col_scenario_c_id: str = ""
    ncaab_113col_scenario_c_tab: str = "NCAAB_113COL_UPLOADER_SCENARIO_C"
    ncaab_94col_player_j1_id: str = ""
    ncaab_94col_player_j1_tab: str = "NCAAB_94COL_PLAYER_J1"
    ncaab_113col_player_j1_id: str = ""
    ncaab_113col_player_j1_tab: str = "NCAAB_113COL_UPLOADER_PLAYER_J1"
    tab_gids: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["exportToSheets"] = bool(self.export_to_sheets)
        d["intermediateSyncScope"] = self.intermediate_sync_scope
        d["intermediateSyncSeason"] = self.intermediate_sync_season
        return d

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None, base: "SheetsSettings | None" = None) -> "SheetsSettings":
        b = base or cls()
        if not isinstance(raw, dict):
            return b
        merged = dict(asdict(b))

        if "exportToSheets" in raw and raw["exportToSheets"] is not None:
            merged["export_to_sheets"] = bool(raw["exportToSheets"])
        if "export_to_sheets" in raw and raw["export_to_sheets"] is not None:
            merged["export_to_sheets"] = bool(raw["export_to_sheets"])

        scope_raw = raw.get("intermediateSyncScope", raw.get("intermediate_sync_scope"))
        if scope_raw is not None:
            sc_up = str(scope_raw).strip().upper()
            merged["intermediate_sync_scope"] = "ALL_SEASONS" if sc_up == "ALL_SEASONS" else "SELECTED_SEASON"

        season_raw = raw.get("intermediateSyncSeason", raw.get("intermediate_sync_season"))
        if season_raw is not None:
            merged["intermediate_sync_season"] = normalize_ncaab_season(season_raw, b.intermediate_sync_season)

        if "workbenchSheetId" in raw and raw["workbenchSheetId"] is not None:
            merged["workbench_sheet_id"] = extract_spreadsheet_id(raw["workbenchSheetId"])
        if "primarySheetId" in raw and raw["primarySheetId"] is not None and "workbench_sheet_id" not in raw:
            merged["workbench_sheet_id"] = extract_spreadsheet_id(raw["primarySheetId"])

        skip_keys = {
            "exportToSheets",
            "export_to_sheets",
            "intermediateSyncScope",
            "intermediate_sync_scope",
            "intermediateSyncSeason",
            "intermediate_sync_season",
            "workbenchSheetId",
            "primarySheetId",
        }
        for k, v in raw.items():
            if k in skip_keys or k not in merged or v is None:
                continue
            if k == "mode":
                m_val = str(v).strip().lower()
                merged["mode"] = "separate" if m_val == "separate" else "workbench"
            elif k == "tab_gids":
                if isinstance(v, dict):
                    clean_gids: dict[str, int] = dict(merged.get("tab_gids") or {})
                    for gk, gv in v.items():
                        try:
                            clean_gids[str(gk)] = int(gv)
                        except (TypeError, ValueError):
                            continue
                    merged["tab_gids"] = clean_gids
            elif k.endswith("_id"):
                merged[k] = extract_spreadsheet_id(v)
            else:
                s_val = str(v).strip()
                if s_val:
                    merged[k] = s_val

        if raw.get("geomantic_input_id") is not None and raw.get("step0_planetary_id") is None:
            merged["step0_planetary_id"] = merged["geomantic_input_id"]
        elif raw.get("step0_planetary_id") is not None and raw.get("geomantic_input_id") is None:
            merged["geomantic_input_id"] = merged["step0_planetary_id"]

        if raw.get("master_75col_id") is not None and raw.get("step_r4_id") is None:
            merged["step_r4_id"] = merged["master_75col_id"]
        elif raw.get("step_r4_id") is not None and raw.get("master_75col_id") is None:
            merged["master_75col_id"] = merged["step_r4_id"]

        # If no valid sheet ID is configured, enforce Parquet Safe Mode (`export_to_sheets=False`)
        has_any_id = bool(merged.get("workbench_sheet_id")) or any(
            bool(merged.get(k)) for k in merged if k.endswith("_id")
        )
        if not has_any_id:
            merged["export_to_sheets"] = False

        return cls(**merged)


def default_sheets_settings_from_env() -> SheetsSettings:
    """Build initial SheetsSettings on a fresh volume.

    RED RULE #0:
    - Reads EXCLUSIVELY `NCAAB_SPREADSHEET_ID` (NEVER `SPREADSHEET_ID` or any NBA env var!).
    - Rejects `PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE` -> `""`.
    - Always boots in `Parquet Safe Mode` (`export_to_sheets=False`) when no dedicated NCAAB sheet ID is set.
    """
    env_sid = extract_spreadsheet_id(os.environ.get("NCAAB_SPREADSHEET_ID", "").strip())
    return SheetsSettings(workbench_sheet_id=env_sid, export_to_sheets=False)


def load_service_account_info() -> dict[str, Any] | None:
    """Parse GOOGLE_SERVICE_ACCOUNT_JSON from raw JSON or Base64 JSON string without ever logging secrets."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        return None
    try:
        if raw.startswith("{"):
            info = json.loads(raw)
        else:
            padded = raw + ("=" * ((4 - len(raw) % 4) % 4))
            decoded = base64.b64decode(padded).decode("utf-8")
            info = json.loads(decoded)
        if isinstance(info, dict) and info.get("client_email") and info.get("private_key"):
            return info
    except Exception:
        return None
    return None


def has_service_account() -> bool:
    return load_service_account_info() is not None


def get_service_account_email() -> str | None:
    info = load_service_account_info()
    if not info:
        return None
    em = str(info.get("client_email") or "").strip()
    return em or None


def sheet_url(
    spreadsheet_id: str,
    tab: str | None = None,
    gid: int | str | None = None,
) -> str:
    clean_id = extract_spreadsheet_id(spreadsheet_id)
    if not clean_id:
        return ""
    if gid is not None and str(gid).strip() != "":
        return f"https://docs.google.com/spreadsheets/d/{clean_id}/edit#gid={gid}"
    return f"https://docs.google.com/spreadsheets/d/{clean_id}/edit"
