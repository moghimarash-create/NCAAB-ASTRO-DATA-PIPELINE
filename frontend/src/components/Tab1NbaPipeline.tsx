import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  CloudDownload,
  CloudUpload,
  Database,
  ExternalLink,
  FileUp,
  Filter,
  Loader2,
  Play,
  RefreshCw,
  Save,
  Sparkles,
  Terminal,
  Users,
} from 'lucide-react';
import { formatNum, getTableDataRows, safeArr, safeStr } from '../lib/format';
import type {
  ActiveJob,
  ConcreteGematriaMode,
  DatasetTableMeta,
  GematriaRunMode,
  NCAABArchiveSummary,
  PipelineStepItem,
  RosterSyncSummary,
  SheetSyncActiveState,
  SheetSyncFeedback,
  SheetTargetInfo,
  Step0Config,
  TeamScope,
} from '../types/api';

interface Tab1NcaabPipelineProps {
  availableSeasons: string[];
  step0Config: Step0Config;
  archiveSummary: NCAABArchiveSummary | null;
  rosterSyncSummary?: RosterSyncSummary | null;
  inputSheetInfo: SheetTargetInfo;
  steps: PipelineStepItem[];
  tables: Record<string, DatasetTableMeta>;
  activeJob: ActiveJob | null;
  exportToSheets: boolean;
  sheetSyncing: SheetSyncActiveState | null;
  sheetFeedbackByTarget: Record<string, SheetSyncFeedback>;
  onSaveStep0: (updates: Partial<Step0Config>) => Promise<void>;
  onFetchArchive: (params: {
    startSeason: string;
    endSeason: string;
    teamScope: TeamScope;
    includePlayoffs: boolean;
  }) => Promise<void>;
  onSyncRosters: () => Promise<void>;
  onUploadGamesFile: (file: File) => Promise<void>;
  onPushInputToSheets: () => Promise<void>;
  onPullInputFromSheets: () => Promise<void>;
  onRunSteps: (params: {
    stepKey?: string;
    runGroup?: 'ALL';
    step0Config?: Partial<Step0Config>;
    importFromSheets?: boolean;
  }) => Promise<void>;
  onOpenPreview: (tableName: string, title?: string) => void;
  onManualSheetSync: (
    direction: 'export' | 'import',
    targetKey: string,
    mode?: ConcreteGematriaMode,
  ) => Promise<void>;
}

export const Tab1NbaPipeline: React.FC<Tab1NcaabPipelineProps> = ({
  availableSeasons,
  step0Config,
  archiveSummary,
  rosterSyncSummary,
  inputSheetInfo,
  steps,
  tables,
  activeJob,
  exportToSheets,
  sheetSyncing,
  sheetFeedbackByTarget,
  onSaveStep0,
  onFetchArchive,
  onSyncRosters,
  onUploadGamesFile,
  onPushInputToSheets,
  onPullInputFromSheets,
  onRunSteps,
  onOpenPreview,
  onManualSheetSync,
}) => {
  const [startSeason, setStartSeason] = useState(step0Config.startSeason || '2022-23');
  const [endSeason, setEndSeason] = useState(step0Config.endSeason || '2026-27');
  const [teamScope, setTeamScope] = useState<TeamScope>(step0Config.teamScope || 'KALSHI_D1_MAJOR');
  const [includePlayoffs, setIncludePlayoffs] = useState(Boolean(step0Config.includePlayoffs));
  const [gematriaMode, setGematriaMode] = useState<GematriaRunMode>(step0Config.gematriaMode || 'ALL');
  const [conjunctionDeg, setConjunctionDeg] = useState<0 | 360>(
    step0Config.conjunctionDeg === 360 ? 360 : 0,
  );
  const [includeNode, setIncludeNode] = useState<boolean>(Boolean(step0Config.includeNode));
  const [includeChiron, setIncludeChiron] = useState<boolean>(Boolean(step0Config.includeChiron));

  useEffect(() => {
    setStartSeason(step0Config.startSeason || '2022-23');
    setEndSeason(step0Config.endSeason || '2026-27');
    setTeamScope(step0Config.teamScope || 'KALSHI_D1_MAJOR');
    setIncludePlayoffs(Boolean(step0Config.includePlayoffs));
    setGematriaMode(step0Config.gematriaMode || 'ALL');
    setConjunctionDeg(step0Config.conjunctionDeg === 360 ? 360 : 0);
    setIncludeNode(Boolean(step0Config.includeNode));
    setIncludeChiron(Boolean(step0Config.includeChiron));
  }, [
    step0Config.startSeason,
    step0Config.endSeason,
    step0Config.teamScope,
    step0Config.includePlayoffs,
    step0Config.gematriaMode,
    step0Config.conjunctionDeg,
    step0Config.includeNode,
    step0Config.includeChiron,
  ]);

  const [fetchingArchive, setFetchingArchive] = useState(false);
  const [syncingRosters, setSyncingRosters] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [savingCfg, setSavingCfg] = useState(false);
  const [pushingInputSheet, setPushingInputSheet] = useState(false);
  const [pullingInputSheet, setPullingInputSheet] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const isJobRunning = activeJob?.status === 'running';
  const busy =
    isJobRunning ||
    fetchingArchive ||
    syncingRosters ||
    uploadingFile ||
    savingCfg ||
    pushingInputSheet ||
    pullingInputSheet ||
    Boolean(sheetSyncing);

  const currentDraftPayload = (): Partial<Step0Config> => ({
    startSeason,
    endSeason,
    teamScope,
    includePlayoffs,
    gematriaMode,
    conjunctionDeg,
    includeNode,
    includeChiron,
  });

  const handleFetchOfficialArchive = async () => {
    setLocalError(null);
    setFetchingArchive(true);
    try {
      await onFetchArchive({ startSeason, endSeason, teamScope, includePlayoffs });
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setFetchingArchive(false);
    }
  };

  const handleSyncRostersClick = async () => {
    setLocalError(null);
    setSyncingRosters(true);
    try {
      await onSyncRosters();
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setSyncingRosters(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLocalError(null);
    setUploadingFile(true);
    try {
      await onUploadGamesFile(file);
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setUploadingFile(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleSaveConfigClick = async () => {
    setLocalError(null);
    setSavingCfg(true);
    try {
      await onSaveStep0(currentDraftPayload());
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setSavingCfg(false);
    }
  };

  const handlePushInputClick = async () => {
    setLocalError(null);
    setPushingInputSheet(true);
    try {
      await onPushInputToSheets();
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setPushingInputSheet(false);
    }
  };

  const handlePullInputClick = async () => {
    setLocalError(null);
    setPullingInputSheet(true);
    try {
      await onPullInputFromSheets();
    } catch (ex) {
      setLocalError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setPullingInputSheet(false);
    }
  };

  const inputRowsInCache = getTableDataRows(tables.ncaab_games_input);
  const logs = safeArr<string>(activeJob?.logs);
  const boundaryIso = safeStr(step0Config.currentSeasonBoundary, '2026-11-01');
  const bodiesMode =
    includeNode && includeChiron
      ? '12B_LEGACY'
      : !includeNode && !includeChiron
        ? '10P_PURE'
        : includeNode
          ? '11B_NODE_ONLY'
          : '11B_CHIRON_ONLY';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Panel 1: 5-Season NCAAB Division I Archive, Scope Selector, NCAAB_Games_Input & Step 0 Lock */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Sparkles size={18} style={{ color: 'var(--gold-400)' }} />
              <span>بخش ۱ — آرشیو ۵ فصل بسکتبال دانشگاهی NCAAB، انتخابگر دامنه تیم‌ها، تب NCAAB_Games_Input و قفل Step 0</span>
            </h2>
            <p className="panel-desc">
              فید رسمی ESPN Men&apos;s College Basketball Division I (groups=50 · بازه ۱ نوامبر تا ۱۰ آوریل هر فصل · فصل عادی + تورنمنت کنفرانس‌ها + گزینه مجزا برای March Madness &amp; NIT) با مختصات ۱۰۰٪ بدون NULL و پرچم Is_Neutral_Site
            </p>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="chip chip-teal mono" title="مرز شروع فصل جاری بسکتبال دانشگاهی 2026-27">
              <CalendarClock size={13} />
              مرز فصل جاری: {boundaryIso}
            </span>

            <button
              id="btn-save-step0-config"
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => void handleSaveConfigClick()}
            >
              {savingCfg ? <Loader2 size={14} className="spin" /> : <Save size={14} />}
              <span>ذخیره قفل Step 0</span>
            </button>

            <button
              id="btn-run-full-orchestrator"
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() => void onRunSteps({ runGroup: 'ALL', step0Config: currentDraftPayload() })}
            >
              {isJobRunning ? <Loader2 size={15} className="spin" /> : <Play size={15} />}
              <span>اجرای یکجای کل پایپ‌لاین (Orchestrator: Step 0 → Step 4)</span>
            </button>
          </div>
        </div>

        {/* KPI Strip for Loaded NCAAB 5-Season Archive */}
        <div className="kpi-strip">
          <div className="kpi-cell">
            <span className="kpi-label">تعداد کل مسابقات در کش (NCAAB_Games_Input)</span>
            <span className="kpi-value mono">
              {formatNum(archiveSummary?.totalGames ?? inputRowsInCache)} بازی
            </span>
          </div>
          <div className="kpi-cell">
            <span className="kpi-label">مسابقات پایان‌یافته (Final + OT)</span>
            <span className="kpi-value mono" style={{ color: 'var(--emerald-400)' }}>
              {formatNum(archiveSummary?.settledGames ?? 0)}
            </span>
          </div>
          <div className="kpi-cell">
            <span className="kpi-label">مسابقات آینده (PENDING)</span>
            <span className="kpi-value mono" style={{ color: 'var(--gold-400)' }}>
              {formatNum(archiveSummary?.pendingGames ?? 0)}
            </span>
          </div>
          <div className="kpi-cell">
            <span className="kpi-label">زمین بی‌طرف (Is_Neutral_Site = 1)</span>
            <span className="kpi-value mono" style={{ color: 'var(--gold-400)' }}>
              {formatNum(archiveSummary?.neutralGames ?? 0)} بازی
            </span>
          </div>
          <div className="kpi-cell">
            <span className="kpi-label">کش باکس‌اسکور ۵ فصل (PLAYER_J1)</span>
            <span className="kpi-value mono" style={{ color: 'var(--teal-400)' }}>
              {formatNum(rosterSyncSummary?.cachedBoxscoreGames ?? 0)} بازی
            </span>
          </div>
          <div className="kpi-cell">
            <span className="kpi-label">مصدومان OUT فعال امروز (ESPN)</span>
            <span className="kpi-value mono" style={{ color: 'var(--crimson-400)' }}>
              {formatNum(rosterSyncSummary?.totalOutOrSuspendedPlayers ?? 0)} بازیکن
            </span>
          </div>
        </div>

        <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Step 0 Scope Selector: KALSHI_D1_MAJOR vs FULL_D1_ALL */}
          <div className="bodies-mode-section" style={{ marginBottom: 0 }}>
            <div className="field-label">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <Filter size={14} style={{ color: 'var(--gold-400)' }} />
                انتخابگر دامنه تیم‌های دانشگاهی (Step 0 Scope Selector — مدیریت بهینه سرعت و حجم شیت):
              </span>
              <span className="mono" style={{ color: 'var(--gold-400)' }}>
                {teamScope}
              </span>
            </div>
            <div className="bodies-mode-grid">
              <button
                id="btn-team-scope-KALSHI_D1_MAJOR"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${teamScope === 'KALSHI_D1_MAJOR' ? 'active' : ''}`}
                onClick={() => setTeamScope('KALSHI_D1_MAJOR')}
              >
                <div className="bodies-mode-title">
                  <span>دامنه KALSHI_D1_MAJOR (۱۵۰ تیم کنفرانس‌های اصلی و کالشی — پیش‌فرض بهینه)</span>
                  <span className="chip chip-gold mono">150 TEAMS · DEFAULT</span>
                </div>
                <span className="bodies-mode-sub">
                  شامل ACC، SEC، Big Ten، Big 12، Big East، Pac-12، Mountain West، WCC، AAC، A-10 + تیم‌های رنکینگ/کالشی (هر مسابقه‌ای که حداقل یکی از دو تیم عضو این مجموعه باشد)
                </span>
              </button>

              <button
                id="btn-team-scope-FULL_D1_ALL"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${teamScope === 'FULL_D1_ALL' ? 'active-teal' : ''}`}
                onClick={() => setTeamScope('FULL_D1_ALL')}
              >
                <div className="bodies-mode-title">
                  <span>دامنه کامل FULL_D1_ALL (تمامی ۳۶۵ تیم Division I در Parquet داخلی)</span>
                  <span className="chip chip-teal mono">365 D1 TEAMS · ~30K+ GAMES</span>
                </div>
                <span className="bodies-mode-sub">
                  تمامی ۳۶۵ تیم Division I در ۵ فصل روی Parquet داخلی + فعال‌سازی خودکار «سینک فشرده ۵ تب آپلودر ۱۱۳ ستونی» در Google Sheets زیر سقف ۸.۵M سلول
                </span>
              </button>
            </div>
          </div>

          {/* Season Range & Postseason Controls */}
          <div className="form-grid">
            <div className="field">
              <label className="field-label" htmlFor="select-start-season">
                از فصل دانشگاهی (Start Season · Nov 1)
              </label>
              <select
                id="select-start-season"
                className="select mono"
                value={startSeason}
                disabled={busy}
                onChange={(e) => setStartSeason(e.target.value)}
              >
                {availableSeasons.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="select-end-season">
                تا پایان برنامه فصل (End Season · Apr 10)
              </label>
              <select
                id="select-end-season"
                className="select mono"
                value={endSeason}
                disabled={busy}
                onChange={(e) => setEndSeason(e.target.value)}
              >
                {availableSeasons.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="select-conjunction-deg">
                درجه مقارنه خورشیدی (☉ Conjunction)
              </label>
              <select
                id="select-conjunction-deg"
                className="select mono"
                value={conjunctionDeg}
                disabled={busy}
                onChange={(e) => setConjunctionDeg(Number(e.target.value) === 360 ? 360 : 0)}
              >
                <option value={0}>0° (پیش‌فرض مرجع ASTRO-DATA-PIPELINE)</option>
                <option value={360}>360° (مدار کامل)</option>
              </select>
            </div>

            <div className="field" style={{ justifyContent: 'flex-end' }}>
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  padding: '8px 12px',
                  background: 'var(--bg-inset)',
                  border: '1px solid var(--border-strong)',
                  borderRadius: 'var(--radius-sm)',
                  cursor: 'pointer',
                  fontWeight: 600,
                }}
              >
                <input
                  id="chk-include-playoffs"
                  type="checkbox"
                  checked={includePlayoffs}
                  disabled={busy}
                  onChange={(e) => setIncludePlayoffs(e.target.checked)}
                />
                <span>افزودن اختیاری NCAA Tournament (March Madness) &amp; NIT</span>
              </label>
            </div>
          </div>

          {/* 1-Click Action Strip for NCAAB_Games_Input & 5-Season Boxscore/ESPN Injury Sync */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 9,
              flexWrap: 'wrap',
              padding: '12px 14px',
              background: 'var(--bg-inset)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
            }}
          >
            <button
              id="btn-fetch-ncaab-archive"
              type="button"
              className="btn btn-teal"
              disabled={busy}
              onClick={() => void handleFetchOfficialArchive()}
            >
              {fetchingArchive ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />}
              <span>
                دریافت خودکار آرشیو ۵ فصل رسمی ESPN NCAAB ({startSeason} تا {endSeason} · {teamScope})
              </span>
            </button>

            <button
              id="btn-sync-ncaab-rosters"
              type="button"
              className="btn btn-emerald"
              disabled={busy}
              onClick={() => void handleSyncRostersClick()}
              title="دریافت افزایشی و قابل Resume باکس‌اسکور ۵ فصل در ncaab_boxscores.parquet + راستر تیم‌ها و مصدومان زنده ESPN + بازمحاسبه حالت PLAYER_J1"
            >
              {syncingRosters ? <Loader2 size={15} className="spin" /> : <Users size={15} />}
              <span>همگام‌سازی باکس‌اسکور ۵ فصل + مصدومان زنده ESPN (PLAYER_J1)</span>
            </button>

            <span id="badge-roster-sync-status" className="chip mono" title="وضعیت کش Parquet باکس‌اسکور بازیکنان دانشگاهی و مصدومان زنده ESPN">
              باکس‌اسکور: <strong style={{ color: 'var(--emerald-400)' }}>{formatNum(rosterSyncSummary?.cachedBoxscoreGames ?? 0)}</strong> بازی · ردیف بازیکن:{' '}
              <strong style={{ color: 'var(--teal-400)' }}>{formatNum(rosterSyncSummary?.totalPlayerRows ?? 0)}</strong> · مصدومان OUT امروز:{' '}
              <strong style={{ color: 'var(--crimson-400)' }}>{formatNum(rosterSyncSummary?.totalOutOrSuspendedPlayers ?? 0)}</strong>
            </span>

            <button
              id="btn-push-ncaab-input-sheet"
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => void handlePushInputClick()}
              title="نوشتن یا به‌روزرسانی لیست مسابقات ۵ فصل در تب ورودی NCAAB_Games_Input گوگل شیت"
            >
              {pushingInputSheet ? <Loader2 size={14} className="spin" /> : <CloudUpload size={14} />}
              <span>نوشتن لیست در تب NCAAB_Games_Input شیت</span>
            </button>

            <button
              id="btn-pull-ncaab-input-sheet"
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => void handlePullInputClick()}
              title="خواندن مستقیم لیست مسابقات و Neutral_Venue_Override از تب NCAAB_Games_Input گوگل شیت"
            >
              {pullingInputSheet ? <Loader2 size={14} className="spin" /> : <CloudDownload size={14} />}
              <span>خواندن مستقیم از تب NCAAB_Games_Input شیت</span>
            </button>

            <input
              ref={fileInputRef}
              id="input-upload-ncaab-games-file"
              type="file"
              accept=".csv,.xlsx,.xlsm"
              style={{ display: 'none' }}
              onChange={(e) => void handleFileChange(e)}
            />
            <button
              id="btn-upload-ncaab-games"
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => fileInputRef.current?.click()}
            >
              {uploadingFile ? <Loader2 size={14} className="spin" /> : <FileUp size={14} />}
              <span>آپلود CSV/XLSX (NCAAB_Games_Input)</span>
            </button>

            {inputRowsInCache > 0 && (
              <button
                id="btn-preview-ncaab-games-input"
                type="button"
                className="btn btn-sm"
                onClick={() => onOpenPreview('ncaab_games_input', 'NCAAB_Games_Input (۱۰ ستون ورودی)')}
              >
                <Database size={13} />
                <span>پیش‌نمایش NCAAB_Games_Input ({formatNum(inputRowsInCache)})</span>
              </button>
            )}

            {inputSheetInfo?.sheetUrl && (
              <a
                href={inputSheetInfo.sheetUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn btn-sm btn-emerald"
                style={{ textDecoration: 'none' }}
              >
                <ExternalLink size={13} />
                <span>تب NCAAB_Games_Input ↗</span>
              </a>
            )}
          </div>

          {/* Per-Season Breakdown Pills (2022-23 through 2026-27) */}
          {archiveSummary?.perSeason && Object.keys(archiveSummary.perSeason).length > 0 && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="chip mono" style={{ fontSize: '0.73rem' }}>
                بازه تاریخ: {archiveSummary.firstDate ?? '—'} → {archiveSummary.lastDate ?? '—'}
              </span>
              {Object.entries(archiveSummary.perSeason).map(([sKey, info]) => (
                <span key={sKey} className="chip mono">
                  <strong style={{ color: 'var(--gold-400)' }}>{sKey}:</strong> {formatNum(info.total)} بازی (
                  <span style={{ color: 'var(--emerald-400)' }}>{formatNum(info.settled)} Final</span> +{' '}
                  <span style={{ color: 'var(--gold-400)' }}>{formatNum(info.pending)} PENDING</span>
                  {typeof info.neutral === 'number' && info.neutral > 0 ? ` · ${formatNum(info.neutral)} Neutral` : ''})
                </span>
              ))}
            </div>
          )}

          {/* Gematria Mode Selector (ALL | PLAYER_J1 | SCENARIO_B | SCENARIO_C | BOTH | TRICODE | FULL_NAME) */}
          <div className="bodies-mode-section" style={{ marginBottom: 0 }}>
            <div className="field-label">
              <span>حالت محاسبه جمتریای ابجدی/عبری مرجع EnglishGem (A=1..T=400) و موتور تفاضلی دوگانه و بازیکن‌محور ۱۲+۱ (Home − Away):</span>
              <span className="mono" style={{ color: 'var(--gold-400)' }}>
                TRICODE · FULL_NAME · SCENARIO_B · SCENARIO_C · PLAYER_J1 (12+1)
              </span>
            </div>
            <div className="bodies-mode-grid">
              <button
                id="btn-gematria-mode-ALL"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'ALL' ? 'active' : ''}`}
                onClick={() => setGematriaMode('ALL')}
              >
                <div className="bodies-mode-title">
                  <span>حالت ALL (تولید هم‌زمان هر ۵ دیتاست استاندارد + Parquet فاز ۲ — پیشنهادی)</span>
                  <span className="chip chip-gold mono">5 MODES · 21 TABS</span>
                </div>
                <span className="bodies-mode-sub">
                  تولید هم‌زمان TRICODE، FULL_NAME، SCENARIO_B، SCENARIO_C و PLAYER_J1 همراه با ممیزی ۶/۶، Parquet مستقیم فاز ۲ و بنچمارک همزادها
                </span>
              </button>

              <button
                id="btn-gematria-mode-PLAYER_J1"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'PLAYER_J1' ? 'active-teal' : ''}`}
                onClick={() => setGematriaMode('PLAYER_J1')}
              >
                <div className="bodies-mode-title">
                  <span>حالت پنجم PLAYER_J1 (معماری بازیکن‌محور ۱۲+۱ با فرمول برنده J1)</span>
                  <span className="chip chip-emerald mono">12/13 Players + 1/13 Club</span>
                </div>
                <span className="bodies-mode-sub">
                  ۱۲ بازیکن فعال به وزن PreGame_MPG با درجات [53°, Name, Name+EffJersey] (&quot;0&quot;→10, &quot;00&quot;→20) + ۱ سهم SCENARIO_C و حذف مصدومان OUT
                </span>
              </button>

              <button
                id="btn-gematria-mode-SCENARIO_B"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'SCENARIO_B' ? 'active-teal' : ''}`}
                onClick={() => setGematriaMode('SCENARIO_B')}
              >
                <div className="bodies-mode-title">
                  <span>حالت SCENARIO_B (تفاضلی ۲لایه تیم + جمتریای سالن برگزاری)</span>
                  <span className="chip chip-teal mono">Home − Away · Arena</span>
                </div>
                <span className="bodies-mode-sub">
                  ۳ نقطه مجزا برای میزبان و میهمان: (Tricode, Full_Name, Tricode+Arena) با حفظ کامل ۱۹ ستون عمومی آسمان
                </span>
              </button>

              <button
                id="btn-gematria-mode-SCENARIO_C"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'SCENARIO_C' ? 'active-teal' : ''}`}
                onClick={() => setGematriaMode('SCENARIO_C')}
              >
                <div className="bodies-mode-title">
                  <span>حالت SCENARIO_C (تفاضلی ۲لایه تیم + سالن + قطب افق ASC/DSC)</span>
                  <span className="chip chip-teal mono">Home(+ASC) − Away(+DSC)</span>
                </div>
                <span className="bodies-mode-sub">
                  میزبان قطب طالع شرقی (+round(ASC)) و میهمان قطب غارب (+round(ASC+180°)) با رفع ۱۰۰٪ برخورد جمتریای تیم‌ها
                </span>
              </button>

              <button
                id="btn-gematria-mode-BOTH"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'BOTH' ? 'active' : ''}`}
                onClick={() => setGematriaMode('BOTH')}
              >
                <div className="bodies-mode-title">
                  <span>حالت BOTH (هر دو دیتاست پایه تک‌لایه)</span>
                  <span className="chip chip-gold mono">TRICODE + FULL_NAME</span>
                </div>
                <span className="bodies-mode-sub">
                  تولید همزمان دو تب و دو فایل پایه NCAAB_94COL_TRICODE و NCAAB_94COL_FULLNAME
                </span>
              </button>

              <button
                id="btn-gematria-mode-TRICODE"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'TRICODE' ? 'active-teal' : ''}`}
                onClick={() => setGematriaMode('TRICODE')}
              >
                <div className="bodies-mode-title">
                  <span>فقط حالت کد رسمی دانشگاه (TRICODE)</span>
                  <span className="chip chip-teal mono">DUKE / UNC / KU / GONZ</span>
                </div>
                <span className="bodies-mode-sub">
                  محاسبه درجات DEG1، DEG2 و DEG3 بر اساس کد رسمی تیم دانشگاهی و ساخت NCAAB_94COL_TRICODE
                </span>
              </button>

              <button
                id="btn-gematria-mode-FULL_NAME"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${gematriaMode === 'FULL_NAME' ? 'active-teal' : ''}`}
                onClick={() => setGematriaMode('FULL_NAME')}
              >
                <div className="bodies-mode-title">
                  <span>فقط حالت نام کامل رسمی دانشگاه (FULL_NAME)</span>
                  <span className="chip chip-teal mono">Duke Blue Devils / UConn Huskies</span>
                </div>
                <span className="bodies-mode-sub">
                  محاسبه درجات DEG1، DEG2 و DEG3 بر اساس نام کامل رسمی ۳۶۵ تیم D1 و ساخت NCAAB_94COL_FULLNAME
                </span>
              </button>
            </div>
          </div>

          {/* Celestial Bodies Mode Selector (10P_PURE default vs 12B_LEGACY with Chiron) */}
          <div className="bodies-mode-section" style={{ marginBottom: 0 }}>
            <div className="field-label">
              <span>ترکیب اجرام سماوی Step 2 و Step 3 (حفظ کامل هر ۲ حالت 10P_PURE پیش‌فرض و 12B_LEGACY با Chiron):</span>
              <span className="mono">{bodiesMode}</span>
            </div>
            <div className="bodies-mode-grid">
              <button
                id="btn-bodies-mode-10P_PURE"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${bodiesMode === '10P_PURE' ? 'active' : ''}`}
                onClick={() => {
                  setIncludeNode(false);
                  setIncludeChiron(false);
                }}
              >
                <div className="bodies-mode-title">
                  <span>۱۰ سیاره خالص پیش‌فرض (Sun تا Pluto بدون Node و Chiron)</span>
                  <span className="chip chip-gold mono">10P_PURE · پیش‌فرض · ۱۱ ردیف/بازی</span>
                </div>
                <span className="bodies-mode-sub">
                  پیش‌فرض استاندارد NCAAB بر اساس ۱۰ سیاره اصلی کلاسیک و مدرن با سرعت بالا در مقیاس ۵ فصل دانشگاهی
                </span>
              </button>

              <button
                id="btn-bodies-mode-12B_LEGACY"
                type="button"
                disabled={busy}
                className={`bodies-mode-btn ${bodiesMode === '12B_LEGACY' ? 'active-teal' : ''}`}
                onClick={() => {
                  setIncludeNode(true);
                  setIncludeChiron(true);
                }}
              >
                <div className="bodies-mode-title">
                  <span>۱۲ جرم کامل مرجع (۱۰ سیاره + Node + Chiron)</span>
                  <span className="chip chip-teal mono">12B_LEGACY · ۱۳ ردیف/بازی</span>
                </div>
                <span className="bodies-mode-sub">
                  هم‌ارزی ۱۰۰٪ با مد ۱۲ جرمی ASTRO-DATA-PIPELINE همراه با فایل افمریس Chiron (seas_18.se1)
                </span>
              </button>
            </div>
          </div>

          {localError && (
            <div className="banner banner-crimson">
              <span>{localError}</span>
            </div>
          )}
        </div>
      </section>

      {/* Panel 2: Step-by-Step Execution Rows (Step 0 -> Step 4) */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <span>بخش ۲ — اجرای مرحله‌به‌مرحله پایپ‌لاین (Step 0 تا Step 4) و همگام‌سازی با Google Sheets</span>
            </h2>
            <p className="panel-desc">
              هر مرحله روی کلید یکتای Game_ID در DuckDB/Parquet اجرا می‌شود؛ خروجی‌های Parquet فاز ۲ پس از اتمام Step 4 بلافاصله آماده دریافت در /api/export/parquet/&#123;mode&#125; هستند.
            </p>
          </div>
          <span className={`chip ${exportToSheets ? 'chip-teal' : ''}`}>
            {exportToSheets
              ? 'همگام‌سازی خودکار شیت (با گارد سقف ۸.۵M سلول): روشن'
              : 'Parquet Safe Mode فعال (سینک دستی شیت در دسترس است)'}
          </span>
        </div>

        <div className="step-list">
          {steps.map((step) => {
            const st = step.state;
            const isStepRunning = isJobRunning && activeJob?.currentStep === step.key;
            const triMeta = step.tableTricode ? tables[step.tableTricode] : undefined;
            const fullMeta = step.tableFullname ? tables[step.tableFullname] : undefined;
            const scenBMeta = step.tableScenarioB ? tables[step.tableScenarioB] : undefined;
            const scenCMeta = step.tableScenarioC ? tables[step.tableScenarioC] : undefined;
            const playerJ1Meta = step.tablePlayerJ1 ? tables[step.tablePlayerJ1] : undefined;
            const triRows = getTableDataRows(triMeta);
            const fullRows = getTableDataRows(fullMeta);
            const scenBRows = getTableDataRows(scenBMeta);
            const scenCRows = getTableDataRows(scenCMeta);
            const playerJ1Rows = getTableDataRows(playerJ1Meta);
            const anyRows =
              triRows > 0 || fullRows > 0 || scenBRows > 0 || scenCRows > 0 || playerJ1Rows > 0;
            const preferredConcreteMode: ConcreteGematriaMode =
              gematriaMode === 'FULL_NAME' ||
              gematriaMode === 'SCENARIO_B' ||
              gematriaMode === 'SCENARIO_C' ||
              gematriaMode === 'PLAYER_J1'
                ? gematriaMode
                : triRows > 0
                  ? 'TRICODE'
                  : fullRows > 0
                    ? 'FULL_NAME'
                    : scenBRows > 0
                      ? 'SCENARIO_B'
                      : scenCRows > 0
                        ? 'SCENARIO_C'
                        : 'PLAYER_J1';
            const fb = sheetFeedbackByTarget[step.sheetTarget];

            return (
              <div key={step.key} id={`step-row-${step.key}`} className="step-row">
                <div className="step-info">
                  <div className="step-heading">
                    <span className="step-code">{step.code}</span>
                    <span className="step-name">{step.nameFa}</span>
                    {isStepRunning ? (
                      <span className="chip chip-gold">
                        <Loader2 size={12} className="spin" />
                        در حال اجرا...
                      </span>
                    ) : st.status === 'success' ? (
                      <span className="chip chip-emerald">
                        <CheckCircle2 size={12} />
                        تکمیل‌شده
                      </span>
                    ) : st.status === 'error' ? (
                      <span className="chip chip-crimson">
                        <AlertCircle size={12} />
                        خطا
                      </span>
                    ) : null}
                  </div>

                  <p className="step-desc">{step.descriptionFa}</p>

                  <div className="step-meta-line">
                    {st.durationMs !== null && (
                      <span className="mono">زمان: {formatNum(st.durationMs)}ms</span>
                    )}
                    {st.message && <span style={{ color: 'var(--emerald-400)' }}>{st.message}</span>}
                    {st.error && <span style={{ color: 'var(--crimson-400)' }}>{st.error}</span>}
                  </div>

                  {fb && (
                    <div
                      className={`banner ${
                        fb.type === 'ok'
                          ? 'banner-emerald'
                          : fb.type === 'err'
                            ? 'banner-crimson'
                            : 'banner-gold'
                      }`}
                      style={{ marginTop: 6, padding: '7px 12px' }}
                    >
                      <span>{fb.text}</span>
                      {fb.sheetUrl && (
                        <a
                          href={fb.sheetUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-sm btn-emerald"
                          style={{ textDecoration: 'none' }}
                        >
                          <ExternalLink size={12} />
                          <span>باز کردن تب ↗</span>
                        </a>
                      )}
                    </div>
                  )}
                </div>

                <div className="step-actions">
                  <button
                    id={`btn-run-step-${step.key}`}
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={busy}
                    onClick={() =>
                      void onRunSteps({
                        stepKey: step.key,
                        step0Config: step.key === '0' ? currentDraftPayload() : undefined,
                      })
                    }
                  >
                    {isStepRunning ? <Loader2 size={13} className="spin" /> : <Play size={13} />}
                    <span>اجرای {step.code}</span>
                  </button>

                  {triRows > 0 && (
                    <button
                      id={`btn-preview-tricode-step-${step.key}`}
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        onOpenPreview(step.tableTricode, `${step.code} · TRICODE (${step.tableTricode})`)
                      }
                    >
                      <Database size={13} />
                      <span className="mono">TRICODE ({formatNum(triRows)})</span>
                    </button>
                  )}

                  {fullRows > 0 && (
                    <button
                      id={`btn-preview-fullname-step-${step.key}`}
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        onOpenPreview(step.tableFullname, `${step.code} · FULL_NAME (${step.tableFullname})`)
                      }
                    >
                      <Database size={13} />
                      <span className="mono">FULL_NAME ({formatNum(fullRows)})</span>
                    </button>
                  )}

                  {scenBRows > 0 && step.tableScenarioB && (
                    <button
                      id={`btn-preview-scenariob-step-${step.key}`}
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        onOpenPreview(step.tableScenarioB!, `${step.code} · SCENARIO_B (${step.tableScenarioB})`)
                      }
                    >
                      <Database size={13} />
                      <span className="mono">SCENARIO_B ({formatNum(scenBRows)})</span>
                    </button>
                  )}

                  {scenCRows > 0 && step.tableScenarioC && (
                    <button
                      id={`btn-preview-scenarioc-step-${step.key}`}
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        onOpenPreview(step.tableScenarioC!, `${step.code} · SCENARIO_C (${step.tableScenarioC})`)
                      }
                    >
                      <Database size={13} />
                      <span className="mono">SCENARIO_C ({formatNum(scenCRows)})</span>
                    </button>
                  )}

                  {playerJ1Rows > 0 && step.tablePlayerJ1 && (
                    <button
                      id={`btn-preview-playerj1-step-${step.key}`}
                      type="button"
                      className="btn btn-sm"
                      onClick={() =>
                        onOpenPreview(step.tablePlayerJ1!, `${step.code} · PLAYER_J1 (${step.tablePlayerJ1})`)
                      }
                    >
                      <Database size={13} />
                      <span className="mono">PLAYER_J1 ({formatNum(playerJ1Rows)})</span>
                    </button>
                  )}

                  {step.sheetTarget && (
                    <>
                      <button
                        id={`btn-export-sheet-step-${step.key}`}
                        type="button"
                        className="btn btn-sm"
                        disabled={busy || !anyRows}
                        onClick={() =>
                          void onManualSheetSync(
                            'export',
                            step.sheetTarget,
                            preferredConcreteMode,
                          )
                        }
                      >
                        <CloudUpload size={13} />
                        <span>نوشتن در شیت</span>
                      </button>

                      <button
                        id={`btn-import-sheet-step-${step.key}`}
                        type="button"
                        className="btn btn-sm"
                        disabled={busy}
                        onClick={() =>
                          void onManualSheetSync(
                            'import',
                            step.sheetTarget,
                            preferredConcreteMode,
                          )
                        }
                      >
                        <CloudDownload size={13} />
                        <span>خواندن از شیت</span>
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Panel 3: Live Async Orchestrator Console */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Terminal size={17} style={{ color: 'var(--teal-400)' }} />
              <span>کنسول زنده اجرای پایپ‌لاین (Live NCAAB Pipeline Logs)</span>
            </h2>
          </div>
          {activeJob && (
            <span className="chip mono">
              {activeJob.jobId} · {activeJob.status.toUpperCase()}
              {activeJob.durationMs !== null ? ` · ${formatNum(activeJob.durationMs)}ms` : ''}
            </span>
          )}
        </div>
        <div id="pipeline-live-console" className="console-box">
          {logs.length > 0
            ? logs.join('\n')
            : 'آماده اجرا — دامنه تیم‌ها (KALSHI_D1_MAJOR یا FULL_D1_ALL) و بازه ۵ فصل را انتخاب کنید و روی «اجرای یکجای کل پایپ‌لاین (Step 0 → Step 4)» کلیک کنید.'}
        </div>
      </section>
    </div>
  );
};
