import React from 'react';
import {
  CheckCircle2,
  Compass,
  Database,
  ExternalLink,
  FileSpreadsheet,
  Languages,
  Layers,
  Loader2,
  Lock,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react';
import { DEFAULT_STEP0_CONFIG, formatNum, safeStr } from '../lib/format';
import type { ActiveJob, NCAABAuditReport, Step0Config } from '../types/api';

export type MainTabId = 'tab1' | 'tab2' | 'tab3';

interface HeaderBarProps {
  activeTab: MainTabId;
  onSelectTab: (tab: MainTabId) => void;
  step0Config: Step0Config;
  exportToSheets: boolean;
  togglingSafeMode?: boolean;
  onToggleExportToSheets: (next: boolean) => void;
  hasServiceAccount: boolean;
  hasConfiguredSheet: boolean;
  primarySheetUrl?: string;
  onOpenSheetsModal: () => void;
  dir: 'rtl' | 'ltr';
  onToggleDir: () => void;
  activeJob: ActiveJob | null;
  auditReport: NCAABAuditReport | null;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  activeTab,
  onSelectTab,
  step0Config,
  exportToSheets,
  togglingSafeMode = false,
  onToggleExportToSheets,
  hasServiceAccount,
  hasConfiguredSheet,
  primarySheetUrl,
  onOpenSheetsModal,
  dir,
  onToggleDir,
  activeJob,
  auditReport,
}) => {
  const cfg = { ...DEFAULT_STEP0_CONFIG, ...(step0Config ?? {}) };
  const isJobRunning = activeJob?.status === 'running';
  const hasValidAudit = Boolean(auditReport && typeof auditReport.totalChecks === 'number');
  const cleanPrimaryUrl = safeStr(primarySheetUrl).trim();
  const boundaryLabel = safeStr(cfg.currentSeasonBoundary, '2026-11-01');

  return (
    <header className="top-header">
      <div className="top-header-inner">
        <div className="brand-row">
          <div className="brand-identity">
            <div className="brand-emblem" aria-hidden="true">
              <Compass size={20} />
            </div>
            <div>
              <h1 className="brand-title">
                <span className="mono">NCAAB-ASTRO-DATA-PIPELINE</span>
                {isJobRunning && (
                  <span className="chip chip-gold">
                    <Loader2 size={13} className="spin" />
                    در حال اجرای مرحله Step {safeStr(activeJob?.currentStep, '...')}
                  </span>
                )}
              </h1>
              <p className="brand-subtitle">
                پایپ‌لاین ۱۰۰٪ ایزوله ۵ فصله بسکتبال دانشگاهی مردان آمریکا (NCAA Division I · ۳۶۵ تیم) — تولید دیتاست ۹۴ ستونی (A..CP)، ۱۱۳ ستونی آپلودر (با Is_Neutral_Site) و خروجی مستقیم Parquet فاز ۲ (NCAAB-FILTER-PRIORITY)
              </p>
            </div>
          </div>

          <div className="header-controls">
            <div
              id="badge-locked-step0-summary"
              className="chip chip-gold"
              title="تنظیمات قفل‌شده Step 0 برای بازه ۵ فصل، مرز فصل جاری، دامنه تیم‌ها، مد جمتریا، درجه مقارنه خورشیدی و ترکیب اجرام"
            >
              <Lock size={13} />
              <span>قفل Step 0:</span>
              <span className="mono">
                NCAAB ({cfg.startSeason} → {cfg.endSeason} · مرز {boundaryLabel}) · {cfg.teamScope} ·{' '}
                {cfg.gematriaMode} · ☉={cfg.conjunctionDeg}° · {cfg.bodiesMode}
              </span>
            </div>

            {hasConfiguredSheet && cleanPrimaryUrl && (
              <a
                id="btn-header-open-google-sheet"
                href={cleanPrimaryUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn btn-sm btn-emerald"
                style={{ textDecoration: 'none' }}
                title="باز کردن مستقیم اسپردشیت Google Sheets اختصاصی NCAAB"
              >
                <ExternalLink size={14} />
                <span>باز کردن در Google Sheets ↗</span>
              </a>
            )}

            <button
              id="btn-toggle-parquet-safe-mode"
              type="button"
              className={`btn btn-sm ${exportToSheets ? 'btn-teal' : ''}`}
              disabled={togglingSafeMode}
              onClick={() => onToggleExportToSheets(!exportToSheets)}
              title="ذخیره پایدار وضعیت همگام‌سازی خودکار با Google Sheets روی Volume اختصاصی /app/data"
            >
              {togglingSafeMode ? <Loader2 size={14} className="spin" /> : <Database size={14} />}
              {exportToSheets ? (
                <span>سینک خودکار Google Sheets: روشن</span>
              ) : (
                <span>Parquet Safe Mode (سینک شیت: خاموش)</span>
              )}
            </button>

            <button
              id="btn-open-sheets-modal"
              type="button"
              className="btn btn-sm"
              onClick={onOpenSheetsModal}
            >
              <FileSpreadsheet size={14} />
              <span>تنظیم شیت‌ها</span>
              <span
                className={`chip ${hasServiceAccount && hasConfiguredSheet ? 'chip-emerald' : ''}`}
                style={{ padding: '1px 6px', fontSize: '0.68rem' }}
              >
                {hasServiceAccount
                  ? hasConfiguredSheet
                    ? 'آماده'
                    : 'شیت خالی (ایمن)'
                  : 'بدون کلید SA'}
              </span>
            </button>

            <button
              id="btn-toggle-direction"
              type="button"
              className="btn btn-sm"
              onClick={onToggleDir}
              title="تغییر جهت نمایش راست‌به‌چپ / چپ‌به‌راست"
            >
              <Languages size={14} />
              <span className="mono">{safeStr(dir, 'rtl').toUpperCase()}</span>
            </button>
          </div>
        </div>

        <nav className="pipeline-tabs" aria-label="تب‌های پایپ‌لاین NCAAB">
          <button
            id="nav-tab-1-ncaab-pipeline"
            type="button"
            className={`pipeline-tab-btn ${activeTab === 'tab1' ? 'active' : ''}`}
            onClick={() => onSelectTab('tab1')}
          >
            <SlidersHorizontal size={16} />
            <span>تب ۱ — آرشیو ۵ فصل NCAAB، انتخابگر دامنه و پایپ‌لاین مرحله‌به‌مرحله</span>
            <span className="tab-step-pill">Step 0 → Step 4</span>
          </button>

          <button
            id="nav-tab-2-arena-resonance"
            type="button"
            className={`pipeline-tab-btn ${activeTab === 'tab2' ? 'active' : ''}`}
            onClick={() => onSelectTab('tab2')}
          >
            <Layers size={16} />
            <span>تب ۲ — بازرس ماتریس ۳۰ سلولی، ASC/MC و ۳۶۵ تیم و سالن‌های دانشگاهی</span>
            <span className="tab-step-pill">30-Cell + 365 D1 Teams</span>
          </button>

          <button
            id="nav-tab-3-audit-export"
            type="button"
            className={`pipeline-tab-btn ${activeTab === 'tab3' ? 'active' : ''}`}
            onClick={() => onSelectTab('tab3')}
          >
            <ShieldCheck size={16} />
            <span>تب ۳ — ممیزی ۶ شرطی، بنچمارک همزادها و ۵ خروجی Parquet / ۹۴ / ۱۱۳ ستونی</span>
            <span className="tab-step-pill">5 Modes · Parquet / XLSX / CSV</span>
            {hasValidAudit && auditReport && (
              <span
                className={`chip ${auditReport.allPassed ? 'chip-emerald' : 'chip-crimson'}`}
                style={{ padding: '1px 7px', fontSize: '0.7rem' }}
              >
                <CheckCircle2 size={11} />
                {formatNum(auditReport.passedCount)}/{formatNum(auditReport.totalChecks, '6')}
              </span>
            )}
          </button>
        </nav>
      </div>
    </header>
  );
};
