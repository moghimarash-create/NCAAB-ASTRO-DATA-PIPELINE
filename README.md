# NCAAB-ASTRO-DATA-PIPELINE

**100% Isolated Multi-Season 94-Column (`A..CP`) & 113-Column Uploader Astrological, Geomantic, Swiss Ephemeris & Resonance Dataset Pipeline for NCAA Men's Basketball Division I (`NCAAB`)**

## Architecture & Red Rule #0 Guarantees
- **100% Isolated Service & Volume**: Dedicated GitHub repository (`moghimarash-create/NCAAB-ASTRO-DATA-PIPELINE`), dedicated Railway service (`ncaab-astro-data-pipeline`), and dedicated persistent Volume mounted at `/app/data`.
- **Zero Cross-Contamination (`Parquet Safe Mode` Default)**: Zero hardcoded or copied `SPREADSHEET_ID` from any external or NBA project. When `NCAAB_SPREADSHEET_ID` is unset or left as placeholder, the service boots strictly in `Parquet Safe Mode` (`export_to_sheets = False`, `workbench_sheet_id = ""`).
- **100% Locked Reference Mathematics (`Step 0 → Step 4`)**:
  - 19-step VBA `EnglishGem (A=1..T=400)` gematria, Geomantic Raml (`F/F2/F3`), 22 Arcana, 36 Decans, `pyswisseph` (`ASC/MC` at real venue horizon, `10P_PURE` default & `12B_LEGACY` with `seas_18.se1` Chiron), 30-cell planetary matrix, `B/C/D` channels, 4-digit Plain Text `GEO-FIG`, `< Game_Date_ET` zero-leakage twin engine, and 6/6 Auto-Audit Gate.
  - All **5 standard modes** built into DuckDB/Parquet (`/app/data`):
    1. `TRICODE` (`DUKE`, `UNC`, `KU`, `GONZ`, ...)
    2. `FULL_NAME` (`Duke Blue Devils`, `UConn Huskies`, ...)
    3. `SCENARIO_B` (2-layer team + venue arena differential `Home − Away`)
    4. `SCENARIO_C` (2-layer team + arena + `ASC/DSC` horizon pole differential `Home(+round(ASC)) − Away(+round(ASC+180°))`)
    5. `PLAYER_J1` (12+1 player-centric `[53°, Name%360, (Name+EffJersey)%360]` with `"0"→10`, `"00"→20`, `< Game_Date_ET` `PreGame_MPG` weights, `1/13` `SCENARIO_C` club share, and live ESPN `OUT` exclusion)

## NCAAB Division I Sports Data Layer
- **5 Seasons (`2022-23` through `2026-27`, current season boundary `2026-11-01`)**: Fetched via `curl_cffi(impersonate="chrome")` from ESPN Men's College Basketball D1 (`groups=50&limit=500&dates=YYYYMMDD`) across Nov 1 – Apr 10 with incremental Parquet date caching on `/app/data`.
- **2-Mode Step 0 Scope Selector**:
  - `KALSHI_D1_MAJOR` (Default — 150 teams across ACC, SEC, Big Ten, Big 12, Big East, Pac-12, Mountain West, WCC, AAC, A-10 + ranked/Kalshi mid-majors; keeps every game where at least one team is in the set).
  - `FULL_D1_ALL` (All 365+ Division I teams).
- **Zero-NULL Venue Coordinates & `Is_Neutral_Site` (`0/1`)**: 365 D1 campus arenas + 83 domestic/international neutral venues + 2,217 geocoded US/Canada/International cities with `pytz`-validated IANA timezones, storing `Is_Neutral_Site` (`0/1`) in column 105 of the 113-column uploader.
- **8.5M-Cell Google Sheets Ceiling Guard + Direct Phase 2 Parquet Endpoints**:
  - `NCAAB_` prefixed 21-tab workbench (`NCAAB_Games_Input`, `NCAAB_94COL_*`, `NCAAB_113COL_UPLOADER_*`) with automatic Compact 5-Uploader `113`-col / recent-season sync whenever projected cells exceed `8,500,000`.
  - Fast Read-Only Phase 2 endpoints for `NCAAB-FILTER-PRIORITY`:
    - `GET /api/export/status`
    - `GET /api/export/parquet/{mode}?variant=113col` (`TRICODE`, `FULL_NAME`, `SCENARIO_B`, `SCENARIO_C`, `PLAYER_J1`)

## Local Verification & Build
```bash
pytest -v
cd frontend && npm install && npm run build && cd ..
uvicorn backend.main:app --host 0.0.0.0 --port 8080
```
