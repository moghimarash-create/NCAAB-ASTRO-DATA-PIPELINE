"""FastAPI Entrypoint for NCAAB-ASTRO-DATA-PIPELINE (Multi-Season 94-Col & 113-Col NCAA Division I Dataset Builder).

Endpoints:
- `GET  /api/health` & `GET /api/healthz` (Railway healthcheck + Red Rule #0 Parquet Safe Mode verification)
- `GET  /api/overview` (Complete pipeline state across Step 0 -> Step 4, all 5 modes & Scope Selector)
- `GET  /api/export/status` & `GET /api/export/parquet/{mode}` (Fast Read-Only Phase 2 Parquet export for `NCAAB-FILTER-PRIORITY`)
- `GET  /api/ncaab/teams` (365 D1 teams, 150 `KALSHI_D1_MAJOR` teams, EnglishGem A=1..T=400 & neutral venues)
- `POST /api/ncaab/fetch-archive` (Fetch 5-season ESPN D1 scoreboard `groups=50` with Scope Selector)
- `POST /api/ncaab/sync-rosters` & `GET /api/ncaab/game-roster` (5-season resumable ESPN boxscores + live injuries for `PLAYER_J1`)
- `POST /api/ncaab/upload-games`, `POST /api/ncaab/sheets/push-input`, `POST /api/ncaab/sheets/pull-input`
- `PUT  /api/config/step0`, `GET/PUT /api/settings/sheets`, `POST /api/settings/sheets/initialize-workbench`, `POST /api/settings/sheets/sync-all`
- `POST /api/pipeline/run`, `GET /api/pipeline/status`, `GET /api/pipeline/steps/{step_key}/logs`
- `GET  /api/table/{table_name}`, `GET /api/resonance/game-matrix`, `POST /api/merger/audit`
- `GET  /api/merger/download-xlsx` & `GET /api/merger/download-csv`
- `/` (Static built React Persian RTL/LTR SPA from `frontend/dist`)
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import (
    CONCRETE_GEMATRIA_MODES,
    CURRENT_SEASON_BOUNDARY_ISO,
    EPHE_DIR,
    FRONTEND_DIST_DIR,
    GOOGLE_SHEETS_HARD_CELL_LIMIT,
    GOOGLE_SHEETS_SAFE_CELL_CEILING,
    INTERMEDIATE_SHEET_TARGETS,
    PORT,
    get_service_account_email,
    has_service_account,
    normalize_concrete_gematria_mode,
)
from backend.db.storage import LocalStorage, write_clean_columnar_parquet
from backend.db.storage import storage as default_storage
from backend.json_sanitizer import SafeJSONResponse
from backend.merger.audit_and_merge import (
    compute_twin_accuracy_benchmark,
    export_ncaab_94col_csv,
    export_ncaab_94col_xlsx,
    mode_export_tag,
    mode_table_suffix,
    run_ncaab_auto_audit,
)
from backend.orchestrator import NCAABPipelineOrchestrator
from backend.orchestrator import orchestrator as default_orchestrator
from backend.pipeline.ncaab_gematria import ENGLISH_GEM_TABLE
from backend.pipeline.ncaab_venues import (
    KALSHI_D1_MAJOR_TRICODES,
    NCAAB_D1_TEAMS,
    NEUTRAL_VENUES_REGISTRY,
    list_all_d1_teams_audit,
)
from backend.pipeline.player_j1_builder import build_player_j1_inspection_and_matrices
from backend.resonance.engine import (
    build_30_cell_matrix_for_game,
    build_differential_30_cell_matrices_for_game,
    extract_game_blocks_from_step0_and_step2,
)
from backend.resonance.steps_r0_r4 import MASTER_COLUMNS_META
from backend.sheets_sync.sync import (
    export_matrix_to_configured_sheet,
    format_pipeline_error,
    read_matrix_from_configured_sheet,
    resolve_primary_spreadsheet_url,
    resolve_step_sheet_target_with_gid,
)

_PER_MODE_TABLE_BASES: tuple[str, ...] = (
    "step0_planetary",
    "astro_input",
    "astro_header",
    "aspects",
    "result_degree",
    "node_output",
    "narrow_search_copy",
    "master_75col",
    "ncaab_94col",
    "ncaab_113col_meta",
)

ALLOWED_PARQUET_TABLES: frozenset[str] = frozenset(
    {
        "ncaab_games_input",
        *(
            f"{base}_{sfx}"
            for sfx in ("tricode", "fullname", "scenario_b", "scenario_c", "player_j1")
            for base in _PER_MODE_TABLE_BASES
        ),
    }
)

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
_PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"


def _resolve_sheet_target_table(target_key: str, mode: str) -> str | None:
    sfx = mode_table_suffix(mode)
    mapping = {
        "ncaab_games_input": "ncaab_games_input",
        "nba_games_input": "ncaab_games_input",
        "step0": f"step0_planetary_{sfx}",
        "step1_astro": f"astro_input_{sfx}",
        "step1_header": f"astro_header_{sfx}",
        "step2": f"aspects_{sfx}",
        "step3_result": f"result_degree_{sfx}",
        "step3_node": f"node_output_{sfx}",
        "step4_narrow": f"narrow_search_copy_{sfx}",
        "step_r4": f"master_75col_{sfx}",
        "step4_master75": f"master_75col_{sfx}",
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
    return mapping.get(target_key)


class FetchArchiveRequest(BaseModel):
    startSeason: str | None = None
    endSeason: str | None = None
    teamScope: str | None = None
    includePlayoffs: bool | None = None


class SyncRostersRequest(BaseModel):
    sync_sheets: bool | None = None
    syncSheets: bool | None = None
    recompute_player_j1: bool | None = None
    recomputePlayerJ1: bool | None = None
    wait: bool | None = None


class PipelineRunRequest(BaseModel):
    stepKey: str | None = None
    steps: list[str] | None = None
    runGroup: str | None = None
    step0Config: dict[str, Any] | None = None
    importFromSheets: bool = False
    exportToSheets: bool | None = None
    wait: bool = False


def create_app(data_dir: Path | str | None = None) -> FastAPI:
    st = LocalStorage(data_dir) if data_dir is not None else default_storage
    orch = NCAABPipelineOrchestrator(st) if data_dir is not None else default_orchestrator

    application = FastAPI(
        title="NCAAB-ASTRO-DATA-PIPELINE API",
        version="1.0.0",
        description="Isolated Multi-Season 94-Column & 113-Column Astrological, Geomantic & Resonance Dataset Builder for NCAA Men's Basketball Division I",
        default_response_class=SafeJSONResponse,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health")
    @application.get("/api/healthz")
    async def health() -> dict[str, Any]:
        cfg = st.get_step0_config()
        sheets_cfg = st.get_sheets_settings()
        primary_sid, primary_surl = resolve_primary_spreadsheet_url(sheets_cfg)
        sa_email = get_service_account_email()
        return {
            "ok": True,
            "status": "ok",
            "service": "ncaab-astro-data-pipeline",
            "version": "1.0.0",
            "port": PORT,
            "dataDir": str(st.base_dir),
            "sheetsConfigPath": str(st.sheets_config_path),
            "parquetSafeModeDefault": True,
            "exportToSheets": bool(sheets_cfg.export_to_sheets),
            "parquetSafeModeActive": not bool(sheets_cfg.export_to_sheets),
            "sheetsMode": sheets_cfg.mode,
            "intermediateSyncScope": sheets_cfg.intermediate_sync_scope,
            "intermediateSyncSeason": sheets_cfg.intermediate_sync_season,
            "googleSheetsSafeCeilingCells": GOOGLE_SHEETS_SAFE_CELL_CEILING,
            "googleSheetsHardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
            "hasConfiguredWorkbenchSheet": bool(primary_sid),
            "primarySheetId": primary_sid,
            "primarySheetUrl": primary_surl,
            "leagueCode": "NCAAB",
            "currentSeasonBoundary": CURRENT_SEASON_BOUNDARY_ISO,
            "teamScope": cfg.team_scope,
            "seasonsLabel": f"{cfg.start_season}..{cfg.end_season}",
            "includePlayoffs": bool(cfg.include_playoffs),
            "gematriaMode": cfg.gematria_mode,
            "activeModes": list(cfg.active_modes),
            "conjunctionDeg": int(cfg.conjunction_deg),
            "bodiesMode": cfg.bodies_mode,
            "includeNode": bool(cfg.include_node),
            "includeChiron": bool(cfg.include_chiron),
            "excludeChiron": bool(cfg.exclude_chiron),
            "hasServiceAccount": has_service_account(),
            "serviceAccountEmail": sa_email,
            "client_email": sa_email,
            "epheChironReady": (EPHE_DIR / "seas_18.se1").exists(),
            "frontendBuilt": (FRONTEND_DIST_DIR / "index.html").exists(),
        }

    @application.get("/api/overview")
    async def get_overview() -> dict[str, Any]:
        return await asyncio.to_thread(orch.get_overview)

    # ---- Phase 2 Direct Read-Only Parquet Export Endpoints (`NCAAB-FILTER-PRIORITY`) ----

    @application.get("/api/export/status")
    async def get_export_status_endpoint() -> dict[str, Any]:
        return await asyncio.to_thread(orch.get_export_status)

    @application.get("/api/export/parquet/{mode}")
    async def export_parquet_by_mode_endpoint(
        mode: str,
        variant: str = Query(default="113col", description="113col (default uploader with Is_Neutral_Site) | 94col | raw_matrix"),
    ) -> Response:
        raw_up = str(mode or "").strip().upper().replace("-", "_").replace(" ", "_")
        allowed_aliases = {
            "TRICODE", "TRI",
            "FULL_NAME", "FULLNAME", "FULL",
            "SCENARIO_B", "SCENARIOB",
            "SCENARIO_C", "SCENARIOC",
            "PLAYER_J1", "PLAYERJ1", "J1",
        }
        if raw_up not in allowed_aliases:
            raise HTTPException(
                status_code=400,
                detail=f"مد نامعتبر ({mode!r})؛ مقادیر مجاز: TRICODE, FULL_NAME, SCENARIO_B, SCENARIO_C, PLAYER_J1",
            )
        canon_mode = normalize_concrete_gematria_mode(raw_up, "TRICODE")
        sfx = mode_table_suffix(canon_mode)
        m_tag = mode_export_tag(canon_mode)
        var_low = str(variant or "113col").strip().lower()

        is_94 = var_low in ("94", "94col", "94_col")
        is_raw = var_low in ("raw", "raw_matrix", "matrix")
        src_table = f"ncaab_94col_{sfx}" if is_94 else f"ncaab_113col_meta_{sfx}"

        if not st.has_table(src_table):
            raise HTTPException(
                status_code=404,
                detail=f"دیتاست Parquet حالت {canon_mode} ({src_table}) هنوز تولید نشده است؛ ابتدا Step 0 تا Step 4 را اجرا کنید.",
            )

        if is_raw:
            raw_pq_path = st.parquet_path(src_table)
            dl_name = f"{src_table}_raw.parquet"
            return FileResponse(
                str(raw_pq_path),
                media_type=_PARQUET_MEDIA_TYPE,
                filename=dl_name,
            )

        clean_fname = f"NCAAB_94COL_{m_tag}.parquet" if is_94 else f"NCAAB_113COL_UPLOADER_{m_tag}.parquet"
        clean_path = st.exports_dir / clean_fname

        if not clean_path.is_file():
            def _materialize() -> Path:
                rows = st.load_matrix(src_table)
                write_clean_columnar_parquet(rows, clean_path)
                return clean_path

            await asyncio.to_thread(_materialize)

        return FileResponse(
            str(clean_path),
            media_type=_PARQUET_MEDIA_TYPE,
            filename=clean_fname,
        )

    # ---- NCAAB Teams, Archive, Boxscores & Live Injuries Endpoints ----

    @application.get("/api/ncaab/teams")
    @application.get("/api/nba/teams")
    async def get_ncaab_teams_reference(scope: str = Query(default="FULL_D1_ALL")) -> dict[str, Any]:
        seen_neutral: set[str] = set()
        neutral_list: list[dict[str, Any]] = []
        for _k, (n_name, n_city, n_state, n_lat, n_lon, n_tz) in NEUTRAL_VENUES_REGISTRY.items():
            dedup = f"{n_name}|{n_city}"
            if dedup in seen_neutral:
                continue
            seen_neutral.add(dedup)
            neutral_list.append(
                {
                    "arena_name": n_name,
                    "arena_city": n_city,
                    "arena_state": n_state,
                    "lat": n_lat,
                    "lon": n_lon,
                    "tz": n_tz,
                }
            )
        teams_list = list_all_d1_teams_audit(scope=scope)
        return {
            "ok": True,
            "leagueCode": "NCAAB",
            "totalD1Teams": len(NCAAB_D1_TEAMS),
            "kalshiMajorTeamsCount": len(KALSHI_D1_MAJOR_TRICODES),
            "returnedTeamsCount": len(teams_list),
            "englishGemTable": dict(ENGLISH_GEM_TABLE),
            "teams": teams_list,
            "neutralVenues": neutral_list,
        }

    @application.post("/api/ncaab/fetch-archive")
    @application.post("/api/nba/fetch-archive")
    async def fetch_ncaab_archive_endpoint(req: FetchArchiveRequest) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(
                orch.fetch_ncaab_archive,
                start_season=req.startSeason,
                end_season=req.endSeason,
                team_scope=req.teamScope,
                include_playoffs=req.includePlayoffs,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/ncaab/sync-rosters")
    @application.post("/api/nba/sync-rosters")
    async def sync_ncaab_rosters_endpoint(
        payload: SyncRostersRequest | None = None,
        sync_sheets: bool = Query(default=False),
        recompute_player_j1: bool = Query(default=True),
        wait: bool = Query(default=True),
    ) -> dict[str, Any]:
        eff_sync = bool(sync_sheets)
        eff_recomp = bool(recompute_player_j1)
        eff_wait = bool(wait)
        if payload is not None:
            if payload.sync_sheets is not None:
                eff_sync = bool(payload.sync_sheets)
            elif payload.syncSheets is not None:
                eff_sync = bool(payload.syncSheets)
            if payload.recompute_player_j1 is not None:
                eff_recomp = bool(payload.recompute_player_j1)
            elif payload.recomputePlayerJ1 is not None:
                eff_recomp = bool(payload.recomputePlayerJ1)
            if payload.wait is not None:
                eff_wait = bool(payload.wait)
        try:
            return await asyncio.to_thread(
                orch.sync_rosters_and_recompute_player_j1,
                sync_sheets=eff_sync,
                recompute_player_j1=eff_recomp,
                wait=eff_wait,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.get("/api/ncaab/game-roster")
    @application.get("/api/nba/game-roster")
    async def get_ncaab_game_roster_endpoint(
        game_id: str | None = Query(default=None),
        gameId: str | None = Query(default=None),
    ) -> dict[str, Any]:
        gid = (game_id or gameId or "").strip()
        if not gid:
            raise HTTPException(status_code=400, detail="پارامتر game_id الزامی است.")
        try:
            return await asyncio.to_thread(orch.get_game_roster_inspection, gid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc.args[0] if exc.args else exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/ncaab/upload-games")
    @application.post("/api/nba/upload-games")
    async def upload_ncaab_games_endpoint(file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            raw = await file.read()
            return await asyncio.to_thread(orch.upload_games_file, raw, file.filename or "NCAAB_Games_Input.csv")
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/ncaab/sheets/push-input")
    @application.post("/api/nba/sheets/push-input")
    async def push_ncaab_input_to_sheets() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(orch.push_games_input_to_sheets)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.post("/api/ncaab/sheets/pull-input")
    @application.post("/api/nba/sheets/pull-input")
    async def pull_ncaab_input_from_sheets() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(orch.pull_games_input_from_sheets)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.get("/api/resonance/columns")
    async def get_resonance_columns() -> dict[str, Any]:
        return {"ok": True, "totalColumns": len(MASTER_COLUMNS_META), "columns": list(MASTER_COLUMNS_META)}

    @application.put("/api/config/step0")
    async def update_step0_config(payload: dict[str, Any]) -> dict[str, Any]:
        if orch.is_running():
            raise HTTPException(status_code=409, detail="پایپ‌لاین هم‌اکنون در حال اجراست؛ پس از اتمام، تنظیمات را تغییر دهید.")
        try:
            updated = await asyncio.to_thread(st.update_step0_config, payload)
            return {"ok": True, "step0Config": updated.to_dict()}
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/api/settings/sheets")
    async def get_sheets_settings() -> dict[str, Any]:
        sa_email = get_service_account_email()
        ss = st.get_sheets_settings()
        primary_sid, primary_surl = resolve_primary_spreadsheet_url(ss)
        last_init = st.load_json_artifact("last_workbench_init_report")
        last_sync = st.load_json_artifact("last_sheets_sync_report")
        return {
            "ok": True,
            "dataDir": str(st.base_dir),
            "sheetsConfigPath": str(st.sheets_config_path),
            "parquetSafeModeDefault": True,
            "exportToSheets": bool(ss.export_to_sheets),
            "parquetSafeModeActive": not bool(ss.export_to_sheets),
            "googleSheetsSafeCeilingCells": GOOGLE_SHEETS_SAFE_CELL_CEILING,
            "googleSheetsHardLimitCells": GOOGLE_SHEETS_HARD_CELL_LIMIT,
            "primarySheetId": primary_sid,
            "primarySheetUrl": primary_surl,
            "hasServiceAccount": has_service_account(),
            "serviceAccountEmail": sa_email,
            "client_email": sa_email,
            "sheetsSettings": ss.to_dict(),
            "lastWorkbenchInitReport": last_init if isinstance(last_init, dict) else None,
            "lastSheetsSyncReport": last_sync if isinstance(last_sync, dict) else None,
        }

    @application.put("/api/settings/sheets")
    async def update_sheets_settings(payload: dict[str, Any]) -> dict[str, Any]:
        updated = await asyncio.to_thread(st.update_sheets_settings, payload)
        primary_sid, primary_surl = resolve_primary_spreadsheet_url(updated)
        return {
            "ok": True,
            "dataDir": str(st.base_dir),
            "sheetsConfigPath": str(st.sheets_config_path),
            "exportToSheets": bool(updated.export_to_sheets),
            "parquetSafeModeActive": not bool(updated.export_to_sheets),
            "primarySheetId": primary_sid,
            "primarySheetUrl": primary_surl,
            "sheetsSettings": updated.to_dict(),
        }

    @application.post("/api/settings/sheets/initialize-workbench")
    async def initialize_workbench_endpoint(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            if isinstance(payload, dict) and payload:
                inner = payload.get("sheetsSettings") if isinstance(payload.get("sheetsSettings"), dict) else payload
                if isinstance(inner, dict) and inner:
                    await asyncio.to_thread(st.update_sheets_settings, inner)
            report = await asyncio.to_thread(orch.initialize_workbench)
            return {"ok": True, "report": report}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.post("/api/settings/sheets/sync-all")
    async def sync_all_sheets_endpoint(
        payload: dict[str, Any] | None = None,
        wait: bool = Query(default=False),
    ) -> dict[str, Any]:
        try:
            effective_wait = bool(wait)
            if isinstance(payload, dict) and payload:
                if isinstance(payload.get("wait"), bool):
                    effective_wait = bool(payload["wait"])
                inner = payload.get("sheetsSettings") if isinstance(payload.get("sheetsSettings"), dict) else None
                if isinstance(inner, dict) and inner:
                    await asyncio.to_thread(st.update_sheets_settings, inner)
            job = await asyncio.to_thread(orch.start_sync_all_sheets_job, wait=effective_wait)
            last_sync = st.load_json_artifact("last_sheets_sync_report") if effective_wait else None
            return {
                "ok": True,
                "job": job,
                "syncReport": last_sync if isinstance(last_sync, dict) else None,
            }
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.get("/api/settings/sheets/sync-report")
    async def get_sheets_sync_report() -> dict[str, Any]:
        last_init = st.load_json_artifact("last_workbench_init_report")
        last_sync = st.load_json_artifact("last_sheets_sync_report")
        return {
            "ok": True,
            "sheetsConfigPath": str(st.sheets_config_path),
            "activeJob": orch.get_active_job(),
            "lastWorkbenchInitReport": last_init if isinstance(last_init, dict) else None,
            "lastSheetsSyncReport": last_sync if isinstance(last_sync, dict) else None,
        }

    @application.post("/api/pipeline/run")
    async def run_pipeline(req: PipelineRunRequest) -> dict[str, Any]:
        grp = (req.runGroup or "").strip().upper()
        if grp in ("ALL", "TAB1", "STEP0_TO_4", "ORCHESTRATOR"):
            steps = ["0", "1", "2", "3", "4"]
        elif req.steps:
            steps = [str(s).strip().upper() for s in req.steps]
        elif req.stepKey:
            steps = [str(req.stepKey).strip().upper()]
        else:
            raise HTTPException(status_code=400, detail="باید stepKey، steps یا runGroup مشخص شود.")

        try:
            job = await asyncio.to_thread(
                orch.start_job,
                steps=steps,
                step0_override=req.step0Config,
                import_from_sheets=req.importFromSheets,
                export_to_sheets=req.exportToSheets,
                wait=req.wait,
            )
            return {"ok": True, "job": job}
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/api/status")
    @application.get("/api/pipeline/status")
    async def get_pipeline_status() -> dict[str, Any]:
        audits: dict[str, Any] = {}
        exports: dict[str, Any] = {}
        for m_name in CONCRETE_GEMATRIA_MODES:
            sfx = mode_table_suffix(m_name)
            aud = st.load_json_artifact(f"audit_{sfx}")
            if isinstance(aud, dict) and isinstance(aud.get("checks"), list):
                audits[m_name] = aud
            exp = st.load_json_artifact(f"export_summary_{sfx}")
            if isinstance(exp, dict) and isinstance(exp.get("totalGames"), int):
                exports[m_name] = exp
        return {
            "ok": True,
            "activeJob": orch.get_active_job(),
            "stepRuns": st.get_step_runs() or {},
            "tables": st.list_dataset_meta() or {},
            "auditsByMode": audits,
            "exportsByMode": exports,
            "exportStatus": orch.get_export_status(),
            "twinBenchmark": st.load_json_artifact("twin_accuracy_benchmark"),
            "lastSheetsSyncReport": st.load_json_artifact("last_sheets_sync_report"),
        }

    @application.get("/api/pipeline/steps/{step_key}/logs")
    async def get_step_logs(
        step_key: str,
        max_lines: int = Query(default=400, ge=10, le=2000),
    ) -> dict[str, Any]:
        lines = await asyncio.to_thread(st.read_step_logs, step_key, max_lines)
        return {"ok": True, "stepKey": step_key.upper(), "logs": lines if isinstance(lines, list) else []}

    @application.post("/api/pipeline/sheets/{target_key}/export")
    async def manual_export_to_sheet(
        target_key: str,
        mode: str = Query(default="TRICODE"),
    ) -> dict[str, Any]:
        table_name = _resolve_sheet_target_table(target_key, mode)
        if not table_name:
            raise HTTPException(status_code=400, detail=f"کلید شیت نامعتبر است: {target_key}")
        if not st.has_table(table_name):
            raise HTTPException(status_code=404, detail=f"جدول {table_name} هنوز در کش داخلی ساخته نشده است.")
        try:
            rows = await asyncio.to_thread(st.load_matrix, table_name)
            fixed_w_map = {
                "ncaab_games_input": 10,
                "nba_games_input": 10,
                "step_r4": 77,
                "step4_master75": 77,
                "ncaab_94col_tricode": 94,
                "ncaab_94col_fullname": 94,
                "ncaab_94col_scenario_b": 94,
                "ncaab_94col_scenario_c": 94,
                "ncaab_94col_player_j1": 94,
                "ncaab_113col_tricode": 113,
                "ncaab_113col_fullname": 113,
                "ncaab_113col_scenario_b": 113,
                "ncaab_113col_scenario_c": 113,
                "ncaab_113col_player_j1": 113,
            }
            fixed_w = fixed_w_map.get(target_key)
            res = await asyncio.to_thread(
                export_matrix_to_configured_sheet,
                st.get_sheets_settings(),
                target_key,
                rows,
                fixed_width=fixed_w,
                apply_season_scope=target_key in INTERMEDIATE_SHEET_TARGETS,
                gid_recorder=st.record_sheet_tab_gid,
            )
            return {"ok": True, "result": res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.post("/api/pipeline/sheets/{target_key}/import")
    async def manual_import_from_sheet(
        target_key: str,
        mode: str = Query(default="TRICODE"),
    ) -> dict[str, Any]:
        if target_key in ("ncaab_games_input", "nba_games_input"):
            try:
                return await asyncio.to_thread(orch.pull_games_input_from_sheets)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

        table_name = _resolve_sheet_target_table(target_key, mode)
        if not table_name:
            raise HTTPException(status_code=400, detail=f"کلید شیت نامعتبر است: {target_key}")
        try:
            rows = await asyncio.to_thread(
                read_matrix_from_configured_sheet,
                st.get_sheets_settings(),
                target_key,
                gid_recorder=st.record_sheet_tab_gid,
            )
            if len(rows) < 2:
                raise ValueError("تب خوانده‌شده از Google Sheets خالی است یا ردیف داده‌ای ندارد.")
            saved = await asyncio.to_thread(st.save_matrix, table_name, rows, source="google_sheets_import")
            updated_ss = st.get_sheets_settings()
            sid, tab_name, gid_val, s_url = resolve_step_sheet_target_with_gid(updated_ss, target_key)
            return {
                "ok": True,
                "table": saved,
                "sheetInfo": {
                    "spreadsheetId": sid,
                    "tabName": tab_name,
                    "gid": gid_val,
                    "rowsRead": len(rows),
                    "sheetUrl": s_url,
                },
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=format_pipeline_error(exc)) from exc

    @application.get("/api/table/{table_name}")
    async def preview_table(
        table_name: str,
        limit: int = Query(default=50, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        search: str = Query(default=""),
        season: str = Query(default=""),
        rowFilter: str = Query(default="ALL"),
    ) -> dict[str, Any]:
        # Accept legacy `nba_` table alias transparently
        resolved_tbl = table_name.replace("nba_", "ncaab_") if table_name.startswith("nba_") else table_name
        if resolved_tbl not in ALLOWED_PARQUET_TABLES:
            raise HTTPException(status_code=400, detail=f"نام جدول نامعتبر است: {table_name}")
        if not st.has_table(resolved_tbl):
            return {
                "ok": True,
                "table": resolved_tbl,
                "meta": None,
                "headers": [],
                "rows": [],
                "totalDataRows": 0,
                "limit": limit,
                "offset": offset,
            }

        def _query() -> dict[str, Any]:
            is_step2 = resolved_tbl.startswith("aspects_")
            header_rows = st.query_parquet(resolved_tbl, "row_idx = 0", None, 1, 0)
            first_row = [str(c) if c is not None else "" for c in (header_rows[0] if header_rows else [])]
            if is_step2 and (not first_row or first_row[0].strip().lower() != "planet"):
                headers = [f"COL_{i + 1}" for i in range(17)]
                where_parts = ["row_idx >= 0"]
            else:
                headers = first_row
                where_parts = ["row_idx > 0"]
            params: list[Any] = []

            q_trim = search.strip()
            if q_trim:
                where_parts.append("raw_json ILIKE ?")
                params.append(f"%{q_trim}%")

            s_trim = season.strip()
            if s_trim:
                hdr_up = [h.strip().upper() for h in headers]
                if "SEASON" in hdr_up and hdr_up.index("SEASON") < 115:
                    s_col = hdr_up.index("SEASON")
                    where_parts.append(f"c{s_col} = ?")
                    params.append(s_trim)
                else:
                    where_parts.append("raw_json ILIKE ?")
                    params.append(f"%{s_trim}%")

            rf = rowFilter.strip().upper()
            if rf == "PENDING":
                if resolved_tbl.startswith(("ncaab_94col_", "ncaab_113col_meta_")):
                    where_parts.append("c92 = 'PENDING'")
                elif resolved_tbl.startswith("master_75col_"):
                    where_parts.append("c73 = 'PENDING'")
                elif resolved_tbl == "ncaab_games_input":
                    where_parts.append("UPPER(c8) NOT LIKE 'FINAL%'")
                else:
                    where_parts.append("raw_json ILIKE '%PENDING%'")
            elif rf == "SETTLED":
                if resolved_tbl.startswith(("ncaab_94col_", "ncaab_113col_meta_")):
                    where_parts.append("c92 IN ('UP', 'DOWN')")
                elif resolved_tbl.startswith("master_75col_"):
                    where_parts.append("c73 IN ('UP', 'DOWN')")
                elif resolved_tbl == "ncaab_games_input":
                    where_parts.append("UPPER(c8) LIKE 'FINAL%'")

            where_sql = " AND ".join(where_parts)
            total_filtered = st.count_parquet(resolved_tbl, where_sql, params)
            data_rows = st.query_parquet(resolved_tbl, where_sql, params, limit, offset)
            meta = st.list_dataset_meta().get(resolved_tbl)
            return {
                "ok": True,
                "table": resolved_tbl,
                "meta": meta,
                "headers": headers,
                "rows": data_rows,
                "totalDataRows": total_filtered,
                "limit": limit,
                "offset": offset,
            }

        return await asyncio.to_thread(_query)

    @application.get("/api/resonance/game-matrix")
    async def get_game_30_cell_matrix(
        mode: str = Query(default="TRICODE"),
        gameId: str | None = Query(default=None),
        search: str = Query(default=""),
        season: str = Query(default=""),
    ) -> dict[str, Any]:
        def _compute() -> dict[str, Any]:
            cfg = st.get_step0_config()
            canon_mode = normalize_concrete_gematria_mode(mode, "TRICODE")
            sfx = mode_table_suffix(canon_mode)
            t_s0 = f"step0_planetary_{sfx}"
            t_asp = f"aspects_{sfx}"
            if not st.has_table(t_s0):
                raise ValueError(f"جدول {t_s0} یافت نشد؛ ابتدا Step 0 و Step 2 را در حالت {canon_mode} اجرا کنید.")
            s0_rows = st.load_matrix(t_s0)
            asp_rows = st.load_matrix(t_asp) if st.has_table(t_asp) else []
            blocks = extract_game_blocks_from_step0_and_step2(
                s0_rows,
                asp_rows,
                gematria_mode=canon_mode,
            )
            if not blocks:
                raise ValueError("هیچ ردیف مسابقه‌ای در کش داخلی یافت نشد.")

            q_low = search.strip().lower()
            s_trim = season.strip()
            filtered = [
                b
                for b in blocks
                if (not s_trim or b.season == s_trim)
                and (
                    not q_low
                    or q_low in b.game_id.lower()
                    or q_low in b.et_iso.lower()
                    or q_low in b.away_tricode.lower()
                    or q_low in b.home_tricode.lower()
                    or q_low in b.away_full_name.lower()
                    or q_low in b.home_full_name.lower()
                    or q_low in f"{b.away_tricode}@{b.home_tricode}".lower()
                    or q_low in f"{b.away_tricode} @ {b.home_tricode}".lower()
                    or q_low in b.arena_name.lower()
                )
            ]
            pool = filtered if filtered else blocks

            chosen = None
            if gameId and gameId.strip():
                wanted_gid = gameId.strip()
                chosen = next((b for b in blocks if b.game_id == wanted_gid), None)
            if chosen is None:
                settled_pool = [b for b in pool if b.is_settled]
                chosen = settled_pool[-1] if settled_pool else pool[0]

            home_mat: list[dict[str, Any]] | None = None
            away_mat: list[dict[str, Any]] | None = None
            diff_mat: list[dict[str, Any]] | None = None
            home_ch_scores: dict[str, float] | None = None
            away_ch_scores: dict[str, float] | None = None
            game_roster: dict[str, Any] | None = None

            if canon_mode == "PLAYER_J1":
                insp_j1 = build_player_j1_inspection_and_matrices(
                    chosen,
                    conjunction_deg=cfg.conjunction_deg,
                    data_dir=st.base_dir,
                )
                home_mat = insp_j1["homeMatrix30"]
                away_mat = insp_j1["awayMatrix30"]
                diff_mat = insp_j1["diffMatrix30"]
                mat_30 = diff_mat
                home_ch_scores = insp_j1["homeChannelScores"]
                away_ch_scores = insp_j1["awayChannelScores"]
                net_ch = insp_j1["netChannelScores"]
                ch_b = float(net_ch["B"])
                ch_c = float(net_ch["C"])
                ch_d = float(net_ch["D"])
                roster_out = dict(insp_j1["gameRoster"])
                roster_out["homeChannelScores"] = home_ch_scores
                roster_out["awayChannelScores"] = away_ch_scores
                roster_out["netChannelScores"] = net_ch
                game_roster = roster_out
            elif chosen.is_differential:
                home_mat, away_mat, diff_mat = build_differential_30_cell_matrices_for_game(
                    chosen,
                    conjunction_deg=cfg.conjunction_deg,
                    data_dir=st.base_dir,
                )
                mat_30 = diff_mat
                h_b = round(sum(float(p["cells"][0]["signedContribution"]) for p in home_mat), 2)
                h_c = round(sum(float(p["cells"][1]["signedContribution"]) for p in home_mat), 2)
                h_d = round(sum(float(p["cells"][2]["signedContribution"]) for p in home_mat), 2)
                a_b = round(sum(float(p["cells"][0]["signedContribution"]) for p in away_mat), 2)
                a_c = round(sum(float(p["cells"][1]["signedContribution"]) for p in away_mat), 2)
                a_d = round(sum(float(p["cells"][2]["signedContribution"]) for p in away_mat), 2)
                home_ch_scores = {"B": h_b, "C": h_c, "D": h_d}
                away_ch_scores = {"B": a_b, "C": a_c, "D": a_d}
                ch_b = round(h_b - a_b, 2)
                ch_c = round(h_c - a_c, 2)
                ch_d = round(h_d - a_d, 2)
            else:
                mat_30 = build_30_cell_matrix_for_game(chosen, conjunction_deg=cfg.conjunction_deg)
                ch_b = round(sum(float(p["cells"][0]["signedContribution"]) for p in mat_30), 2)
                ch_c = round(sum(float(p["cells"][1]["signedContribution"]) for p in mat_30), 2)
                ch_d = round(sum(float(p["cells"][2]["signedContribution"]) for p in mat_30), 2)

            selector_slice = pool[-100:]
            selector_items = [
                {
                    "gameId": b.game_id,
                    "season": b.season,
                    "gameDateEt": b.et_iso,
                    "matchup": f"{b.away_tricode} @ {b.home_tricode}",
                    "arenaName": b.arena_name,
                    "isNeutral": b.is_neutral,
                    "isSettled": b.is_settled,
                    "scoreLabel": f"{b.away_score}-{b.home_score}" if b.is_settled else "PENDING",
                }
                for b in reversed(selector_slice)
            ]

            return {
                "ok": True,
                "gematriaMode": canon_mode,
                "isDifferential": bool(chosen.is_differential),
                "gameId": chosen.game_id,
                "season": chosen.season,
                "gameDateEt": chosen.et_iso,
                "localDate": chosen.local_date.isoformat(),
                "weekday": chosen.weekday_short,
                "awayTricode": chosen.away_tricode,
                "homeTricode": chosen.home_tricode,
                "awayFullName": chosen.away_full_name,
                "homeFullName": chosen.home_full_name,
                "matchup": f"{chosen.away_tricode} @ {chosen.home_tricode}",
                "arenaName": chosen.arena_name,
                "arenaCity": chosen.arena_city,
                "arenaState": chosen.arena_state,
                "arenaTz": chosen.arena_tz,
                "arenaLat": chosen.arena_lat,
                "arenaLon": chosen.arena_lon,
                "isNeutral": chosen.is_neutral,
                "isNeutralSite": 1 if chosen.is_neutral else 0,
                "startTimeUtc": chosen.start_time_utc,
                "startTimeLocal": chosen.start_time_local,
                "startTimeEt": chosen.start_time_et,
                "dayRuler": chosen.day_ruler,
                "hourRuler": chosen.hour_ruler,
                "hourIndex": chosen.hour_index,
                "ascDeg": chosen.asc_deg,
                "dscDeg": chosen.dsc_deg,
                "mcDeg": chosen.mc_deg,
                "retroCount": chosen.retro_count,
                "velocityRegime": chosen.velocity_regime,
                "isSettled": chosen.is_settled,
                "actualDir": chosen.actual_dir,
                "awayScore": chosen.away_score if chosen.is_settled else "PENDING",
                "homeScore": chosen.home_score if chosen.is_settled else "PENDING",
                "scoreDiff": chosen.score_diff if chosen.is_settled else "PENDING",
                "totalPoints": chosen.total_points if chosen.is_settled else "PENDING",
                "homeGem": chosen.home_gem,
                "awayGem": chosen.away_gem,
                "combinedGem": chosen.combined_gem,
                "degrees": [chosen.deg1, chosen.deg2, chosen.deg3],
                "homeDegrees": [chosen.deg1, chosen.deg2, chosen.deg3] if chosen.is_differential else None,
                "awayDegrees": [chosen.away_deg1, chosen.away_deg2, chosen.away_deg3] if chosen.is_differential else None,
                "conjunctionDeg": int(cfg.conjunction_deg),
                "channelBScore": ch_b,
                "channelCScore": ch_c,
                "channelDScore": ch_d,
                "spreadCvsB": round(ch_c - ch_b, 2),
                "homeChannelScores": home_ch_scores,
                "awayChannelScores": away_ch_scores,
                "matrix30": mat_30,
                "homeMatrix30": home_mat,
                "awayMatrix30": away_mat,
                "diffMatrix30": diff_mat,
                "gameRoster": game_roster,
                "matchingGamesTotal": len(pool),
                "selectorGames": selector_items,
            }

        try:
            return await asyncio.to_thread(_compute)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/merger/audit")
    async def run_audit_endpoint(mode: str = Query(default="TRICODE")) -> dict[str, Any]:
        raw_m = str(mode or "").strip().upper().replace("-", "_").replace(" ", "_")
        if raw_m in ("ALL", "ALL_4", "ALL4", "ALL_5", "ALL5"):
            def _audit_all() -> dict[str, Any]:
                audits_by_mode: dict[str, Any] = {}
                for m_name in CONCRETE_GEMATRIA_MODES:
                    audits_by_mode[m_name] = run_ncaab_auto_audit(st, mode=m_name)
                twin_bench = compute_twin_accuracy_benchmark(st)
                first_rep = audits_by_mode.get("TRICODE") or next(iter(audits_by_mode.values()))
                return {
                    **first_rep,
                    "ok": True,
                    "mode": "ALL",
                    "allPassed": all(bool(r.get("allPassed")) for r in audits_by_mode.values()),
                    "auditsByMode": audits_by_mode,
                    "twinBenchmark": twin_bench,
                }

            return await asyncio.to_thread(_audit_all)
        return await asyncio.to_thread(run_ncaab_auto_audit, st, mode=mode)

    @application.get("/api/merger/download-xlsx")
    async def download_ncaab_xlsx(mode: str = Query(default="TRICODE")) -> Response:
        canon_mode = normalize_concrete_gematria_mode(mode, "TRICODE")
        sfx = mode_table_suffix(canon_mode)
        mode_tag = mode_export_tag(canon_mode)
        summary = st.load_json_artifact(f"export_summary_{sfx}")
        if isinstance(summary, dict) and summary.get("xlsxPath"):
            p = Path(str(summary["xlsxPath"]))
            fname = str(summary.get("xlsxFilename") or f"NCAAB_94COL_{mode_tag}.xlsx")
            if p.is_file():
                return Response(
                    content=p.read_bytes(),
                    media_type=_XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )

        t_94 = f"ncaab_94col_{sfx}"
        t_113 = f"ncaab_113col_meta_{sfx}"
        t_m75 = f"master_75col_{sfx}"
        if not (st.has_table(t_94) and st.has_table(t_113) and st.has_table(t_m75)):
            raise HTTPException(
                status_code=404,
                detail=f"فایل اکسل ۹۴ ستونی حالت {canon_mode} هنوز تولید نشده است؛ ابتدا Step 0 تا Step 4 را اجرا کنید.",
            )

        def _build_xlsx() -> tuple[bytes, str]:
            r94 = st.load_matrix(t_94)
            r113 = st.load_matrix(t_113)
            m77 = st.load_matrix(t_m75)
            m75 = [r[:75] for r in m77]
            return export_ncaab_94col_xlsx(r94, r113, m75, mode=canon_mode), f"NCAAB_94COL_{mode_tag}.xlsx"

        data, filename = await asyncio.to_thread(_build_xlsx)
        return Response(
            content=data,
            media_type=_XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @application.get("/api/merger/download-csv")
    async def download_ncaab_csv(
        mode: str = Query(default="TRICODE"),
        includeMeta: bool = Query(default=False),
    ) -> Response:
        canon_mode = normalize_concrete_gematria_mode(mode, "TRICODE")
        sfx = mode_table_suffix(canon_mode)
        mode_tag = mode_export_tag(canon_mode)
        summary = st.load_json_artifact(f"export_summary_{sfx}")
        path_key = "csvWithMetaPath" if includeMeta else "csvPath"
        name_key = "csvWithMetaFilename" if includeMeta else "csvFilename"
        default_name = f"NCAAB_94COL_{mode_tag}{'_WITH_META' if includeMeta else ''}.csv"

        if isinstance(summary, dict) and summary.get(path_key):
            p = Path(str(summary[path_key]))
            fname = str(summary.get(name_key) or default_name)
            if p.is_file():
                return Response(
                    content=p.read_bytes(),
                    media_type=_CSV_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )

        target_tbl = f"ncaab_113col_meta_{sfx}" if includeMeta else f"ncaab_94col_{sfx}"
        if not st.has_table(target_tbl):
            raise HTTPException(
                status_code=404,
                detail=f"جدول {target_tbl} هنوز ساخته نشده است؛ ابتدا Step 0 تا Step 4 را اجرا کنید.",
            )

        def _build_csv() -> bytes:
            rows = st.load_matrix(target_tbl)
            return export_ncaab_94col_csv(rows)

        csv_bytes = await asyncio.to_thread(_build_csv)
        return Response(
            content=csv_bytes,
            media_type=_CSV_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{default_name}"'},
        )

    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve())):
            return FileResponse(str(candidate))
        index_html = FRONTEND_DIST_DIR / "index.html"
        if index_html.is_file():
            return FileResponse(str(index_html))
        return {"ok": True, "service": "ncaab-astro-data-pipeline", "ui": "Frontend dist not built yet"}

    return application


app = create_app()
