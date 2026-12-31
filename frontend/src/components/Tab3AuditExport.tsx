import React, { useCallback, useEffect, useState } from 'react';
import {
  Award,
  CheckCircle2,
  CloudUpload,
  Database,
  Download,
  ExternalLink,
  FileSpreadsheet,
  HardDriveDownload,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { api } from '../lib/api';
import {
  ALL_CONCRETE_MODES,
  formatBytes,
  formatNum,
  getTableDataRows,
  modeShortBadgeFa,
  modeToExportTag,
  modeToTableSuffix,
  safeArr,
  safeStr,
} from '../lib/format';
import type {
  ConcreteGematriaMode,
  DatasetTableMeta,
  ExportStatusResponse,
  FinalSheetsInfoMap,
  NCAABAuditReport,
  NCAABExportSummary,
  SheetSyncActiveState,
  Step0Config,
  TablePreviewResponse,
  TwinAccuracyBenchmark,
} from '../types/api';

interface Tab3AuditExportProps {
  step0Config: Step0Config;
  auditsByMode: Partial<Record<ConcreteGematriaMode, NCAABAuditReport>>;
  exportsByMode: Partial<Record<ConcreteGematriaMode, NCAABExportSummary>>;
  exportStatus?: ExportStatusResponse | null;
  twinBenchmark?: TwinAccuracyBenchmark | null;
  finalSheetsInfo: FinalSheetsInfoMap;
  tables: Record<string, DatasetTableMeta>;
  sheetSyncing: SheetSyncActiveState | null;
  onRunAuditNow: (mode: ConcreteGematriaMode | 'ALL') => Promise<void>;
  onOpenPreview: (tableName: string, title?: string) => void;
  onManualSheetSync: (
    direction: 'export' | 'import',
    targetKey: string,
    mode?: ConcreteGematriaMode,
  ) => Promise<void>;
}

export const Tab3AuditExport: React.FC<Tab3AuditExportProps> = ({
  step0Config,
  auditsByMode,
  exportsByMode,
  exportStatus,
  twinBenchmark,
  finalSheetsInfo,
  tables,
  sheetSyncing,
  onRunAuditNow,
  onOpenPreview,
  onManualSheetSync,
}) => {
  const [viewMode, setViewMode] = useState<ConcreteGematriaMode>(
    step0Config.activeModes?.[0] || 'TRICODE',
  );
  const [auditing, setAuditing] = useState(false);
  const [inlinePreview, setInlinePreview] = useState<TablePreviewResponse | null>(null);
  const [loadingInline, setLoadingInline] = useState(false);

  const activeAudit = auditsByMode[viewMode] ?? null;
  const sfx = modeToTableSuffix(viewMode);
  const table94Name = `ncaab_94col_${sfx}`;
  const table94Rows = getTableDataRows(tables[table94Name]);

  const loadInline94 = useCallback(async () => {
    if (table94Rows === 0) {
      setInlinePreview(null);
      return;
    }
    setLoadingInline(true);
    try {
      const res = await api.previewTable({
        tableName: table94Name,
        limit: 25,
        offset: 0,
      });
      setInlinePreview(res);
    } catch {
      setInlinePreview(null);
    } finally {
      setLoadingInline(false);
    }
  }, [table94Name, table94Rows]);

  useEffect(() => {
    void loadInline94();
  }, [loadInline94]);

  const handleAuditClick = async (target: ConcreteGematriaMode | 'ALL') => {
    setAuditing(true);
    try {
      await onRunAuditNow(target);
    } finally {
      setAuditing(false);
    }
  };

  const inlineHeaders = safeArr<string>(inlinePreview?.headers);
  const inlineRows = safeArr<(string | number | null)[]>(inlinePreview?.rows);
  const geoColIdx = inlineHeaders.findIndex((h) => safeStr(h).trim().toUpperCase() === 'GEO-FIG');
  const dirColIdx = inlineHeaders.findIndex((h) => safeStr(h) === 'Actual_Dir');

  const benchmarkModes = safeArr(twinBenchmark?.modes);
  const thresholdDefs =
    safeArr(twinBenchmark?.thresholds).length > 0
      ? safeArr(twinBenchmark?.thresholds)
      : [
          { key: 'ALL_HISTORY', labelFa: 'کل بازی‌های دارای سابقه (All History)', minMatchPct: 0 },
          { key: 'GE_75', labelFa: 'تطابق بالا (Match_Score_Pct ≥ 75%)', minMatchPct: 75 },
          { key: 'GE_85', labelFa: 'تطابق بسیار بالا (Match_Score_Pct ≥ 85%)', minMatchPct: 85 },
          { key: 'GE_90', labelFa: 'تطابق نخبگان (Match_Score_Pct ≥ 90%)', minMatchPct: 90 },
        ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Panel 1: 5 Export Cards for NCAAB_94COL, NCAAB_113COL_UPLOADER & Direct Phase 2 Parquet */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <FileSpreadsheet size={18} style={{ color: 'var(--emerald-400)' }} />
              <span>۵ دیتاست استاندارد ۹۴ ستونی (A تا CP)، ۱۱۳ ستونی آپلودر (با Is_Neutral_Site) و اندپوینت مستقیم Parquet فاز ۲</span>
            </h2>
            <p className="panel-desc">
              سرویس فاز ۲ (NCAAB-FILTER-PRIORITY) می‌تواند کل دیتاست ۵ فصله هر ۵ مدل را بدون محدودیت سقف سلول Google Sheets مستقیماً از GET /api/export/parquet/&#123;mode&#125; و /api/export/status بخواند.
            </p>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {exportStatus && (
              <span
                className={`chip mono ${
                  exportStatus.allModesReady && exportStatus.allAuditsPassed ? 'chip-emerald' : 'chip-gold'
                }`}
              >
                <HardDriveDownload size={13} />
                Parquet فاز ۲: {formatNum(exportStatus.readyModesCount)}/{formatNum(exportStatus.totalModesCount)} مدل آماده
              </span>
            )}
            <button
              id="btn-audit-all-5-modes"
              type="button"
              className="btn btn-sm btn-teal"
              disabled={auditing}
              onClick={() => void handleAuditClick('ALL')}
            >
              {auditing ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
              <span>ممیزی ۶/۶ و بروزرسانی بنچمارک هر ۵ مدل (ALL)</span>
            </button>
          </div>
        </div>

        <div className="panel-body">
          <div className="bodies-mode-grid">
            {ALL_CONCRETE_MODES.map((mKey) => {
              const mSfx = modeToTableSuffix(mKey);
              const mTag = modeToExportTag(mKey);
              const exp = exportsByMode[mKey];
              const aud = auditsByMode[mKey];
              const pqStatus = exportStatus?.modes?.[mKey];
              const rowsCnt = getTableDataRows(tables[`ncaab_94col_${mSfx}`]);
              const sheetTargetKey94 = `ncaab_94col_${mSfx}`;
              const sheetTargetKey113 = `ncaab_113col_${mSfx}`;
              const sheetInfo94 = finalSheetsInfo?.[mKey];
              const sheetInfo113 =
                mKey === 'TRICODE'
                  ? finalSheetsInfo?.TRICODE_113
                  : mKey === 'FULL_NAME'
                    ? finalSheetsInfo?.FULL_NAME_113
                    : mKey === 'SCENARIO_B'
                      ? finalSheetsInfo?.SCENARIO_B_113
                      : mKey === 'SCENARIO_C'
                        ? finalSheetsInfo?.SCENARIO_C_113
                        : finalSheetsInfo?.PLAYER_J1_113;
              const isSyncing94 = sheetSyncing?.targetKey === sheetTargetKey94;
              const isSyncing113 = sheetSyncing?.targetKey === sheetTargetKey113;
              const pq113Bytes = exp?.parquet113SizeBytes ?? pqStatus?.parquet113SizeBytes ?? 0;

              return (
                <div
                  key={mKey}
                  style={{
                    padding: '15px 16px',
                    background: 'var(--bg-inset)',
                    border: '1px solid var(--border-strong)',
                    borderRadius: 'var(--radius-md)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 12,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                      <span className="mono" style={{ fontWeight: 800, fontSize: '0.94rem', color: 'var(--gold-400)' }}>
                        NCAAB_94COL_{mTag} &amp; 113COL
                      </span>
                      <span style={{ fontSize: '0.75rem', color: 'var(--teal-400)' }}>
                        {modeShortBadgeFa(mKey)}
                      </span>
                    </div>
                    {aud ? (
                      <span className={`chip ${aud.allPassed ? 'chip-emerald' : 'chip-crimson'}`}>
                        <CheckCircle2 size={12} />
                        ممیزی {aud.passedCount}/{aud.totalChecks}
                      </span>
                    ) : (
                      <span className="chip">در انتظار اجرای Step 4</span>
                    )}
                  </div>

                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                    <span>تعداد بازی‌ها: <strong className="mono">{formatNum(exp?.totalGames ?? rowsCnt)}</strong></span>
                    {exp && (
                      <>
                        <span>Final: <strong className="mono" style={{ color: 'var(--emerald-400)' }}>{formatNum(exp.settledGames)}</strong></span>
                        <span>PENDING: <strong className="mono" style={{ color: 'var(--gold-400)' }}>{formatNum(exp.pendingGames)}</strong></span>
                        {pq113Bytes > 0 && (
                          <span>Parquet 113: <strong className="mono" style={{ color: 'var(--teal-400)' }}>{formatBytes(pq113Bytes)}</strong></span>
                        )}
                        <span>XLSX: <strong className="mono">{formatBytes(exp.xlsxSizeBytes)}</strong></span>
                      </>
                    )}
                  </div>

                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {rowsCnt > 0 ? (
                      <>
                        <a
                          id={`link-download-parquet113-${mSfx}`}
                          href={`/api/export/parquet/${mKey}?variant=113col`}
                          className="btn btn-emerald btn-sm"
                          style={{ textDecoration: 'none' }}
                          title="خروجی مستقیم Parquet ۱۱۳ ستونی آپلودر (شامل Is_Neutral_Site و متادیتای کامل) برای NCAAB-FILTER-PRIORITY"
                        >
                          <HardDriveDownload size={14} />
                          <span>Parquet ۱۱۳ ستونی (فاز ۲)</span>
                        </a>

                        <a
                          id={`link-download-parquet94-${mSfx}`}
                          href={`/api/export/parquet/${mKey}?variant=94col`}
                          className="btn btn-sm"
                          style={{ textDecoration: 'none' }}
                          title="خروجی مستقیم Parquet ۹۴ ستونی استاندارد (A..CP)"
                        >
                          <HardDriveDownload size={13} />
                          <span>Parquet ۹۴ ستونی</span>
                        </a>

                        <a
                          id={`link-download-xlsx-${mSfx}`}
                          href={`/api/merger/download-xlsx?mode=${mKey}`}
                          className="btn btn-primary btn-sm"
                          style={{ textDecoration: 'none' }}
                        >
                          <Download size={14} />
                          <span>XLSX ({mTag})</span>
                        </a>

                        <a
                          id={`link-download-csv113-${mSfx}`}
                          href={`/api/merger/download-csv?mode=${mKey}&includeMeta=true`}
                          className="btn btn-teal btn-sm"
                          style={{ textDecoration: 'none' }}
                        >
                          <Download size={14} />
                          <span>CSV ۱۱۳ ستونی</span>
                        </a>

                        <a
                          id={`link-download-csv94-${mSfx}`}
                          href={`/api/merger/download-csv?mode=${mKey}&includeMeta=false`}
                          className="btn btn-sm"
                          style={{ textDecoration: 'none' }}
                        >
                          <Download size={13} />
                          <span>CSV ۹۴ ستونی</span>
                        </a>

                        <button
                          id={`btn-sync-sheet-94col-${mSfx}`}
                          type="button"
                          className="btn btn-sm"
                          disabled={Boolean(sheetSyncing)}
                          onClick={() => void onManualSheetSync('export', sheetTargetKey94, mKey)}
                        >
                          {isSyncing94 ? <Loader2 size={13} className="spin" /> : <CloudUpload size={13} />}
                          <span>سینک 94COL</span>
                        </button>

                        <button
                          id={`btn-sync-sheet-113col-${mSfx}`}
                          type="button"
                          className="btn btn-sm"
                          disabled={Boolean(sheetSyncing)}
                          onClick={() => void onManualSheetSync('export', sheetTargetKey113, mKey)}
                        >
                          {isSyncing113 ? <Loader2 size={13} className="spin" /> : <CloudUpload size={13} />}
                          <span>سینک 113COL</span>
                        </button>

                        <button
                          id={`btn-open-modal-94col-${mSfx}`}
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            onOpenPreview(`ncaab_94col_${mSfx}`, `NCAAB_94COL_${mTag} (۹۴ ستون A..CP)`)
                          }
                        >
                          <Database size={13} />
                          <span>پیش‌نمایش ۹۴</span>
                        </button>

                        <button
                          id={`btn-open-modal-113col-${mSfx}`}
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            onOpenPreview(
                              `ncaab_113col_meta_${mSfx}`,
                              `NCAAB_113COL_UPLOADER_${mTag} (۱۱۳ ستون شامل Is_Neutral_Site)`,
                            )
                          }
                        >
                          <Database size={13} />
                          <span>پیش‌نمایش ۱۱۳</span>
                        </button>
                      </>
                    ) : (
                      <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                        برای فعال شدن دانلود Parquet/XLSX/CSV و سینک این مدل، در تب ۱ پایپ‌لاین را در حالت ALL یا {mKey} اجرا کنید.
                      </span>
                    )}

                    {sheetInfo94?.sheetUrl && (
                      <a
                        href={sheetInfo94.sheetUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-sm btn-emerald"
                        style={{ textDecoration: 'none' }}
                      >
                        <ExternalLink size={13} />
                        <span>تب 94COL ↗</span>
                      </a>
                    )}

                    {sheetInfo113?.sheetUrl && (
                      <a
                        href={sheetInfo113.sheetUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-sm btn-emerald"
                        style={{ textDecoration: 'none' }}
                      >
                        <ExternalLink size={13} />
                        <span>تب 113COL ↗</span>
                      </a>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Panel 2: Out-of-Sample Zero-Leakage Twin Accuracy Benchmark across 5 Modes */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Award size={18} style={{ color: 'var(--gold-400)' }} />
              <span>جدول مقایسه‌ای دقت همزادهای بدون نشت داده (Out-of-Sample Zero-Leakage Twin Accuracy Benchmark)</span>
            </h2>
            <p className="panel-desc">
              مقایسه مستقیم درصد برد همزاد نزدیک‌ترین بازی گذشته (Game_Date_ET اکیداً کوچکتر از تاریخ مسابقه) روی بازی‌های پایان‌یافته Final در ۴ آستانه تطابق برای هر ۵ مدل NCAAB
            </p>
          </div>
          {twinBenchmark?.computedAt && (
            <span className="chip mono">بروزرسانی: {twinBenchmark.computedAt}</span>
          )}
        </div>

        {benchmarkModes.length === 0 ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>
            پس از اجرای Step 4، جدول مقایسه‌ای دقت همزادهای بدون نشت داده بین هر ۵ حالت به صورت خودکار محاسبه و نمایش داده می‌شود.
          </div>
        ) : (
          <div className="table-scroll">
            <table id="table-twin-accuracy-benchmark" className="data-table">
              <thead>
                <tr>
                  <th>مدل جمتریا / معماری رزونانس</th>
                  <th>نوع موتور</th>
                  <th>بازی‌های Final دارای سابقه</th>
                  {thresholdDefs.map((th) => (
                    <th key={th.key}>{th.labelFa}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {benchmarkModes.map((mEntry) => (
                  <tr key={mEntry.gematriaMode}>
                    <td>
                      <strong className="mono" style={{ color: 'var(--gold-400)' }}>
                        {mEntry.gematriaMode}
                      </strong>
                      <div style={{ fontSize: '0.73rem', color: 'var(--text-secondary)' }}>
                        {mEntry.modeLabelFa}
                      </div>
                    </td>
                    <td>
                      <span className={`chip ${mEntry.isDifferential ? 'chip-teal' : ''}`}>
                        {mEntry.isDifferential ? 'تفاضلی (Home − Away)' : 'تک‌لایه کلاسیک'}
                      </span>
                    </td>
                    <td className="mono">
                      {formatNum(mEntry.settledWithPriorHistory)} / {formatNum(mEntry.totalSettledGames)}
                    </td>
                    {thresholdDefs.map((th) => {
                      const b = mEntry.bucketsByKey?.[th.key];
                      if (!b || b.decisiveGames === 0) {
                        return (
                          <td key={th.key} className="mono" style={{ color: 'var(--text-muted)' }}>
                            — (0 بازی)
                          </td>
                        );
                      }
                      const wr = b.winRateDecisivePct ?? 0;
                      const cellClass = wr >= 52.4 ? 'cell-up' : wr < 50 ? 'cell-down' : '';
                      return (
                        <td key={th.key} className={cellClass}>
                          <div className="mono" style={{ fontWeight: 800, fontSize: '0.88rem' }}>
                            {wr.toFixed(2)}%
                          </div>
                          <div className="mono" style={{ fontSize: '0.72rem', opacity: 0.9 }}>
                            {formatNum(b.wins)}W - {formatNum(b.losses)}L
                            {b.ties > 0 ? ` - ${formatNum(b.ties)}T` : ''} (n={formatNum(b.decisiveGames)})
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Panel 3: 6-Condition NCAAB Auto-Audit Gate */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <ShieldCheck size={18} style={{ color: 'var(--gold-400)' }} />
              <span>دروازه ممیزی خودکار ۶ شرطی NCAAB (Auto-Audit Gate — گارد صفر نشت داده، صفر NULL ورزشگاه و صحت ۹۴/۱۱۳ ستون)</span>
            </h2>
            <p className="panel-desc">
              بررسی یکتایی Game_ID، نگاشت امتیازات بسکتبال دانشگاهی [20..220]، گارد عدم نشت (&lt; Game_Date_ET) بدون N/A کاذب، صفر NULL مختصات و Is_Neutral_Site، Swiss Ephemeris و فرمت متنی ۴رقمی GEO-FIG
            </p>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {ALL_CONCRETE_MODES.map((mKey) => (
              <button
                key={mKey}
                id={`btn-audit-mode-${mKey}`}
                type="button"
                className={`preset-pill ${viewMode === mKey ? 'selected' : ''}`}
                onClick={() => setViewMode(mKey)}
              >
                {mKey}
              </button>
            ))}
            <button
              id="btn-run-6check-audit"
              type="button"
              className="btn btn-sm btn-teal"
              disabled={auditing}
              onClick={() => void handleAuditClick(viewMode)}
            >
              {auditing ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
              <span>اجرای مجدد ممیزی ({viewMode})</span>
            </button>
          </div>
        </div>

        <div className="audit-list">
          {activeAudit && safeArr(activeAudit.checks).length > 0 ? (
            activeAudit.checks.map((chk) => (
              <div key={chk.id} className="audit-item">
                <div className={`audit-status-icon ${chk.passed ? 'pass' : 'fail'}`}>
                  {chk.passed ? <CheckCircle2 size={17} /> : <XCircle size={17} />}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                  <strong style={{ fontSize: '0.88rem', color: 'var(--text-primary)' }}>{chk.titleFa}</strong>
                  <span
                    style={{
                      fontSize: '0.8rem',
                      color: chk.passed ? 'var(--emerald-400)' : 'var(--crimson-400)',
                    }}
                  >
                    {chk.summaryFa}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <div style={{ padding: 24, color: 'var(--text-muted)', textAlign: 'center' }}>
              هنوز گزارش ممیزی برای حالت {viewMode} ثبت نشده است؛ پس از اجرای Step 4 به صورت خودکار ۶ شرط راستی‌آزمایی می‌شود.
            </div>
          )}
        </div>
      </section>

      {/* Panel 4: Inline 94-Column (A..CP) Preview Grid */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Database size={17} style={{ color: 'var(--teal-400)' }} />
              <span>پیش‌نمایش مستقیم جدول نهایی ۹۴ ستونی (A تا CP · حالت {viewMode})</span>
            </h2>
            <p className="panel-desc">
              ۱۹ ستون اول دکان/رمل (با GEO-FIG متنی ۴رقمی در ستون S) + ۷۵ ستون رزونانس و همزادهای بدون نشت داده + نتایج Final/PENDING
            </p>
          </div>
          {table94Rows > 0 && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onOpenPreview(table94Name, `${table94Name.toUpperCase()} (${formatNum(table94Rows)} بازی)`)}
            >
              <span>جستجو و صفحه‌بندی کامل ({formatNum(table94Rows)} ردیف)</span>
            </button>
          )}
        </div>

        {loadingInline ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-secondary)' }}>
            <Loader2 size={18} className="spin" style={{ verticalAlign: 'middle', marginInlineEnd: 8 }} />
            در حال خواندن ۹۴ ستون از کش Parquet...
          </div>
        ) : inlineRows.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-muted)' }}>
            جدول {table94Name} هنوز تولید نشده است.
          </div>
        ) : (
          <div id="grid-preview-94col" className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  {inlineHeaders.map((h, idx) => (
                    <th key={idx} className={idx < 19 ? 'col-19' : ''}>
                      {safeStr(h) || `[SEP_${idx + 1}]`}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {inlineRows.map((r, rIdx) => (
                  <tr key={rIdx}>
                    <td>{rIdx + 1}</td>
                    {inlineHeaders.map((_, cIdx) => {
                      const val = r[cIdx];
                      const sVal = val === null || val === undefined ? '' : String(val);
                      let cls = '';
                      if (cIdx === geoColIdx && sVal) cls = 'cell-geo';
                      else if (cIdx === dirColIdx || sVal === 'PENDING') {
                        if (sVal === 'UP') cls = 'cell-up';
                        else if (sVal === 'DOWN') cls = 'cell-down';
                        else if (sVal === 'PENDING') cls = 'cell-pending';
                      }
                      return (
                        <td key={cIdx} className={cls}>
                          {sVal}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
