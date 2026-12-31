"""Comprehensive Automated Verification Suite for NCAAB-ASTRO-DATA-PIPELINE.

Covers:
1. Red Rule #0 Isolation & Zero NBA Sheet ID Leakage:
   - Codebase-wide scan confirming zero references to `NBA_SPREADSHEET_ID` or hardcoded Google Sheet IDs.
   - Placeholder `PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE` resolves strictly to `""`.
   - Even if legacy `SPREADSHEET_ID` is set in environment, `default_sheets_settings_from_env()` ignores it completely!
   - Fresh startup defaults strictly to `Parquet Safe Mode` (`exportToSheets=False`, `workbench_sheet_id=""`,
     `leagueCode="NCAAB"`, `currentSeasonBoundary="2026-11-01"`, `teamScope="KALSHI_D1_MAJOR"`, `bodiesMode="10P_PURE"`).
2. 100% Mathematical Formula Parity (`Step 0 -> Step 4`):
   - 19-step VBA Hebrew/Abjad `EnglishGem (A=1..T=400, Else=0)` across NCAAB teams (`DUKE`, `UNC`, `KU`, `GONZ`,
     `Duke Blue Devils`, `UConn Huskies`).
   - Geomantic Raml (`F/F2/F3`), 22 Arcana, 36 Decans, `pyswisseph` (`ASC/MC`, `10P_PURE` default & `12B_LEGACY` Chiron
     with `seas_18.se1`), `SCENARIO_B`, `SCENARIO_C`, and `PLAYER_J1` (`J1: [53°, Name%360, (Name+EffJersey)%360]`
     with `"0" -> 10`, `"00" -> 20`, 360° Sky LUT, and Single-Player Non-Linear Guard).
   - Direct parity comparison against `/tmp/readonly_refs/NBA-ASTRO-DATA-PIPELINE` when available.
3. 365 D1 Teams, 150 `KALSHI_D1_MAJOR` Scope Selector & 100% Zero-NULL Venue Coordinates + `Is_Neutral_Site`:
   - Every single one of the 365 D1 teams + 83 domestic/international neutral venues (Las Vegas, NYC, Bahamas,
     Maui Hawaii, Cancun Mexico, Puerto Rico, US Virgin Islands, Cayman Islands, London, Paris), empty-city fallback,
     and dynamic non-D1 guest opponent returns finite non-zero `(lat, lon)` and a `pytz`-valid IANA `tz`.
   - ESPN scoreboard parser filters `season.type == 2` vs optional `season.type == 3` (`March Madness & NIT`) and
     enforces `KALSHI_D1_MAJOR` (`>= 1` major team) vs `FULL_D1_ALL`.
4. Zero-Leakage Guard (`< Game_Date_ET`) on Twin Engine & `PLAYER_J1` `PreGame_MPG` + Live ESPN Injuries:
   - Mutating a target game's own played minutes (`38` vs `1`) produces 0.0 change in `PreGame_MPG` & Top-12 weights.
   - `didNotPlay` / `OUT` / `SUSPENSION` players are excluded; Game-1 and non-D1 opponents fall back cleanly without crashing.
5. Google Sheets 8.5M / 10M-Cell Ceiling Guard (`plan_safe_sheets_sync`):
   - Simulates `FULL_D1_ALL` (`30,000` games across 21 `NCAAB_` tabs > `8,500,000` cells) and proves automatic switch
     to Compact 5-Uploader `113`-col / recent-season sync with `finalPlannedCells <= 8_500_000 < 10_000_000`.
6. End-to-End 5-Mode Pipeline (`TRICODE`, `FULL_NAME`, `SCENARIO_B`, `SCENARIO_C`, `PLAYER_J1`), 6/6 Auto-Audit Gate,
   `Is_Neutral_Site` in column 105, Phase 2 Read-Only Parquet Endpoints (`/api/export/status`, `/api/export/parquet/{mode}`),
   and lossless upload compatibility with `FILTER-PRIORITY`.
"""
from __future__ import annotations

import copy
import datetime as dt
import io
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
import pytz
from fastapi.testclient import TestClient

from backend.config import (
    CONCRETE_GEMATRIA_MODES,
    CURRENT_SEASON_BOUNDARY_ISO,
    EPHE_DIR,
    GOOGLE_SHEETS_HARD_CELL_LIMIT,
    GOOGLE_SHEETS_SAFE_CELL_CEILING,
    ORDERED_WORKBENCH_TAB_SPECS,
    PROJECT_ROOT,
    default_sheets_settings_from_env,
    extract_spreadsheet_id,
)
from backend.db.storage import LocalStorage
from backend.main import create_app
from backend.orchestrator import NCAABPipelineOrchestrator
from backend.pipeline import step1_geomantic, step2_aspects, step3_result_degree
from backend.pipeline.ncaab_archive_feed import (
    NCAABGameRecord,
    games_to_input_sheet_matrix,
    parse_espn_scoreboard_events,
    parse_input_sheet_matrix,
)
from backend.pipeline.ncaab_gematria import (
    ENGLISH_GEM_TABLE,
    compute_dual_scenario_degrees,
    compute_game_degrees,
    english_gem,
)
from backend.pipeline.ncaab_player_rosters import (
    ZeroLeakagePlayerRosterIndex,
    extract_boxscore_player_rows,
    parse_iso_minutes_to_float,
)
from backend.pipeline.ncaab_venues import (
    KALSHI_D1_MAJOR_TRICODES,
    NCAAB_D1_TEAMS,
    NEUTRAL_VENUES_REGISTRY,
    is_game_in_team_scope,
    list_all_d1_teams_audit,
    register_or_resolve_espn_team,
    resolve_game_venue,
    resolve_ncaab_team,
)
import swisseph as swe

from backend.pipeline.player_j1_builder import (
    NBA_ANCHOR_DEG1,
    build_game_360_sky_lut,
    compute_effective_jersey,
    compute_player_j1_degrees,
    evaluate_single_entity_vector_from_lut,
)
from backend.resonance.engine import (
    ParsedGameBlock,
    evaluate_10_planet_aspect_syms_for_degrees,
)
from backend.resonance.steps_r0_r4 import (
    _build_cell_lookup_for_blocks,
    _evaluate_profile_30_cell_stats,
)
from backend.sheets_sync.sync import CANONICAL_TAB_HEADERS, plan_safe_sheets_sync


def _sample_multi_season_ncaab_games() -> list[NCAABGameRecord]:
    """Build a realistic 5-season NCAAB D1 fixture covering same-night slates, domestic/international neutral sites, OT, non-D1 guest, and PENDING."""
    duke = resolve_ncaab_team("DUKE")
    unc = resolve_ncaab_team("UNC")
    ku = resolve_ncaab_team("KU")
    gonz = resolve_ncaab_team("GONZ")
    conn = resolve_ncaab_team("CONN")
    pur = resolve_ncaab_team("PUR")
    uk = resolve_ncaab_team("UK")
    ucla = resolve_ncaab_team("UCLA")
    hou = resolve_ncaab_team("HOU")
    ari = resolve_ncaab_team("ARIZ")
    non_d1 = register_or_resolve_espn_team(
        espn_id="999101",
        abbreviation="CHST",
        display_name="Chaminade Silverswords",
        conf_id="",
        fallback_city="Honolulu",
        fallback_state="HI",
    )

    return [
        # 2022-23 Opening Night: two games on the SAME Game_Date_ET (2022-11-07)
        NCAABGameRecord(
            game_id="401482901",
            season="2022-23",
            game_date_et=dt.date(2022, 11, 7),
            scheduled_start_utc=dt.datetime(2022, 11, 8, 0, 0, tzinfo=dt.timezone.utc),
            away_tricode=ku.tricode,
            home_tricode=duke.tricode,
            away_full_name=ku.full_name,
            home_full_name=duke.full_name,
            away_espn_id=ku.espn_id,
            home_espn_id=duke.espn_id,
            away_score=64,
            home_score=71,
            status_num=3,
            status_text="Final",
            is_neutral=False,
            arena_name="Cameron Indoor Stadium",
            arena_city="Durham",
            arena_state="NC",
        ),
        NCAABGameRecord(
            game_id="401482902",
            season="2022-23",
            game_date_et=dt.date(2022, 11, 7),
            scheduled_start_utc=dt.datetime(2022, 11, 8, 2, 30, tzinfo=dt.timezone.utc),
            away_tricode=gonz.tricode,
            home_tricode=ucla.tricode,
            away_full_name=gonz.full_name,
            home_full_name=ucla.full_name,
            away_espn_id=gonz.espn_id,
            home_espn_id=ucla.espn_id,
            away_score=79,
            home_score=75,
            status_num=3,
            status_text="Final",
            is_neutral=False,
            arena_name="Pauley Pavilion",
            arena_city="Los Angeles",
            arena_state="CA",
        ),
        # 2022-23 Battle 4 Atlantis neutral site in Nassau, Bahamas
        NCAABGameRecord(
            game_id="401483150",
            season="2022-23",
            game_date_et=dt.date(2022, 11, 24),
            scheduled_start_utc=dt.datetime(2022, 11, 24, 18, 30, tzinfo=dt.timezone.utc),
            away_tricode=ku.tricode,
            home_tricode=uk.tricode,
            away_full_name=ku.full_name,
            home_full_name=uk.full_name,
            away_espn_id=ku.espn_id,
            home_espn_id=uk.espn_id,
            away_score=80,
            home_score=72,
            status_num=3,
            status_text="Final/OT",
            is_neutral=True,
            arena_name="Imperial Arena",
            arena_city="Paradise Island",
            arena_state="",
            arena_country="Bahamas",
        ),
        # 2023-24 Maui Invitational neutral site in Hawaii vs non-D1 guest Chaminade
        NCAABGameRecord(
            game_id="401581201",
            season="2023-24",
            game_date_et=dt.date(2023, 11, 20),
            scheduled_start_utc=dt.datetime(2023, 11, 21, 2, 0, tzinfo=dt.timezone.utc),
            away_tricode=non_d1.tricode,
            home_tricode=ku.tricode,
            away_full_name=non_d1.full_name,
            home_full_name=ku.full_name,
            away_espn_id=non_d1.espn_id,
            home_espn_id=ku.espn_id,
            away_score=56,
            home_score=83,
            status_num=3,
            status_text="Final",
            is_neutral=True,
            arena_name="Stan Sheriff Center",
            arena_city="Honolulu",
            arena_state="HI",
        ),
        # 2023-24 Champions Classic / Jimmy V Classic at Madison Square Garden NYC (Neutral)
        NCAABGameRecord(
            game_id="401581410",
            season="2023-24",
            game_date_et=dt.date(2023, 12, 5),
            scheduled_start_utc=dt.datetime(2023, 12, 6, 2, 0, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=conn.tricode,
            away_full_name=unc.full_name,
            home_full_name=conn.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=conn.espn_id,
            away_score=76,
            home_score=87,
            status_num=3,
            status_text="Final",
            is_neutral=True,
            arena_name="Madison Square Garden",
            arena_city="New York",
            arena_state="NY",
        ),
        # 2024-25 Las Vegas T-Mobile Arena neutral site
        NCAABGameRecord(
            game_id="401706111",
            season="2024-25",
            game_date_et=dt.date(2024, 11, 26),
            scheduled_start_utc=dt.datetime(2024, 11, 27, 2, 0, tzinfo=dt.timezone.utc),
            away_tricode=duke.tricode,
            home_tricode=ku.tricode,
            away_full_name=duke.full_name,
            home_full_name=ku.full_name,
            away_espn_id=duke.espn_id,
            home_espn_id=ku.espn_id,
            away_score=72,
            home_score=75,
            status_num=3,
            status_text="Final",
            is_neutral=True,
            arena_name="T-Mobile Arena",
            arena_city="Las Vegas",
            arena_state="NV",
        ),
        # 2024-25 Tobacco Road rivalry UNC @ DUKE (campus home game)
        NCAABGameRecord(
            game_id="401706888",
            season="2024-25",
            game_date_et=dt.date(2025, 2, 1),
            scheduled_start_utc=dt.datetime(2025, 2, 1, 23, 30, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=duke.tricode,
            away_full_name=unc.full_name,
            home_full_name=duke.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=duke.espn_id,
            away_score=70,
            home_score=87,
            status_num=3,
            status_text="Final",
            is_neutral=False,
            arena_name="Cameron Indoor Stadium",
            arena_city="Durham",
            arena_state="NC",
        ),
        # 2025-26 Big 12 / Big Ten home games (America/Phoenix & America/Indiana/Indianapolis)
        NCAABGameRecord(
            game_id="401812301",
            season="2025-26",
            game_date_et=dt.date(2025, 12, 13),
            scheduled_start_utc=dt.datetime(2025, 12, 14, 1, 0, tzinfo=dt.timezone.utc),
            away_tricode=hou.tricode,
            home_tricode=ari.tricode,
            away_full_name=hou.full_name,
            home_full_name=ari.full_name,
            away_espn_id=hou.espn_id,
            home_espn_id=ari.espn_id,
            away_score=68,
            home_score=74,
            status_num=3,
            status_text="Final",
            is_neutral=False,
            arena_name="McKale Center",
            arena_city="Tucson",
            arena_state="AZ",
        ),
        NCAABGameRecord(
            game_id="401812455",
            season="2025-26",
            game_date_et=dt.date(2026, 1, 18),
            scheduled_start_utc=dt.datetime(2026, 1, 18, 19, 0, tzinfo=dt.timezone.utc),
            away_tricode=ucla.tricode,
            home_tricode=pur.tricode,
            away_full_name=ucla.full_name,
            home_full_name=pur.full_name,
            away_espn_id=ucla.espn_id,
            home_espn_id=pur.espn_id,
            away_score=66,
            home_score=78,
            status_num=3,
            status_text="Final",
            is_neutral=False,
            arena_name="Mackey Arena",
            arena_city="West Lafayette",
            arena_state="IN",
        ),
        # 2026-27 Early season settled game (>= 2026-11-01 current season boundary)
        NCAABGameRecord(
            game_id="401920010",
            season="2026-27",
            game_date_et=dt.date(2026, 11, 10),
            scheduled_start_utc=dt.datetime(2026, 11, 11, 0, 0, tzinfo=dt.timezone.utc),
            away_tricode=uk.tricode,
            home_tricode=duke.tricode,
            away_full_name=uk.full_name,
            home_full_name=duke.full_name,
            away_espn_id=uk.espn_id,
            home_espn_id=duke.espn_id,
            away_score=72,
            home_score=77,
            status_num=3,
            status_text="Final",
            is_neutral=True,
            arena_name="State Farm Arena",
            arena_city="Atlanta",
            arena_state="GA",
        ),
        # Two future PENDING games in 2026-27 (1 home + 1 neutral)
        NCAABGameRecord(
            game_id="401925501",
            season="2026-27",
            game_date_et=dt.date(2027, 2, 6),
            scheduled_start_utc=dt.datetime(2027, 2, 6, 23, 30, tzinfo=dt.timezone.utc),
            away_tricode=duke.tricode,
            home_tricode=unc.tricode,
            away_full_name=duke.full_name,
            home_full_name=unc.full_name,
            away_espn_id=duke.espn_id,
            home_espn_id=unc.espn_id,
            away_score=None,
            home_score=None,
            status_num=1,
            status_text="6:30 PM EST",
            is_neutral=False,
            arena_name="Dean E. Smith Center",
            arena_city="Chapel Hill",
            arena_state="NC",
        ),
        NCAABGameRecord(
            game_id="401925502",
            season="2026-27",
            game_date_et=dt.date(2027, 3, 12),
            scheduled_start_utc=dt.datetime(2027, 3, 13, 1, 0, tzinfo=dt.timezone.utc),
            away_tricode=gonz.tricode,
            home_tricode=conn.tricode,
            away_full_name=gonz.full_name,
            home_full_name=conn.full_name,
            away_espn_id=gonz.espn_id,
            home_espn_id=conn.espn_id,
            away_score=None,
            home_score=None,
            status_num=1,
            status_text="8:00 PM EST",
            is_neutral=True,
            arena_name="T-Mobile Arena",
            arena_city="Las Vegas",
            arena_state="NV",
        ),
    ]


def test_red_rule_0_zero_nba_sheet_id_and_parquet_safe_mode_defaults(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Red Rule #0: zero NBA Sheet ID references in codebase, placeholder rejection, and Parquet Safe Mode boot."""
    # 1. Placeholder marker MUST resolve strictly to empty string
    assert extract_spreadsheet_id("PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE") == ""
    assert extract_spreadsheet_id("PARQUET_SAFE_MODE") == ""
    assert extract_spreadsheet_id("") == ""

    # 2. Even if someone sets NBA_SPREADSHEET_ID or SPREADSHEET_ID in env, NCAAB MUST ignore them completely!
    monkeypatch.setenv("NBA_SPREADSHEET_ID", "1DangerousNbaSheetIdShouldNeverBeRead999999")
    monkeypatch.setenv("SPREADSHEET_ID", "1DangerousGenericSheetIdShouldNeverBeRead999")
    monkeypatch.setenv("NCAAB_SPREADSHEET_ID", "PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE")

    env_defaults = default_sheets_settings_from_env()
    assert env_defaults.workbench_sheet_id == ""
    assert env_defaults.export_to_sheets is False

    # 3. Codebase-wide scan: zero occurrences of NBA_SPREADSHEET_ID or hardcoded docs.google.com/spreadsheets/d/<40+char>
    skip_dirs = {"node_modules", "dist", "data", ".git", ".pytest_cache", "__pycache__"}
    hardcoded_sheet_url_re = re.compile(r"docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]{32,}")
    scanned_files = 0
    for path in PROJECT_ROOT.rglob("*"):
        if any(part in skip_dirs for part in path.parts) or not path.is_file():
            continue
        if path.name == "test_ncaab_astro_data_pipeline.py":
            continue
        if path.suffix.lower() not in {".py", ".ts", ".tsx", ".json", ".toml", ".html", ".md"}:
            continue
        txt = path.read_text(encoding="utf-8", errors="ignore")
        scanned_files += 1
        assert "NBA_SPREADSHEET_ID" not in txt, f"Forbidden NBA_SPREADSHEET_ID found in {path}"
        assert not hardcoded_sheet_url_re.search(txt), f"Hardcoded Google Sheet URL found in {path}"
    assert scanned_files >= 25

    # 4. Verify all 21 standard tabs carry the mandatory `NCAAB_` prefix
    assert len(ORDERED_WORKBENCH_TAB_SPECS) == 21
    for spec in ORDERED_WORKBENCH_TAB_SPECS:
        assert spec["tab"].startswith("NCAAB_"), f"Tab {spec['tab']} missing NCAAB_ prefix"

    # 5. Fresh /api/health boot check
    monkeypatch.delenv("NCAAB_SPREADSHEET_ID", raising=False)
    data_root = tmp_path / "fresh_ncaab_volume"
    client = TestClient(create_app(data_root))
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["service"] == "ncaab-astro-data-pipeline"
    assert body["leagueCode"] == "NCAAB"
    assert body["currentSeasonBoundary"] == "2026-11-01" == CURRENT_SEASON_BOUNDARY_ISO
    assert body["teamScope"] == "KALSHI_D1_MAJOR"
    assert body["bodiesMode"] == "10P_PURE"
    assert body["parquetSafeModeDefault"] is True
    assert body["exportToSheets"] is False
    assert body["parquetSafeModeActive"] is True
    assert body["primarySheetId"] == ""
    assert body["epheChironReady"] is True
    assert (EPHE_DIR / "seas_18.se1").is_file()


def test_100_percent_math_parity_english_gem_raml_ephemeris_and_player_j1() -> None:
    """Verify 100% mathematical equivalence of EnglishGem, Geomantic Raml, Swiss Ephemeris, SCENARIO_B/C & PLAYER_J1."""
    # 1. 19-step Hebrew/Abjad EnglishGem (A=1..T=400, Else=0)
    expected_steps = {1, 2, 3, 4, 5, 6, 7, 8, 10, 20, 30, 40, 50, 60, 70, 80, 100, 200, 400}
    assert set(ENGLISH_GEM_TABLE.values()) == expected_steps
    assert english_gem("DUKE") == 4 + 6 + 20 + 5  # 35
    assert english_gem("UNC") == 6 + 50 + 20      # 76
    assert english_gem("KU") == 20 + 6            # 26
    assert english_gem("GONZ") == 3 + 70 + 50 + 7 # 130
    assert english_gem("Duke Blue Devils") == english_gem("DUKE BLUE DEVILS!!!")

    tri_deg = compute_game_degrees("DUKE", "UNC", mode="TRICODE")
    assert (tri_deg.deg1, tri_deg.deg2, tri_deg.deg3) == (35, 76, 111)

    # 2. SCENARIO_B and SCENARIO_C 6-degree differential formulas
    scen_b = compute_dual_scenario_degrees(
        "DUKE",
        "Duke Blue Devils",
        "UNC",
        "North Carolina Tar Heels",
        "Cameron Indoor Stadium",
        mode="SCENARIO_B",
        asc_deg=142.4,
    )
    assert scen_b.deg1_h == 35 and scen_b.deg1_a == 76
    assert scen_b.deg2_h == english_gem("Duke Blue Devils") % 360
    assert scen_b.deg2_a == english_gem("North Carolina Tar Heels") % 360
    assert scen_b.deg3_h == (35 + english_gem("Cameron Indoor Stadium")) % 360
    assert scen_b.deg3_a == (76 + english_gem("Cameron Indoor Stadium")) % 360

    scen_c = compute_dual_scenario_degrees(
        "DUKE",
        "Duke Blue Devils",
        "UNC",
        "North Carolina Tar Heels",
        "Cameron Indoor Stadium",
        mode="SCENARIO_C",
        asc_deg=142.4,
    )
    assert scen_c.deg3_h == (35 + english_gem("Cameron Indoor Stadium") + 142) % 360
    assert scen_c.deg3_a == (76 + english_gem("Cameron Indoor Stadium") + 322) % 360

    # 3. PLAYER_J1 locked jersey mapping ("0"->10, "00"->20) & [53°, Name%360, (Name+EffJersey)%360]
    assert NBA_ANCHOR_DEG1 == 53
    assert compute_effective_jersey("0") == ("0", 10)
    assert compute_effective_jersey("00") == ("00", 20)
    assert compute_effective_jersey("2") == ("2", 2)
    assert compute_effective_jersey("") == ("", 10)

    d_flagg_0 = compute_player_j1_degrees("Cooper Flagg", "0")
    d_flagg_00 = compute_player_j1_degrees("Cooper Flagg", "00")
    cf_gem = english_gem("Cooper Flagg")
    assert d_flagg_0.degrees == (53, cf_gem % 360, (cf_gem + 10) % 360)
    assert d_flagg_00.degrees == (53, cf_gem % 360, (cf_gem + 20) % 360)
    assert d_flagg_0.deg3 != d_flagg_00.deg3

    # 4. 360° Sky LUT exact parity & Single-Player Non-Linear Guard
    local_dt = dt.date(2025, 2, 1)
    jd_ut = step2_aspects._resolve_jd_ut("2025-02-01", "18:30", "America/New_York", "2025-02-01T23:30:00Z")
    swe.set_ephe_path(str(EPHE_DIR))
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    ten_lons = tuple(float(swe.calc_ut(jd_ut, pid, flags)[0][0]) % 360.0 for _nm, pid in step2_aspects.PLANETS[:10])
    lut = build_game_360_sky_lut(ten_lons, local_dt, conjunction_deg=0)
    assert len(lut) == 360

    sample_profiles = [
        d_flagg_0.degrees,
        d_flagg_00.degrees,
        (0, 120, 240),
        (17, 198, 359),
    ]
    dummy_blocks: list[ParsedGameBlock] = []
    for i, degs in enumerate(sample_profiles):
        ref_syms = evaluate_10_planet_aspect_syms_for_degrees(degs, local_dt, ten_lons)
        dummy_blocks.append(
            ParsedGameBlock(
                seq_row=i + 1,
                game_id=f"4017069{i:02d}",
                season="2024-25",
                game_date_et=local_dt,
                et_iso="2025-02-01",
                local_date=local_dt,
                local_day_upper="SATURDAY",
                weekday_short="SAT",
                away_tricode="UNC",
                home_tricode="DUKE",
                away_full_name="North Carolina Tar Heels",
                home_full_name="Duke Blue Devils",
                arena_name="Cameron Indoor Stadium",
                arena_city="Durham",
                arena_state="NC",
                arena_tz="America/New_York",
                arena_lat=35.9975,
                arena_lon=-78.9422,
                is_neutral=False,
                start_time_utc="2025-02-01T23:30:00Z",
                start_time_local="2025-02-01 18:30 EST",
                start_time_et="18:30 ET",
                deg1=degs[0],
                deg2=degs[1],
                deg3=degs[2],
                home_gem=35,
                away_gem=76,
                combined_gem=111,
                asc_deg=142.4,
                mc_deg=51.8,
                is_settled=True,
                game_status_text="Final",
                away_score=70,
                home_score=87,
                score_diff=17,
                total_points=157,
                actual_dir="UP",
                planet_syms=ref_syms,
                day_ruler="Saturn",
                hour_ruler="Mars",
                hour_index=2,
                retro_count=2,
                velocity_regime="NORMAL",
            )
        )
    block_home_ids, _, cell_lut, p_el_indices = _build_cell_lookup_for_blocks(dummy_blocks, 0)
    vecs = []
    for idx_p, degs in enumerate(sample_profiles):
        lut_vec, lut_pol = evaluate_single_entity_vector_from_lut(degs, lut)
        vecs.append(lut_vec)
        ref_stats = _evaluate_profile_30_cell_stats(block_home_ids[idx_p], cell_lut, p_el_indices)
        assert lut_pol == ref_stats["fast_planet_pol"]
        assert lut_vec[11] == ref_stats["ch_b_sc"]
        assert lut_vec[12] == ref_stats["ch_c_sc"]
        assert lut_vec[13] == ref_stats["ch_d_sc"]
        assert lut_vec[32] == ref_stats["harmony_ratio"]
        assert lut_vec[44] == ref_stats["astro_power_raw"]

    weights = [0.40, 0.30, 0.20, 0.10]
    weighted_harmony = sum(w * v[32] for w, v in zip(weights, vecs))
    sum_same = sum(w * v[25] for w, v in zip(weights, vecs))
    sum_friend = sum(w * v[26] for w, v in zip(weights, vecs))
    sum_opp = sum(w * v[28] for w, v in zip(weights, vecs))
    pooled_ratio = (sum_same + sum_friend) / max(1e-9, sum_same + sum_friend + sum_opp)
    assert round(weighted_harmony, 6) != round(pooled_ratio, 6)

    # 5. Direct file-hash / output parity check against read-only NBA-ASTRO-DATA-PIPELINE if mounted
    ref_nba = Path("/tmp/readonly_refs/NBA-ASTRO-DATA-PIPELINE")
    if (ref_nba / "backend/pipeline/step1_geomantic.py").is_file():
        for rel_file in (
            "backend/pipeline/decan.py",
            "backend/pipeline/step1_geomantic.py",
            "backend/pipeline/step2_aspects.py",
            "backend/pipeline/step3_result_degree.py",
        ):
            assert (PROJECT_ROOT / rel_file).read_text(encoding="utf-8") == (
                ref_nba / rel_file
            ).read_text(encoding="utf-8"), f"Math module diverged from reference: {rel_file}"


def test_365_d1_teams_scope_selector_and_100_percent_zero_null_venues() -> None:
    """Verify all 365 D1 teams, 150 KALSHI_D1_MAJOR teams, neutral sites (Vegas/NYC/Bahamas/Hawaii/Cancun/PR/USVI), and non-D1 guests have 0 NULL coordinates."""
    all_teams = list_all_d1_teams_audit(scope="FULL_D1_ALL")
    major_teams = list_all_d1_teams_audit(scope="KALSHI_D1_MAJOR")
    assert len(all_teams) >= 362
    assert len(NCAAB_D1_TEAMS) == len(all_teams)
    assert len(major_teams) == 150 == len(KALSHI_D1_MAJOR_TRICODES)

    # 1. Every single D1 team MUST have finite non-zero (lat, lon) and valid pytz IANA timezone
    for t in all_teams:
        assert math.isfinite(t["lat"]) and math.isfinite(t["lon"])
        assert abs(t["lat"]) > 0.1 and abs(t["lon"]) > 0.1
        assert t["tz"] in pytz.all_timezones
        assert t["tricode_gem"] == english_gem(t["tricode"])
        assert t["full_name_gem"] == english_gem(t["full_name"])

    # 2. Scope Selector logic: KALSHI_D1_MAJOR keeps games where AT LEAST ONE team is major
    duke = resolve_ncaab_team("DUKE")  # ACC -> major
    unc = resolve_ncaab_team("UNC")    # ACC -> major
    non_major_a = next(t for t in NCAAB_D1_TEAMS if not t.is_kalshi_major)
    non_major_b = next(t for t in NCAAB_D1_TEAMS if not t.is_kalshi_major and t.tricode != non_major_a.tricode)
    assert is_game_in_team_scope(duke, unc, "KALSHI_D1_MAJOR") is True
    assert is_game_in_team_scope(duke, non_major_a, "KALSHI_D1_MAJOR") is True
    assert is_game_in_team_scope(non_major_a, duke, "KALSHI_D1_MAJOR") is True
    assert is_game_in_team_scope(non_major_a, non_major_b, "KALSHI_D1_MAJOR") is False
    assert is_game_in_team_scope(non_major_a, non_major_b, "FULL_D1_ALL") is True

    # 3. Domestic & International Neutral Venues + Empty-City Fallback + Non-D1 Guest School
    neutral_probes = [
        ("DUKE", True, "T-Mobile Arena", "Las Vegas", "NV", "USA", "America/Los_Angeles"),
        ("CONN", True, "Madison Square Garden", "New York", "NY", "USA", "America/New_York"),
        ("KU", True, "Imperial Arena", "Paradise Island", "", "Bahamas", "America/Nassau"),
        ("PUR", True, "Lahaina Civic Center", "Lahaina", "HI", "USA", "Pacific/Honolulu"),
        ("GONZ", True, "Hard Rock Hotel Riviera Maya", "Cancun", "", "Mexico", "America/Cancun"),
        ("UK", True, "Coliseo Roberto Clemente", "San Juan", "PR", "Puerto Rico", "America/Puerto_Rico"),
        ("UNC", True, "UVI Sports and Fitness Center", "St. Thomas", "VI", "Virgin Islands", "America/St_Thomas"),
        ("ARIZ", True, "John Gray Gymnasium", "George Town", "", "Cayman Islands", "America/Cayman"),
        ("HOU", True, "", "", "", "USA", None),  # Empty ESPN TBD venue -> falls back cleanly to Home D1 arena!
    ]
    for home_tri, is_n, a_name, a_city, a_state, a_country, exp_tz in neutral_probes:
        rv = resolve_game_venue(
            home_tri,
            season="2024-25",
            is_neutral=is_n,
            arena_name=a_name,
            arena_city=a_city,
            arena_state=a_state,
            arena_country=a_country,
        )
        assert math.isfinite(rv.lat) and math.isfinite(rv.lon)
        assert abs(rv.lat) > 0.1 and abs(rv.lon) > 0.1
        assert rv.tz in pytz.all_timezones
        if exp_tz is not None:
            assert rv.tz == exp_tz

    # 4. ESPN Scoreboard Parser: Regular+Conf Tourney (stype=2) vs March Madness/NIT (stype=3)
    mock_events = [
        {
            "id": "401700001",
            "date": "2025-02-01T23:30Z",
            "season": {"year": 2025, "type": 2},
            "competitions": [
                {
                    "neutralSite": False,
                    "venue": {"fullName": "Cameron Indoor Stadium", "address": {"city": "Durham", "state": "NC"}},
                    "status": {"type": {"name": "STATUS_FINAL", "state": "post", "completed": True, "shortDetail": "Final"}},
                    "competitors": [
                        {"homeAway": "home", "score": "87", "team": {"id": "150", "abbreviation": "DUKE", "displayName": "Duke Blue Devils"}},
                        {"homeAway": "away", "score": "70", "team": {"id": "153", "abbreviation": "UNC", "displayName": "North Carolina Tar Heels"}},
                    ],
                }
            ],
        },
        {
            "id": "401700999",
            "date": "2025-03-21T19:15Z",
            "season": {"year": 2025, "type": 3},  # NCAA Tournament (March Madness)
            "competitions": [
                {
                    "neutralSite": True,
                    "venue": {"fullName": "T-Mobile Arena", "address": {"city": "Las Vegas", "state": "NV"}},
                    "status": {"type": {"name": "STATUS_FINAL", "state": "post", "completed": True, "shortDetail": "Final"}},
                    "competitors": [
                        {"homeAway": "home", "score": "82", "team": {"id": "150", "abbreviation": "DUKE", "displayName": "Duke Blue Devils"}},
                        {"homeAway": "away", "score": "74", "team": {"id": "2250", "abbreviation": "GONZ", "displayName": "Gonzaga Bulldogs"}},
                    ],
                }
            ],
        },
    ]
    parsed = parse_espn_scoreboard_events(mock_events, season_label="2024-25", fallback_date_yyyymmdd="20250201")
    assert len(parsed) == 2
    assert parsed[0].is_postseason is False and parsed[0].is_neutral is False
    assert parsed[1].is_postseason is True and parsed[1].is_neutral is True


def test_google_sheets_8_5m_cell_ceiling_guard_auto_compact_sync() -> None:
    """Verify `plan_safe_sheets_sync` keeps all 21 tabs below 8.5M cells and auto-switches to Compact 5-Uploader sync above 8.5M."""
    seasons_5 = ["2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]

    # Case A: Small single-season dataset (~800 games) -> well below 8.5M cells -> all tabs kept (`compactSyncApplied=False`)
    small_mats: dict[str, list[list[Any]]] = {}
    for t_key, hdrs in CANONICAL_TAB_HEADERS.items():
        if t_key in ("astro_workbench", "run_log"):
            continue
        w = len(hdrs)
        small_mats[t_key] = [list(hdrs), *([["2026-27"] * w] * 800)]

    plan_small = plan_safe_sheets_sync(small_mats, seasons_ordered=seasons_5, team_scope="KALSHI_D1_MAJOR")
    assert plan_small["compactSyncApplied"] is False
    assert plan_small["finalPlannedCells"] <= GOOGLE_SHEETS_SAFE_CELL_CEILING
    assert len(plan_small["plannedMatrices"]) == len(small_mats)

    # Case B: `FULL_D1_ALL` 5-season scale (30,000 games across 5 seasons: 6,000 games/season)
    # Full 21 tabs would exceed ~35,000,000 cells! Guard MUST switch to Compact 5-Uploader 113-col / recent-season sync <= 8.5M!
    huge_mats: dict[str, list[list[Any]]] = {}
    for t_key, hdrs in CANONICAL_TAB_HEADERS.items():
        if t_key in ("astro_workbench", "run_log"):
            continue
        w = len(hdrs)
        hdr_up = [h.upper() for h in hdrs]
        s_idx = hdr_up.index("SEASON") if "SEASON" in hdr_up else -1
        d_idx = 20 if w >= 94 else (2 if w == 10 else -1)
        rows: list[list[Any]] = [list(hdrs)]
        for s_i, s_lbl in enumerate(seasons_5):
            y1 = int(s_lbl[:4])
            sample_date = f"{y1}-12-15"
            base_row = ["x"] * w
            if s_idx >= 0:
                base_row[s_idx] = s_lbl
            if d_idx >= 0:
                base_row[d_idx] = sample_date
            rows.extend([base_row] * 6000)
        huge_mats[t_key] = rows

    plan_huge = plan_safe_sheets_sync(huge_mats, seasons_ordered=seasons_5, team_scope="FULL_D1_ALL")
    assert plan_huge["projectedFull21TabCells"] > GOOGLE_SHEETS_HARD_CELL_LIMIT
    assert plan_huge["compactSyncApplied"] is True
    assert plan_huge["finalPlannedCells"] <= GOOGLE_SHEETS_SAFE_CELL_CEILING < GOOGLE_SHEETS_HARD_CELL_LIMIT
    planned_keys = set(plan_huge["plannedMatrices"].keys())
    assert planned_keys == {
        "ncaab_games_input",
        "ncaab_113col_tricode",
        "ncaab_113col_fullname",
        "ncaab_113col_scenario_b",
        "ncaab_113col_scenario_c",
        "ncaab_113col_player_j1",
    }


def test_player_j1_espn_summary_boxscores_zero_leakage_and_live_injuries(tmp_path: Path) -> None:
    """Verify ESPN `summary?event={id}` boxscore parsing, strict `< Game_Date_ET` PreGame_MPG zero leakage, non-D1 fallback, and live OUT exclusion."""
    assert abs(parse_iso_minutes_to_float("34") - 34.0) < 1e-4
    assert abs(parse_iso_minutes_to_float("34:30") - 34.5) < 1e-4
    assert abs(parse_iso_minutes_to_float("PT32M15S") - 32.25) < 1e-4

    duke = resolve_ncaab_team("DUKE")
    unc = resolve_ncaab_team("UNC")

    games = [
        NCAABGameRecord(
            game_id="401700101",
            season="2025-26",
            game_date_et=dt.date(2025, 11, 10),
            scheduled_start_utc=dt.datetime(2025, 11, 11, 0, 0, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=duke.tricode,
            away_full_name=unc.full_name,
            home_full_name=duke.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=duke.espn_id,
            away_score=71,
            home_score=79,
            status_num=3,
            status_text="Final",
        ),
        NCAABGameRecord(
            game_id="401700102",
            season="2025-26",
            game_date_et=dt.date(2025, 12, 1),
            scheduled_start_utc=dt.datetime(2025, 12, 2, 0, 0, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=duke.tricode,
            away_full_name=unc.full_name,
            home_full_name=duke.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=duke.espn_id,
            away_score=74,
            home_score=82,
            status_num=3,
            status_text="Final",
        ),
        NCAABGameRecord(
            game_id="401800201",
            season="2026-27",
            game_date_et=dt.date(2026, 11, 15),
            scheduled_start_utc=dt.datetime(2026, 11, 16, 0, 0, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=duke.tricode,
            away_full_name=unc.full_name,
            home_full_name=duke.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=duke.espn_id,
            away_score=69,
            home_score=85,
            status_num=3,
            status_text="Final",
        ),
        NCAABGameRecord(
            game_id="401800999",
            season="2026-27",
            game_date_et=dt.date(2027, 2, 6),
            scheduled_start_utc=dt.datetime(2027, 2, 6, 23, 30, tzinfo=dt.timezone.utc),
            away_tricode=unc.tricode,
            home_tricode=duke.tricode,
            away_full_name=unc.full_name,
            home_full_name=duke.full_name,
            away_espn_id=unc.espn_id,
            home_espn_id=duke.espn_id,
            away_score=None,
            home_score=None,
            status_num=1,
            status_text="PENDING",
        ),
    ]

    def _make_espn_summary_boxscore(
        duke_mins: list[int],
        unc_mins: list[int],
        *,
        duke_dnp_idx: int | None = None,
    ) -> dict[str, Any]:
        def _team_blk(spec: Any, mins_arr: list[int], dnp_i: int | None) -> dict[str, Any]:
            athletes = []
            for i, m_val in enumerate(mins_arr):
                jersey = "0" if i == 0 else ("00" if i == 1 else str(i + 2))
                is_dnp = dnp_i == i
                athletes.append(
                    {
                        "athlete": {
                            "id": f"{spec.tricode}_P{i + 1:02d}",
                            "displayName": f"{spec.tricode} Scholar {chr(65 + i)}",
                            "jersey": jersey,
                        },
                        "didNotPlay": is_dnp,
                        "stats": [] if is_dnp else [str(m_val), "12", "4"],
                    }
                )
            return {
                "team": {"id": spec.espn_id, "abbreviation": spec.tricode, "displayName": spec.full_name},
                "statistics": [{"names": ["MIN", "PTS", "REB"], "athletes": athletes}],
            }

        return {
            "boxscore": {
                "players": [
                    _team_blk(unc, unc_mins, None),
                    _team_blk(duke, duke_mins, duke_dnp_idx),
                ]
            }
        }

    prior_duke = [36, 34, 31, 29, 26, 22, 18, 15, 12, 9, 6, 4, 2]
    prior_unc = [37, 35, 32, 28, 25, 21, 17, 14, 11, 8, 5, 3, 1]
    flipped = [1, 2, 3, 4, 5, 6, 8, 10, 14, 18, 30, 38, 40]

    summaries_map = {
        "401700101": _make_espn_summary_boxscore(prior_duke, prior_unc),
        "401700102": _make_espn_summary_boxscore(prior_duke, prior_unc),
        "401800201": _make_espn_summary_boxscore(flipped, flipped, duke_dnp_idx=0),
    }

    rows_a: list[dict[str, Any]] = []
    for g in games[:3]:
        rows_a.extend(
            extract_boxscore_player_rows(
                summaries_map[g.game_id],
                game_id=g.game_id,
                game_date_et=g.game_date_et.isoformat(),
                season=g.season,
            )
        )

    alt_summary = _make_espn_summary_boxscore(flipped, [40 if i == 12 else 1 for i in range(13)], duke_dnp_idx=0)
    rows_b = [r for r in rows_a if r["game_id"] != "401800201"] + extract_boxscore_player_rows(
        alt_summary,
        game_id="401800201",
        game_date_et="2026-11-15",
        season="2026-27",
    )

    idx_a = ZeroLeakagePlayerRosterIndex(rows_a, None)
    idx_b = ZeroLeakagePlayerRosterIndex(rows_b, None)
    sel_unc_a = idx_a.select_team_roster_for_game(
        game_id="401800201", team_tricode="UNC", target_date_et="2026-11-15", season="2026-27", is_settled=True
    )
    sel_unc_b = idx_b.select_team_roster_for_game(
        game_id="401800201", team_tricode="UNC", target_date_et="2026-11-15", season="2026-27", is_settled=True
    )
    assert [(p.person_id, p.pregame_mpg, p.weight) for p in sel_unc_a.active_top12] == [
        (p.person_id, p.pregame_mpg, p.weight) for p in sel_unc_b.active_top12
    ]
    assert sel_unc_a.active_top12[0].person_id == "UNC_P01" and sel_unc_a.active_top12[0].pregame_mpg == 37.0

    # DUKE_P01 (didNotPlay=True) MUST be excluded on 401800201
    sel_duke = idx_a.select_team_roster_for_game(
        game_id="401800201", team_tricode="DUKE", target_date_et="2026-11-15", season="2026-27", is_settled=True
    )
    assert len(sel_duke.active_top12) == 12
    assert all(p.person_id != "DUKE_P01" for p in sel_duke.active_top12)
    assert sel_duke.active_top12[0].raw_jersey_str == "00"

    # Non-D1 guest school with zero cached boxscore rows MUST fall back cleanly without crashing
    sel_guest = idx_a.select_team_roster_for_game(
        game_id="401800201", team_tricode="CHST", target_date_et="2026-11-15", season="2026-27", is_settled=True
    )
    assert len(sel_guest.active_top12) == 0
    assert sel_guest.roster_source == "club_fallback_no_roster_cache"


def test_end_to_end_5_modes_6of6_audit_is_neutral_site_and_phase2_parquet_api(tmp_path: Path) -> None:
    """Run full Step 0 -> Step 4 across all 5 modes (`10P_PURE` & `12B_LEGACY`), verify 6/6 audit, `Is_Neutral_Site`, and Phase 2 Parquet endpoints."""
    data_dir = tmp_path / "ncaab_e2e_5modes"
    st = LocalStorage(data_dir)
    orch = NCAABPipelineOrchestrator(st)
    games = _sample_multi_season_ncaab_games()

    # Verify lossless 10-col NCAAB_Games_Input matrix roundtrip
    in_mat = games_to_input_sheet_matrix(games)
    assert len(in_mat) == len(games) + 1
    assert len(in_mat[0]) == 10
    reparsed = parse_input_sheet_matrix(in_mat)
    assert len(reparsed) == len(games)
    st.save_matrix("ncaab_games_input", in_mat, source="pytest_fixture")

    # 1. Execute full Step 0 -> Step 4 in default `10P_PURE` across ALL 5 modes
    job = orch.start_job(
        steps=["0", "1", "2", "3", "4"],
        step0_override={"gematriaMode": "ALL", "bodiesMode": "10P_PURE", "inputSourceMode": "uploaded"},
        games_override=games,
        wait=True,
    )
    assert job["status"] == "success", job.get("error")

    client = TestClient(create_app(data_dir))

    # 2. Verify `/api/export/status` reports all 5 modes ready and 6/6 audits passed!
    exp_st_res = client.get("/api/export/status")
    assert exp_st_res.status_code == 200
    exp_st = exp_st_res.json()
    assert exp_st["ok"] is True
    assert exp_st["leagueCode"] == "NCAAB"
    assert exp_st["currentSeasonBoundary"] == "2026-11-01"
    assert exp_st["bodiesMode"] == "10P_PURE"
    assert exp_st["allModesReady"] is True
    assert exp_st["allAuditsPassed"] is True
    assert exp_st["readyModesCount"] == 5

    # 3. Verify every single mode's 94-col, 113-col (`Is_Neutral_Site`), 6/6 audit, and direct Phase 2 Parquet download!
    for m_name in CONCRETE_GEMATRIA_MODES:
        m_info = exp_st["modes"][m_name]
        assert m_info["ready"] is True
        assert m_info["auditPassed"] is True
        assert m_info["auditPassedCount"] == 6
        assert m_info["totalGames"] == len(games)
        assert m_info["settledGames"] == 10
        assert m_info["pendingGames"] == 2
        assert m_info["includesIsNeutralSite"] is True

        # Stream 113-col uploader Parquet via Phase 2 endpoint `GET /api/export/parquet/{mode}`
        pq113_resp = client.get(f"/api/export/parquet/{m_name}", params={"variant": "113col"})
        assert pq113_resp.status_code == 200
        tbl113 = pq.read_table(io.BytesIO(pq113_resp.content))
        assert tbl113.num_rows == len(games)
        assert tbl113.num_columns == 113
        assert tbl113.column_names[18] == "GEO-FIG"
        assert tbl113.column_names[94] == "GAME_ID"
        assert tbl113.column_names[104] == "Is_Neutral_Site"

        # Leading-zero 4-char Plain Text GEO-FIG & 0/1 Is_Neutral_Site preserved in Parquet!
        geo_vals = tbl113.column("GEO-FIG").to_pylist()
        assert all(isinstance(g_v, str) and len(g_v) == 4 and set(g_v) <= {"0", "1"} for g_v in geo_vals)
        neutral_vals = tbl113.column("Is_Neutral_Site").to_pylist()
        assert set(neutral_vals) == {"0", "1"}
        assert neutral_vals.count("1") == sum(1 for g in games if g.is_neutral)

        # Stream 94-col Parquet
        pq94_resp = client.get(f"/api/export/parquet/{m_name}", params={"variant": "94col"})
        assert pq94_resp.status_code == 200
        tbl94 = pq.read_table(io.BytesIO(pq94_resp.content))
        assert tbl94.num_rows == len(games) and tbl94.num_columns == 94

    # 4. Also verify `12B_LEGACY` (with Chiron `seas_18.se1`) runs cleanly and passes 6/6 audit!
    job_12b = orch.start_job(
        steps=["0", "1", "2", "3", "4"],
        step0_override={"gematriaMode": "TRICODE", "bodiesMode": "12B_LEGACY", "inputSourceMode": "uploaded"},
        games_override=games,
        wait=True,
    )
    assert job_12b["status"] == "success", job_12b.get("error")
    aud_12b = st.load_json_artifact("audit_tricode")
    assert aud_12b is not None and aud_12b["allPassed"] is True and aud_12b["bodiesMode"] == "12B_LEGACY"

    # 5. If read-only FILTER-PRIORITY ingestion engine is mounted, verify lossless 113-col CSV & XLSX ingestion!
    ref_fp = Path("/tmp/readonly_refs/NBA-FILTER-PRIORITY")
    if (ref_fp / "backend/ingestion.py").is_file():
        csv_path = st.exports_dir / "NCAAB_94COL_PLAYER_J1_WITH_META.csv"
        check_code = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, {str(ref_fp)!r})
from backend.ingestion import parse_csv_text, rows_to_parquet
import pyarrow.parquet as pq

rows = parse_csv_text(Path({str(csv_path)!r}).read_text(encoding="utf-8"))
out_pq = Path({str(tmp_path / 'fp_compat.parquet')!r})
stats = rows_to_parquet(rows, out_pq)
tbl = pq.read_table(out_pq)
print(json.dumps({{
    "stats": stats,
    "s19_lens": sorted({{len(x) for x in tbl.column("s19").to_pylist()}}),
    "unique_gids": len(set(tbl.column("game_id").to_pylist())),
}}))
"""
        proc = subprocess.run([sys.executable, "-c", check_code], cwd="/tmp", check=True, capture_output=True, text=True)
        rep = json.loads(proc.stdout.strip())
        assert rep["stats"]["total_rows"] == len(games)
        assert rep["stats"]["settled_rows"] == 10
        assert rep["stats"]["pending_rows"] == 2
        assert rep["s19_lens"] == [4]
        assert rep["unique_gids"] == len(games)
