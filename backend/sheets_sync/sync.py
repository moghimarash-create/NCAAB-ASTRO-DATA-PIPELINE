"""Two-Mode Google Sheets Batch Reader/Writer, `NCAAB_` 21-Tab Initializer & 8.5M-Cell Ceiling Guard.

Guarantees:
1. Red Rule #0 Isolation:
   - Default `primarySheetId` / `workbench_sheet_id` in code/GitHub is strictly `""` (empty) and `export_to_sheets=False`.
   - Runtime Google Sheets config persists exclusively in `/app/data/sheets_config.json` on the isolated volume.
   - Uses `GOOGLE_SERVICE_ACCOUNT_JSON` without ever printing, logging, or exposing private keys.
2. `NCAAB_` Prefixed 21-Tab Standard Workbench (`NCAAB_ASTRO_WORKBENCH` .. `NCAAB_Run_Log`).
3. Mandatory Plain Text Lock on `GEO-FIG`, `DEC_GEO_FIG`, `RULER_GEO_FIG`, and `Game_ID`/`GAME_ID` columns.
4. Automatic Pre-Sync 8.5M-Cell Ceiling Guard (`plan_safe_sheets_sync`):
   - Computes total projected cells across all 21 tabs BEFORE writing to Google Sheets.
   - Whenever projected cells exceed `GOOGLE_SHEETS_SAFE_CELL_CEILING` (`8,500,000` cells — e.g. in `FULL_D1_ALL`
     or 5-season `KALSHI_D1_MAJOR`), automatically activates **"Compact Sync: 5 Uploader 113-Col Tabs / Recent Seasons"**
     (`NCAAB_ASTRO_WORKBENCH`, `NCAAB_Games_Input`, the 5 `NCAAB_113COL_UPLOADER_*` tabs, and `NCAAB_Run_Log`,
     trimmed to recent seasons if needed so total workbook cells stay strictly `<= 8,500,000` and Google Sheets'
     10,000,000-cell limit is NEVER hit!).
"""
from __future__ import annotations

import csv
import io
import random
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

import gspread
from google.oauth2.service_account import Credentials

from backend.config import (
    COMPACT_5_UPLOADER_TARGETS,
    GOOGLE_SHEETS_HARD_CELL_LIMIT,
    GOOGLE_SHEETS_SAFE_CELL_CEILING,
    INTERMEDIATE_SHEET_TARGETS,
    ORDERED_WORKBENCH_TAB_SPECS,
    WORKBENCH_TAB_NAMES,
    SheetsSettings,
    Step0Config,
    extract_spreadsheet_id,
    get_service_account_email,
    has_service_account,
    load_service_account_info,
    sheet_url,
)
from backend.pipeline.ncaab_archive_feed import NCAAB_GAMES_INPUT_HEADERS, _infer_season_from_game_id_or_date
from backend.pipeline.step0_planetary_hours import STEP0_NCAAB_HEADERS
from backend.pipeline.step1_geomantic import ASTRO_HEADER_HEADERS, ASTRO_INPUT_HEADERS
from backend.pipeline.step2_aspects import STEP2_ASPECTS_HEADERS
from backend.pipeline.step3_result_degree import NODE_HEADERS_NBA
from backend.pipeline.step4_decan_builder import NARROW_COPY_HEADERS, NCAAB_EXTRA_19_META_HEADERS
from backend.resonance.steps_r0_r4 import MASTER_COLUMN_KEYS

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

TRANSIENT_MARKERS = (
    "[429]",
    "429",
    "[500]",
    "[502]",
    "[503]",
    "[504]",
    "quota",
    "rate limit",
    "rate_limit",
    "resource_exhausted",
    "timed out",
)

WORKBENCH_INDEX_HEADERS: list[str] = [
    "TAB_ORDER",
    "TARGET_KEY",
    "TAB_NAME",
    "PIPELINE_STAGE",
    "SYNC_SCOPE",
    "COLUMNS_COUNT",
    "DATA_ROWS",
    "LAST_SYNC_UTC",
    "DESCRIPTION",
]

RUN_LOG_HEADERS: list[str] = [
    "RUN_AT_UTC",
    "STEP",
    "MARKET_CODE",
    "GEMATRIA_BCD",
    "SOURCE_ROWS",
    "SHEET1_ROWS",
    "NARROW_19_ROWS",
    "DURATION_SEC",
]

RESULT_DEGREE_56_HEADERS: list[str] = [
    *(f"COL_{idx + 1}" for idx in range(54)),
    "GAME_ID",
    "SEASON",
]

FINAL_94_HEADERS: list[str] = [*NARROW_COPY_HEADERS, *MASTER_COLUMN_KEYS]
FINAL_113_UPLOADER_HEADERS: list[str] = [*FINAL_94_HEADERS, *NCAAB_EXTRA_19_META_HEADERS]

CANONICAL_TAB_HEADERS: dict[str, list[str]] = {
    "astro_workbench": WORKBENCH_INDEX_HEADERS,
    "ncaab_games_input": NCAAB_GAMES_INPUT_HEADERS,
    "step0": STEP0_NCAAB_HEADERS,
    "step1_astro": ASTRO_INPUT_HEADERS,
    "step1_header": ASTRO_HEADER_HEADERS,
    "step2": STEP2_ASPECTS_HEADERS,
    "step3_result": RESULT_DEGREE_56_HEADERS,
    "step3_node": list(NODE_HEADERS_NBA),
    "step4_narrow": [*NARROW_COPY_HEADERS, "GAME_ID", "SEASON"],
    "step_r4": [*MASTER_COLUMN_KEYS, "GAME_ID", "SEASON"],
    "step4_master75": [*MASTER_COLUMN_KEYS, "GAME_ID", "SEASON"],
    "ncaab_94col_tricode": FINAL_94_HEADERS,
    "ncaab_113col_tricode": FINAL_113_UPLOADER_HEADERS,
    "ncaab_94col_fullname": FINAL_94_HEADERS,
    "ncaab_113col_fullname": FINAL_113_UPLOADER_HEADERS,
    "ncaab_94col_scenario_b": FINAL_94_HEADERS,
    "ncaab_113col_scenario_b": FINAL_113_UPLOADER_HEADERS,
    "ncaab_94col_scenario_c": FINAL_94_HEADERS,
    "ncaab_113col_scenario_c": FINAL_113_UPLOADER_HEADERS,
    "ncaab_94col_player_j1": FINAL_94_HEADERS,
    "ncaab_113col_player_j1": FINAL_113_UPLOADER_HEADERS,
    "run_log": RUN_LOG_HEADERS,
    "step4_log": RUN_LOG_HEADERS,
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _log(log_fn: Callable[[str], None] | None, msg: str) -> None:
    if log_fn:
        log_fn(msg)


def _infer_row_season(row: Sequence[Any], headers_up: Sequence[str], target_key: str) -> str:
    """Infer `YYYY-YY` season from `SEASON` column or `Date`/`Game_Date_ET` column for recent-season compact sync."""
    if "SEASON" in headers_up:
        idx = headers_up.index("SEASON")
        if idx < len(row) and str(row[idx] or "").strip():
            return str(row[idx]).strip()
    from datetime import date as dt_date

    # In 94-col / 113-col tables, index 20 is `Date` (`YYYY-MM-DD`)
    date_candidates: list[str] = []
    if len(row) > 20 and len(str(row[20] or "")) >= 10:
        date_candidates.append(str(row[20])[:10])
    if len(row) > 2 and len(str(row[2] or "")) >= 10:
        date_candidates.append(str(row[2])[:10])
    if len(row) > 1 and len(str(row[1] or "")) >= 10:
        date_candidates.append(str(row[1])[:10])
    for dc in date_candidates:
        try:
            d_obj = dt_date.fromisoformat(dc)
            return _infer_season_from_game_id_or_date("", d_obj)
        except ValueError:
            continue
    return ""


def filter_rows_to_recent_seasons(
    target_key: str,
    rows: list[list[Any]],
    allowed_seasons: set[str],
) -> list[list[Any]]:
    """Filter a matrix (`rows[0]` header + `rows[1:]` data) to rows belonging to `allowed_seasons`."""
    if len(rows) < 2 or not allowed_seasons:
        return rows
    hdr_up = [str(c or "").strip().upper() for c in rows[0]]
    filtered = [r for r in rows[1:] if _infer_row_season(r, hdr_up, target_key) in allowed_seasons]
    return [rows[0], *filtered] if filtered else rows[:1]


def plan_safe_sheets_sync(
    tab_matrices: Mapping[str, list[list[Any]]],
    *,
    seasons_ordered: Sequence[str],
    team_scope: str = "KALSHI_D1_MAJOR",
    safe_ceiling: int = GOOGLE_SHEETS_SAFE_CELL_CEILING,
) -> dict[str, Any]:
    """Compute projected Google Sheets workbook cells & enforce the 8.5M-cell Safe Ceiling Guard.

    - Calculates `projected_full_cells` across all provided tabs (plus placeholder overhead for index/run_log).
    - If `projected_full_cells <= safe_ceiling`, keeps all 21 tabs untouched (`compactSyncApplied = False`).
    - If `projected_full_cells > safe_ceiling` (e.g. `FULL_D1_ALL` ~30,000 games or 5-season `KALSHI_D1_MAJOR` 21-tab),
      automatically switches to **Compact Sync Mode**:
        * Active tabs reduced to `NCAAB_Games_Input` + the **5 `NCAAB_113COL_UPLOADER_*` tabs** (+ `NCAAB_ASTRO_WORKBENCH` & `NCAAB_Run_Log`).
        * If those 6 data tabs across all seasons still exceed `safe_ceiling`, progressively trims oldest seasons
          until total cells `<= safe_ceiling` (always keeping at least the most recent season).
    """
    overhead_cells = (30 * 9) + (60 * 8) + (15 * 60 * 113)  # index + run_log + empty initialized tab headers

    def _matrix_cells(mat: list[list[Any]]) -> int:
        if not mat:
            return 0
        cols = max((len(r) for r in mat[:2]), default=0)
        return max(2, len(mat)) * max(1, cols)

    projected_full_cells = overhead_cells + sum(_matrix_cells(m) for m in tab_matrices.values())
    seasons_list = list(seasons_ordered) if seasons_ordered else ["2026-27"]

    if projected_full_cells <= safe_ceiling:
        return {
            "compactSyncApplied": False,
            "compactSyncReason": "",
            "teamScope": team_scope,
            "projectedFull21TabCells": projected_full_cells,
            "finalPlannedCells": projected_full_cells,
            "safeCeilingCells": safe_ceiling,
            "hardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
            "recentSeasonsKept": seasons_list,
            "plannedMatrices": dict(tab_matrices),
            "skippedTabs": [],
        }

    # Activate Compact Sync: keep `ncaab_games_input` + 5 `ncaab_113col_*` uploader tabs
    compact_keys = ["ncaab_games_input", *COMPACT_5_UPLOADER_TARGETS]
    kept_Base = {k: tab_matrices[k] for k in compact_keys if k in tab_matrices}
    skipped_tabs = [k for k in tab_matrices.keys() if k not in kept_Base]

    # Try keeping all seasons in the 5 uploader tabs first; if still > safe_ceiling, trim oldest seasons progressively
    chosen_seasons = list(seasons_list)
    chosen_matrices = dict(kept_Base)
    planned_cells = overhead_cells + sum(_matrix_cells(m) for m in chosen_matrices.values())

    if planned_cells > safe_ceiling and len(seasons_list) > 1:
        for start_idx in range(1, len(seasons_list)):
            sub_seasons = seasons_list[start_idx:]
            sub_set = set(sub_seasons)
            cand_mats = {
                k: filter_rows_to_recent_seasons(k, mat, sub_set)
                for k, mat in kept_Base.items()
            }
            cand_cells = overhead_cells + sum(_matrix_cells(m) for m in cand_mats.values())
            chosen_seasons = sub_seasons
            chosen_matrices = cand_mats
            planned_cells = cand_cells
            if cand_cells <= safe_ceiling:
                break

    # Extreme safety fallback if even 1 single season > safe_ceiling: cap rows per tab to recent rows
    if planned_cells > safe_ceiling and chosen_matrices:
        per_tab_cols = sum(max((len(r) for r in m[:2]), default=113) for m in chosen_matrices.values())
        max_rows_per_tab = max(100, (safe_ceiling - overhead_cells) // max(1, per_tab_cols))
        capped_mats: dict[str, list[list[Any]]] = {}
        for k, mat in chosen_matrices.items():
            if len(mat) > max_rows_per_tab:
                capped_mats[k] = [mat[0], *mat[-(max_rows_per_tab - 1) :]]
            else:
                capped_mats[k] = mat
        chosen_matrices = capped_mats
        planned_cells = overhead_cells + sum(_matrix_cells(m) for m in chosen_matrices.values())

    reason_fa = (
        f"گارد سقف Google Sheets فعال شد: حجم کل ۲۱ تب ({projected_full_cells:,} سلول) از سقف امن "
        f"{safe_ceiling:,} سلول فراتر بود؛ حالت «سینک فشرده ۵ تب آپلودر ۱۱۳ ستونی / فصل‌های اخیر "
        f"({'..'.join([chosen_seasons[0], chosen_seasons[-1]]) if len(chosen_seasons) > 1 else chosen_seasons[0]})» "
        f"با حجم امن {planned_cells:,} سلول اعمال شد (کل ۵ فصل کامل در Parquet داخلی و اندپوینت /api/export/parquet آماده است)."
    )
    return {
        "compactSyncApplied": True,
        "compactSyncReason": reason_fa,
        "teamScope": team_scope,
        "projectedFull21TabCells": projected_full_cells,
        "finalPlannedCells": planned_cells,
        "safeCeilingCells": safe_ceiling,
        "hardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
        "recentSeasonsKept": chosen_seasons,
        "plannedMatrices": chosen_matrices,
        "skippedTabs": skipped_tabs,
    }


class SheetsOperationError(RuntimeError):
    """Wraps Google Sheets / HTTP exceptions with clear Persian actionable diagnostics."""

    def __init__(
        self,
        original: BaseException,
        *,
        context: str = "",
        sheet_id: str = "",
        tab: str = "",
    ) -> None:
        self.original = original
        self.context = context
        self.sheet_id = sheet_id
        self.tab = tab
        super().__init__(_build_error_description(original, context=context, sheet_id=sheet_id, tab=tab))


def _build_error_description(
    e: BaseException,
    *,
    context: str = "",
    sheet_id: str = "",
    tab: str = "",
) -> str:
    if isinstance(e, SheetsOperationError):
        return str(e)

    raw_text = str(e).strip()
    base = f"{type(e).__name__}: {raw_text if raw_text else repr(e)}"
    sa_email = get_service_account_email() or "GOOGLE_SERVICE_ACCOUNT_JSON تنظیم نشده"
    target_desc = (
        f" «{context}» ({sheet_id})"
        if (context and sheet_id)
        else (f" ({sheet_id})" if sheet_id else f" «{context}»" if context else "")
    )

    low = raw_text.lower()
    if isinstance(e, PermissionError) or (
        isinstance(e, gspread.exceptions.APIError)
        and ("403" in low or "permission" in low or "caller does not have permission" in low)
    ):
        return (
            f"{base} — عدم دسترسی سرویس‌اکانت ({sa_email}) به شیت{target_desc}. "
            f"لطفاً شیت اختصاصی NCAAB را در Google Sheets با دسترسی Editor با ایمیل {sa_email} به اشتراک (Share) بگذارید."
        )

    if isinstance(e, gspread.exceptions.SpreadsheetNotFound) or (
        isinstance(e, gspread.exceptions.APIError) and ("404" in low or "not found" in low)
    ):
        return (
            f"{base} — شیت{target_desc} یافت نشد یا با سرویس‌اکانت ({sa_email}) Share نشده است. "
            f"آیدی شیت اختصاصی NCAAB را در «تنظیم شیت‌ها» بررسی کرده و با دسترسی Editor با {sa_email} به اشتراک بگذارید."
        )

    if isinstance(e, gspread.exceptions.WorksheetNotFound):
        missing_tab = tab or raw_text or "?"
        return f"{base} — تب «{missing_tab}» در شیت{target_desc} پیدا نشد."

    return base


def format_pipeline_error(
    e: BaseException,
    *,
    context: str = "",
    sheet_id: str = "",
    tab: str = "",
) -> str:
    return _build_error_description(e, context=context, sheet_id=sheet_id, tab=tab)


def get_gspread_client() -> gspread.Client:
    info = load_service_account_info()
    if not info:
        raise RuntimeError(
            "متغیر محیطی GOOGLE_SERVICE_ACCOUNT_JSON روی سرور تنظیم نشده یا معتبر نیست. "
            "برنامه در حالت امن کش داخلی DuckDB/Parquet کار می‌کند؛ برای سینک با Google Sheets این متغیر را در Railway تنظیم کنید."
        )
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)


def sheets_retry(
    fn: Callable[..., Any],
    *args: Any,
    max_attempts: int = 8,
    base_sleep: float = 2.0,
    log_fn: Callable[[str], None] | None = None,
    **kwargs: Any,
) -> Any:
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            s = str(exc).lower()
            if not any(m in s for m in TRANSIENT_MARKERS) or attempt == max_attempts:
                raise
            jitter = random.uniform(0.15, 0.75)
            wait_s = min(60.0, base_sleep * (2 ** (attempt - 1)) + jitter)
            _log(log_fn, f"  [Sheets Backoff {attempt}/{max_attempts}] انتظار {wait_s:.1f}s پس از محدودیت نرخ Google API...")
            time.sleep(wait_s)
    if last_exc:
        raise last_exc
    return None


def col_letter(n: int) -> str:
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _pad_row(row: list[Any], width: int) -> list[Any]:
    vals = ["" if c is None else c for c in row[:width]]
    if len(vals) < width:
        vals.extend([""] * (width - len(vals)))
    return vals


def resolve_primary_spreadsheet_url(sheets_cfg: SheetsSettings) -> tuple[str, str]:
    if sheets_cfg.mode == "workbench":
        sid = extract_spreadsheet_id(sheets_cfg.workbench_sheet_id)
        return sid, sheet_url(sid)

    for candidate in (
        sheets_cfg.astro_workbench_id,
        sheets_cfg.ncaab_94col_tricode_id,
        sheets_cfg.ncaab_113col_tricode_id,
        sheets_cfg.ncaab_94col_fullname_id,
        sheets_cfg.ncaab_113col_fullname_id,
        sheets_cfg.ncaab_94col_scenario_b_id,
        sheets_cfg.ncaab_113col_scenario_b_id,
        sheets_cfg.ncaab_94col_scenario_c_id,
        sheets_cfg.ncaab_113col_scenario_c_id,
        sheets_cfg.ncaab_94col_player_j1_id,
        sheets_cfg.ncaab_113col_player_j1_id,
        sheets_cfg.ncaab_games_input_id,
        sheets_cfg.geomantic_input_id,
        sheets_cfg.step0_planetary_id,
        sheets_cfg.astro_input_id,
        sheets_cfg.aspects_id,
        sheets_cfg.result_degree_id,
        sheets_cfg.master_75col_id,
        sheets_cfg.step_r4_id,
        sheets_cfg.decan_calc_id,
    ):
        sid = extract_spreadsheet_id(candidate)
        if sid:
            return sid, sheet_url(sid)
    return "", ""


def _separate_mode_mapping(sheets_cfg: SheetsSettings) -> dict[str, tuple[str, str]]:
    step0_id = sheets_cfg.geomantic_input_id or sheets_cfg.step0_planetary_id
    step0_tab = sheets_cfg.geomantic_input_tab or sheets_cfg.step0_planetary_tab or "NCAAB_Step0_Geomantic_Input"
    m75_id = sheets_cfg.master_75col_id or sheets_cfg.step_r4_id or sheets_cfg.decan_calc_id
    m75_tab = sheets_cfg.master_75col_tab or "NCAAB_Master_75Col"
    return {
        "astro_workbench": (
            sheets_cfg.astro_workbench_id or sheets_cfg.ncaab_94col_tricode_id or sheets_cfg.ncaab_games_input_id,
            sheets_cfg.astro_workbench_tab or "NCAAB_ASTRO_WORKBENCH",
        ),
        "ncaab_games_input": (sheets_cfg.ncaab_games_input_id, sheets_cfg.ncaab_games_input_tab or "NCAAB_Games_Input"),
        "step0": (step0_id, step0_tab),
        "step1_astro": (sheets_cfg.astro_input_id, sheets_cfg.astro_input_tab or "NCAAB_Astro_Input"),
        "step1_header": (sheets_cfg.astro_header_id, sheets_cfg.astro_header_tab or "NCAAB_Astro_Header_Input"),
        "step2": (sheets_cfg.aspects_id, sheets_cfg.aspects_tab or "NCAAB_Step2_Aspects"),
        "step3_result": (sheets_cfg.result_degree_id, sheets_cfg.result_degree_tab or "NCAAB_Step3_Result_Degree"),
        "step3_node": (sheets_cfg.result_degree_id, sheets_cfg.node_output_tab or "NCAAB_Node_Output"),
        "step4_narrow": (sheets_cfg.decan_calc_id, sheets_cfg.narrow_copy_tab or "NCAAB_Step4_Narrow_Search_Copy"),
        "step_r4": (m75_id, m75_tab),
        "step4_master75": (m75_id, m75_tab),
        "ncaab_94col_tricode": (sheets_cfg.ncaab_94col_tricode_id, sheets_cfg.ncaab_94col_tricode_tab or "NCAAB_94COL_TRICODE"),
        "ncaab_113col_tricode": (
            sheets_cfg.ncaab_113col_tricode_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_113col_tricode_tab or "NCAAB_113COL_UPLOADER_TRICODE",
        ),
        "ncaab_94col_fullname": (sheets_cfg.ncaab_94col_fullname_id, sheets_cfg.ncaab_94col_fullname_tab or "NCAAB_94COL_FULLNAME"),
        "ncaab_113col_fullname": (
            sheets_cfg.ncaab_113col_fullname_id or sheets_cfg.ncaab_94col_fullname_id,
            sheets_cfg.ncaab_113col_fullname_tab or "NCAAB_113COL_UPLOADER_FULLNAME",
        ),
        "ncaab_94col_scenario_b": (
            sheets_cfg.ncaab_94col_scenario_b_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_94col_scenario_b_tab or "NCAAB_94COL_SCENARIO_B",
        ),
        "ncaab_113col_scenario_b": (
            sheets_cfg.ncaab_113col_scenario_b_id or sheets_cfg.ncaab_94col_scenario_b_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_113col_scenario_b_tab or "NCAAB_113COL_UPLOADER_SCENARIO_B",
        ),
        "ncaab_94col_scenario_c": (
            sheets_cfg.ncaab_94col_scenario_c_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_94col_scenario_c_tab or "NCAAB_94COL_SCENARIO_C",
        ),
        "ncaab_113col_scenario_c": (
            sheets_cfg.ncaab_113col_scenario_c_id or sheets_cfg.ncaab_94col_scenario_c_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_113col_scenario_c_tab or "NCAAB_113COL_UPLOADER_SCENARIO_C",
        ),
        "ncaab_94col_player_j1": (
            sheets_cfg.ncaab_94col_player_j1_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_94col_player_j1_tab or "NCAAB_94COL_PLAYER_J1",
        ),
        "ncaab_113col_player_j1": (
            sheets_cfg.ncaab_113col_player_j1_id or sheets_cfg.ncaab_94col_player_j1_id or sheets_cfg.ncaab_94col_tricode_id,
            sheets_cfg.ncaab_113col_player_j1_tab or "NCAAB_113COL_UPLOADER_PLAYER_J1",
        ),
        "run_log": (
            sheets_cfg.decan_calc_id or sheets_cfg.ncaab_94col_tricode_id or sheets_cfg.astro_workbench_id,
            sheets_cfg.run_log_tab or "NCAAB_Run_Log",
        ),
        "step4_log": (
            sheets_cfg.decan_calc_id or sheets_cfg.ncaab_94col_tricode_id or sheets_cfg.astro_workbench_id,
            sheets_cfg.run_log_tab or "NCAAB_Run_Log",
        ),
    }


def resolve_step_sheet_target_with_gid(
    sheets_cfg: SheetsSettings,
    target_key: str,
) -> tuple[str, str, int | None, str]:
    canon_key = "ncaab_games_input" if target_key == "nba_games_input" else target_key
    if sheets_cfg.mode == "workbench":
        sid = extract_spreadsheet_id(sheets_cfg.workbench_sheet_id)
        tab = WORKBENCH_TAB_NAMES[canon_key]
    else:
        mapping = _separate_mode_mapping(sheets_cfg)
        raw_id, tab = mapping[canon_key]
        sid = extract_spreadsheet_id(raw_id)

    gid: int | None = None
    if sid and isinstance(sheets_cfg.tab_gids, dict):
        raw_gid = sheets_cfg.tab_gids.get(f"{sid}:{tab}")
        if raw_gid is not None:
            try:
                gid = int(raw_gid)
            except (TypeError, ValueError):
                gid = None
    return sid, tab, gid, sheet_url(sid, tab=tab, gid=gid)


def resolve_step_sheet_target(
    sheets_cfg: SheetsSettings,
    target_key: str,
) -> tuple[str, str, str]:
    sid, tab, _gid, url = resolve_step_sheet_target_with_gid(sheets_cfg, target_key)
    return sid, tab, url


def filter_intermediate_rows_by_season(
    target_key: str,
    rows: list[list[Any]],
    sheets_cfg: SheetsSettings,
) -> list[list[Any]]:
    if not rows or target_key not in INTERMEDIATE_SHEET_TARGETS:
        return rows
    if str(sheets_cfg.intermediate_sync_scope or "").strip().upper() == "ALL_SEASONS":
        return rows

    wanted_season = str(sheets_cfg.intermediate_sync_season or "").strip()
    if not wanted_season:
        return rows

    if target_key == "step2":
        has_hdr = bool(rows[0]) and str(rows[0][0] or "").strip().lower() == "planet"
        body_src = rows[1:] if has_hdr else rows
        filtered_s2 = [
            r for r in body_src if len(r) > 11 and str(r[11] or "").strip() == wanted_season
        ]
        if not filtered_s2:
            return rows if has_hdr else [list(STEP2_ASPECTS_HEADERS), *rows]
        return [rows[0], *filtered_s2] if has_hdr else [list(STEP2_ASPECTS_HEADERS), *filtered_s2]

    hdr = [str(c or "").strip().upper() for c in rows[0]]
    if "SEASON" not in hdr:
        return rows
    s_idx = hdr.index("SEASON")
    filtered_body = [
        r for r in rows[1:] if len(r) > s_idx and str(r[s_idx] or "").strip() == wanted_season
    ]
    return [rows[0], *filtered_body] if filtered_body else rows


def identify_plain_text_columns_from_headers(headers: list[Any], *, target_key: str = "") -> tuple[list[int], set[int], set[int]]:
    if not headers and target_key == "step2":
        return [10], set(), {10}

    all_cols: list[int] = []
    geo_cols: set[int] = set()
    gid_cols: set[int] = set()
    for idx, raw_h in enumerate(headers):
        h_up = str(raw_h or "").strip().upper()
        if "GEO-FIG" in h_up or "GEO_FIG" in h_up:
            all_cols.append(idx)
            geo_cols.add(idx)
        elif h_up in ("GAME_ID", "GAMEID"):
            all_cols.append(idx)
            gid_cols.add(idx)
    if target_key == "step2" and 10 not in gid_cols:
        all_cols.append(10)
        gid_cols.add(10)
    return sorted(set(all_cols)), geo_cols, gid_cols


def _sync_local_ws_dimensions(ws: Any, *, new_rows: int | None = None, new_cols: int | None = None) -> None:
    props = getattr(ws, "_properties", None)
    if isinstance(props, dict):
        gp = props.setdefault("gridProperties", {})
        if new_rows is not None:
            gp["rowCount"] = int(new_rows)
        if new_cols is not None:
            gp["columnCount"] = int(new_cols)
    else:
        if new_rows is not None and hasattr(ws, "row_count"):
            try:
                setattr(ws, "row_count", int(new_rows))
            except Exception:
                pass
        if new_cols is not None and hasattr(ws, "col_count"):
            try:
                setattr(ws, "col_count", int(new_cols))
            except Exception:
                pass


def ensure_grid_dimensions(
    ss: gspread.Spreadsheet,
    ws: gspread.Worksheet,
    rows: int,
    cols: int,
    *,
    log_fn: Callable[[str], None] | None = None,
) -> None:
    requests: list[dict[str, Any]] = []
    target_rows = max(int(ws.row_count), int(rows))
    target_cols = max(int(ws.col_count), int(cols))
    if rows > ws.row_count:
        requests.append({"appendDimension": {"sheetId": ws.id, "dimension": "ROWS", "length": rows - ws.row_count}})
    if cols > ws.col_count:
        requests.append({"appendDimension": {"sheetId": ws.id, "dimension": "COLUMNS", "length": cols - ws.col_count}})
    if requests:
        sheets_retry(ss.batch_update, {"requests": requests}, log_fn=log_fn)
        _sync_local_ws_dimensions(ws, new_rows=target_rows, new_cols=target_cols)


def ensure_worksheet_safe(
    ss: gspread.Spreadsheet,
    title: str,
    rows: int,
    cols: int,
    *,
    sheet_id: str = "",
    log_fn: Callable[[str], None] | None = None,
) -> gspread.Worksheet:
    try:
        ws = sheets_retry(ss.worksheet, title, log_fn=log_fn)
        ensure_grid_dimensions(ss, ws, max(rows, 2), max(cols, 1), log_fn=log_fn)
        return ws
    except gspread.WorksheetNotFound:
        pass

    try:
        ws_new = sheets_retry(
            ss.add_worksheet,
            title=title,
            rows=max(rows, 50),
            cols=max(cols, 10),
            log_fn=log_fn,
        )
        _log(log_fn, f"  [Sheets] تب جدید «{title}» در اسپردشیت ({sheet_id}) ساخته شد.")
        return ws_new
    except Exception as exc:
        raise SheetsOperationError(exc, context=title, sheet_id=sheet_id, tab=title) from exc


def _build_sheet_format_requests(
    ws_id: int,
    n_rows: int,
    n_cols: int,
    text_col_indices: list[int],
    *,
    freeze_header: bool = True,
) -> list[dict[str, Any]]:
    reqs: list[dict[str, Any]] = []
    if freeze_header and n_rows >= 1:
        reqs.append(
            {
                "updateSheetProperties": {
                    "properties": {"sheetId": ws_id, "gridProperties": {"frozenRowCount": 1}},
                    "fields": "gridProperties.frozenRowCount",
                }
            }
        )
        reqs.append(
            {
                "repeatCell": {
                    "range": {
                        "sheetId": ws_id,
                        "startRowIndex": 0,
                        "endRowIndex": 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": n_cols,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.06, "green": 0.09, "blue": 0.16},
                            "textFormat": {
                                "bold": True,
                                "foregroundColor": {"red": 0.97, "green": 0.98, "blue": 0.99},
                            },
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)",
                }
            }
        )
    for c_i in text_col_indices:
        if c_i < n_cols:
            reqs.append(
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": ws_id,
                            "startRowIndex": 1 if freeze_header else 0,
                            "endRowIndex": max(2, n_rows),
                            "startColumnIndex": c_i,
                            "endColumnIndex": c_i + 1,
                        },
                        "cell": {"userEnteredFormat": {"numberFormat": {"type": "TEXT"}}},
                        "fields": "userEnteredFormat.numberFormat",
                    }
                }
            )
    return reqs


def _apply_sheet_formatting(
    ss: gspread.Spreadsheet,
    ws: gspread.Worksheet,
    n_rows: int,
    n_cols: int,
    text_col_indices: list[int],
    *,
    freeze_header: bool = True,
    log_fn: Callable[[str], None] | None = None,
) -> None:
    reqs = _build_sheet_format_requests(
        int(ws.id),
        n_rows,
        n_cols,
        text_col_indices,
        freeze_header=freeze_header,
    )
    if reqs:
        sheets_retry(ss.batch_update, {"requests": reqs}, log_fn=log_fn)


def write_values_batch_chunked(
    ss: gspread.Spreadsheet,
    ws: gspread.Worksheet,
    rows: list[list[Any]],
    *,
    text_col_indices: list[int],
    geo_col_indices: set[int] | None = None,
    gid_col_indices: set[int] | None = None,
    fixed_width: int | None = None,
    chunk_size: int | None = None,
    value_input_option: str = "RAW",
    freeze_header: bool = True,
    sleep_s: float = 0.35,
    sheet_id: str = "",
    log_fn: Callable[[str], None] | None = None,
) -> int:
    try:
        sheets_retry(ws.clear, log_fn=log_fn)
        if not rows:
            return 0
        width = fixed_width if fixed_width is not None else max(len(r) for r in rows)
        resolved_chunk = chunk_size or (4000 if width <= 22 else (2500 if width <= 65 else 2100))
        ensure_grid_dimensions(ss, ws, len(rows), width, log_fn=log_fn)

        _apply_sheet_formatting(
            ss,
            ws,
            len(rows),
            width,
            text_col_indices,
            freeze_header=freeze_header,
            log_fn=log_fn,
        )

        geo_set = geo_col_indices or set()
        gid_set = gid_col_indices or set()
        end_let = col_letter(width)
        written = 0

        for idx in range(0, len(rows), resolved_chunk):
            raw_chunk = rows[idx : idx + resolved_chunk]
            chunk: list[list[Any]] = []
            for r_offset, r in enumerate(raw_chunk):
                padded = _pad_row(r, width)
                is_data_row = (idx + r_offset) > 0 or not freeze_header
                if is_data_row:
                    for tc in text_col_indices:
                        if tc < width and padded[tc] not in ("", None):
                            s_tc = str(padded[tc]).strip().lstrip("'")
                            if tc in geo_set and len(s_tc) <= 4 and all(ch in ("0", "1") for ch in s_tc):
                                s_tc = s_tc.zfill(4)
                            elif tc in gid_set:
                                s_tc = str(s_tc)
                            padded[tc] = s_tc
                chunk.append(padded)

            r1 = idx + 1
            r2 = idx + len(chunk)
            a1_range = f"'{ws.title}'!A{r1}:{end_let}{r2}"
            sheets_retry(
                ss.values_batch_update,
                {
                    "valueInputOption": value_input_option,
                    "data": [
                        {
                            "range": a1_range,
                            "majorDimension": "ROWS",
                            "values": chunk,
                        }
                    ],
                },
                log_fn=log_fn,
            )
            written += len(chunk)
            _log(log_fn, f"  [Sheets values.batchUpdate] ثبت {written:,}/{len(rows):,} ردیف در {a1_range}")
            if idx + resolved_chunk < len(rows) and sleep_s > 0:
                time.sleep(sleep_s)

        _apply_sheet_formatting(
            ss,
            ws,
            len(rows),
            width,
            text_col_indices,
            freeze_header=freeze_header,
            log_fn=log_fn,
        )
        try:
            desired_r = max(len(rows), 2)
            desired_c = max(width, 1)
            if ws.row_count > desired_r or ws.col_count > desired_c:
                sheets_retry(ws.resize, rows=desired_r, cols=desired_c, log_fn=log_fn)
                _sync_local_ws_dimensions(ws, new_rows=desired_r, new_cols=desired_c)
        except Exception:
            pass
        return written
    except SheetsOperationError:
        raise
    except Exception as exc:
        raise SheetsOperationError(exc, context=ws.title, sheet_id=sheet_id, tab=ws.title) from exc


def export_matrix_to_configured_sheet(
    sheets_cfg: SheetsSettings,
    target_key: str,
    rows: list[list[Any]],
    *,
    fixed_width: int | None = None,
    value_input_option: str = "RAW",
    apply_season_scope: bool = True,
    gid_recorder: Callable[[str, str, int], None] | None = None,
    ss_cache: dict[str, gspread.Spreadsheet] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    sid, tab_name, _ = resolve_step_sheet_target(sheets_cfg, target_key)
    if not sid:
        raise RuntimeError(
            f"شناسه Google Sheet برای «{tab_name}» خالی است؛ ابتدا در پنجره «تنظیم شیت‌ها» شناسه شیت اختصاصی NCAAB را وارد و ذخیره کنید."
        )

    normalized_rows = rows
    if target_key == "step2" and rows and str((rows[0][0] if rows[0] else "") or "").strip().lower() != "planet":
        normalized_rows = [list(STEP2_ASPECTS_HEADERS), *rows]

    effective_rows = (
        filter_intermediate_rows_by_season(target_key, normalized_rows, sheets_cfg)
        if apply_season_scope
        else normalized_rows
    )
    hdr_row = effective_rows[0] if effective_rows else CANONICAL_TAB_HEADERS.get(target_key, [])
    text_cols, geo_cols, gid_cols = identify_plain_text_columns_from_headers(hdr_row, target_key=target_key)

    if ss_cache is not None and sid in ss_cache:
        ss = ss_cache[sid]
    else:
        gc = get_gspread_client()
        try:
            ss = sheets_retry(gc.open_by_key, sid, log_fn=log_fn)
        except Exception as exc:
            raise SheetsOperationError(exc, context=target_key, sheet_id=sid, tab=tab_name) from exc
        if ss_cache is not None:
            ss_cache[sid] = ss

    width = fixed_width if fixed_width is not None else max((len(r) for r in effective_rows), default=1)
    ws = ensure_worksheet_safe(ss, tab_name, rows=len(effective_rows), cols=width, sheet_id=sid, log_fn=log_fn)
    ws_gid = int(ws.id)
    if gid_recorder is not None:
        gid_recorder(sid, ws.title, ws_gid)

    written = write_values_batch_chunked(
        ss,
        ws,
        effective_rows,
        text_col_indices=text_cols,
        geo_col_indices=geo_cols,
        gid_col_indices=gid_cols,
        fixed_width=width,
        value_input_option=value_input_option,
        freeze_header=True,
        sheet_id=sid,
        log_fn=log_fn,
    )
    has_header = bool(effective_rows)
    data_rows = max(0, written - (1 if has_header else 0))
    direct_url = sheet_url(sid, tab=ws.title, gid=ws_gid)
    return {
        "targetKey": target_key,
        "spreadsheetId": sid,
        "tabName": ws.title,
        "gid": ws_gid,
        "rowsWritten": written,
        "dataRows": data_rows,
        "colCount": width,
        "cellsWritten": written * width,
        "plainTextColumns": [str(hdr_row[i]) for i in text_cols if i < len(hdr_row)],
        "seasonScoped": bool(
            apply_season_scope
            and target_key in INTERMEDIATE_SHEET_TARGETS
            and sheets_cfg.intermediate_sync_scope == "SELECTED_SEASON"
        ),
        "sheetUrl": direct_url,
    }


def build_astro_workbench_matrix(
    sheets_cfg: SheetsSettings,
    *,
    step0_cfg: Step0Config | None = None,
    tab_stats: dict[str, dict[str, Any]] | None = None,
    audit_summary: dict[str, str] | None = None,
    compact_sync_info: dict[str, Any] | None = None,
) -> list[list[Any]]:
    cfg = step0_cfg or Step0Config()
    now_utc = _utc_iso()
    scope_inter = (
        f"SELECTED_SEASON ({sheets_cfg.intermediate_sync_season})"
        if sheets_cfg.intermediate_sync_scope == "SELECTED_SEASON"
        else f"ALL_SEASONS ({cfg.start_season}..{cfg.end_season})"
    )
    scope_full = f"ALL_SEASONS ({cfg.start_season}..{cfg.end_season})"
    if isinstance(compact_sync_info, dict) and compact_sync_info.get("compactSyncApplied"):
        kept_s = compact_sync_info.get("recentSeasonsKept") or []
        if kept_s:
            scope_full = f"COMPACT_8.5M_GUARD ({kept_s[0]}..{kept_s[-1]})"
        scope_inter = "SKIPPED_IN_COMPACT_SYNC (Parquet Available)"

    rows: list[list[Any]] = [list(WORKBENCH_INDEX_HEADERS)]
    for spec in ORDERED_WORKBENCH_TAB_SPECS:
        t_key = spec["key"]
        hdr = CANONICAL_TAB_HEADERS.get(t_key, [])
        st_info = (tab_stats or {}).get(t_key, {})
        resolved_tab = resolve_step_sheet_target(sheets_cfg, t_key)[1]
        if spec["scope"] == "INTERMEDIATE":
            sc_lbl = scope_inter
        elif spec["scope"] == "ALL_SEASONS":
            sc_lbl = scope_full
        else:
            sc_lbl = spec["scope"]

        cols_cnt = int(st_info.get("colCount") or len(hdr))
        data_cnt = st_info.get("dataRows", 0)
        sync_ts = str(st_info.get("syncedAt") or now_utc)
        rows.append(
            [
                int(spec["order"]),
                t_key,
                resolved_tab,
                spec["stage"],
                sc_lbl,
                cols_cnt,
                data_cnt,
                sync_ts,
                spec["description"],
            ]
        )

    aud_map = audit_summary or {}
    aud_line = (
        f"Scope={cfg.team_scope} | Audit TRICODE={aud_map.get('TRICODE') or 'READY'} | "
        f"FULL_NAME={aud_map.get('FULL_NAME') or 'READY'} | "
        f"SCENARIO_B={aud_map.get('SCENARIO_B') or 'READY'} | "
        f"SCENARIO_C={aud_map.get('SCENARIO_C') or 'READY'} | "
        f"PLAYER_J1={aud_map.get('PLAYER_J1') or 'READY'}"
    )
    rows.append(["", "", "", "", "", "", "", "", ""])
    rows.append(
        [
            "LOCK",
            "step0_config",
            "NCAAB-ASTRO-DATA-PIPELINE",
            f"{cfg.start_season}..{cfg.end_season}",
            cfg.gematria_mode,
            cfg.bodies_mode,
            f"CONJ={cfg.conjunction_deg}deg",
            now_utc,
            aud_line,
        ]
    )
    return rows


def append_run_log_entry(
    sheets_cfg: SheetsSettings,
    *,
    step_label: str,
    market_code: str,
    gematria_label: str,
    source_rows: int,
    sheet1_rows: int,
    narrow_19_rows: int,
    duration_sec: float,
    gid_recorder: Callable[[str, str, int], None] | None = None,
    ss_cache: dict[str, gspread.Spreadsheet] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any] | None:
    sid, tab_log, _ = resolve_step_sheet_target(sheets_cfg, "run_log")
    if not sid:
        return None

    if ss_cache is not None and sid in ss_cache:
        ss = ss_cache[sid]
    else:
        gc = get_gspread_client()
        ss = sheets_retry(gc.open_by_key, sid, log_fn=log_fn)
        if ss_cache is not None:
            ss_cache[sid] = ss

    ws_log = ensure_worksheet_safe(ss, tab_log, rows=50, cols=len(RUN_LOG_HEADERS), sheet_id=sid, log_fn=log_fn)
    ws_gid = int(ws_log.id)
    if gid_recorder is not None:
        gid_recorder(sid, ws_log.title, ws_gid)

    existing_hdr = [str(v).strip().upper() for v in (sheets_retry(ws_log.row_values, 1, log_fn=log_fn) or [])]
    if existing_hdr[: len(RUN_LOG_HEADERS)] != RUN_LOG_HEADERS:
        sheets_retry(ws_log.clear, log_fn=log_fn)
        _apply_sheet_formatting(ss, ws_log, 50, len(RUN_LOG_HEADERS), [], freeze_header=True, log_fn=log_fn)
        sheets_retry(
            ss.values_batch_update,
            {
                "valueInputOption": "RAW",
                "data": [{"range": f"'{ws_log.title}'!A1:H1", "majorDimension": "ROWS", "values": [RUN_LOG_HEADERS]}],
            },
            log_fn=log_fn,
        )

    entry = [
        _utc_iso(),
        step_label,
        market_code,
        gematria_label,
        int(source_rows),
        int(sheet1_rows),
        int(narrow_19_rows),
        round(float(duration_sec), 3),
    ]
    sheets_retry(
        ws_log.append_row,
        entry,
        value_input_option="RAW",
        insert_data_option="INSERT_ROWS",
        log_fn=log_fn,
    )
    return {
        "targetKey": "run_log",
        "spreadsheetId": sid,
        "tabName": ws_log.title,
        "gid": ws_gid,
        "sheetUrl": sheet_url(sid, tab=ws_log.title, gid=ws_gid),
    }


def initialize_workbench_tabs(
    sheets_cfg: SheetsSettings,
    *,
    step0_cfg: Step0Config | None = None,
    tab_stats: dict[str, dict[str, Any]] | None = None,
    audit_summary: dict[str, str] | None = None,
    gid_recorder: Callable[[str, str, int], None] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Create, order, format (`Plain Text` on `GEO-FIG` & `Game_ID`), and header-initialize all 21 `NCAAB_` tabs."""
    t0 = time.monotonic()
    primary_sid, _ = resolve_primary_spreadsheet_url(sheets_cfg)
    if not primary_sid:
        raise RuntimeError(
            "شناسه Google Sheet خالی است؛ ابتدا لینک یا شناسه شیت اختصاصی NCAAB را در «تنظیم شیت‌ها» وارد و ذخیره کنید."
        )

    gc = get_gspread_client()
    ss_by_id: dict[str, gspread.Spreadsheet] = {}
    ws_list_by_sid: dict[str, dict[str, gspread.Worksheet]] = {}

    def _get_ss(sid: str) -> gspread.Spreadsheet:
        if sid not in ss_by_id:
            try:
                ss_obj = sheets_retry(gc.open_by_key, sid, log_fn=log_fn)
            except Exception as exc:
                raise SheetsOperationError(exc, context="Initialize NCAAB Workbench", sheet_id=sid) from exc
            ss_by_id[sid] = ss_obj
            existing = sheets_retry(ss_obj.worksheets, log_fn=log_fn) or []
            ws_list_by_sid[sid] = {w.title: w for w in existing}
        return ss_by_id[sid]

    if sheets_cfg.mode == "workbench":
        ss_main = _get_ss(primary_sid)
        existing_map = ws_list_by_sid[primary_sid]
        wb_tab_name = WORKBENCH_TAB_NAMES["astro_workbench"]
        if wb_tab_name not in existing_map and len(existing_map) == 1:
            only_ws = next(iter(existing_map.values()))
            if only_ws.title in ("Sheet1", "برگ1", "Sheet 1", "برگه1"):
                sample_vals = sheets_retry(only_ws.get_values, "A1:Z5", log_fn=log_fn) or []
                has_any_cell = any(str(c).strip() for r in sample_vals for c in r)
                if not has_any_cell:
                    sheets_retry(only_ws.update_title, wb_tab_name, log_fn=log_fn)
                    del existing_map[next(iter(existing_map.keys()))]
                    existing_map[wb_tab_name] = only_ws

    initialized_tabs: list[dict[str, Any]] = []
    batch_struct_reqs_by_sid: dict[str, list[dict[str, Any]]] = {}
    batch_header_writes_by_sid: dict[str, list[dict[str, Any]]] = {}

    for order_idx, spec in enumerate(ORDERED_WORKBENCH_TAB_SPECS):
        t_key = spec["key"]
        sid, tab_name, _ = resolve_step_sheet_target(sheets_cfg, t_key)
        if not sid:
            continue
        ss = _get_ss(sid)
        existing_map = ws_list_by_sid[sid]
        hdr = CANONICAL_TAB_HEADERS[t_key]
        n_cols = len(hdr)
        text_cols, _geo_cols, _gid_cols = identify_plain_text_columns_from_headers(hdr, target_key=t_key)

        created_new = False
        if tab_name in existing_map:
            ws = existing_map[tab_name]
            ensure_grid_dimensions(ss, ws, 50, n_cols, log_fn=log_fn)
        else:
            ws = sheets_retry(
                ss.add_worksheet,
                title=tab_name,
                rows=60,
                cols=max(n_cols, 10),
                log_fn=log_fn,
            )
            existing_map[tab_name] = ws
            created_new = True

        ws_gid = int(ws.id)
        if gid_recorder is not None:
            gid_recorder(sid, tab_name, ws_gid)

        reqs = batch_struct_reqs_by_sid.setdefault(sid, [])
        if sheets_cfg.mode == "workbench" and sid == primary_sid:
            reqs.append(
                {
                    "updateSheetProperties": {
                        "properties": {"sheetId": ws_gid, "index": order_idx},
                        "fields": "index",
                    }
                }
            )
        reqs.extend(
            _build_sheet_format_requests(
                ws_gid,
                max(int(ws.row_count or 60), 60),
                n_cols,
                text_cols,
                freeze_header=True,
            )
        )

        need_header = created_new
        if not need_header and t_key != "astro_workbench":
            row1 = sheets_retry(ws.row_values, 1, log_fn=log_fn) or []
            if not any(str(x).strip() for x in row1):
                need_header = True

        if need_header and t_key != "astro_workbench":
            end_let = col_letter(n_cols)
            batch_header_writes_by_sid.setdefault(sid, []).append(
                {
                    "range": f"'{tab_name}'!A1:{end_let}1",
                    "majorDimension": "ROWS",
                    "values": [hdr],
                }
            )

        initialized_tabs.append(
            {
                "order": spec["order"],
                "targetKey": t_key,
                "spreadsheetId": sid,
                "tabName": tab_name,
                "gid": ws_gid,
                "created": created_new,
                "colCount": n_cols,
                "plainTextColumns": [hdr[i] for i in text_cols if i < len(hdr)],
                "sheetUrl": sheet_url(sid, tab=tab_name, gid=ws_gid),
            }
        )

    for sid, reqs in batch_struct_reqs_by_sid.items():
        if reqs:
            ss = ss_by_id[sid]
            for i in range(0, len(reqs), 400):
                sheets_retry(ss.batch_update, {"requests": reqs[i : i + 400]}, log_fn=log_fn)

    for sid, data_ranges in batch_header_writes_by_sid.items():
        if data_ranges:
            ss = ss_by_id[sid]
            sheets_retry(
                ss.values_batch_update,
                {"valueInputOption": "RAW", "data": data_ranges},
                log_fn=log_fn,
            )

    wb_matrix = build_astro_workbench_matrix(
        sheets_cfg,
        step0_cfg=step0_cfg,
        tab_stats=tab_stats,
        audit_summary=audit_summary,
    )
    export_matrix_to_configured_sheet(
        sheets_cfg,
        "astro_workbench",
        wb_matrix,
        fixed_width=len(WORKBENCH_INDEX_HEADERS),
        apply_season_scope=False,
        gid_recorder=gid_recorder,
        ss_cache=ss_by_id,
        log_fn=log_fn,
    )
    dur_sec = round(time.monotonic() - t0, 3)
    cfg = step0_cfg or Step0Config()
    append_run_log_entry(
        sheets_cfg,
        step_label=f"Initialize NCAAB Workbench ({len(initialized_tabs)} Standard Tabs)",
        market_code="NCAAB",
        gematria_label=f"{cfg.gematria_mode} · {cfg.team_scope} ({cfg.start_season}..{cfg.end_season})",
        source_rows=len(initialized_tabs),
        sheet1_rows=len(initialized_tabs),
        narrow_19_rows=len(initialized_tabs),
        duration_sec=dur_sec,
        gid_recorder=gid_recorder,
        ss_cache=ss_by_id,
        log_fn=log_fn,
    )

    return {
        "ok": True,
        "primarySpreadsheetId": primary_sid,
        "primarySheetUrl": sheet_url(primary_sid),
        "totalTabsInitialized": len(initialized_tabs),
        "durationSec": dur_sec,
        "serviceAccountEmail": get_service_account_email(),
        "tabs": initialized_tabs,
    }


def read_matrix_from_configured_sheet(
    sheets_cfg: SheetsSettings,
    target_key: str,
    *,
    col_range: str | None = None,
    gid_recorder: Callable[[str, str, int], None] | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> list[list[Any]]:
    sid, tab_name, _ = resolve_step_sheet_target(sheets_cfg, target_key)
    if not sid:
        raise RuntimeError(f"شناسه Google Sheet برای خواندن تب «{tab_name}» تنظیم نشده است.")

    if has_service_account():
        gc = get_gspread_client()
        try:
            ss = sheets_retry(gc.open_by_key, sid, log_fn=log_fn)
            ws = sheets_retry(ss.worksheet, tab_name, log_fn=log_fn)
            if gid_recorder is not None:
                gid_recorder(sid, ws.title, int(ws.id))
            if col_range:
                rows = sheets_retry(
                    ws.get_values,
                    col_range,
                    value_render_option="FORMATTED_VALUE",
                    date_time_render_option="FORMATTED_STRING",
                    log_fn=log_fn,
                )
            else:
                rows = sheets_retry(
                    ws.get_values,
                    value_render_option="FORMATTED_VALUE",
                    date_time_render_option="FORMATTED_STRING",
                    log_fn=log_fn,
                )
            _log(log_fn, f"  [Sheets Read] {len(rows or []):,} ردیف از {sid}!{tab_name} خوانده شد.")
            return [list(r) for r in (rows or [])]
        except Exception as exc:
            raise SheetsOperationError(exc, context=target_key, sheet_id=sid, tab=tab_name) from exc

    url = f"https://docs.google.com/spreadsheets/d/{sid}/gviz/tq?tqx=out:csv&sheet={urllib.request.quote(tab_name)}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=35) as resp:
            raw = resp.read().decode("utf-8-sig", errors="replace")
        rows_csv = list(csv.reader(io.StringIO(raw)))
        _log(log_fn, f"  [Sheets Public CSV] {len(rows_csv):,} ردیف از {sid}!{tab_name} خوانده شد.")
        return rows_csv
    except Exception as exc:
        raise SheetsOperationError(exc, context=target_key, sheet_id=sid, tab=tab_name) from exc
