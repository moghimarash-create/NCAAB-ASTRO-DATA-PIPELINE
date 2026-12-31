import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  CloudUpload,
  ExternalLink,
  Info,
  Loader2,
  ShieldAlert,
  X,
} from 'lucide-react';
import { HeaderBar, type MainTabId } from './components/HeaderBar';
import { ParquetPreviewModal } from './components/ParquetPreviewModal';
import { SheetsConfigModal } from './components/SheetsConfigModal';
import { Tab1NbaPipeline } from './components/Tab1NbaPipeline';
import { Tab2ArenaResonance } from './components/Tab2ArenaResonance';
import { Tab3AuditExport } from './components/Tab3AuditExport';
import { api } from './lib/api';
import {
  buildSpreadsheetUrl,
  DEFAULT_SHEETS_SETTINGS,
  DEFAULT_STEP0_CONFIG,
  extractSpreadsheetId,
  formatNum,
  getTableDataRows,
  safeArr,
  safeStr,
} from './lib/format';
import type {
  ConcreteGematriaMode,
  OverviewResponse,
  PipelineStepItem,
  SheetSyncActiveState,
  SheetSyncFeedback,
  SheetsSettings,
  Step0Config,
  TeamScope,
} from './types/api';

export const App: React.FC = () => {
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootErr, setBootErr] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<MainTabId>('tab1');
  const [dir, setDir] = useState<'rtl' | 'ltr'>('rtl');

  const [exportToSheets, setExportToSheets] = useState<boolean>(false);
  const [togglingSafeMode, setTogglingSafeMode] = useState<boolean>(false);

  const [sheetsModalOpen, setSheetsModalOpen] = useState(false);
  const [previewModal, setPreviewModal] = useState<{ table: string | null; title?: string }>({
    table: null,
  });

  const [sheetSyncing, setSheetSyncing] = useState<SheetSyncActiveState | null>(null);
  const [sheetFeedbackByTarget, setSheetFeedbackByTarget] = useState<
    Record<string, SheetSyncFeedback>
  >({});
  const [safeModeWritePrompt, setSafeModeWritePrompt] = useState<{
    targetKey: string;
    tabName: string;
    mode: ConcreteGematriaMode;
  } | null>(null);
  const [toast, setToast] = useState<SheetSyncFeedback | null>(null);

  useEffect(() => {
    document.documentElement.dir = dir;
    document.documentElement.lang = dir === 'rtl' ? 'fa' : 'en';
  }, [dir]);

  const loadOverview = useCallback(async () => {
    try {
      const res = await api.getOverview();
      setOverview(res);
      const serverExportFlag = Boolean(
        res.exportToSheets ??
          res.sheetsSettings?.exportToSheets ??
          res.sheetsSettings?.export_to_sheets ??
          false,
      );
      setExportToSheets(serverExportFlag);
      setBootErr(null);
    } catch (ex) {
      setBootErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (overview?.activeJob?.status !== 'running') return;
    const timer = window.setInterval(() => {
      void loadOverview();
    }, 1300);
    return () => window.clearInterval(timer);
  }, [overview?.activeJob?.status, loadOverview]);

  const handleToggleExportToSheets = async (next: boolean) => {
    setExportToSheets(next);
    setTogglingSafeMode(true);
    try {
      await api.updateSheetsSettings({
        export_to_sheets: next,
        exportToSheets: next,
      });
      await loadOverview();
      setToast({
        type: next ? 'ok' : 'info',
        text: next
          ? 'سینک خودکار Google Sheets (با گارد سقف ۸.۵M سلول) روشن و روی /app/data ذخیره شد.'
          : 'قفل Parquet Safe Mode فعال شد (نوشتن خودکار در Google Sheets خاموش است).',
      });
    } catch (ex) {
      setToast({
        type: 'err',
        text: `خطا در ذخیره تنظیمات شیت: ${ex instanceof Error ? ex.message : String(ex)}`,
      });
    } finally {
      setTogglingSafeMode(false);
    }
  };

  const handleSaveStep0 = async (updates: Partial<Step0Config>) => {
    await api.updateStep0Config(updates);
    await loadOverview();
    setToast({
      type: 'ok',
      text: 'تنظیمات قفل‌شده Step 0 برای NCAAB با موفقیت ذخیره شد.',
    });
  };

  const handleFetchArchive = async (params: {
    startSeason: string;
    endSeason: string;
    teamScope: TeamScope;
    includePlayoffs: boolean;
  }) => {
    setToast({
      type: 'info',
      text: `در حال دریافت آرشیو ۵ فصل رسمی ESPN NCAAB (${params.startSeason} تا ${params.endSeason} · ${params.teamScope})...`,
    });
    const res = await api.fetchNcaabArchive(params);
    await loadOverview();
    setToast({
      type: 'ok',
      text: `آرشیو رسمی NCAAB بارگذاری شد: ${formatNum(res.archiveSummary.totalGames)} بازی (${formatNum(res.archiveSummary.settledGames)} Final + ${formatNum(res.archiveSummary.pendingGames)} PENDING · ${formatNum(res.archiveSummary.neutralGames)} زمین بی‌طرف).`,
    });
  };

  const handleUploadGamesFile = async (file: File) => {
    const res = await api.uploadNcaabGames(file);
    await loadOverview();
    setToast({
      type: 'ok',
      text: `فایل ${file.name} با موفقیت بارگذاری شد (${formatNum(res.archiveSummary.totalGames)} مسابقه).`,
    });
  };

  const handlePushInputToSheets = async () => {
    const ssCurrent: SheetsSettings = {
      ...DEFAULT_SHEETS_SETTINGS,
      ...(overview?.sheetsSettings ?? {}),
    };
    const hasSid =
      ssCurrent.mode === 'workbench'
        ? Boolean(extractSpreadsheetId(ssCurrent.workbench_sheet_id))
        : Boolean(extractSpreadsheetId(ssCurrent.ncaab_games_input_id));
    if (!hasSid) {
      setToast({
        type: 'info',
        text: 'ابتدا شناسه Google Sheet اختصاصی جدید NCAAB را در پنجره «تنظیم شیت‌ها» وارد و ذخیره کنید.',
      });
      setSheetsModalOpen(true);
      return;
    }
    setToast({
      type: 'info',
      text: 'در حال نوشتن لیست ۵ فصله مسابقات در تب NCAAB_Games_Input گوگل شیت...',
    });
    const res = await api.pushGamesInputToSheets();
    await loadOverview();
    setToast({
      type: 'ok',
      text: `${formatNum(res.rowsExported)} مسابقه با موفقیت در تب «${res.sheetResult.tabName}» ثبت شد.`,
      sheetUrl: res.sheetResult.sheetUrl,
      tabName: res.sheetResult.tabName,
    });
  };

  const handlePullInputFromSheets = async () => {
    const ssCurrent: SheetsSettings = {
      ...DEFAULT_SHEETS_SETTINGS,
      ...(overview?.sheetsSettings ?? {}),
    };
    const hasSid =
      ssCurrent.mode === 'workbench'
        ? Boolean(extractSpreadsheetId(ssCurrent.workbench_sheet_id))
        : Boolean(extractSpreadsheetId(ssCurrent.ncaab_games_input_id));
    if (!hasSid) {
      setToast({
        type: 'info',
        text: 'ابتدا شناسه Google Sheet اختصاصی جدید NCAAB را در پنجره «تنظیم شیت‌ها» وارد و ذخیره کنید.',
      });
      setSheetsModalOpen(true);
      return;
    }
    const res = await api.pullGamesInputFromSheets();
    await loadOverview();
    setToast({
      type: 'ok',
      text: `${formatNum(res.archiveSummary.totalGames)} مسابقه از تب NCAAB_Games_Input گوگل شیت خوانده شد.`,
    });
  };

  const handleSaveSheets = async (payload: Partial<SheetsSettings>) => {
    const res = await api.updateSheetsSettings(payload);
    if (typeof res?.exportToSheets === 'boolean') {
      setExportToSheets(res.exportToSheets);
    }
    await loadOverview();
    setToast({
      type: 'ok',
      text: `تنظیمات Google Sheets اختصاصی NCAAB در ${safeStr(res?.sheetsConfigPath, '/app/data/sheets_config.json')} ذخیره شد.`,
      sheetUrl: safeStr(res?.primarySheetUrl).trim() || undefined,
      tabName: 'NCAAB_ASTRO_WORKBENCH',
    });
  };

  const handleInitializeWorkbench = async (payload: Partial<SheetsSettings>) => {
    const res = await api.initializeWorkbench(payload);
    await loadOverview();
    setToast({
      type: 'ok',
      text: `مقداردهی اولیه شیت NCAAB انجام شد: ${formatNum(res.report.totalTabsInitialized)} تب با پیشوند NCAAB_ و فرمت Plain Text روی GEO-FIG و Game_ID ساخته شدند.`,
      sheetUrl: safeStr(res.report.primarySheetUrl).trim() || undefined,
      tabName: 'NCAAB_ASTRO_WORKBENCH',
    });
    return res.report;
  };

  const handleSyncAllSheets = async (payload: Partial<SheetsSettings>) => {
    const res = await api.syncAllSheets({ sheetsSettings: payload, wait: false });
    await loadOverview();
    setToast({
      type: 'info',
      text: `همگام‌سازی امن ۲۱ تب استاندارد NCAAB_ با گارد سقف ۸.۵M سلول (${res.job.jobId}) آغاز شد.`,
    });
  };

  const handleSyncRosters = async () => {
    setToast({
      type: 'info',
      text: 'همگام‌سازی افزایشی باکس‌اسکور ۵ فصل ESPN (ncaab_boxscores.parquet) + مصدومان زنده و بازمحاسبه PLAYER_J1 آغاز شد...',
    });
    await api.syncNcaabRosters({
      syncSheets: exportToSheets,
      recomputePlayerJ1: true,
      wait: false,
    });
    await loadOverview();
  };

  const handleRunSteps = async (params: {
    stepKey?: string;
    runGroup?: 'ALL';
    step0Config?: Partial<Step0Config>;
    importFromSheets?: boolean;
  }) => {
    setToast(null);
    await api.runPipeline({
      ...params,
      exportToSheets,
      importFromSheets: Boolean(params.importFromSheets),
      wait: false,
    });
    await loadOverview();
  };

  const resolveFallbackTabName = (targetKey: string, allSteps: PipelineStepItem[]): string => {
    const fixedNames: Record<string, string> = {
      astro_workbench: 'NCAAB_ASTRO_WORKBENCH',
      ncaab_games_input: 'NCAAB_Games_Input',
      step0: 'NCAAB_Step0_Geomantic_Input',
      step1_astro: 'NCAAB_Astro_Input',
      step1_header: 'NCAAB_Astro_Header_Input',
      step2: 'NCAAB_Step2_Aspects',
      step3_result: 'NCAAB_Step3_Result_Degree',
      step3_node: 'NCAAB_Node_Output',
      step4_narrow: 'NCAAB_Step4_Narrow_Search_Copy',
      step_r4: 'NCAAB_Master_75Col',
      step4_master75: 'NCAAB_Master_75Col',
      ncaab_94col_tricode: 'NCAAB_94COL_TRICODE',
      ncaab_113col_tricode: 'NCAAB_113COL_UPLOADER_TRICODE',
      ncaab_94col_fullname: 'NCAAB_94COL_FULLNAME',
      ncaab_113col_fullname: 'NCAAB_113COL_UPLOADER_FULLNAME',
      ncaab_94col_scenario_b: 'NCAAB_94COL_SCENARIO_B',
      ncaab_113col_scenario_b: 'NCAAB_113COL_UPLOADER_SCENARIO_B',
      ncaab_94col_scenario_c: 'NCAAB_94COL_SCENARIO_C',
      ncaab_113col_scenario_c: 'NCAAB_113COL_UPLOADER_SCENARIO_C',
      ncaab_94col_player_j1: 'NCAAB_94COL_PLAYER_J1',
      ncaab_113col_player_j1: 'NCAAB_113COL_UPLOADER_PLAYER_J1',
      run_log: 'NCAAB_Run_Log',
    };
    if (fixedNames[targetKey]) return fixedNames[targetKey];
    const stepItem = allSteps.find((s) => s?.sheetTarget === targetKey);
    return safeStr(stepItem?.sheetTab, targetKey);
  };

  const executeManualSheetSync = async (
    direction: 'export' | 'import',
    targetKey: string,
    mode: ConcreteGematriaMode = 'TRICODE',
  ) => {
    const allSteps = safeArr<PipelineStepItem>(overview?.steps);
    const fallbackTab = resolveFallbackTabName(targetKey, allSteps);
    const actionFa = direction === 'export' ? 'نوشتن چانک‌شده در شیت' : 'خواندن از شیت';

    setSheetSyncing({ targetKey, direction });
    setToast({
      type: 'info',
      text: `در حال ${actionFa} برای تب «${fallbackTab}»...`,
      tabName: fallbackTab,
    });

    try {
      if (direction === 'export') {
        const res = await api.manualSheetExport(targetKey, mode);
        const tabName = safeStr(res?.result?.tabName, fallbackTab);
        const scopeNote = res?.result?.seasonScoped ? ' (فصل انتخابی)' : '';
        const okFeedback: SheetSyncFeedback = {
          type: 'ok',
          text: `ثبت چانک‌شده در تب «${tabName}»${scopeNote} انجام شد (${formatNum(res?.result?.rowsWritten)} ردیف).`,
          sheetUrl: safeStr(res?.result?.sheetUrl).trim() || undefined,
          tabName,
          gid: res?.result?.gid ?? null,
        };
        setSheetFeedbackByTarget((prev) => ({ ...prev, [targetKey]: okFeedback }));
        setToast(okFeedback);
      } else {
        const res = await api.manualSheetImport(targetKey, mode);
        const tabName = safeStr(res?.sheetInfo?.tabName, fallbackTab);
        const rowsCount =
          res?.sheetInfo?.rowsRead ??
          res?.archiveSummary?.totalGames ??
          getTableDataRows(res?.table);
        const okFeedback: SheetSyncFeedback = {
          type: 'ok',
          text: `خواندن از تب «${tabName}» به کش داخلی Parquet (${formatNum(rowsCount)} ردیف) انجام شد.`,
          sheetUrl: safeStr(res?.sheetInfo?.sheetUrl).trim() || undefined,
          tabName,
          gid: res?.sheetInfo?.gid ?? null,
        };
        setSheetFeedbackByTarget((prev) => ({ ...prev, [targetKey]: okFeedback }));
        setToast(okFeedback);
      }
      await loadOverview();
    } catch (ex) {
      const errText = ex instanceof Error ? ex.message : String(ex);
      const errFeedback: SheetSyncFeedback = {
        type: 'err',
        text: `خطا هنگام ${actionFa} («${fallbackTab}»): ${errText}`,
        tabName: fallbackTab,
      };
      setSheetFeedbackByTarget((prev) => ({ ...prev, [targetKey]: errFeedback }));
      setToast(errFeedback);
    } finally {
      setSheetSyncing(null);
    }
  };

  const handleManualSheetSync = async (
    direction: 'export' | 'import',
    targetKey: string,
    mode: ConcreteGematriaMode = 'TRICODE',
  ) => {
    const ssCurrent: SheetsSettings = {
      ...DEFAULT_SHEETS_SETTINGS,
      ...(overview?.sheetsSettings ?? {}),
    };
    const allSteps = safeArr<PipelineStepItem>(overview?.steps);
    const stepItem = allSteps.find((s) => s?.sheetTarget === targetKey);
    const tabName = resolveFallbackTabName(targetKey, allSteps);

    const hasSheetId =
      (ssCurrent.mode === 'workbench' && Boolean(extractSpreadsheetId(ssCurrent.workbench_sheet_id))) ||
      Boolean(extractSpreadsheetId(stepItem?.sheetId)) ||
      (targetKey === 'ncaab_94col_tricode' && Boolean(extractSpreadsheetId(ssCurrent.ncaab_94col_tricode_id))) ||
      (targetKey === 'ncaab_113col_tricode' &&
        Boolean(extractSpreadsheetId(ssCurrent.ncaab_113col_tricode_id || ssCurrent.ncaab_94col_tricode_id))) ||
      (targetKey === 'ncaab_94col_fullname' && Boolean(extractSpreadsheetId(ssCurrent.ncaab_94col_fullname_id))) ||
      (targetKey === 'ncaab_113col_fullname' &&
        Boolean(extractSpreadsheetId(ssCurrent.ncaab_113col_fullname_id || ssCurrent.ncaab_94col_fullname_id))) ||
      (targetKey === 'ncaab_94col_scenario_b' && Boolean(extractSpreadsheetId(ssCurrent.ncaab_94col_scenario_b_id))) ||
      (targetKey === 'ncaab_113col_scenario_b' &&
        Boolean(extractSpreadsheetId(ssCurrent.ncaab_113col_scenario_b_id || ssCurrent.ncaab_94col_scenario_b_id))) ||
      (targetKey === 'ncaab_94col_scenario_c' && Boolean(extractSpreadsheetId(ssCurrent.ncaab_94col_scenario_c_id))) ||
      (targetKey === 'ncaab_113col_scenario_c' &&
        Boolean(extractSpreadsheetId(ssCurrent.ncaab_113col_scenario_c_id || ssCurrent.ncaab_94col_scenario_c_id))) ||
      (targetKey === 'ncaab_94col_player_j1' && Boolean(extractSpreadsheetId(ssCurrent.ncaab_94col_player_j1_id))) ||
      (targetKey === 'ncaab_113col_player_j1' &&
        Boolean(extractSpreadsheetId(ssCurrent.ncaab_113col_player_j1_id || ssCurrent.ncaab_94col_player_j1_id)));

    if (!hasSheetId) {
      setToast({
        type: 'info',
        text: `شناسه Google Sheet برای تب «${tabName}» تنظیم نشده است؛ لطفاً شناسه شیت اختصاصی جدید NCAAB را وارد و ذخیره کنید.`,
        tabName,
      });
      setSheetsModalOpen(true);
      return;
    }

    if (direction === 'export' && !exportToSheets) {
      setSafeModeWritePrompt({ targetKey, tabName, mode });
      return;
    }

    await executeManualSheetSync(direction, targetKey, mode);
  };

  const handleRunAuditNow = async (mode: ConcreteGematriaMode | 'ALL') => {
    try {
      const rep = await api.runAudit(mode);
      await loadOverview();
      setToast({
        type: rep.allPassed ? 'ok' : 'err',
        text:
          mode === 'ALL'
            ? rep.allPassed
              ? 'ممیزی ۶/۶ هر ۵ مدل NCAAB (TRICODE، FULL_NAME، SCENARIO_B، SCENARIO_C و PLAYER_J1) و بنچمارک همزادها با موفقیت تایید شد.'
              : 'ممیزی هم‌زمان ۵ مدل در یک یا چند حالت مغایرت گزارش کرد.'
            : rep.allPassed
              ? `ممیزی ۶ شرطی حالت ${mode} با موفقیت کامل (${rep.passedCount}/${rep.totalChecks}) تایید شد.`
              : `ممیزی حالت ${mode} مغایرت گزارش کرد (${rep.passedCount}/${rep.totalChecks}).`,
      });
    } catch (ex) {
      setToast({
        type: 'err',
        text: ex instanceof Error ? ex.message : String(ex),
      });
    }
  };

  if (loading && !overview) {
    return (
      <div className="main-container" style={{ paddingTop: 64, textAlign: 'center' }}>
        <Loader2 size={26} className="spin" style={{ color: 'var(--gold-400)' }} />
        <p style={{ color: 'var(--text-secondary)', marginTop: 10 }}>
          در حال اتصال به موتور ایزوله NCAAB-ASTRO-DATA-PIPELINE...
        </p>
      </div>
    );
  }

  if (bootErr || !overview) {
    return (
      <div className="main-container" style={{ paddingTop: 48 }}>
        <div className="banner banner-crimson">
          <span>خطا در اتصال به بک‌اند: {bootErr ?? 'پاسخی دریافت نشد'}</span>
          <button type="button" className="btn btn-sm" onClick={() => void loadOverview()}>
            تلاش مجدد
          </button>
        </div>
      </div>
    );
  }

  const lockedStep0: Step0Config = { ...DEFAULT_STEP0_CONFIG, ...(overview.step0Config ?? {}) };
  const ss: SheetsSettings = { ...DEFAULT_SHEETS_SETTINGS, ...(overview.sheetsSettings ?? {}) };
  const availableSeasons = safeArr<string>(overview.availableSeasons);
  const safeTables = overview.tables && typeof overview.tables === 'object' ? overview.tables : {};
  const safeSteps = safeArr<PipelineStepItem>(overview.steps);

  const hasConfiguredSheet =
    ss.mode === 'workbench'
      ? Boolean(extractSpreadsheetId(ss.workbench_sheet_id))
      : Boolean(
          extractSpreadsheetId(
            ss.astro_workbench_id ||
              ss.ncaab_games_input_id ||
              ss.geomantic_input_id ||
              ss.step0_planetary_id ||
              ss.ncaab_94col_tricode_id ||
              ss.ncaab_94col_fullname_id ||
              ss.ncaab_94col_scenario_b_id ||
              ss.ncaab_94col_scenario_c_id ||
              ss.ncaab_94col_player_j1_id,
          ),
        );

  const primarySheetUrl =
    safeStr(overview.primarySheetUrl).trim() ||
    (ss.mode === 'workbench' ? buildSpreadsheetUrl(ss.workbench_sheet_id) : '');

  return (
    <div className="app-shell">
      <HeaderBar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        step0Config={lockedStep0}
        exportToSheets={exportToSheets}
        togglingSafeMode={togglingSafeMode}
        onToggleExportToSheets={(next) => void handleToggleExportToSheets(next)}
        hasServiceAccount={Boolean(overview.hasServiceAccount)}
        hasConfiguredSheet={hasConfiguredSheet}
        primarySheetUrl={primarySheetUrl}
        onOpenSheetsModal={() => setSheetsModalOpen(true)}
        dir={dir}
        onToggleDir={() => setDir((d) => (d === 'rtl' ? 'ltr' : 'rtl'))}
        activeJob={overview.activeJob ?? null}
        auditReport={overview.stepM1Audit ?? null}
      />

      <main className="main-container">
        <div
          id="tab-pane-1"
          className={activeTab === 'tab1' ? '' : 'tab-pane-hidden'}
          aria-hidden={activeTab !== 'tab1'}
        >
          <Tab1NbaPipeline
            availableSeasons={availableSeasons}
            step0Config={lockedStep0}
            archiveSummary={overview.archiveSummary ?? null}
            rosterSyncSummary={overview.rosterSyncSummary ?? null}
            inputSheetInfo={overview.inputSheetInfo}
            steps={safeSteps}
            tables={safeTables}
            activeJob={overview.activeJob ?? null}
            exportToSheets={exportToSheets}
            sheetSyncing={sheetSyncing}
            sheetFeedbackByTarget={sheetFeedbackByTarget}
            onSaveStep0={handleSaveStep0}
            onFetchArchive={handleFetchArchive}
            onSyncRosters={handleSyncRosters}
            onUploadGamesFile={handleUploadGamesFile}
            onPushInputToSheets={handlePushInputToSheets}
            onPullInputFromSheets={handlePullInputFromSheets}
            onRunSteps={handleRunSteps}
            onOpenPreview={(table, title) => setPreviewModal({ table, title })}
            onManualSheetSync={handleManualSheetSync}
          />
        </div>

        {activeTab === 'tab2' && (
          <Tab2ArenaResonance step0Config={lockedStep0} availableSeasons={availableSeasons} />
        )}

        {activeTab === 'tab3' && (
          <Tab3AuditExport
            step0Config={lockedStep0}
            auditsByMode={overview.auditsByMode ?? {}}
            exportsByMode={overview.exportsByMode ?? {}}
            exportStatus={overview.exportStatus ?? null}
            twinBenchmark={overview.twinBenchmark ?? null}
            finalSheetsInfo={overview.finalSheetsInfo}
            tables={safeTables}
            sheetSyncing={sheetSyncing}
            onRunAuditNow={handleRunAuditNow}
            onOpenPreview={(table, title) => setPreviewModal({ table, title })}
            onManualSheetSync={handleManualSheetSync}
          />
        )}
      </main>

      {safeModeWritePrompt && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-dialog" style={{ maxWidth: 560 }}>
            <div className="panel-header">
              <div className="panel-title-group">
                <h2 className="panel-title">
                  <ShieldAlert size={18} style={{ color: 'var(--gold-400)' }} />
                  <span>قفل Parquet Safe Mode فعال است</span>
                </h2>
              </div>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setSafeModeWritePrompt(null)}
              >
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              <p style={{ margin: 0, lineHeight: 1.75 }}>
                تایید نوشتن دستی در تب{' '}
                <span className="chip chip-gold mono">{safeModeWritePrompt.tabName}</span>:
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <button
                  id="btn-confirm-manual-write-once"
                  type="button"
                  className="btn btn-teal"
                  style={{ justifyContent: 'flex-start', padding: '10px 14px' }}
                  onClick={() => {
                    const p = safeModeWritePrompt;
                    setSafeModeWritePrompt(null);
                    void executeManualSheetSync('export', p.targetKey, p.mode);
                  }}
                >
                  <CloudUpload size={16} />
                  <span>نوشتن یک‌باره همین تب در Google Sheets (حفظ قفل Safe Mode)</span>
                </button>
                <button
                  id="btn-confirm-enable-sheets-and-write"
                  type="button"
                  className="btn btn-emerald"
                  style={{ justifyContent: 'flex-start', padding: '10px 14px' }}
                  onClick={() => {
                    const p = safeModeWritePrompt;
                    setSafeModeWritePrompt(null);
                    setExportToSheets(true);
                    void api
                      .updateSheetsSettings({ export_to_sheets: true, exportToSheets: true })
                      .finally(() => {
                        void executeManualSheetSync('export', p.targetKey, p.mode);
                      });
                  }}
                >
                  <CheckCircle2 size={16} />
                  <span>روشن کردن دائمی سینک خودکار Google Sheets و ثبت همین تب</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div
          id="floating-toast-notification"
          role="status"
          aria-live="polite"
          className={`floating-toast ${
            toast.type === 'ok' ? 'toast-ok' : toast.type === 'err' ? 'toast-err' : 'toast-info'
          }`}
        >
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 9 }}>
              {sheetSyncing ? (
                <Loader2 size={18} className="spin" style={{ color: 'var(--gold-400)', flexShrink: 0, marginTop: 2 }} />
              ) : toast.type === 'ok' ? (
                <CheckCircle2 size={18} style={{ color: 'var(--emerald-400)', flexShrink: 0, marginTop: 2 }} />
              ) : toast.type === 'err' ? (
                <AlertCircle size={18} style={{ color: 'var(--crimson-400)', flexShrink: 0, marginTop: 2 }} />
              ) : (
                <Info size={18} style={{ color: 'var(--gold-400)', flexShrink: 0, marginTop: 2 }} />
              )}
              <span style={{ lineHeight: 1.6 }}>{toast.text}</span>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              style={{ padding: '3px 7px', flexShrink: 0 }}
              onClick={() => setToast(null)}
            >
              <X size={14} />
            </button>
          </div>
          {toast.sheetUrl && (
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <a
                href={toast.sheetUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn btn-sm btn-emerald"
                style={{ textDecoration: 'none' }}
              >
                <ExternalLink size={13} />
                <span>باز کردن تب ({toast.tabName}) در Google Sheets ↗</span>
              </a>
            </div>
          )}
        </div>
      )}

      <SheetsConfigModal
        isOpen={sheetsModalOpen}
        onClose={() => setSheetsModalOpen(false)}
        settings={ss}
        sheetsConfigPath={overview.sheetsConfigPath}
        workbenchTabs={overview.workbenchTabs}
        lastWorkbenchInitReport={overview.lastWorkbenchInitReport ?? null}
        lastSheetsSyncReport={overview.lastSheetsSyncReport ?? null}
        availableSeasons={availableSeasons}
        hasServiceAccount={Boolean(overview.hasServiceAccount)}
        serviceAccountEmail={overview.serviceAccountEmail ?? null}
        exportToSheets={exportToSheets}
        isPipelineRunning={overview.activeJob?.status === 'running'}
        onToggleExportToSheets={(next) => void handleToggleExportToSheets(next)}
        onSave={handleSaveSheets}
        onInitializeWorkbench={handleInitializeWorkbench}
        onSyncAllSheets={handleSyncAllSheets}
      />

      <ParquetPreviewModal
        tableName={previewModal.table}
        title={previewModal.title}
        availableSeasons={availableSeasons}
        onClose={() => setPreviewModal({ table: null })}
      />
    </div>
  );
};

export default App;
