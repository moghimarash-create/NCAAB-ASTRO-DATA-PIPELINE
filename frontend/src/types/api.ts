export type ConcreteGematriaMode = 'TRICODE' | 'FULL_NAME' | 'SCENARIO_B' | 'SCENARIO_C' | 'PLAYER_J1';
export type GematriaRunMode = ConcreteGematriaMode | 'BOTH' | 'ALL';
export type BodiesMode = '10P_PURE' | '12B_LEGACY' | '11B_NODE_ONLY' | '11B_CHIRON_ONLY';
export type TeamScope = 'KALSHI_D1_MAJOR' | 'FULL_D1_ALL';
export type InputSourceMode = 'ncaab_official' | 'google_sheets' | 'uploaded';
export type IntermediateSyncScope = 'SELECTED_SEASON' | 'ALL_SEASONS';

export interface Step0Config {
  schemaVersion?: number;
  leagueCode: 'NCAAB';
  currentSeasonBoundary?: string;
  startSeason: string;
  endSeason: string;
  seasons: string[];
  teamScope: TeamScope;
  teamScopeLabelFa?: string;
  includePlayoffs: boolean;
  gematriaMode: GematriaRunMode;
  activeModes: ConcreteGematriaMode[];
  conjunctionDeg: 0 | 360;
  includeNode: boolean;
  includeChiron: boolean;
  bodiesMode: BodiesMode;
  bodiesModeLabelFa?: string;
  excludeChiron?: boolean;
  inputSourceMode: InputSourceMode;
}

export interface SheetsSettings {
  mode: 'workbench' | 'separate';
  export_to_sheets: boolean;
  exportToSheets?: boolean;
  intermediate_sync_scope: IntermediateSyncScope;
  intermediateSyncScope?: IntermediateSyncScope;
  intermediate_sync_season: string;
  intermediateSyncSeason?: string;
  workbench_sheet_id: string;
  astro_workbench_id: string;
  astro_workbench_tab: string;
  ncaab_games_input_id: string;
  ncaab_games_input_tab: string;
  geomantic_input_id: string;
  geomantic_input_tab: string;
  step0_planetary_id: string;
  step0_planetary_tab: string;
  astro_input_id: string;
  astro_input_tab: string;
  astro_header_id: string;
  astro_header_tab: string;
  aspects_id: string;
  aspects_tab: string;
  result_degree_id: string;
  result_degree_tab: string;
  node_output_tab: string;
  decan_calc_id: string;
  narrow_copy_tab: string;
  run_log_tab: string;
  master_75col_id: string;
  master_75col_tab: string;
  step_r4_id: string;
  ncaab_94col_tricode_id: string;
  ncaab_94col_tricode_tab: string;
  ncaab_113col_tricode_id: string;
  ncaab_113col_tricode_tab: string;
  ncaab_94col_fullname_id: string;
  ncaab_94col_fullname_tab: string;
  ncaab_113col_fullname_id: string;
  ncaab_113col_fullname_tab: string;
  ncaab_94col_scenario_b_id: string;
  ncaab_94col_scenario_b_tab: string;
  ncaab_113col_scenario_b_id: string;
  ncaab_113col_scenario_b_tab: string;
  ncaab_94col_scenario_c_id: string;
  ncaab_94col_scenario_c_tab: string;
  ncaab_113col_scenario_c_id: string;
  ncaab_113col_scenario_c_tab: string;
  ncaab_94col_player_j1_id: string;
  ncaab_94col_player_j1_tab: string;
  ncaab_113col_player_j1_id: string;
  ncaab_113col_player_j1_tab: string;
  tab_gids?: Record<string, number>;
}

export interface ArchiveSeasonBreakdown {
  total: number;
  settled: number;
  pending: number;
  neutral?: number;
}

export interface NCAABArchiveSummary {
  source?: string;
  seasons: string[];
  teamScope?: TeamScope;
  includePlayoffs: boolean;
  totalGames: number;
  settledGames: number;
  pendingGames: number;
  neutralGames: number;
  firstDate: string | null;
  lastDate: string | null;
  lastSettledDate: string | null;
  perSeason: Record<string, ArchiveSeasonBreakdown>;
  fetchedAt?: string;
  updatedAt?: string;
}

export interface StepRunState {
  stepKey: string;
  status: 'idle' | 'running' | 'success' | 'error';
  startedAt: string | null;
  finishedAt: string | null;
  durationMs: number | null;
  rowsWritten: number | null;
  message: string | null;
  error: string | null;
  stamp?: Record<string, unknown>;
  extra?: Record<string, unknown>;
}

export interface PipelineStepItem {
  key: string;
  tab: number;
  code: string;
  nameFa: string;
  descriptionFa: string;
  tableBase: string;
  secondaryTableBase?: string;
  table: string;
  secondaryTable: string;
  tableTricode: string;
  tableFullname: string;
  tableScenarioB?: string;
  tableScenarioC?: string;
  tablePlayerJ1?: string;
  sheetTarget: string;
  sheetId: string;
  sheetTab: string;
  sheetGid: number | null;
  sheetUrl: string;
  stampMatchesStep0: boolean;
  state: StepRunState;
}

export interface DatasetTableMeta {
  table: string;
  tableName: string;
  rowCount: number;
  totalRows: number;
  dataRows: number;
  colCount: number;
  columnsCount: number;
  headersPreview: string[];
  source: string;
  updatedAt: string;
  stamp: Record<string, unknown>;
}

export interface ActiveJob {
  jobId: string;
  steps: string[];
  currentStep: string | null;
  status: 'running' | 'success' | 'error';
  leagueCode: string;
  teamScope?: TeamScope;
  seasonsLabel: string;
  includePlayoffs: boolean;
  gematriaMode: GematriaRunMode;
  activeModes: ConcreteGematriaMode[];
  conjunctionDeg: number;
  bodiesMode: string;
  includeNode: boolean;
  includeChiron: boolean;
  importFromSheets: boolean;
  exportToSheets: boolean;
  startedAt: string;
  finishedAt: string | null;
  durationMs: number | null;
  error: string | null;
  logs: string[];
}

export interface TwinAccuracyBucket {
  thresholdKey: 'ALL_HISTORY' | 'GE_75' | 'GE_85' | 'GE_90' | string;
  thresholdLabelFa: string;
  minMatchPct: number;
  evaluatedGames: number;
  decisiveGames: number;
  wins: number;
  losses: number;
  ties: number;
  winRateDecisivePct: number | null;
  winRateAllPct: number | null;
  coveragePct: number;
  avgMatchScorePct: number | null;
}

export interface TwinAccuracyModeEntry {
  gematriaMode: ConcreteGematriaMode;
  modeLabelFa: string;
  isDifferential: boolean;
  totalSettledGames: number;
  settledWithPriorHistory: number;
  buckets: TwinAccuracyBucket[];
  bucketsByKey: Record<string, TwinAccuracyBucket>;
}

export interface TwinAccuracyBenchmark {
  ok: boolean;
  computedAt: string;
  thresholds: Array<{ key: string; labelFa: string; minMatchPct: number }>;
  modes: TwinAccuracyModeEntry[];
  byMode: Partial<Record<ConcreteGematriaMode, TwinAccuracyModeEntry>>;
}

export interface AuditCheckItem {
  id: string;
  number: number;
  titleFa: string;
  passed: boolean;
  summaryFa: string;
  details: Record<string, unknown>;
}

export interface NCAABAuditReport {
  ok: boolean;
  mode?: ConcreteGematriaMode | 'ALL';
  allPassed: boolean;
  passedCount: number;
  totalChecks: number;
  gematriaMode: ConcreteGematriaMode;
  teamScope?: TeamScope;
  seasonsLabel: string;
  conjunctionDeg: number;
  bodiesMode: string;
  auditedAt: string;
  durationMs: number;
  checks: AuditCheckItem[];
  auditsByMode?: Partial<Record<ConcreteGematriaMode, NCAABAuditReport>>;
  twinBenchmark?: TwinAccuracyBenchmark | null;
}

export interface NCAABExportSummary {
  gematriaMode: ConcreteGematriaMode;
  teamScope?: TeamScope;
  seasonsLabel: string;
  bodiesMode: string;
  conjunctionDeg: number;
  totalGames: number;
  settledGames: number;
  pendingGames: number;
  falseNaCount: number;
  columnsCount: number;
  uploaderColumnsCount: number;
  xlsxFilename: string;
  xlsxPath: string;
  xlsxSizeBytes: number;
  csvFilename: string;
  csvPath: string;
  csvWithMetaFilename: string;
  csvWithMetaPath: string;
  parquet113Filename?: string;
  parquet113Path?: string;
  parquet113SizeBytes?: number;
  parquet94Filename?: string;
  parquet94Path?: string;
  parquet94SizeBytes?: number;
  builtAt: string;
}

export interface ExportModeStatusItem {
  mode: ConcreteGematriaMode;
  exportTag: string;
  ready: boolean;
  totalGames: number;
  settledGames: number;
  pendingGames: number;
  columns94: number;
  columns113: number;
  includesIsNeutralSite: boolean;
  auditPassed: boolean;
  auditPassedCount: number;
  auditTotalChecks: number;
  parquet113SizeBytes: number;
  parquet94SizeBytes: number;
  updatedAt: string;
  stamp: Record<string, unknown>;
  downloadUrl113: string;
  downloadUrl94: string;
  downloadUrlDefault: string;
}

export interface ExportStatusResponse {
  ok: boolean;
  service: string;
  leagueCode: 'NCAAB';
  currentSeasonBoundary: string;
  seasons: string[];
  seasonsLabel: string;
  teamScope: TeamScope;
  includePlayoffs: boolean;
  bodiesMode: string;
  conjunctionDeg: number;
  readyModesCount: number;
  totalModesCount: number;
  allModesReady: boolean;
  allAuditsPassed: boolean;
  googleSheetsSafeCeilingCells: number;
  googleSheetsHardLimitCells: number;
  modes: Record<ConcreteGematriaMode, ExportModeStatusItem>;
  checkedAt: string;
}

export interface SheetTargetInfo {
  sheetId: string;
  tabName: string;
  gid: number | null;
  sheetUrl: string;
}

export interface FinalSheetsInfoMap {
  TRICODE: SheetTargetInfo;
  FULL_NAME: SheetTargetInfo;
  SCENARIO_B?: SheetTargetInfo;
  SCENARIO_C?: SheetTargetInfo;
  PLAYER_J1?: SheetTargetInfo;
  TRICODE_113?: SheetTargetInfo;
  FULL_NAME_113?: SheetTargetInfo;
  SCENARIO_B_113?: SheetTargetInfo;
  SCENARIO_C_113?: SheetTargetInfo;
  PLAYER_J1_113?: SheetTargetInfo;
}

export interface RosterSyncSummary {
  cachedBoxscoreGames: number;
  totalPlayerRows: number;
  totalRosterPlayers: number;
  totalActivePlayers: number;
  totalOutOrSuspendedPlayers: number;
  espnTeamsCount: number;
  pendingSummariesChecked?: number;
  boxscoreParquetPath: string;
  syncedAt: string | null;
}

export interface GameRosterPlayerItem {
  rank: number;
  personId: string;
  playerName: string;
  playerNameAscii: string;
  nameGem: number;
  rawJersey: string;
  effectiveJersey: number;
  deg1: number;
  deg2: number;
  deg3: number;
  degrees: [number, number, number];
  pregameMpg: number;
  priorGamesUsed: number;
  mpgSource: string;
  weightWithin12: number;
  weightIn12Plus1: number;
  channelBScore: number;
  channelCScore: number;
  channelDScore: number;
  spreadCvsB: number;
  harmonyRatio: number;
  astroPowerRaw: number;
}

export interface GameRosterExcludedPlayerItem {
  personId: string;
  playerName: string;
  rawJersey: string;
  reason: string;
  detail: string;
  pregameMpg: number;
}

export interface GameRosterClubAnchor {
  mode: string;
  shareWeight: number;
  horizonPole: string;
  horizonDeg: number;
  degrees: [number, number, number];
  channelBScore: number;
  channelCScore: number;
  channelDScore: number;
  astroPowerRaw: number;
}

export interface GameRosterSide {
  tricode: string;
  fullName: string;
  rosterSource: string;
  activeCount: number;
  rosterShareWeight: number;
  clubAnchor: GameRosterClubAnchor;
  activeTop12: GameRosterPlayerItem[];
  excludedPlayers: GameRosterExcludedPlayerItem[];
}

export interface GameRosterResponse {
  ok: boolean;
  gameId: string;
  season: string;
  gameDateEt: string;
  scheduledStartUtc: string;
  matchup: string;
  arenaName: string;
  isSettled: boolean;
  gameStatusText: string;
  ascDeg: number;
  dscDeg: number;
  formula: string;
  home: GameRosterSide;
  away: GameRosterSide;
  homeChannelScores?: { B: number; C: number; D: number };
  awayChannelScores?: { B: number; C: number; D: number };
  netChannelScores?: { B: number; C: number; D: number };
}

export interface WorkbenchTabStatusItem {
  order: number;
  key: string;
  tab: string;
  stage: string;
  scope: string;
  description: string;
  sheetId: string;
  tabName: string;
  gid: number | null;
  sheetUrl: string;
  colCount: number;
}

export interface InitializedTabReportItem {
  order: number;
  targetKey: string;
  spreadsheetId: string;
  tabName: string;
  gid: number;
  created: boolean;
  colCount: number;
  plainTextColumns: string[];
  sheetUrl: string;
}

export interface WorkbenchInitReport {
  ok: boolean;
  primarySpreadsheetId: string;
  primarySheetUrl: string;
  totalTabsInitialized: number;
  durationSec: number;
  serviceAccountEmail: string | null;
  initializedAt?: string;
  tabs: InitializedTabReportItem[];
}

export interface SyncedTabReportItem {
  targetKey: string;
  spreadsheetId: string;
  tabName: string;
  gid: number;
  rowsWritten: number;
  dataRows: number;
  colCount: number;
  plainTextColumns?: string[];
  seasonScoped?: boolean;
  sheetUrl: string;
  syncedAt?: string;
}

export interface SheetsSyncReport {
  ok: boolean;
  primarySpreadsheetId: string;
  primarySheetUrl: string;
  serviceAccountEmail: string | null;
  intermediateSyncScope: IntermediateSyncScope;
  intermediateSyncSeason: string;
  compactSyncApplied?: boolean;
  compactSyncReason?: string;
  projectedTotalCells?: number;
  finalPlannedCells?: number;
  safeCeilingCells?: number;
  totalTabsSynced: number;
  totalRowsWritten: number;
  totalDataRowsWritten: number;
  durationSec: number;
  syncedAt: string;
  tabs: SyncedTabReportItem[];
}

export interface OverviewResponse {
  ok: boolean;
  service: string;
  leagueCode?: 'NCAAB';
  currentSeasonBoundary?: string;
  parquetSafeModeDefault: boolean;
  exportToSheets: boolean;
  parquetSafeModeActive: boolean;
  sheetsConfigPath?: string;
  primarySheetId: string;
  primarySheetUrl: string;
  inputSheetInfo: SheetTargetInfo;
  finalSheetsInfo: FinalSheetsInfoMap;
  workbenchTabs?: WorkbenchTabStatusItem[];
  lastWorkbenchInitReport?: WorkbenchInitReport | null;
  lastSheetsSyncReport?: SheetsSyncReport | null;
  rosterSyncSummary?: RosterSyncSummary | null;
  exportStatus?: ExportStatusResponse | null;
  availableSeasons: string[];
  dataDir: string;
  step0Config: Step0Config;
  expectedStamp: Record<string, unknown>;
  sheetsSettings: SheetsSettings;
  hasServiceAccount: boolean;
  serviceAccountEmail: string | null;
  client_email: string | null;
  archiveSummary: NCAABArchiveSummary | null;
  steps: PipelineStepItem[];
  tables: Record<string, DatasetTableMeta>;
  activeJob: ActiveJob | null;
  auditsByMode: Partial<Record<ConcreteGematriaMode, NCAABAuditReport>>;
  exportsByMode: Partial<Record<ConcreteGematriaMode, NCAABExportSummary>>;
  twinBenchmark?: TwinAccuracyBenchmark | null;
  stepM1Audit: NCAABAuditReport | null;
  stepM2Summary: NCAABExportSummary | null;
}

export interface TablePreviewResponse {
  ok: boolean;
  table: string;
  meta: DatasetTableMeta | null;
  headers: string[];
  rows: (string | number | null)[][];
  totalDataRows: number;
  limit: number;
  offset: number;
}

export interface MatrixCellItem {
  channel: 'B' | 'C' | 'D';
  gematriaValue: number;
  awayGematriaValue?: number;
  roleFa: string;
  active: boolean;
  rawSymbol: string;
  symbol: string;
  aspectName: string;
  aspectDeg: number | null;
  aspectElem: string;
  interaction: string;
  weight: number;
  nature: string;
  homeActive?: boolean;
  awayActive?: boolean;
  homeSymbol?: string;
  awaySymbol?: string;
  homeAspectName?: string;
  awayAspectName?: string;
  homeContribution?: number;
  awayContribution?: number;
  signedContribution: number;
}

export interface PlanetMatrixRow {
  planetIndex: number;
  planet: string;
  planetFa: string;
  planetSymbol: string;
  planetElement: string;
  planetPole: number;
  planetPoleLabel: string;
  group: 'FAST_5' | 'OUTER_5';
  activeCells: number;
  homeRowScore?: number;
  awayRowScore?: number;
  rowSignedScore: number;
  planetTotalScore?: number;
  cells: MatrixCellItem[];
}

export interface SelectorGameItem {
  gameId: string;
  season: string;
  gameDateEt: string;
  matchup: string;
  arenaName: string;
  isNeutral: boolean;
  isSettled: boolean;
  scoreLabel: string;
}

export interface GameMatrixResponse {
  ok: boolean;
  gematriaMode: ConcreteGematriaMode;
  isDifferential?: boolean;
  gameId: string;
  season: string;
  gameDateEt: string;
  localDate: string;
  weekday: string;
  awayTricode: string;
  homeTricode: string;
  awayFullName: string;
  homeFullName: string;
  matchup: string;
  arenaName: string;
  arenaCity: string;
  arenaState: string;
  arenaTz: string;
  arenaLat: number;
  arenaLon: number;
  isNeutral: boolean;
  startTimeUtc: string;
  startTimeLocal: string;
  startTimeEt: string;
  dayRuler: string;
  hourRuler: string;
  hourIndex: number;
  ascDeg: number;
  dscDeg?: number;
  mcDeg: number;
  retroCount: number;
  velocityRegime: string;
  isSettled: boolean;
  actualDir: string;
  awayScore: number | string;
  homeScore: number | string;
  scoreDiff: number | string;
  totalPoints: number | string;
  homeGem: number;
  awayGem: number;
  combinedGem: number;
  degrees: [number, number, number];
  homeDegrees?: [number, number, number] | null;
  awayDegrees?: [number, number, number] | null;
  conjunctionDeg: number;
  channelBScore: number;
  channelCScore: number;
  channelDScore: number;
  spreadCvsB: number;
  homeChannelScores?: { B: number; C: number; D: number } | null;
  awayChannelScores?: { B: number; C: number; D: number } | null;
  matrix30: PlanetMatrixRow[];
  homeMatrix30?: PlanetMatrixRow[] | null;
  awayMatrix30?: PlanetMatrixRow[] | null;
  diffMatrix30?: PlanetMatrixRow[] | null;
  gameRoster?: GameRosterResponse | null;
  matchingGamesTotal: number;
  selectorGames: SelectorGameItem[];
}

export interface NCAABTeamAuditItem {
  espn_id: string;
  tricode: string;
  kalshi_code: string;
  full_name: string;
  conference: string;
  is_kalshi_major: boolean;
  tricode_gem: number;
  tricode_deg: number;
  full_name_gem: number;
  full_name_deg: number;
  default_arena: string;
  city: string;
  state: string;
  lat: number;
  lon: number;
  tz: string;
}

export interface NCAABTeamsReferenceResponse {
  ok: boolean;
  leagueCode: 'NCAAB';
  totalD1Teams: number;
  kalshiMajorTeamsCount: number;
  returnedTeamsCount: number;
  englishGemTable: Record<string, number>;
  teams: NCAABTeamAuditItem[];
  neutralVenues: Array<{
    arena_name: string;
    arena_city: string;
    arena_state: string;
    lat: number;
    lon: number;
    tz: string;
  }>;
}

export interface SheetSyncActiveState {
  targetKey: string;
  direction: 'export' | 'import';
}

export interface SheetSyncFeedback {
  type: 'ok' | 'err' | 'info';
  text: string;
  sheetUrl?: string;
  tabName?: string;
  gid?: number | null;
}
