import type { ConcreteGematriaMode, DatasetTableMeta, SheetsSettings, Step0Config } from '../types/api';

export const ALL_CONCRETE_MODES: ConcreteGematriaMode[] = [
  'TRICODE',
  'FULL_NAME',
  'SCENARIO_B',
  'SCENARIO_C',
  'PLAYER_J1',
];

export function modeToTableSuffix(mode: ConcreteGematriaMode): string {
  switch (mode) {
    case 'TRICODE':
      return 'tricode';
    case 'FULL_NAME':
      return 'fullname';
    case 'SCENARIO_B':
      return 'scenario_b';
    case 'SCENARIO_C':
      return 'scenario_c';
    case 'PLAYER_J1':
      return 'player_j1';
  }
}

export function modeToExportTag(mode: ConcreteGematriaMode): string {
  switch (mode) {
    case 'TRICODE':
      return 'TRICODE';
    case 'FULL_NAME':
      return 'FULLNAME';
    case 'SCENARIO_B':
      return 'SCENARIO_B';
    case 'SCENARIO_C':
      return 'SCENARIO_C';
    case 'PLAYER_J1':
      return 'PLAYER_J1';
  }
}

export function modeShortBadgeFa(mode: ConcreteGematriaMode): string {
  switch (mode) {
    case 'TRICODE':
      return 'TRICODE (کد رسمی دانشگاه · DUKE / UNC / KU / GONZ)';
    case 'FULL_NAME':
      return 'FULL_NAME (نام رسمی کامل · Duke Blue Devils / UConn Huskies)';
    case 'SCENARIO_B':
      return 'SCENARIO_B (تفاضلی ۲لایه تیم + سالن برگزاری)';
    case 'SCENARIO_C':
      return 'SCENARIO_C (تفاضلی ۲لایه + سالن + قطب افق ASC/DSC)';
    case 'PLAYER_J1':
      return 'PLAYER_J1 (بازیکن‌محور ۱۲+۱ با فرمول J1، PreGame_MPG و حذف مصدومان OUT)';
  }
}

export const DEFAULT_STEP0_CONFIG: Step0Config = {
  schemaVersion: 3,
  leagueCode: 'NCAAB',
  currentSeasonBoundary: '2026-11-01',
  startSeason: '2022-23',
  endSeason: '2026-27',
  seasons: ['2022-23', '2023-24', '2024-25', '2025-26', '2026-27'],
  teamScope: 'KALSHI_D1_MAJOR',
  includePlayoffs: false,
  gematriaMode: 'ALL',
  activeModes: ['TRICODE', 'FULL_NAME', 'SCENARIO_B', 'SCENARIO_C', 'PLAYER_J1'],
  conjunctionDeg: 0,
  includeNode: false,
  includeChiron: false,
  bodiesMode: '10P_PURE',
  inputSourceMode: 'ncaab_official',
};

export const DEFAULT_SHEETS_SETTINGS: SheetsSettings = {
  mode: 'workbench',
  export_to_sheets: false,
  exportToSheets: false,
  intermediate_sync_scope: 'SELECTED_SEASON',
  intermediateSyncScope: 'SELECTED_SEASON',
  intermediate_sync_season: '2026-27',
  intermediateSyncSeason: '2026-27',
  workbench_sheet_id: '',
  astro_workbench_id: '',
  astro_workbench_tab: 'NCAAB_ASTRO_WORKBENCH',
  ncaab_games_input_id: '',
  ncaab_games_input_tab: 'NCAAB_Games_Input',
  geomantic_input_id: '',
  geomantic_input_tab: 'NCAAB_Step0_Geomantic_Input',
  step0_planetary_id: '',
  step0_planetary_tab: 'NCAAB_Step0_Geomantic_Input',
  astro_input_id: '',
  astro_input_tab: 'NCAAB_Astro_Input',
  astro_header_id: '',
  astro_header_tab: 'NCAAB_Astro_Header_Input',
  aspects_id: '',
  aspects_tab: 'NCAAB_Step2_Aspects',
  result_degree_id: '',
  result_degree_tab: 'NCAAB_Step3_Result_Degree',
  node_output_tab: 'NCAAB_Node_Output',
  decan_calc_id: '',
  narrow_copy_tab: 'NCAAB_Step4_Narrow_Search_Copy',
  run_log_tab: 'NCAAB_Run_Log',
  master_75col_id: '',
  master_75col_tab: 'NCAAB_Master_75Col',
  step_r4_id: '',
  ncaab_94col_tricode_id: '',
  ncaab_94col_tricode_tab: 'NCAAB_94COL_TRICODE',
  ncaab_113col_tricode_id: '',
  ncaab_113col_tricode_tab: 'NCAAB_113COL_UPLOADER_TRICODE',
  ncaab_94col_fullname_id: '',
  ncaab_94col_fullname_tab: 'NCAAB_94COL_FULLNAME',
  ncaab_113col_fullname_id: '',
  ncaab_113col_fullname_tab: 'NCAAB_113COL_UPLOADER_FULLNAME',
  ncaab_94col_scenario_b_id: '',
  ncaab_94col_scenario_b_tab: 'NCAAB_94COL_SCENARIO_B',
  ncaab_113col_scenario_b_id: '',
  ncaab_113col_scenario_b_tab: 'NCAAB_113COL_UPLOADER_SCENARIO_B',
  ncaab_94col_scenario_c_id: '',
  ncaab_94col_scenario_c_tab: 'NCAAB_94COL_SCENARIO_C',
  ncaab_113col_scenario_c_id: '',
  ncaab_113col_scenario_c_tab: 'NCAAB_113COL_UPLOADER_SCENARIO_C',
  ncaab_94col_player_j1_id: '',
  ncaab_94col_player_j1_tab: 'NCAAB_94COL_PLAYER_J1',
  ncaab_113col_player_j1_id: '',
  ncaab_113col_player_j1_tab: 'NCAAB_113COL_UPLOADER_PLAYER_J1',
  tab_gids: {},
};

const PLACEHOLDER_MARKERS = new Set([
  '',
  'NONE',
  'NULL',
  'PARQUET_SAFE_MODE',
  'PASTE_NEW_NCAAB_SHEET_ID_OR_LEAVE_PARQUET_SAFE_MODE',
  'PASTE_SHEET_ID_HERE',
]);

export function safeStr(val: unknown, fallback = ''): string {
  if (val === null || val === undefined) return fallback;
  return String(val);
}

export function safeArr<T>(val: readonly T[] | T[] | null | undefined): T[];
export function safeArr<T = unknown>(val: unknown): T[];
export function safeArr<T>(val: unknown): T[] {
  return Array.isArray(val) ? (val as T[]) : [];
}

export function toSafeNumber(val: unknown): number | null {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
}

export function formatNum(val: unknown, fallback = '0'): string {
  const n = toSafeNumber(val);
  if (n === null) return fallback;
  return n.toLocaleString('en-US');
}

export function formatBytes(bytes: unknown): string {
  const n = toSafeNumber(bytes);
  if (n === null || n <= 0) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function extractSpreadsheetId(raw: unknown): string {
  const s = safeStr(raw).trim();
  if (!s) return '';
  const sUp = s.toUpperCase();
  if (PLACEHOLDER_MARKERS.has(sUp) || sUp.startsWith('PASTE_NEW_NCAAB')) return '';
  const match = s.match(/\/spreadsheets\/d\/([a-zA-Z0-9-_]+)/);
  const cand = match && match[1] ? match[1].trim() : s.split('/')[0].split('?')[0].trim();
  if (PLACEHOLDER_MARKERS.has(cand.toUpperCase()) || cand.toUpperCase().startsWith('PASTE_NEW_NCAAB')) {
    return '';
  }
  return cand;
}

export function buildSpreadsheetUrl(rawIdOrUrl: unknown, gid?: number | null): string {
  const sid = extractSpreadsheetId(rawIdOrUrl);
  if (!sid) return '';
  if (gid !== null && gid !== undefined) {
    return `https://docs.google.com/spreadsheets/d/${sid}/edit#gid=${gid}`;
  }
  return `https://docs.google.com/spreadsheets/d/${sid}/edit`;
}

export function getTableDataRows(meta?: DatasetTableMeta | null): number {
  if (!meta) return 0;
  return toSafeNumber(meta.dataRows ?? meta.rowCount) ?? 0;
}
