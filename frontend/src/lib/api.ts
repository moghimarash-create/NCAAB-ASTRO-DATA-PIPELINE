import type {
  ActiveJob,
  ConcreteGematriaMode,
  DatasetTableMeta,
  ExportStatusResponse,
  GameMatrixResponse,
  GameRosterResponse,
  NCAABArchiveSummary,
  NCAABAuditReport,
  NCAABTeamsReferenceResponse,
  OverviewResponse,
  RosterSyncSummary,
  SheetsSettings,
  SheetsSyncReport,
  Step0Config,
  TablePreviewResponse,
  TeamScope,
  WorkbenchInitReport,
} from '../types/api';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers ?? {}),
    },
  });
  const text = await resp.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : {};
  } catch {
    throw new Error(`پاسخ نامعتبر از سرور (${resp.status}): ${text.slice(0, 180)}`);
  }
  if (!resp.ok) {
    const detail =
      parsed && typeof parsed === 'object' && 'detail' in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `HTTP ${resp.status}`;
    throw new Error(detail);
  }
  return parsed as T;
}

export const api = {
  getOverview(): Promise<OverviewResponse> {
    return requestJson<OverviewResponse>('/api/overview');
  },

  getExportStatus(): Promise<ExportStatusResponse> {
    return requestJson<ExportStatusResponse>('/api/export/status');
  },

  getNcaabTeamsReference(scope: TeamScope = 'FULL_D1_ALL'): Promise<NCAABTeamsReferenceResponse> {
    const qs = new URLSearchParams({ scope });
    return requestJson<NCAABTeamsReferenceResponse>(`/api/ncaab/teams?${qs.toString()}`);
  },

  fetchNcaabArchive(params: {
    startSeason: string;
    endSeason: string;
    teamScope: TeamScope;
    includePlayoffs: boolean;
  }): Promise<{ ok: boolean; archiveSummary: NCAABArchiveSummary; step0Config: Step0Config }> {
    return requestJson('/api/ncaab/fetch-archive', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  },

  syncNcaabRosters(params?: {
    syncSheets?: boolean;
    recomputePlayerJ1?: boolean;
    wait?: boolean;
  }): Promise<{
    ok: boolean;
    jobId?: string;
    job?: ActiveJob;
    durationMs?: number;
    rosterSyncSummary?: RosterSyncSummary | null;
    recomputedPlayerJ1?: boolean;
    syncedSheets?: boolean;
  }> {
    return requestJson('/api/ncaab/sync-rosters', {
      method: 'POST',
      body: JSON.stringify({
        syncSheets: Boolean(params?.syncSheets),
        recomputePlayerJ1: params?.recomputePlayerJ1 ?? true,
        wait: params?.wait ?? false,
      }),
    });
  },

  getGameRoster(gameId: string): Promise<GameRosterResponse> {
    const qs = new URLSearchParams({ game_id: gameId });
    return requestJson<GameRosterResponse>(`/api/ncaab/game-roster?${qs.toString()}`);
  },

  uploadNcaabGames(file: File): Promise<{
    ok: boolean;
    archiveSummary: NCAABArchiveSummary;
    step0Config: Step0Config;
  }> {
    const fd = new FormData();
    fd.append('file', file);
    return requestJson('/api/ncaab/upload-games', {
      method: 'POST',
      body: fd,
    });
  },

  pushGamesInputToSheets(): Promise<{
    ok: boolean;
    rowsExported: number;
    sheetResult: {
      spreadsheetId: string;
      tabName: string;
      gid: number;
      rowsWritten: number;
      sheetUrl: string;
    };
  }> {
    return requestJson('/api/ncaab/sheets/push-input', { method: 'POST' });
  },

  pullGamesInputFromSheets(): Promise<{
    ok: boolean;
    archiveSummary: NCAABArchiveSummary;
    step0Config: Step0Config;
  }> {
    return requestJson('/api/ncaab/sheets/pull-input', { method: 'POST' });
  },

  updateStep0Config(payload: Partial<Step0Config>): Promise<{ ok: boolean; step0Config: Step0Config }> {
    return requestJson('/api/config/step0', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  updateSheetsSettings(payload: Partial<SheetsSettings>): Promise<{
    ok: boolean;
    sheetsConfigPath?: string;
    exportToSheets: boolean;
    parquetSafeModeActive: boolean;
    primarySheetId: string;
    primarySheetUrl: string;
    sheetsSettings: SheetsSettings;
  }> {
    return requestJson('/api/settings/sheets', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  },

  initializeWorkbench(payload?: Partial<SheetsSettings>): Promise<{
    ok: boolean;
    report: WorkbenchInitReport;
  }> {
    return requestJson('/api/settings/sheets/initialize-workbench', {
      method: 'POST',
      body: JSON.stringify(payload ? { sheetsSettings: payload } : {}),
    });
  },

  syncAllSheets(params?: {
    sheetsSettings?: Partial<SheetsSettings>;
    wait?: boolean;
  }): Promise<{
    ok: boolean;
    job: ActiveJob;
    syncReport?: SheetsSyncReport | null;
  }> {
    const waitQs = params?.wait ? '?wait=true' : '';
    return requestJson(`/api/settings/sheets/sync-all${waitQs}`, {
      method: 'POST',
      body: JSON.stringify({
        sheetsSettings: params?.sheetsSettings,
        wait: Boolean(params?.wait),
      }),
    });
  },

  runPipeline(params: {
    stepKey?: string;
    steps?: string[];
    runGroup?: 'ALL';
    step0Config?: Partial<Step0Config>;
    importFromSheets?: boolean;
    exportToSheets?: boolean;
    wait?: boolean;
  }): Promise<{ ok: boolean; job: ActiveJob }> {
    return requestJson('/api/pipeline/run', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  },

  manualSheetExport(
    targetKey: string,
    mode: ConcreteGematriaMode = 'TRICODE',
  ): Promise<{
    ok: boolean;
    result: {
      spreadsheetId: string;
      tabName: string;
      gid: number;
      rowsWritten: number;
      seasonScoped: boolean;
      sheetUrl: string;
    };
  }> {
    return requestJson(`/api/pipeline/sheets/${encodeURIComponent(targetKey)}/export?mode=${mode}`, {
      method: 'POST',
    });
  },

  manualSheetImport(
    targetKey: string,
    mode: ConcreteGematriaMode = 'TRICODE',
  ): Promise<{
    ok: boolean;
    table?: DatasetTableMeta;
    archiveSummary?: NCAABArchiveSummary;
    sheetInfo?: {
      spreadsheetId: string;
      tabName: string;
      gid: number | null;
      rowsRead: number;
      sheetUrl: string;
    };
  }> {
    return requestJson(`/api/pipeline/sheets/${encodeURIComponent(targetKey)}/import?mode=${mode}`, {
      method: 'POST',
    });
  },

  previewTable(params: {
    tableName: string;
    limit?: number;
    offset?: number;
    search?: string;
    season?: string;
    rowFilter?: 'ALL' | 'SETTLED' | 'PENDING';
  }): Promise<TablePreviewResponse> {
    const qs = new URLSearchParams();
    qs.set('limit', String(params.limit ?? 60));
    qs.set('offset', String(params.offset ?? 0));
    if (params.search) qs.set('search', params.search);
    if (params.season) qs.set('season', params.season);
    if (params.rowFilter) qs.set('rowFilter', params.rowFilter);
    return requestJson(`/api/table/${encodeURIComponent(params.tableName)}?${qs.toString()}`);
  },

  getGameMatrix(params: {
    mode: ConcreteGematriaMode;
    gameId?: string;
    search?: string;
    season?: string;
  }): Promise<GameMatrixResponse> {
    const qs = new URLSearchParams();
    qs.set('mode', params.mode);
    if (params.gameId) qs.set('gameId', params.gameId);
    if (params.search) qs.set('search', params.search);
    if (params.season) qs.set('season', params.season);
    return requestJson(`/api/resonance/game-matrix?${qs.toString()}`);
  },

  runAudit(mode: ConcreteGematriaMode | 'ALL'): Promise<NCAABAuditReport> {
    return requestJson(`/api/merger/audit?mode=${mode}`, {
      method: 'POST',
    });
  },
};
