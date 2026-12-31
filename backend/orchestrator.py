"""Unified Step 0 -> Step 4 Async Orchestrator, 8.5M-Cell Safe Google Sheets Sync & Phase 2 Parquet Export Manager.

Architecture & Guarantees for NCAAB-ASTRO-DATA-PIPELINE:
- 100% preservation of reference Step 0 -> Step 4 math & Parquet Safe Mode default
  (`import_from_sheets=False`, `export_to_sheets=False`, empty default Sheet IDs in code/GitHub).
- Supports 2-mode Scope Selector (`KALSHI_D1_MAJOR` default ~150 teams vs `FULL_D1_ALL` 365+ teams)
  and optional `NCAA Tournament (March Madness) & NIT` toggle across 5 seasons (`2022-23`..`2026-27`).
- Executes all 5 modes (`TRICODE`, `FULL_NAME`, `SCENARIO_B`, `SCENARIO_C`, `PLAYER_J1`) with 6/6 Auto-Audit Gate
  and generates clean columnar Zstd Parquet exports (`NCAAB_113COL_UPLOADER_<MODE>.parquet` & `NCAAB_94COL_<MODE>.parquet`)
  for direct Phase 2 (`NCAAB-FILTER-PRIORITY`) streaming via `GET /api/export/parquet/{mode}`.
- Enforces the pre-sync 8.5M-cell Google Sheets ceiling guard (`plan_safe_sheets_sync`) before every multi-tab sync.
"""
from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Callable, Sequence

from backend.config import (
    AVAILABLE_NCAAB_SEASONS,
    CONCRETE_GEMATRIA_MODES,
    CURRENT_SEASON_BOUNDARY_ISO,
    GOOGLE_SHEETS_HARD_CELL_LIMIT,
    GOOGLE_SHEETS_SAFE_CELL_CEILING,
    ORDERED_WORKBENCH_TAB_SPECS,
    Step0Config,
    build_execution_stamp,
    compare_execution_stamps,
    expand_season_range,
    get_service_account_email,
    has_service_account,
    normalize_ncaab_season,
    normalize_team_scope,
)
from backend.db.storage import LocalStorage, write_clean_columnar_parquet
from backend.db.storage import storage as default_storage
from backend.merger.audit_and_merge import (
    compute_twin_accuracy_benchmark,
    export_ncaab_94col_csv,
    export_ncaab_94col_xlsx,
    mode_export_tag,
    mode_table_suffix,
    run_ncaab_auto_audit,
)
from backend.pipeline import (
    step0_planetary_hours,
    step1_geomantic,
    step2_aspects,
    step3_result_degree,
    step4_decan_builder,
)
from backend.pipeline.ncaab_archive_feed import (
    NCAABGameRecord,
    fetch_multi_season_ncaab_games,
    games_to_input_sheet_matrix,
    parse_input_sheet_matrix,
    parse_uploaded_games_bytes,
)
from backend.resonance.engine import extract_game_blocks_from_step0_and_step2
from backend.resonance.steps_r0_r4 import build_master_75col_for_games
from backend.sheets_sync.sync import (
    CANONICAL_TAB_HEADERS,
    WORKBENCH_INDEX_HEADERS,
    append_run_log_entry,
    build_astro_workbench_matrix,
    export_matrix_to_configured_sheet,
    filter_intermediate_rows_by_season,
    format_pipeline_error,
    initialize_workbench_tabs,
    plan_safe_sheets_sync,
    read_matrix_from_configured_sheet,
    resolve_primary_spreadsheet_url,
    resolve_step_sheet_target_with_gid,
)

ALL_STEPS_META: list[dict[str, Any]] = [
    {
        "key": "0",
        "tab": 1,
        "code": "STEP 0",
        "nameFa": "ورود بازی‌های ۵ فصل NCAAB، انتخابگر دامنه تیم‌ها، ورزشگاه‌های بدون NULL و ساعات سیاره‌ای",
        "descriptionFa": (
            "دریافت ۵ فصل بسکتبال دانشگاهی مردان آمریکا (2022-23 تا 2026-27) از فید رسمی ESPN D1 با انتخابگر دامنه "
            "KALSHI_D1_MAJOR (۱۵۰ تیم اصلی) یا FULL_D1_ALL (تمامی ۳۶۵ تیم D1)، استخراج ۱۰۰٪ بدون NULL مختصات و تایم‌زون "
            "ورزشگاه و زمین بی‌طرف (Is_Neutral_Site)، طلوع/غروب، ساعت سیاره‌ای و درجات جمتریا DEG1/DEG2/DEG3."
        ),
        "tableBase": "step0_planetary",
        "sheetTarget": "step0",
    },
    {
        "key": "1",
        "tab": 1,
        "code": "STEP 1",
        "nameFa": "ماشین‌حساب رمل Geomantic، ۲۲ آرکانا و ۳۶ دکان (NCAAB_Astro_Input و NCAAB_Astro_Header_Input)",
        "descriptionFa": (
            "اجرای ۱۰۰٪ بدون تغییر فرمول‌های رمل مرجع (DayNumber + DigitalSum، مقادیر F/F2/F3، مزاج EL1/EL2 و ۳۶ دکان) "
            "و تولید جداول Astro_Input و Astro_Header_Input به ازای کلید یکتای Game_ID."
        ),
        "tableBase": "astro_input",
        "secondaryTableBase": "astro_header",
        "sheetTarget": "step1_astro",
    },
    {
        "key": "2",
        "tab": 1,
        "code": "STEP 2",
        "nameFa": "افمریس Swiss Ephemeris، طالع ASC، وسط‌السماء MC، Retro_Count و شبکه ۲۴ زاویه",
        "descriptionFa": (
            "محاسبه موقعیت اجرام سماوی (10P_PURE پیش‌فرض یا 12B_LEGACY با Chiron)، طالع ASC و وسط‌السماء MC به افق واقعی "
            "ورزشگاه بازی، شمارش سیارات برگشتی Retro_Count، رژیم Velocity_Regime و شبکه ۲۴ زاویه نجومی با pyswisseph."
        ),
        "tableBase": "aspects",
        "sheetTarget": "step2",
    },
    {
        "key": "3",
        "tab": 1,
        "code": "STEP 3",
        "nameFa": "ماتریس امتیاز عناصر، قطبیت Yang/Yin، کانال‌های B/C/D، Node_Output و Master_75Col",
        "descriptionFa": (
            "ساخت وفادارانه ستون‌های Result_Degree، Node_Output (۵۸ ستون A:BF) و Master_75Col به همراه ماتریس ۳۰ سلولی، "
            "کانال‌های B/C/D، مدل‌های تفاضلی SCENARIO_B/SCENARIO_C و معماری ۱۲+۱ بازیکن‌محور PLAYER_J1 با 360° Sky LUT."
        ),
        "tableBase": "node_output",
        "secondaryTableBase": "master_75col",
        "sheetTarget": "step3_node",
    },
    {
        "key": "4",
        "tab": 1,
        "code": "STEP 4",
        "nameFa": "محاسبه ELE-P/FINAL/PRIM، GEO-FIG متنی ۴رقمی، همزادهای بدون نشت و خروجی ۹۴ و ۱۱۳ ستونی + Parquet فاز ۲",
        "descriptionFa": (
            "محاسبه ELE-P، ELE-FINAL، ELE-PRIM و کد ۴رقمی متنی GEO-FIG (با حفظ صفر ابتدایی)، گارد عدم نشت (< Game_Date_ET)، "
            "ممیزی ۶ شرطی، گارد سقف ۸.۵ میلیون سلول Google Sheets و تولید دیتاست‌های ۹۴ ستونی، ۱۱۳ ستونی آپلودر (با Is_Neutral_Site) و Parquet مستقیم فاز ۲."
        ),
        "tableBase": "ncaab_94col",
        "secondaryTableBase": "narrow_search_copy",
        "sheetTarget": "ncaab_94col_tricode",
    },
]

VALID_STEP_KEYS: tuple[str, ...] = tuple(item["key"] for item in ALL_STEPS_META)


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _summarize_games_records(
    games: Sequence[NCAABGameRecord],
    *,
    source_label: str,
    team_scope: str = "KALSHI_D1_MAJOR",
    include_playoffs: bool = False,
) -> dict[str, Any]:
    ordered = sorted(
        games,
        key=lambda g: (g.game_date_et.isoformat(), g.scheduled_start_utc.isoformat(), g.game_id),
    )
    per_season: dict[str, dict[str, int]] = {}
    settled_total = 0
    pending_total = 0
    neutral_total = 0
    settled_dates: list[str] = []

    for g in ordered:
        bucket = per_season.setdefault(g.season, {"total": 0, "settled": 0, "pending": 0, "neutral": 0})
        bucket["total"] += 1
        if g.is_final_settled:
            bucket["settled"] += 1
            settled_total += 1
            settled_dates.append(g.game_date_et.isoformat())
        else:
            bucket["pending"] += 1
            pending_total += 1
        if g.is_neutral:
            bucket["neutral"] += 1
            neutral_total += 1

    seasons_sorted = sorted(per_season.keys())
    return {
        "source": source_label,
        "seasons": seasons_sorted,
        "teamScope": team_scope,
        "includePlayoffs": bool(include_playoffs),
        "totalGames": len(ordered),
        "settledGames": settled_total,
        "pendingGames": pending_total,
        "neutralGames": neutral_total,
        "firstDate": ordered[0].game_date_et.isoformat() if ordered else None,
        "lastDate": ordered[-1].game_date_et.isoformat() if ordered else None,
        "lastSettledDate": max(settled_dates) if settled_dates else None,
        "perSeason": per_season,
        "updatedAt": _utc_now(),
    }


class NCAABPipelineOrchestrator:
    """Thread-safe async orchestrator for NCAAB-ASTRO-DATA-PIPELINE (Step 0 -> Step 4, 21-Tab Workbench & Phase 2 Parquet)."""

    def __init__(self, st: LocalStorage | None = None) -> None:
        self.storage = st or default_storage
        self._lock = threading.RLock()
        self._active_job: dict[str, Any] | None = None

    def get_active_job(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._active_job) if self._active_job else None

    def is_running(self) -> bool:
        with self._lock:
            return bool(self._active_job and self._active_job.get("status") == "running")

    def _collect_cached_tab_stats_and_audits(self) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        cfg = self.storage.get_step0_config()
        primary_sfx = mode_table_suffix(cfg.active_modes[0])
        tables = self.storage.list_dataset_meta()
        last_sync = self.storage.load_json_artifact("last_sheets_sync_report")
        synced_by_key: dict[str, dict[str, Any]] = {}
        if isinstance(last_sync, dict) and isinstance(last_sync.get("tabs"), list):
            for t_item in last_sync["tabs"]:
                if isinstance(t_item, dict) and t_item.get("targetKey"):
                    synced_by_key[str(t_item["targetKey"])] = t_item

        key_to_parquet = {
            "ncaab_games_input": "ncaab_games_input",
            "step0": f"step0_planetary_{primary_sfx}",
            "step1_astro": f"astro_input_{primary_sfx}",
            "step1_header": f"astro_header_{primary_sfx}",
            "step2": f"aspects_{primary_sfx}",
            "step3_result": f"result_degree_{primary_sfx}",
            "step3_node": f"node_output_{primary_sfx}",
            "step4_narrow": f"narrow_search_copy_{primary_sfx}",
            "step_r4": f"master_75col_{primary_sfx}",
            "ncaab_94col_tricode": "ncaab_94col_tricode",
            "ncaab_113col_tricode": "ncaab_113col_meta_tricode",
            "ncaab_94col_fullname": "ncaab_94col_fullname",
            "ncaab_113col_fullname": "ncaab_113col_meta_fullname",
            "ncaab_94col_scenario_b": "ncaab_94col_scenario_b",
            "ncaab_113col_scenario_b": "ncaab_113col_meta_scenario_b",
            "ncaab_94col_scenario_c": "ncaab_94col_scenario_c",
            "ncaab_113col_scenario_c": "ncaab_113col_meta_scenario_c",
            "ncaab_94col_player_j1": "ncaab_94col_player_j1",
            "ncaab_113col_player_j1": "ncaab_113col_meta_player_j1",
        }

        tab_stats: dict[str, dict[str, Any]] = {}
        for spec in ORDERED_WORKBENCH_TAB_SPECS:
            tk = spec["key"]
            if tk in synced_by_key:
                s_entry = synced_by_key[tk]
                tab_stats[tk] = {
                    "colCount": int(s_entry.get("colCount") or len(CANONICAL_TAB_HEADERS.get(tk, []))),
                    "dataRows": int(s_entry.get("dataRows") or 0),
                    "syncedAt": str(s_entry.get("syncedAt") or last_sync.get("syncedAt") or _utc_now()),
                }
            else:
                pq_tbl = key_to_parquet.get(tk, "")
                meta = tables.get(pq_tbl) if pq_tbl else None
                tab_stats[tk] = {
                    "colCount": int((meta or {}).get("colCount") or len(CANONICAL_TAB_HEADERS.get(tk, []))),
                    "dataRows": int((meta or {}).get("dataRows") or 0),
                    "syncedAt": str((meta or {}).get("updatedAt") or _utc_now()),
                }

        audit_summary: dict[str, str] = {}
        for m_name in CONCRETE_GEMATRIA_MODES:
            sfx = mode_table_suffix(m_name)
            aud = self.storage.load_json_artifact(f"audit_{sfx}")
            if isinstance(aud, dict) and isinstance(aud.get("passedCount"), int):
                status_word = "PASSED" if aud.get("allPassed") else "FAILED"
                audit_summary[m_name] = f"{aud['passedCount']}/{aud.get('totalChecks', 6)} {status_word}"
            else:
                audit_summary[m_name] = "PENDING"
        return tab_stats, audit_summary

    def get_roster_sync_summary(self) -> dict[str, Any] | None:
        """Return cached 5-season NCAAB boxscore + ESPN live roster/injury summary from `/app/data`."""
        from backend.pipeline.ncaab_player_rosters import (
            BOXSCORE_CACHE_FILENAME,
            _read_cached_boxscore_game_ids,
            load_espn_live_cache,
        )
        import pyarrow.parquet as pq

        saved = self.storage.load_json_artifact("roster_sync_summary")
        pq_path = self.storage.base_dir / BOXSCORE_CACHE_FILENAME
        espn_snap = load_espn_live_cache(self.storage.base_dir)
        if not pq_path.is_file() and espn_snap is None and not isinstance(saved, dict):
            return None

        cached_gids = len(_read_cached_boxscore_game_ids(pq_path)) if pq_path.is_file() else 0
        player_rows = int(pq.read_metadata(pq_path).num_rows) if pq_path.is_file() else 0
        out_cnt = int((espn_snap or {}).get("totalOutOrSuspendedPlayers") or 0)
        act_cnt = int((espn_snap or {}).get("totalActivePlayers") or 0)
        rost_cnt = int((espn_snap or {}).get("totalRosterPlayers") or 0)
        synced_at = (
            (saved or {}).get("syncedAt")
            if isinstance(saved, dict)
            else ((espn_snap or {}).get("fetchedAt") or None)
        )
        return {
            "cachedBoxscoreGames": cached_gids,
            "totalPlayerRows": player_rows,
            "totalRosterPlayers": rost_cnt,
            "totalActivePlayers": act_cnt,
            "totalOutOrSuspendedPlayers": out_cnt,
            "espnTeamsCount": int((espn_snap or {}).get("teamsCount") or 0),
            "pendingSummariesChecked": int((espn_snap or {}).get("pendingSummariesChecked") or 0),
            "boxscoreParquetPath": str(pq_path),
            "syncedAt": synced_at,
        }

    def get_export_status(self) -> dict[str, Any]:
        """Return Phase 2 (`NCAAB-FILTER-PRIORITY`) Read-Only Parquet Export status across all 5 modes."""
        cfg = self.storage.get_step0_config()
        tables = self.storage.list_dataset_meta()
        modes_status: dict[str, dict[str, Any]] = {}
        ready_count = 0
        audits_green_count = 0

        for m_name in CONCRETE_GEMATRIA_MODES:
            sfx = mode_table_suffix(m_name)
            m_tag = mode_export_tag(m_name)
            t_94 = f"ncaab_94col_{sfx}"
            t_113 = f"ncaab_113col_meta_{sfx}"
            has_94 = self.storage.has_table(t_94)
            has_113 = self.storage.has_table(t_113)
            is_ready = bool(has_94 and has_113)
            if is_ready:
                ready_count += 1

            p113_clean = self.storage.exports_dir / f"NCAAB_113COL_UPLOADER_{m_tag}.parquet"
            p94_clean = self.storage.exports_dir / f"NCAAB_94COL_{m_tag}.parquet"
            aud = self.storage.load_json_artifact(f"audit_{sfx}")
            exp_sum = self.storage.load_json_artifact(f"export_summary_{sfx}")
            aud_passed = bool(isinstance(aud, dict) and aud.get("allPassed"))
            if aud_passed:
                audits_green_count += 1

            meta_113 = tables.get(t_113) or {}
            modes_status[m_name] = {
                "mode": m_name,
                "exportTag": m_tag,
                "ready": is_ready,
                "totalGames": int((exp_sum or {}).get("totalGames") or meta_113.get("dataRows") or 0),
                "settledGames": int((exp_sum or {}).get("settledGames") or 0),
                "pendingGames": int((exp_sum or {}).get("pendingGames") or 0),
                "columns94": 94,
                "columns113": 113,
                "includesIsNeutralSite": True,
                "auditPassed": aud_passed,
                "auditPassedCount": int((aud or {}).get("passedCount") or 0) if isinstance(aud, dict) else 0,
                "auditTotalChecks": int((aud or {}).get("totalChecks") or 6) if isinstance(aud, dict) else 6,
                "parquet113SizeBytes": int(p113_clean.stat().st_size) if p113_clean.is_file() else (
                    int(self.storage.parquet_path(t_113).stat().st_size) if has_113 else 0
                ),
                "parquet94SizeBytes": int(p94_clean.stat().st_size) if p94_clean.is_file() else (
                    int(self.storage.parquet_path(t_94).stat().st_size) if has_94 else 0
                ),
                "updatedAt": str((exp_sum or {}).get("builtAt") or meta_113.get("updatedAt") or ""),
                "stamp": meta_113.get("stamp") or {},
                "downloadUrl113": f"/api/export/parquet/{m_name}?variant=113col",
                "downloadUrl94": f"/api/export/parquet/{m_name}?variant=94col",
                "downloadUrlDefault": f"/api/export/parquet/{m_name}",
            }

        return {
            "ok": True,
            "service": "ncaab-astro-data-pipeline",
            "leagueCode": "NCAAB",
            "currentSeasonBoundary": CURRENT_SEASON_BOUNDARY_ISO,
            "seasons": cfg.seasons_list,
            "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
            "teamScope": cfg.team_scope,
            "includePlayoffs": bool(cfg.include_playoffs),
            "bodiesMode": cfg.bodies_mode,
            "conjunctionDeg": int(cfg.conjunction_deg),
            "readyModesCount": ready_count,
            "totalModesCount": len(CONCRETE_GEMATRIA_MODES),
            "allModesReady": ready_count == len(CONCRETE_GEMATRIA_MODES),
            "allAuditsPassed": audits_green_count == len(CONCRETE_GEMATRIA_MODES) and ready_count > 0,
            "googleSheetsSafeCeilingCells": GOOGLE_SHEETS_SAFE_CELL_CEILING,
            "googleSheetsHardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
            "modes": modes_status,
            "checkedAt": _utc_now(),
        }

    def get_overview(self) -> dict[str, Any]:
        cfg = self.storage.get_step0_config()
        sheets_cfg = self.storage.get_sheets_settings()
        runs = self.storage.get_step_runs()
        tables = self.storage.list_dataset_meta()
        primary_mode = cfg.active_modes[0]
        primary_sfx = mode_table_suffix(primary_mode)
        expected_stamp = build_execution_stamp(cfg, mode=primary_mode)

        archive_summary = self.storage.load_json_artifact("ncaab_archive_summary")
        if not isinstance(archive_summary, dict) or not isinstance(archive_summary.get("totalGames"), int):
            archive_summary = None

        audits_by_mode: dict[str, Any] = {}
        exports_by_mode: dict[str, Any] = {}
        for m_name in CONCRETE_GEMATRIA_MODES:
            sfx = mode_table_suffix(m_name)
            aud = self.storage.load_json_artifact(f"audit_{sfx}")
            if isinstance(aud, dict) and isinstance(aud.get("checks"), list):
                audits_by_mode[m_name] = aud
            exp = self.storage.load_json_artifact(f"export_summary_{sfx}")
            if isinstance(exp, dict) and isinstance(exp.get("totalGames"), int):
                exports_by_mode[m_name] = exp

        twin_benchmark = self.storage.load_json_artifact("twin_accuracy_benchmark")
        if audits_by_mode and (
            not isinstance(twin_benchmark, dict)
            or len(twin_benchmark.get("modes") or []) < len(audits_by_mode)
        ):
            twin_benchmark = compute_twin_accuracy_benchmark(self.storage)

        steps_out: list[dict[str, Any]] = []
        for sm in ALL_STEPS_META:
            skey = sm["key"]
            raw_run = runs.get(skey) if isinstance(runs, dict) else None
            st_run = {
                "stepKey": skey,
                "status": "idle",
                "startedAt": None,
                "finishedAt": None,
                "durationMs": None,
                "rowsWritten": None,
                "message": None,
                "error": None,
                "stamp": {},
                "extra": {},
                **(raw_run if isinstance(raw_run, dict) else {}),
            }
            tbase = sm.get("tableBase") or ""
            sec_base = sm.get("secondaryTableBase") or ""
            tname = f"{tbase}_{primary_sfx}" if tbase else ""
            sec_name = f"{sec_base}_{primary_sfx}" if sec_base else ""

            tbl_stamp = tables.get(tname, {}).get("stamp") if tname and tname in tables else st_run.get("stamp")
            stamp_matches_step0 = False
            if isinstance(tbl_stamp, dict) and tbl_stamp:
                stamp_matches_step0, _ = compare_execution_stamps(expected_stamp, tbl_stamp)

            sheet_target = sm.get("sheetTarget") or ""
            if skey == "4":
                sheet_target = f"ncaab_94col_{primary_sfx}"

            sheet_id, sheet_tab, sheet_gid, s_url = ("", "", None, "")
            if sheet_target:
                sheet_id, sheet_tab, sheet_gid, s_url = resolve_step_sheet_target_with_gid(
                    sheets_cfg,
                    sheet_target,
                )

            steps_out.append(
                {
                    **sm,
                    "table": tname,
                    "secondaryTable": sec_name,
                    "tableTricode": f"{tbase}_tricode" if tbase else "",
                    "tableFullname": f"{tbase}_fullname" if tbase else "",
                    "tableScenarioB": f"{tbase}_scenario_b" if tbase else "",
                    "tableScenarioC": f"{tbase}_scenario_c" if tbase else "",
                    "tablePlayerJ1": f"{tbase}_player_j1" if tbase else "",
                    "sheetTarget": sheet_target,
                    "sheetId": sheet_id,
                    "sheetTab": sheet_tab,
                    "sheetGid": sheet_gid,
                    "sheetUrl": s_url,
                    "stampMatchesStep0": stamp_matches_step0,
                    "state": st_run,
                }
            )

        def _target_info(tkey: str) -> dict[str, Any]:
            sid_t, tab_t, gid_t, url_t = resolve_step_sheet_target_with_gid(sheets_cfg, tkey)
            return {"sheetId": sid_t, "tabName": tab_t, "gid": gid_t, "sheetUrl": url_t}

        workbench_tabs_status: list[dict[str, Any]] = []
        for spec in ORDERED_WORKBENCH_TAB_SPECS:
            t_info = _target_info(spec["key"])
            workbench_tabs_status.append(
                {
                    **spec,
                    **t_info,
                    "colCount": len(CANONICAL_TAB_HEADERS.get(spec["key"], [])),
                }
            )

        primary_sid, primary_surl = resolve_primary_spreadsheet_url(sheets_cfg)
        sa_email = get_service_account_email()
        last_sync_report = self.storage.load_json_artifact("last_sheets_sync_report")
        last_init_report = self.storage.load_json_artifact("last_workbench_init_report")

        return {
            "ok": True,
            "service": "ncaab-astro-data-pipeline",
            "leagueCode": "NCAAB",
            "currentSeasonBoundary": CURRENT_SEASON_BOUNDARY_ISO,
            "parquetSafeModeDefault": True,
            "exportToSheets": bool(sheets_cfg.export_to_sheets),
            "parquetSafeModeActive": not bool(sheets_cfg.export_to_sheets),
            "sheetsConfigPath": str(self.storage.sheets_config_path),
            "primarySheetId": primary_sid,
            "primarySheetUrl": primary_surl,
            "inputSheetInfo": _target_info("ncaab_games_input"),
            "finalSheetsInfo": {
                "TRICODE": _target_info("ncaab_94col_tricode"),
                "FULL_NAME": _target_info("ncaab_94col_fullname"),
                "SCENARIO_B": _target_info("ncaab_94col_scenario_b"),
                "SCENARIO_C": _target_info("ncaab_94col_scenario_c"),
                "PLAYER_J1": _target_info("ncaab_94col_player_j1"),
                "TRICODE_113": _target_info("ncaab_113col_tricode"),
                "FULL_NAME_113": _target_info("ncaab_113col_fullname"),
                "SCENARIO_B_113": _target_info("ncaab_113col_scenario_b"),
                "SCENARIO_C_113": _target_info("ncaab_113col_scenario_c"),
                "PLAYER_J1_113": _target_info("ncaab_113col_player_j1"),
            },
            "workbenchTabs": workbench_tabs_status,
            "lastWorkbenchInitReport": last_init_report if isinstance(last_init_report, dict) else None,
            "lastSheetsSyncReport": last_sync_report if isinstance(last_sync_report, dict) else None,
            "availableSeasons": list(AVAILABLE_NCAAB_SEASONS),
            "dataDir": str(self.storage.base_dir),
            "step0Config": cfg.to_dict(),
            "expectedStamp": expected_stamp,
            "sheetsSettings": sheets_cfg.to_dict(),
            "hasServiceAccount": has_service_account(),
            "serviceAccountEmail": sa_email,
            "client_email": sa_email,
            "archiveSummary": archive_summary,
            "rosterSyncSummary": self.get_roster_sync_summary(),
            "exportStatus": self.get_export_status(),
            "steps": steps_out,
            "tables": tables if isinstance(tables, dict) else {},
            "activeJob": self.get_active_job(),
            "auditsByMode": audits_by_mode,
            "exportsByMode": exports_by_mode,
            "twinBenchmark": twin_benchmark if isinstance(twin_benchmark, dict) else None,
            "stepM1Audit": audits_by_mode.get(primary_mode) or next(iter(audits_by_mode.values()), None),
            "stepM2Summary": exports_by_mode.get(primary_mode) or next(iter(exports_by_mode.values()), None),
        }

    # ---- Multi-Season Official ESPN NCAAB Archive & `NCAAB_Games_Input` Operations ----

    def fetch_ncaab_archive(
        self,
        *,
        start_season: str | None = None,
        end_season: str | None = None,
        team_scope: str | None = None,
        include_playoffs: bool | None = None,
        date_fetcher: Callable[[str], dict[str, Any]] | None = None,
        season_fetcher: Callable[[str], dict[str, Any]] | None = None,
        scoreboard_fetcher: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if self.is_running():
            raise RuntimeError("پایپ‌لاین هم‌اکنون در حال اجراست؛ لطفاً پس از اتمام اجرای فعلی آرشیو NCAAB را دریافت کنید.")

        cur_cfg = self.storage.get_step0_config()
        s_start = normalize_ncaab_season(start_season or cur_cfg.start_season, cur_cfg.start_season)
        s_end = normalize_ncaab_season(end_season or cur_cfg.end_season, cur_cfg.end_season)
        t_scope = normalize_team_scope(team_scope or cur_cfg.team_scope, cur_cfg.team_scope)
        inc_po = cur_cfg.include_playoffs if include_playoffs is None else bool(include_playoffs)
        seasons = expand_season_range(s_start, s_end)

        games, summary = fetch_multi_season_ncaab_games(
            seasons,
            team_scope=t_scope,
            include_playoffs=inc_po,
            data_dir=self.storage.base_dir,
            date_fetcher=date_fetcher,
            season_fetcher=season_fetcher,
            scoreboard_fetcher=scoreboard_fetcher,
        )
        matrix_10 = games_to_input_sheet_matrix(games)
        updated_cfg = self.storage.update_step0_config(
            {
                "startSeason": seasons[0],
                "endSeason": seasons[-1],
                "teamScope": t_scope,
                "includePlayoffs": inc_po,
                "inputSourceMode": "ncaab_official",
            }
        )
        stamp = build_execution_stamp(
            updated_cfg,
            total_games=summary["totalGames"],
            settled_games=summary["settledGames"],
            pending_games=summary["pendingGames"],
            last_settled_date=summary["lastSettledDate"],
        )
        self.storage.save_matrix("ncaab_games_input", matrix_10, source="ncaab_official_archive", stamp=stamp)
        summary["source"] = "ncaab_official"
        self.storage.save_json_artifact("ncaab_archive_summary", summary)
        return {"ok": True, "archiveSummary": summary, "step0Config": updated_cfg.to_dict()}

    def upload_games_file(self, file_bytes: bytes, filename: str) -> dict[str, Any]:
        if self.is_running():
            raise RuntimeError("پایپ‌لاین هم‌اکنون در حال اجراست؛ پس از پایان اجرای فعلی فایل بازی‌ها را آپلود کنید.")
        cur_cfg = self.storage.get_step0_config()
        games = parse_uploaded_games_bytes(file_bytes, filename, data_dir=self.storage.base_dir)
        matrix_10 = games_to_input_sheet_matrix(games)
        summary = _summarize_games_records(games, source_label=f"uploaded:{filename}", team_scope=cur_cfg.team_scope)
        seasons = summary["seasons"]
        updates: dict[str, Any] = {"inputSourceMode": "uploaded"}
        if seasons:
            updates["startSeason"] = seasons[0]
            updates["endSeason"] = seasons[-1]
        updated_cfg = self.storage.update_step0_config(updates)
        stamp = build_execution_stamp(
            updated_cfg,
            total_games=summary["totalGames"],
            settled_games=summary["settledGames"],
            pending_games=summary["pendingGames"],
            last_settled_date=summary["lastSettledDate"],
        )
        self.storage.save_matrix("ncaab_games_input", matrix_10, source=f"uploaded:{filename}", stamp=stamp)
        self.storage.save_json_artifact("ncaab_archive_summary", summary)
        return {"ok": True, "archiveSummary": summary, "step0Config": updated_cfg.to_dict()}

    def push_games_input_to_sheets(self) -> dict[str, Any]:
        if not self.storage.has_table("ncaab_games_input"):
            self.fetch_ncaab_archive()
        rows = self.storage.load_matrix("ncaab_games_input")
        if len(rows) < 2:
            raise RuntimeError("جدول داخلی NCAAB_Games_Input خالی است؛ ابتدا آرشیو NCAAB را دریافت یا آپلود کنید.")
        sheets_cfg = self.storage.get_sheets_settings()
        res = export_matrix_to_configured_sheet(
            sheets_cfg,
            "ncaab_games_input",
            rows,
            fixed_width=10,
            apply_season_scope=False,
            gid_recorder=self.storage.record_sheet_tab_gid,
        )
        return {"ok": True, "sheetResult": res, "rowsExported": len(rows) - 1}

    def pull_games_input_from_sheets(self) -> dict[str, Any]:
        if self.is_running():
            raise RuntimeError("پایپ‌لاین هم‌اکنون در حال اجراست؛ پس از اتمام، از شیت بخوانید.")
        cur_cfg = self.storage.get_step0_config()
        sheets_cfg = self.storage.get_sheets_settings()
        raw_rows = read_matrix_from_configured_sheet(
            sheets_cfg,
            "ncaab_games_input",
            col_range="A:J",
            gid_recorder=self.storage.record_sheet_tab_gid,
        )
        games = parse_input_sheet_matrix(raw_rows, data_dir=self.storage.base_dir)
        matrix_10 = games_to_input_sheet_matrix(games)
        summary = _summarize_games_records(games, source_label="google_sheets", team_scope=cur_cfg.team_scope)
        seasons = summary["seasons"]
        updates: dict[str, Any] = {"inputSourceMode": "google_sheets"}
        if seasons:
            updates["startSeason"] = seasons[0]
            updates["endSeason"] = seasons[-1]
        updated_cfg = self.storage.update_step0_config(updates)
        stamp = build_execution_stamp(
            updated_cfg,
            total_games=summary["totalGames"],
            settled_games=summary["settledGames"],
            pending_games=summary["pendingGames"],
            last_settled_date=summary["lastSettledDate"],
        )
        self.storage.save_matrix("ncaab_games_input", matrix_10, source="google_sheets", stamp=stamp)
        self.storage.save_json_artifact("ncaab_archive_summary", summary)
        return {"ok": True, "archiveSummary": summary, "step0Config": updated_cfg.to_dict()}

    # ---- 5-Season ESPN Boxscore + Live Roster/Injury Sync & Game-Roster Inspector (`PLAYER_J1`) ----

    def sync_rosters_and_recompute_player_j1(
        self,
        *,
        sync_sheets: bool = False,
        recompute_player_j1: bool = True,
        concurrency: int = 44,
        games_override: Sequence[NCAABGameRecord] | None = None,
        boxscore_fetcher: Callable[[str], dict[str, Any] | None] | None = None,
        espn_roster_fetcher: Callable[[str, str], dict[str, Any]] | None = None,
        espn_injuries_fetcher: Callable[[], dict[str, Any]] | None = None,
        wait: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self.is_running():
                raise RuntimeError("یک پردازش فعال هم‌اکنون در حال اجراست؛ لطفاً تا پایان آن صبر کنید.")
            cfg = self.storage.get_step0_config()
            job_id = f"rosters-sync-{uuid.uuid4().hex[:8]}"
            job: dict[str, Any] = {
                "jobId": job_id,
                "steps": ["ROSTERS_SYNC", *(["0", "1", "2", "3", "4"] if recompute_player_j1 else [])],
                "currentStep": "ROSTERS_SYNC",
                "status": "running",
                "leagueCode": "NCAAB",
                "teamScope": cfg.team_scope,
                "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
                "includePlayoffs": bool(cfg.include_playoffs),
                "gematriaMode": "PLAYER_J1",
                "activeModes": ["PLAYER_J1"],
                "conjunctionDeg": int(cfg.conjunction_deg),
                "bodiesMode": cfg.bodies_mode,
                "includeNode": bool(cfg.include_node),
                "includeChiron": bool(cfg.include_chiron),
                "importFromSheets": False,
                "exportToSheets": bool(sync_sheets),
                "startedAt": _utc_now(),
                "finishedAt": None,
                "durationMs": None,
                "error": None,
                "logs": [],
            }
            self._active_job = job

        result_holder: dict[str, Any] = {}

        def _worker() -> None:
            t0 = time.monotonic()
            from backend.pipeline.ncaab_player_rosters import sync_all_ncaab_rosters_and_injuries

            def log_fn(msg: str) -> None:
                self._append_log("PLAYER_J1", msg)

            try:
                cur_cfg = self.storage.get_step0_config()
                games = self._resolve_games_for_step0(
                    cur_cfg,
                    import_sheets=False,
                    games_override=games_override,
                    season_fetcher=None,
                    scoreboard_fetcher=None,
                    log_fn=log_fn,
                )
                roster_rep = sync_all_ncaab_rosters_and_injuries(
                    games,
                    data_dir=self.storage.base_dir,
                    concurrency=concurrency,
                    boxscore_fetcher=boxscore_fetcher,
                    espn_roster_fetcher=espn_roster_fetcher,
                    espn_injuries_fetcher=espn_injuries_fetcher,
                    log_fn=log_fn,
                )
                summary_artifact = {
                    "syncedAt": roster_rep["syncedAt"],
                    "boxscores": roster_rep["boxscores"],
                    "espnLive": roster_rep["espnLive"],
                }
                self.storage.save_json_artifact("roster_sync_summary", summary_artifact)

                audit_j1 = None
                export_j1 = None
                if recompute_player_j1:
                    log_fn("بازمحاسبه سریع حالت پنجم بازیکن‌محور PLAYER_J1 (معماری 12+1 با 360° Sky LUT)...")
                    completed_set: set[str] = set()
                    for sk in ("0", "1", "2", "3", "4"):
                        with self._lock:
                            if self._active_job and self._active_job["jobId"] == job_id:
                                self._active_job["currentStep"] = sk
                        self._execute_step(
                            sk,
                            import_sheets=False,
                            export_sheets=bool(sync_sheets),
                            completed_in_job=completed_set,
                            games_override=games,
                            modes_override=("PLAYER_J1",),
                        )
                        completed_set.add(sk)
                    audit_j1 = self.storage.load_json_artifact("audit_player_j1")
                    export_j1 = self.storage.load_json_artifact("export_summary_player_j1")

                dur_ms = int((time.monotonic() - t0) * 1000)
                payload_out = {
                    "ok": True,
                    "jobId": job_id,
                    "durationMs": dur_ms,
                    "rosterSync": roster_rep,
                    "rosterSyncSummary": self.get_roster_sync_summary(),
                    "recomputedPlayerJ1": bool(recompute_player_j1),
                    "syncedSheets": bool(sync_sheets),
                    "auditPlayerJ1": audit_j1,
                    "exportPlayerJ1": export_j1,
                }
                result_holder["result"] = payload_out
                with self._lock:
                    if self._active_job and self._active_job["jobId"] == job_id:
                        self._active_job["status"] = "success"
                        self._active_job["currentStep"] = None
                        self._active_job["finishedAt"] = _utc_now()
                        self._active_job["durationMs"] = dur_ms
            except Exception as exc:
                dur_ms = int((time.monotonic() - t0) * 1000)
                err_msg = format_pipeline_error(exc, context="PLAYER_J1 NCAAB Roster Sync")
                self._append_log("PLAYER_J1", f"خطا: {err_msg}")
                result_holder["error"] = exc
                with self._lock:
                    if self._active_job and self._active_job["jobId"] == job_id:
                        self._active_job["status"] = "error"
                        self._active_job["error"] = err_msg
                        self._active_job["finishedAt"] = _utc_now()
                        self._active_job["durationMs"] = dur_ms

        if wait:
            _worker()
            if "error" in result_holder:
                raise result_holder["error"]
            return result_holder["result"]

        t = threading.Thread(target=_worker, daemon=True, name=f"ncaab-rosters-sync-{job_id}")
        t.start()
        return {"ok": True, "job": dict(job), "rosterSyncSummary": self.get_roster_sync_summary()}

    def get_game_roster_inspection(self, game_id: str) -> dict[str, Any]:
        from backend.config import normalize_ascii_digits
        from backend.pipeline.player_j1_builder import build_player_j1_inspection_and_matrices

        clean_gid = normalize_ascii_digits(game_id).strip().lstrip("'")
        if not clean_gid:
            raise ValueError("پارامتر game_id الزامی است.")

        cfg = self.storage.get_step0_config()
        s0_rows: list[list[Any]] = []
        for sfx_cand in ("player_j1", "scenario_c", "tricode", "fullname", "scenario_b"):
            t_s0 = f"step0_planetary_{sfx_cand}"
            if self.storage.has_table(t_s0):
                s0_rows = self.storage.load_matrix(t_s0)
                break

        target_blk = None
        if len(s0_rows) >= 2:
            matched_s0 = [s0_rows[0], *[r for r in s0_rows[1:] if len(r) > 13 and str(r[13]).strip() == clean_gid]]
            if len(matched_s0) >= 2:
                blocks = extract_game_blocks_from_step0_and_step2(
                    matched_s0,
                    [],
                    gematria_mode="PLAYER_J1",
                )
                if blocks:
                    target_blk = blocks[0]

        if target_blk is None and self.storage.has_table("ncaab_games_input"):
            in_rows = self.storage.load_matrix("ncaab_games_input")
            games = parse_input_sheet_matrix(in_rows, data_dir=self.storage.base_dir)
            g_found = next((g for g in games if g.game_id == clean_gid), None)
            if g_found is not None:
                s0_single, _ = step0_planetary_hours.compute_step0_for_games([g_found], gematria_mode="PLAYER_J1")
                blocks = extract_game_blocks_from_step0_and_step2(s0_single, [], gematria_mode="PLAYER_J1")
                if blocks:
                    target_blk = blocks[0]

        if target_blk is None:
            raise KeyError(f"مسابقه‌ای با شناسه Game_ID={clean_gid!r} در دیتاست NCAAB یافت نشد.")

        insp = build_player_j1_inspection_and_matrices(
            target_blk,
            conjunction_deg=cfg.conjunction_deg,
            data_dir=self.storage.base_dir,
        )
        roster_out = dict(insp["gameRoster"])
        roster_out["homeChannelScores"] = insp["homeChannelScores"]
        roster_out["awayChannelScores"] = insp["awayChannelScores"]
        roster_out["netChannelScores"] = insp["netChannelScores"]
        return roster_out

    # ---- Initialize Workbench (All 21 `NCAAB_` Tabs) & 8.5M-Cell Guarded Sync ----

    def initialize_workbench(self) -> dict[str, Any]:
        cfg = self.storage.get_step0_config()
        sheets_cfg = self.storage.get_sheets_settings()
        tab_stats, audit_summary = self._collect_cached_tab_stats_and_audits()
        report = initialize_workbench_tabs(
            sheets_cfg,
            step0_cfg=cfg,
            tab_stats=tab_stats,
            audit_summary=audit_summary,
            gid_recorder=self.storage.record_sheet_tab_gid,
        )
        report["initializedAt"] = _utc_now()
        self.storage.save_json_artifact("last_workbench_init_report", report)
        return report

    def start_sync_all_sheets_job(self, *, wait: bool = False) -> dict[str, Any]:
        with self._lock:
            if self.is_running():
                raise RuntimeError("یک پردازش فعال هم‌اکنون در حال اجراست؛ لطفاً تا پایان آن صبر کنید.")
            cfg = self.storage.get_step0_config()
            sheets_cfg = self.storage.get_sheets_settings()
            primary_sid, _ = resolve_primary_spreadsheet_url(sheets_cfg)
            if not primary_sid:
                raise ValueError(
                    "شناسه Google Sheet خالی است؛ ابتدا لینک یا شناسه شیت اختصاصی NCAAB را در «تنظیم شیت‌ها» وارد و ذخیره کنید."
                )

            job_id = f"sheets-sync-{uuid.uuid4().hex[:8]}"
            job: dict[str, Any] = {
                "jobId": job_id,
                "steps": ["SHEETS_SYNC"],
                "currentStep": "SHEETS_SYNC",
                "status": "running",
                "leagueCode": "NCAAB",
                "teamScope": cfg.team_scope,
                "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
                "includePlayoffs": bool(cfg.include_playoffs),
                "gematriaMode": cfg.gematria_mode,
                "activeModes": list(cfg.active_modes),
                "conjunctionDeg": int(cfg.conjunction_deg),
                "bodiesMode": cfg.bodies_mode,
                "includeNode": bool(cfg.include_node),
                "includeChiron": bool(cfg.include_chiron),
                "importFromSheets": False,
                "exportToSheets": True,
                "startedAt": _utc_now(),
                "finishedAt": None,
                "durationMs": None,
                "error": None,
                "logs": [],
            }
            self._active_job = job

        if wait:
            self._run_sync_all_worker(job_id)
            return dict(self._active_job or job)

        t = threading.Thread(
            target=self._run_sync_all_worker,
            args=(job_id,),
            daemon=True,
            name=f"ncaab-sheets-sync-{job_id}",
        )
        t.start()
        return dict(job)

    def _run_sync_all_worker(self, job_id: str) -> None:
        t0 = time.monotonic()
        try:
            cfg = self.storage.get_step0_config()
            sheets_cfg = self.storage.get_sheets_settings()
            primary_mode = cfg.active_modes[0]
            p_sfx = mode_table_suffix(primary_mode)

            def log_fn(msg: str) -> None:
                self._append_log("SYNC", msg)

            required_tables = (
                "ncaab_games_input",
                f"step0_planetary_{p_sfx}",
                "ncaab_94col_tricode",
                "ncaab_113col_meta_tricode",
                "ncaab_94col_fullname",
                "ncaab_113col_meta_fullname",
                "ncaab_94col_scenario_b",
                "ncaab_113col_meta_scenario_b",
                "ncaab_94col_scenario_c",
                "ncaab_113col_meta_scenario_c",
                "ncaab_94col_player_j1",
                "ncaab_113col_meta_player_j1",
            )
            if not all(self.storage.has_table(t) for t in required_tables):
                log_fn("برخی جداول Parquet موجود نیستند؛ اجرای خودکار Step 0 تا Step 4 در حالت ALL (هر ۵ مدل)...")
                self.storage.update_step0_config({"gematriaMode": "ALL"})
                cfg = self.storage.get_step0_config()
                completed_set: set[str] = set()
                for sk in ("0", "1", "2", "3", "4"):
                    self._execute_step(
                        sk,
                        import_sheets=False,
                        export_sheets=False,
                        completed_in_job=completed_set,
                    )
                    completed_set.add(sk)
                primary_mode = cfg.active_modes[0]
                p_sfx = mode_table_suffix(primary_mode)

            sheets_cfg = self.storage.get_sheets_settings()
            tab_stats_init, audit_summary = self._collect_cached_tab_stats_and_audits()
            total_std_tabs = len(ORDERED_WORKBENCH_TAB_SPECS)
            log_fn(f"گام ۱: ساخت، مرتب‌سازی و اعمال فرمت Plain Text روی همه {total_std_tabs} تب NCAAB_...")
            init_rep = initialize_workbench_tabs(
                sheets_cfg,
                step0_cfg=cfg,
                tab_stats=tab_stats_init,
                audit_summary=audit_summary,
                gid_recorder=self.storage.record_sheet_tab_gid,
                log_fn=log_fn,
            )
            self.storage.save_json_artifact("last_workbench_init_report", init_rep)

            raw_sync_plan: list[tuple[str, str, int | None, bool]] = [
                ("ncaab_games_input", "ncaab_games_input", 10, False),
                ("step0", f"step0_planetary_{p_sfx}", None, True),
                ("step1_astro", f"astro_input_{p_sfx}", None, True),
                ("step1_header", f"astro_header_{p_sfx}", None, True),
                ("step2", f"aspects_{p_sfx}", None, True),
                ("step3_result", f"result_degree_{p_sfx}", None, True),
                ("step3_node", f"node_output_{p_sfx}", None, True),
                ("step4_narrow", f"narrow_search_copy_{p_sfx}", None, True),
                ("step_r4", f"master_75col_{p_sfx}", None, True),
                ("ncaab_94col_tricode", "ncaab_94col_tricode", 94, False),
                ("ncaab_113col_tricode", "ncaab_113col_meta_tricode", 113, False),
                ("ncaab_94col_fullname", "ncaab_94col_fullname", 94, False),
                ("ncaab_113col_fullname", "ncaab_113col_meta_fullname", 113, False),
                ("ncaab_94col_scenario_b", "ncaab_94col_scenario_b", 94, False),
                ("ncaab_113col_scenario_b", "ncaab_113col_meta_scenario_b", 113, False),
                ("ncaab_94col_scenario_c", "ncaab_94col_scenario_c", 94, False),
                ("ncaab_113col_scenario_c", "ncaab_113col_meta_scenario_c", 113, False),
                ("ncaab_94col_player_j1", "ncaab_94col_player_j1", 94, False),
                ("ncaab_113col_player_j1", "ncaab_113col_meta_player_j1", 113, False),
            ]

            candidate_matrices: dict[str, list[list[Any]]] = {}
            fixed_widths: dict[str, int | None] = {}
            for target_key, pq_table, fixed_w, season_scoped in raw_sync_plan:
                if not self.storage.has_table(pq_table):
                    continue
                rows = self.storage.load_matrix(pq_table)
                eff_rows = filter_intermediate_rows_by_season(target_key, rows, sheets_cfg) if season_scoped else rows
                candidate_matrices[target_key] = eff_rows
                fixed_widths[target_key] = fixed_w

            guard_plan = plan_safe_sheets_sync(
                candidate_matrices,
                seasons_ordered=cfg.seasons_list,
                team_scope=cfg.team_scope,
                safe_ceiling=GOOGLE_SHEETS_SAFE_CELL_CEILING,
            )
            if guard_plan["compactSyncApplied"]:
                log_fn(guard_plan["compactSyncReason"])
            else:
                log_fn(
                    f"گارد سقف سلول Google Sheets سبز است: {guard_plan['finalPlannedCells']:,} / {GOOGLE_SHEETS_SAFE_CELL_CEILING:,} سلول."
                )

            planned_matrices: dict[str, list[list[Any]]] = guard_plan["plannedMatrices"]
            ss_cache: dict[str, Any] = {}
            synced_tabs: list[dict[str, Any]] = []
            live_tab_stats: dict[str, dict[str, Any]] = {}

            for target_key, _pq_table, fixed_w, _season_scoped in raw_sync_plan:
                if target_key not in planned_matrices:
                    continue
                rows_to_write = planned_matrices[target_key]
                log_fn(f"سینک تب «{target_key}» ({len(rows_to_write):,} ردیف)...")
                res = export_matrix_to_configured_sheet(
                    sheets_cfg,
                    target_key,
                    rows_to_write,
                    fixed_width=fixed_widths.get(target_key, fixed_w),
                    apply_season_scope=False,
                    gid_recorder=self.storage.record_sheet_tab_gid,
                    ss_cache=ss_cache,
                    log_fn=log_fn,
                )
                now_ts = _utc_now()
                res["syncedAt"] = now_ts
                synced_tabs.append(res)
                live_tab_stats[target_key] = {
                    "colCount": res["colCount"],
                    "dataRows": res["dataRows"],
                    "syncedAt": now_ts,
                }
                time.sleep(0.35)

            dur_sec = round(time.monotonic() - t0, 3)
            sheets_cfg = self.storage.get_sheets_settings()
            total_input_games = live_tab_stats.get("ncaab_games_input", {}).get("dataRows", 0)
            total_uploader_games = live_tab_stats.get("ncaab_113col_player_j1", {}).get(
                "dataRows", live_tab_stats.get("ncaab_113col_tricode", {}).get("dataRows", 0)
            )
            total_narrow_games = live_tab_stats.get("step4_narrow", {}).get("dataRows", 0)

            log_res = append_run_log_entry(
                sheets_cfg,
                step_label=(
                    "Compact 5-Uploader Safe Sync (<8.5M Cells)"
                    if guard_plan["compactSyncApplied"]
                    else f"Full {total_std_tabs}-Tab NCAAB Workbench Sync"
                ),
                market_code="NCAAB",
                gematria_label=f"ALL_5_MODES · {cfg.team_scope} ({cfg.start_season}..{cfg.end_season})",
                source_rows=total_input_games,
                sheet1_rows=total_uploader_games,
                narrow_19_rows=total_narrow_games,
                duration_sec=dur_sec,
                gid_recorder=self.storage.record_sheet_tab_gid,
                ss_cache=ss_cache,
                log_fn=log_fn,
            )
            if log_res is not None:
                now_rl = _utc_now()
                live_tab_stats["run_log"] = {"colCount": 8, "dataRows": 1, "syncedAt": now_rl}
                synced_tabs.append(
                    {
                        **log_res,
                        "rowsWritten": 2,
                        "dataRows": 1,
                        "colCount": 8,
                        "cellsWritten": 16,
                        "plainTextColumns": [],
                        "seasonScoped": False,
                        "syncedAt": now_rl,
                    }
                )

            live_tab_stats["astro_workbench"] = {
                "colCount": len(WORKBENCH_INDEX_HEADERS),
                "dataRows": len(ORDERED_WORKBENCH_TAB_SPECS) + 1,
                "syncedAt": _utc_now(),
            }
            wb_matrix = build_astro_workbench_matrix(
                self.storage.get_sheets_settings(),
                step0_cfg=cfg,
                tab_stats=live_tab_stats,
                audit_summary=audit_summary,
                compact_sync_info=guard_plan,
            )
            wb_res = export_matrix_to_configured_sheet(
                self.storage.get_sheets_settings(),
                "astro_workbench",
                wb_matrix,
                fixed_width=len(WORKBENCH_INDEX_HEADERS),
                apply_season_scope=False,
                gid_recorder=self.storage.record_sheet_tab_gid,
                ss_cache=ss_cache,
                log_fn=log_fn,
            )
            wb_res["syncedAt"] = _utc_now()
            synced_tabs.insert(0, wb_res)

            primary_sid, primary_surl = resolve_primary_spreadsheet_url(self.storage.get_sheets_settings())
            total_rows_written = sum(int(t.get("rowsWritten") or 0) for t in synced_tabs)
            total_data_rows = sum(int(t.get("dataRows") or 0) for t in synced_tabs)
            total_cells_written = sum(int(t.get("cellsWritten") or 0) for t in synced_tabs)
            sync_report = {
                "ok": True,
                "primarySpreadsheetId": primary_sid,
                "primarySheetUrl": primary_surl,
                "serviceAccountEmail": get_service_account_email(),
                "teamScope": cfg.team_scope,
                "intermediateSyncScope": sheets_cfg.intermediate_sync_scope,
                "intermediateSyncSeason": sheets_cfg.intermediate_sync_season,
                "compactSyncApplied": bool(guard_plan["compactSyncApplied"]),
                "compactSyncReason": guard_plan["compactSyncReason"],
                "recentSeasonsKept": guard_plan["recentSeasonsKept"],
                "projectedFull21TabCells": guard_plan["projectedFull21TabCells"],
                "finalPlannedCells": guard_plan["finalPlannedCells"],
                "totalCellsWritten": total_cells_written,
                "safeCeilingCells": GOOGLE_SHEETS_SAFE_CELL_CEILING,
                "hardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
                "totalTabsSynced": len(synced_tabs),
                "skippedTabs": guard_plan["skippedTabs"],
                "totalRowsWritten": total_rows_written,
                "totalDataRowsWritten": total_data_rows,
                "durationSec": round(time.monotonic() - t0, 3),
                "syncedAt": _utc_now(),
                "tabs": synced_tabs,
            }
            self.storage.save_json_artifact("last_sheets_sync_report", sync_report)

            dur_ms = int((time.monotonic() - t0) * 1000)
            log_fn(
                f"همگام‌سازی {len(synced_tabs)} تب ({total_cells_written:,} سلول زیر سقف ۸.۵M) در {dur_ms:,}ms تکمیل شد."
            )
            with self._lock:
                if self._active_job and self._active_job["jobId"] == job_id:
                    self._active_job["status"] = "success"
                    self._active_job["currentStep"] = None
                    self._active_job["finishedAt"] = _utc_now()
                    self._active_job["durationMs"] = dur_ms
        except Exception as exc:
            dur_ms = int((time.monotonic() - t0) * 1000)
            err_msg = format_pipeline_error(exc, context="NCAAB Full Workbench Sync")
            self._append_log("SYNC", f"خطا: {err_msg}")
            with self._lock:
                if self._active_job and self._active_job["jobId"] == job_id:
                    self._active_job["status"] = "error"
                    self._active_job["error"] = err_msg
                    self._active_job["finishedAt"] = _utc_now()
                    self._active_job["durationMs"] = dur_ms

    # ---- Step 0 -> Step 4 Async Pipeline Execution ----

    def start_job(
        self,
        *,
        steps: list[str],
        step0_override: dict[str, Any] | None = None,
        import_from_sheets: bool = False,
        export_to_sheets: bool | None = None,
        wait: bool = False,
        games_override: Sequence[NCAABGameRecord] | None = None,
        season_fetcher: Callable[[str], dict[str, Any]] | None = None,
        scoreboard_fetcher: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        cleaned_steps = [str(s).strip().upper() for s in steps if str(s).strip().upper() in VALID_STEP_KEYS]
        if not cleaned_steps:
            raise ValueError(f"لیست مراحل معتبر نیست؛ مراحل مجاز: {VALID_STEP_KEYS}")

        with self._lock:
            if self.is_running():
                raise RuntimeError("یک پردازش فعال هم‌اکنون در حال اجراست؛ لطفاً تا پایان آن صبر کنید.")
            if step0_override:
                self.storage.update_step0_config(step0_override)
            cfg = self.storage.get_step0_config()
            resolved_export = (
                bool(self.storage.get_sheets_settings().export_to_sheets)
                if export_to_sheets is None
                else bool(export_to_sheets)
            )

            job_id = f"job-{uuid.uuid4().hex[:10]}"
            job: dict[str, Any] = {
                "jobId": job_id,
                "steps": cleaned_steps,
                "currentStep": cleaned_steps[0],
                "status": "running",
                "leagueCode": "NCAAB",
                "teamScope": cfg.team_scope,
                "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
                "includePlayoffs": bool(cfg.include_playoffs),
                "gematriaMode": cfg.gematria_mode,
                "activeModes": list(cfg.active_modes),
                "conjunctionDeg": int(cfg.conjunction_deg),
                "bodiesMode": cfg.bodies_mode,
                "includeNode": bool(cfg.include_node),
                "includeChiron": bool(cfg.include_chiron),
                "importFromSheets": bool(import_from_sheets),
                "exportToSheets": resolved_export,
                "startedAt": _utc_now(),
                "finishedAt": None,
                "durationMs": None,
                "error": None,
                "logs": [],
            }
            self._active_job = job

        if wait:
            self._run_worker(
                job_id,
                games_override=games_override,
                season_fetcher=season_fetcher,
                scoreboard_fetcher=scoreboard_fetcher,
            )
            return dict(self._active_job or job)

        t = threading.Thread(
            target=self._run_worker,
            args=(job_id,),
            kwargs={
                "games_override": games_override,
                "season_fetcher": season_fetcher,
                "scoreboard_fetcher": scoreboard_fetcher,
            },
            daemon=True,
            name=f"ncaab-astro-pipeline-{job_id}",
        )
        t.start()
        return dict(job)

    def _append_log(self, step_key: str | None, line: str, step_buf: list[str] | None = None) -> None:
        ts = time.strftime("%H:%M:%S", time.gmtime())
        prefix = f"[Step {step_key}] " if step_key is not None else ""
        formatted = f"[{ts}] {prefix}{line}"
        if step_buf is not None:
            step_buf.append(formatted)
        with self._lock:
            if self._active_job is not None:
                logs: list[str] = self._active_job["logs"]
                logs.append(formatted)
                if len(logs) > 900:
                    del logs[: len(logs) - 900]

    def _run_worker(
        self,
        job_id: str,
        *,
        games_override: Sequence[NCAABGameRecord] | None = None,
        season_fetcher: Callable[[str], dict[str, Any]] | None = None,
        scoreboard_fetcher: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        t0_job = time.monotonic()
        with self._lock:
            job = self._active_job
            assert job is not None and job["jobId"] == job_id
            steps = list(job["steps"])
            import_sheets = bool(job["importFromSheets"])
            export_sheets = bool(job["exportToSheets"])

        completed_in_job: set[str] = set()
        try:
            cfg = self.storage.get_step0_config()
            self._append_log(
                None,
                f"شروع پایپ‌لاین NCAAB ({cfg.start_season} تا {cfg.end_season}) | دامنه={cfg.team_scope} | مد={cfg.gematria_mode} "
                f"| ☉={cfg.conjunction_deg}° | اجرام={cfg.bodies_mode} | مراحل={steps} "
                f"| سینک شیت={'روشن' if export_sheets else 'خاموش (Parquet Safe Mode)'}",
            )
            for skey in steps:
                with self._lock:
                    if self._active_job:
                        self._active_job["currentStep"] = skey
                self._execute_step(
                    skey,
                    import_sheets=import_sheets,
                    export_sheets=export_sheets,
                    completed_in_job=completed_in_job,
                    games_override=games_override,
                    season_fetcher=season_fetcher,
                    scoreboard_fetcher=scoreboard_fetcher,
                )
                completed_in_job.add(skey)

            dur_ms = int((time.monotonic() - t0_job) * 1000)
            self._append_log(None, f"اجرای مراحل {steps} با موفقیت ۱۰۰٪ در {dur_ms:,}ms به پایان رسید.")
            with self._lock:
                if self._active_job:
                    self._active_job["status"] = "success"
                    self._active_job["currentStep"] = None
                    self._active_job["finishedAt"] = _utc_now()
                    self._active_job["durationMs"] = dur_ms
        except Exception as exc:
            dur_ms = int((time.monotonic() - t0_job) * 1000)
            err_msg = format_pipeline_error(exc)
            if not getattr(exc, "_step_logged", False):
                self._append_log(self._active_job.get("currentStep") if self._active_job else None, f"خطا: {err_msg}")
            with self._lock:
                if self._active_job:
                    self._active_job["status"] = "error"
                    self._active_job["error"] = err_msg
                    self._active_job["finishedAt"] = _utc_now()
                    self._active_job["durationMs"] = dur_ms

    def _resolve_games_for_step0(
        self,
        cfg: Step0Config,
        *,
        import_sheets: bool,
        games_override: Sequence[NCAABGameRecord] | None,
        season_fetcher: Callable[[str], dict[str, Any]] | None,
        scoreboard_fetcher: Callable[[], dict[str, Any]] | None,
        log_fn: Callable[[str], None],
    ) -> list[NCAABGameRecord]:
        sheets_cfg = self.storage.get_sheets_settings()
        rec_gid = self.storage.record_sheet_tab_gid

        if games_override is not None:
            games = list(games_override)
            matrix_10 = games_to_input_sheet_matrix(games)
            summary = _summarize_games_records(
                games, source_label="override", team_scope=cfg.team_scope, include_playoffs=cfg.include_playoffs
            )
            self.storage.save_matrix("ncaab_games_input", matrix_10, source="override")
            self.storage.save_json_artifact("ncaab_archive_summary", summary)
            return games

        if import_sheets or cfg.input_source_mode == "google_sheets":
            sid, tab_nm, _, _ = resolve_step_sheet_target_with_gid(sheets_cfg, "ncaab_games_input")
            if sid:
                log_fn(f"خواندن لیست بازی‌ها از تب Google Sheets ({tab_nm})...")
                sheet_rows = read_matrix_from_configured_sheet(
                    sheets_cfg,
                    "ncaab_games_input",
                    col_range="A:J",
                    gid_recorder=rec_gid,
                    log_fn=log_fn,
                )
                games = parse_input_sheet_matrix(sheet_rows, data_dir=self.storage.base_dir)
                matrix_10 = games_to_input_sheet_matrix(games)
                summary = _summarize_games_records(games, source_label="google_sheets", team_scope=cfg.team_scope)
                self.storage.save_matrix("ncaab_games_input", matrix_10, source="google_sheets")
                self.storage.save_json_artifact("ncaab_archive_summary", summary)
                return games
            if import_sheets:
                raise RuntimeError("شناسه Google Sheet برای خواندن تب NCAAB_Games_Input تنظیم نشده است.")

        if cfg.input_source_mode == "uploaded":
            if not self.storage.has_table("ncaab_games_input"):
                raise RuntimeError("حالت فایل آپلودی انتخاب شده اما جدول NCAAB_Games_Input خالی است.")
            return parse_input_sheet_matrix(self.storage.load_matrix("ncaab_games_input"), data_dir=self.storage.base_dir)

        wanted_seasons = set(cfg.seasons_list)
        if season_fetcher is None and self.storage.has_table("ncaab_games_input"):
            cached_summary = self.storage.load_json_artifact("ncaab_archive_summary")
            if (
                isinstance(cached_summary, dict)
                and cached_summary.get("source") == "ncaab_official"
                and str(cached_summary.get("teamScope") or "KALSHI_D1_MAJOR") == cfg.team_scope
                and bool(cached_summary.get("includePlayoffs")) == bool(cfg.include_playoffs)
                and wanted_seasons.issubset(set(cached_summary.get("seasons") or []))
            ):
                cached_rows = self.storage.load_matrix("ncaab_games_input")
                if len(cached_rows) >= 2:
                    all_cached = parse_input_sheet_matrix(cached_rows, data_dir=self.storage.base_dir)
                    filtered = [g for g in all_cached if g.season in wanted_seasons]
                    if filtered:
                        log_fn(
                            f"بارگذاری سریع {len(filtered):,} مسابقه از کش داخلی NCAAB_Games_Input "
                            f"({cfg.team_scope} · {cfg.start_season} تا {cfg.end_season})..."
                        )
                        return filtered

        games, summary = fetch_multi_season_ncaab_games(
            cfg.seasons_list,
            team_scope=cfg.team_scope,
            include_playoffs=cfg.include_playoffs,
            data_dir=self.storage.base_dir,
            season_fetcher=season_fetcher,
            scoreboard_fetcher=scoreboard_fetcher,
            log_fn=log_fn,
        )
        matrix_10 = games_to_input_sheet_matrix(games)
        summary["source"] = "ncaab_official"
        self.storage.save_matrix("ncaab_games_input", matrix_10, source="ncaab_official_archive")
        self.storage.save_json_artifact("ncaab_archive_summary", summary)
        return games

    def _execute_step(
        self,
        step_key: str,
        *,
        import_sheets: bool,
        export_sheets: bool,
        completed_in_job: set[str],
        games_override: Sequence[NCAABGameRecord] | None = None,
        season_fetcher: Callable[[str], dict[str, Any]] | None = None,
        scoreboard_fetcher: Callable[[], dict[str, Any]] | None = None,
        modes_override: tuple[str, ...] | None = None,
    ) -> None:
        t0 = time.monotonic()
        started_iso = _utc_now()
        step_buf: list[str] = []
        cfg = self.storage.get_step0_config()
        sheets_cfg = self.storage.get_sheets_settings()
        rec_gid = self.storage.record_sheet_tab_gid
        active_modes = tuple(modes_override) if modes_override else cfg.active_modes
        is_partial_mode_override = modes_override is not None
        primary_mode = active_modes[0]

        def log_fn(msg: str) -> None:
            self._append_log(step_key, msg, step_buf)

        self.storage.save_step_run(
            step_key,
            status="running",
            started_at=started_iso,
            message=f"در حال اجرای مرحله Step {step_key} برای {list(active_modes)}...",
        )

        rows_written = 0
        summary_msg = ""
        extra_meta: dict[str, Any] = {"modes": list(active_modes), "teamScope": cfg.team_scope, "byMode": {}}
        primary_stamp = build_execution_stamp(cfg, mode=primary_mode)

        try:
            if step_key == "0":
                games = self._resolve_games_for_step0(
                    cfg,
                    import_sheets=import_sheets,
                    games_override=games_override,
                    season_fetcher=season_fetcher,
                    scoreboard_fetcher=scoreboard_fetcher,
                    log_fn=log_fn,
                )
                if (
                    "PLAYER_J1" in active_modes
                    and games_override is None
                    and season_fetcher is None
                ):
                    from backend.pipeline.ncaab_player_rosters import sync_all_ncaab_rosters_and_injuries

                    log_fn("همگام‌سازی افزایشی باکس‌اسکورهای ۵ فصل ESPN و مصدومان زنده برای PLAYER_J1...")
                    roster_rep = sync_all_ncaab_rosters_and_injuries(
                        games,
                        data_dir=self.storage.base_dir,
                        log_fn=log_fn,
                    )
                    self.storage.save_json_artifact(
                        "roster_sync_summary",
                        {
                            "syncedAt": roster_rep["syncedAt"],
                            "boxscores": roster_rep["boxscores"],
                            "espnLive": roster_rep["espnLive"],
                        },
                    )
                for m_name in active_modes:
                    sfx = mode_table_suffix(m_name)
                    s0_rows, s0_stats = step0_planetary_hours.compute_step0_for_games(
                        games,
                        gematria_mode=m_name,
                        log_fn=log_fn,
                    )
                    m_stamp = build_execution_stamp(
                        cfg,
                        mode=m_name,
                        total_games=s0_stats["totalRows"],
                        settled_games=s0_stats["settledRows"],
                        pending_games=s0_stats["forwardRows"],
                        last_settled_date=s0_stats["lastSettledDate"],
                    )
                    self.storage.save_matrix(f"step0_planetary_{sfx}", s0_rows, source="step0", stamp=m_stamp)
                    extra_meta["byMode"][m_name] = s0_stats
                    if m_name == primary_mode:
                        rows_written = int(s0_stats["totalRows"])
                        primary_stamp = m_stamp

                p_stats = extra_meta["byMode"][primary_mode]
                summary_msg = (
                    f"{rows_written:,} مسابقه NCAAB ({p_stats['settledRows']:,} Final + {p_stats['forwardRows']:,} PENDING · {cfg.team_scope}) "
                    f"در حالت {' + '.join(active_modes)} محاسبه شد"
                )

            elif step_key == "1":
                for m_name in active_modes:
                    sfx = mode_table_suffix(m_name)
                    t_s0 = f"step0_planetary_{sfx}"
                    if import_sheets and "0" not in completed_in_job and m_name == primary_mode:
                        in_rows = read_matrix_from_configured_sheet(
                            sheets_cfg,
                            "step0",
                            gid_recorder=rec_gid,
                            log_fn=log_fn,
                        )
                        self.storage.save_matrix(t_s0, in_rows, source="google_sheets", stamp=primary_stamp)
                    else:
                        in_rows = self.storage.load_matrix(t_s0)
                    m_stamp = self.storage.get_table_stamp(t_s0) or build_execution_stamp(cfg, mode=m_name)
                    if len(in_rows) < 2:
                        raise RuntimeError(f"ورودی Step 1 ({t_s0}) خالی است؛ ابتدا Step 0 را اجرا کنید.")

                    astro_rows, header_rows, s1_stats = step1_geomantic.compute_step1(in_rows, log_fn=log_fn)
                    self.storage.save_matrix(f"astro_input_{sfx}", astro_rows, source="step1", stamp=m_stamp)
                    self.storage.save_matrix(f"astro_header_{sfx}", header_rows, source="step1", stamp=m_stamp)
                    extra_meta["byMode"][m_name] = s1_stats
                    if m_name == primary_mode:
                        rows_written = max(0, len(astro_rows) - 1)
                        primary_stamp = m_stamp

                summary_msg = f"Astro_Input و Astro_Header_Input برای {rows_written:,} مسابقه ({' + '.join(active_modes)}) ساخته شد"

            elif step_key == "2":
                rows_per_game = 1 + 10 + (1 if cfg.include_node else 0) + (1 if cfg.include_chiron else 0)
                for m_name in active_modes:
                    sfx = mode_table_suffix(m_name)
                    t_ai = f"astro_input_{sfx}"
                    t_ah = f"astro_header_{sfx}"
                    if import_sheets and "1" not in completed_in_job and m_name == primary_mode:
                        astro_rows = read_matrix_from_configured_sheet(
                            sheets_cfg, "step1_astro", gid_recorder=rec_gid, log_fn=log_fn
                        )
                        header_rows = read_matrix_from_configured_sheet(
                            sheets_cfg, "step1_header", gid_recorder=rec_gid, log_fn=log_fn
                        )
                    else:
                        astro_rows = self.storage.load_matrix(t_ai)
                        header_rows = self.storage.load_matrix(t_ah)
                    m_stamp = self.storage.get_table_stamp(t_ai) or build_execution_stamp(cfg, mode=m_name)
                    if len(astro_rows) < 2 or len(header_rows) < 2:
                        raise RuntimeError(f"ورودی Step 2 ({t_ai} / {t_ah}) خالی است؛ ابتدا Step 1 را اجرا کنید.")

                    aspect_rows, proc_games, errs, _ephem = step2_aspects.compute(
                        astro_rows,
                        header_rows,
                        include_node=cfg.include_node,
                        include_chiron=cfg.include_chiron,
                        log_fn=log_fn,
                    )
                    self.storage.save_matrix(f"aspects_{sfx}", aspect_rows, source="step2", stamp=m_stamp)
                    data_aspect_rows = max(0, len(aspect_rows) - 1)
                    extra_meta["byMode"][m_name] = {
                        "processedGames": proc_games,
                        "aspectRows": data_aspect_rows,
                        "skippedRows": len(errs),
                        "rowsPerGame": rows_per_game,
                    }
                    if m_name == primary_mode:
                        rows_written = data_aspect_rows
                        primary_stamp = m_stamp

                proc_g = extra_meta["byMode"][primary_mode]["processedGames"]
                summary_msg = (
                    f"{rows_written:,} ردیف زوایا، ASC/MC و Retro ({proc_g:,} بازی × {rows_per_game} ردیف · {cfg.bodies_mode}) محاسبه شد"
                )

            elif step_key == "3":
                for m_name in active_modes:
                    sfx = mode_table_suffix(m_name)
                    t_s0 = f"step0_planetary_{sfx}"
                    t_asp = f"aspects_{sfx}"
                    if import_sheets and "2" not in completed_in_job and m_name == primary_mode:
                        aspect_rows = read_matrix_from_configured_sheet(
                            sheets_cfg, "step2", gid_recorder=rec_gid, log_fn=log_fn
                        )
                    else:
                        aspect_rows = self.storage.load_matrix(t_asp)
                    s0_rows = self.storage.load_matrix(t_s0)
                    m_stamp = self.storage.get_table_stamp(t_asp) or build_execution_stamp(cfg, mode=m_name)
                    if len(aspect_rows) < 2 or len(s0_rows) < 2:
                        raise RuntimeError(f"ورودی Step 3 ({t_asp} / {t_s0}) خالی است؛ ابتدا Step 0 تا Step 2 را اجرا کنید.")

                    result_rows, node_rows = step3_result_degree.compute_step3(
                        aspect_rows,
                        conjunction_deg=cfg.conjunction_deg,
                        log_fn=log_fn,
                    )
                    blocks = extract_game_blocks_from_step0_and_step2(
                        s0_rows,
                        aspect_rows,
                        gematria_mode=m_name,
                    )
                    master_77, _r75_map, _meta_map = build_master_75col_for_games(
                        blocks,
                        conjunction_deg=cfg.conjunction_deg,
                        data_dir=self.storage.base_dir,
                    )

                    self.storage.save_matrix(f"result_degree_{sfx}", result_rows, source="step3", stamp=m_stamp)
                    self.storage.save_matrix(f"node_output_{sfx}", node_rows, source="step3", stamp=m_stamp)
                    self.storage.save_matrix(f"master_75col_{sfx}", master_77, source="step3", stamp=m_stamp)
                    extra_meta["byMode"][m_name] = {
                        "resultDegreeRows": max(0, len(result_rows) - 1),
                        "nodeOutputRows": max(0, len(node_rows) - 1),
                        "master75Rows": max(0, len(master_77) - 1),
                    }
                    if m_name == primary_mode:
                        rows_written = max(0, len(node_rows) - 1)
                        primary_stamp = m_stamp

                summary_msg = (
                    f"Node_Output ({rows_written:,}×۵۸) و Master_75Col کانال‌های B/C/D ({' + '.join(active_modes)}) ساخته شد"
                )

            elif step_key == "4":
                for m_name in active_modes:
                    sfx = mode_table_suffix(m_name)
                    t_s0 = f"step0_planetary_{sfx}"
                    t_asp = f"aspects_{sfx}"
                    t_node = f"node_output_{sfx}"

                    if import_sheets and "3" not in completed_in_job and m_name == primary_mode:
                        node_rows = read_matrix_from_configured_sheet(
                            sheets_cfg, "step3_node", gid_recorder=rec_gid, log_fn=log_fn
                        )
                    else:
                        node_rows = self.storage.load_matrix(t_node)
                    s0_rows = self.storage.load_matrix(t_s0)
                    aspect_rows = self.storage.load_matrix(t_asp)
                    m_stamp = self.storage.get_table_stamp(t_node) or build_execution_stamp(cfg, mode=m_name)

                    if len(node_rows) < 2 or len(s0_rows) < 2 or len(aspect_rows) < 2:
                        raise RuntimeError(
                            f"ورودی Step 4 ({t_node}) خالی است؛ ابتدا مراحل Step 0 تا Step 3 را اجرا کنید."
                        )

                    blocks = extract_game_blocks_from_step0_and_step2(
                        s0_rows,
                        aspect_rows,
                        gematria_mode=m_name,
                    )
                    _m77_init, row75_by_gid, meta_by_gid = build_master_75col_for_games(
                        blocks,
                        conjunction_deg=cfg.conjunction_deg,
                        data_dir=self.storage.base_dir,
                    )
                    s4_out = step4_decan_builder.compute_step4_and_merge_94col(
                        node_rows,
                        row75_by_gid,
                        meta_by_gid,
                        gematria_mode=m_name,
                        log_fn=log_fn,
                    )

                    narrow_21 = s4_out["narrowRows21"]
                    master_77_final = s4_out["masterRows77"]
                    master_75_pure = s4_out["masterRows75Pure"]
                    rows_94 = s4_out["rows94"]
                    rows_113_meta = s4_out["rows113Meta"]

                    self.storage.save_matrix(f"narrow_search_copy_{sfx}", narrow_21, source="step4", stamp=m_stamp)
                    self.storage.save_matrix(f"master_75col_{sfx}", master_77_final, source="step4", stamp=m_stamp)
                    self.storage.save_matrix(f"ncaab_94col_{sfx}", rows_94, source="step4", stamp=m_stamp)
                    self.storage.save_matrix(f"ncaab_113col_meta_{sfx}", rows_113_meta, source="step4", stamp=m_stamp)

                    audit_res = run_ncaab_auto_audit(self.storage, mode=m_name, log_fn=log_fn)
                    if not audit_res["allPassed"]:
                        failed_titles = [c["titleFa"] for c in audit_res["checks"] if not c["passed"]]
                        raise RuntimeError(
                            f"دروازه ممیزی ۶ شرطی ({m_name}) متوقف شد: {' | '.join(failed_titles)}"
                        )

                    mode_tag = mode_export_tag(m_name)
                    xlsx_fname = f"NCAAB_94COL_{mode_tag}.xlsx"
                    csv_94_fname = f"NCAAB_94COL_{mode_tag}.csv"
                    csv_meta_fname = f"NCAAB_94COL_{mode_tag}_WITH_META.csv"
                    pq_113_fname = f"NCAAB_113COL_UPLOADER_{mode_tag}.parquet"
                    pq_94_fname = f"NCAAB_94COL_{mode_tag}.parquet"

                    xlsx_bytes = export_ncaab_94col_xlsx(rows_94, rows_113_meta, master_75_pure, mode=m_name)
                    csv_94_bytes = export_ncaab_94col_csv(rows_94)
                    csv_meta_bytes = export_ncaab_94col_csv(rows_113_meta)

                    xlsx_path = self.storage.exports_dir / xlsx_fname
                    csv_94_path = self.storage.exports_dir / csv_94_fname
                    csv_meta_path = self.storage.exports_dir / csv_meta_fname
                    pq_113_path = self.storage.exports_dir / pq_113_fname
                    pq_94_path = self.storage.exports_dir / pq_94_fname

                    xlsx_path.write_bytes(xlsx_bytes)
                    csv_94_path.write_bytes(csv_94_bytes)
                    csv_meta_path.write_bytes(csv_meta_bytes)
                    pq_113_meta = write_clean_columnar_parquet(rows_113_meta, pq_113_path)
                    pq_94_meta = write_clean_columnar_parquet(rows_94, pq_94_path)

                    exp_summary = {
                        "gematriaMode": m_name,
                        "teamScope": cfg.team_scope,
                        "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
                        "bodiesMode": cfg.bodies_mode,
                        "conjunctionDeg": int(cfg.conjunction_deg),
                        "totalGames": s4_out["totalGames"],
                        "settledGames": s4_out["settledGames"],
                        "pendingGames": s4_out["pendingGames"],
                        "falseNaCount": s4_out["falseNaCount"],
                        "columnsCount": 94,
                        "uploaderColumnsCount": 113,
                        "xlsxFilename": xlsx_fname,
                        "xlsxPath": str(xlsx_path),
                        "xlsxSizeBytes": len(xlsx_bytes),
                        "csvFilename": csv_94_fname,
                        "csvPath": str(csv_94_path),
                        "csvWithMetaFilename": csv_meta_fname,
                        "csvWithMetaPath": str(csv_meta_path),
                        "parquet113Filename": pq_113_fname,
                        "parquet113Path": str(pq_113_path),
                        "parquet113SizeBytes": pq_113_meta["sizeBytes"],
                        "parquet94Filename": pq_94_fname,
                        "parquet94Path": str(pq_94_path),
                        "parquet94SizeBytes": pq_94_meta["sizeBytes"],
                        "builtAt": _utc_now(),
                    }
                    self.storage.save_json_artifact(f"export_summary_{sfx}", exp_summary)
                    if m_name == primary_mode:
                        if not is_partial_mode_override or self.storage.load_json_artifact("step_m2_summary") is None:
                            self.storage.save_json_artifact("step_m2_summary", exp_summary)
                        rows_written = int(s4_out["totalGames"])
                        primary_stamp = m_stamp

                    extra_meta["byMode"][m_name] = exp_summary

                twin_bench = compute_twin_accuracy_benchmark(self.storage)
                extra_meta["twinBenchmark"] = twin_bench

                # If export_sheets is enabled and a dedicated NCAAB spreadsheet is configured, execute 8.5M-cell guarded sync
                primary_sid, _ = resolve_primary_spreadsheet_url(sheets_cfg)
                if export_sheets and primary_sid and not is_partial_mode_override:
                    self._run_guarded_post_step4_sheets_sync(cfg, sheets_cfg, log_fn=log_fn)

                summary_msg = (
                    f"دیتاست نهایی ۹۴ و ۱۱۳ ستونی و Parquet فاز ۲ ({rows_written:,} بازی · ۶/۶ ممیزی سبز · {' + '.join(active_modes)}) آماده است"
                )
                if export_sheets and primary_sid and not is_partial_mode_override:
                    summary_msg += " + سینک امن Google Sheets (با گارد سقف ۸.۵M سلول)"

            else:
                raise ValueError(f"کلید مرحله ناشناخته است: {step_key}")

            dur_ms = int((time.monotonic() - t0) * 1000)
            log_fn(f"تکمیل در {dur_ms:,}ms — {summary_msg}")
            self.storage.write_step_logs(step_key, step_buf)
            self.storage.save_step_run(
                step_key,
                status="success",
                started_at=started_iso,
                finished_at=_utc_now(),
                duration_ms=dur_ms,
                rows_written=rows_written,
                message=summary_msg,
                error=None,
                stamp=primary_stamp,
                extra=extra_meta,
            )
        except Exception as exc:
            dur_ms = int((time.monotonic() - t0) * 1000)
            err_msg = format_pipeline_error(exc, context=f"Step {step_key}")
            log_fn(f"خطا پس از {dur_ms:,}ms: {err_msg}")
            self.storage.write_step_logs(step_key, step_buf)
            self.storage.save_step_run(
                step_key,
                status="error",
                started_at=started_iso,
                finished_at=_utc_now(),
                duration_ms=dur_ms,
                rows_written=rows_written or None,
                message=None,
                error=err_msg,
                stamp=primary_stamp,
                extra=extra_meta,
            )
            setattr(exc, "_step_logged", True)
            raise

    def _run_guarded_post_step4_sheets_sync(
        self,
        cfg: Step0Config,
        sheets_cfg: Any,
        *,
        log_fn: Callable[[str], None],
    ) -> None:
        p_sfx = mode_table_suffix(cfg.active_modes[0])
        raw_plan: list[tuple[str, str, int | None, bool]] = [
            ("ncaab_games_input", "ncaab_games_input", 10, False),
            ("step0", f"step0_planetary_{p_sfx}", None, True),
            ("step1_astro", f"astro_input_{p_sfx}", None, True),
            ("step1_header", f"astro_header_{p_sfx}", None, True),
            ("step2", f"aspects_{p_sfx}", None, True),
            ("step3_result", f"result_degree_{p_sfx}", None, True),
            ("step3_node", f"node_output_{p_sfx}", None, True),
            ("step4_narrow", f"narrow_search_copy_{p_sfx}", None, True),
            ("step_r4", f"master_75col_{p_sfx}", None, True),
        ]
        for m_name in cfg.active_modes:
            sfx = mode_table_suffix(m_name)
            raw_plan.append((f"ncaab_94col_{sfx}", f"ncaab_94col_{sfx}", 94, False))
            raw_plan.append((f"ncaab_113col_{sfx}", f"ncaab_113col_meta_{sfx}", 113, False))

        cand_mats: dict[str, list[list[Any]]] = {}
        fixed_w_map: dict[str, int | None] = {}
        for tk, pq_tbl, fw, sc in raw_plan:
            if self.storage.has_table(pq_tbl):
                r = self.storage.load_matrix(pq_tbl)
                cand_mats[tk] = filter_intermediate_rows_by_season(tk, r, sheets_cfg) if sc else r
                fixed_w_map[tk] = fw

        guard = plan_safe_sheets_sync(
            cand_mats,
            seasons_ordered=cfg.seasons_list,
            team_scope=cfg.team_scope,
            safe_ceiling=GOOGLE_SHEETS_SAFE_CELL_CEILING,
        )
        if guard["compactSyncApplied"]:
            log_fn(guard["compactSyncReason"])
        ss_cache: dict[str, Any] = {}
        for tk, mat in guard["plannedMatrices"].items():
            export_matrix_to_configured_sheet(
                sheets_cfg,
                tk,
                mat,
                fixed_width=fixed_w_map.get(tk),
                apply_season_scope=False,
                gid_recorder=self.storage.record_sheet_tab_gid,
                ss_cache=ss_cache,
                log_fn=log_fn,
            )


orchestrator = NCAABPipelineOrchestrator()
