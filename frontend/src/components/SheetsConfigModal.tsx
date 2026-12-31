import React, { useEffect, useState } from 'react';
import {
  Check,
  CheckCircle2,
  CloudUpload,
  Copy,
  ExternalLink,
  FileSpreadsheet,
  Loader2,
  Save,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import {
  buildSpreadsheetUrl,
  DEFAULT_SHEETS_SETTINGS,
  extractSpreadsheetId,
  formatNum,
  safeArr,
  safeStr,
} from '../lib/format';
import type {
  IntermediateSyncScope,
  SheetsSettings,
  SheetsSyncReport,
  WorkbenchInitReport,
  WorkbenchTabStatusItem,
} from '../types/api';

const WORKBENCH_21_STANDARD_TABS: {
  order: number;
  key: string;
  tab: string;
  cols: number;
  label: string;
  scopeNote: string;
  plainTextLock?: string;
}[] = [
  {
    order: 1,
    key: 'astro_workbench',
    tab: 'NCAAB_ASTRO_WORKBENCH',
    cols: 9,
    label: 'داشبورد وضعیت پایپ‌لاین NCAAB، فهرست ۲۱ تب، گارد سقف ۸.۵M سلول و خلاصه ممیزی ۶/۶ هر ۵ مدل',
    scopeNote: 'INDEX',
  },
  {
    order: 2,
    key: 'ncaab_games_input',
    tab: 'NCAAB_Games_Input',
    cols: 10,
    label: 'ورودی ۱۰ ستونی مسابقات ۵ فصل NCAAB (Final + OT + PENDING + Neutral_Venue_Override)',
    scopeNote: 'کل ۵ فصل (یا گارد فشرده)',
    plainTextLock: 'Game_ID (TEXT)',
  },
  {
    order: 3,
    key: 'step0',
    tab: 'NCAAB_Step0_Geomantic_Input',
    cols: 35,
    label: 'Step 0 — ورزشگاه‌های ۳۶۵ تیم D1 و زمین بی‌طرف، تبدیل UTC به وقت محلی، ساعات سیاره‌ای و DEG1/2/3',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'Game_ID (TEXT)',
  },
  {
    order: 4,
    key: 'step1_astro',
    tab: 'NCAAB_Astro_Input',
    cols: 27,
    label: 'Step 1 — ماشین‌حساب رمل Geomantic (F/F2/F3)، ۲۲ آرکانا و ۳۶ دکان',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GAME_ID (TEXT)',
  },
  {
    order: 5,
    key: 'step1_header',
    tab: 'NCAAB_Astro_Header_Input',
    cols: 16,
    label: 'Step 1 — هدر مزاج و عناصر EL1/EL2، حاکمان دکان و DEC_F_TRIO',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GAME_ID (TEXT)',
  },
  {
    order: 6,
    key: 'step2',
    tab: 'NCAAB_Step2_Aspects',
    cols: 17,
    label: 'Step 2 — طول دایره‌البروجی سیارات، ASC، MC، Retro_Count و ۲۴ زاویه نجومی',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GAME_ID (TEXT)',
  },
  {
    order: 7,
    key: 'step3_result',
    tab: 'NCAAB_Step3_Result_Degree',
    cols: 56,
    label: 'Step 3 — پردازش ۴ فازی درجات زوایا و جدول ۵۴+۲ ستونی Result_Degree',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GAME_ID (TEXT)',
  },
  {
    order: 8,
    key: 'step3_node',
    tab: 'NCAAB_Node_Output',
    cols: 60,
    label: 'Step 3 — اسکیمای استاندارد Node_Output (A:BF + GAME_ID/SEASON)',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'DEC/RULER_GEO_FIG + GAME_ID (TEXT)',
  },
  {
    order: 9,
    key: 'step4_narrow',
    tab: 'NCAAB_Step4_Narrow_Search_Copy',
    cols: 21,
    label: 'Step 4 — ۱۹ ستون اول دکان/رمل (ELE-P، ELE-FINAL، ELE-PRIM و GEO-FIG در ستون S)',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 10,
    key: 'step_r4',
    tab: 'NCAAB_Master_75Col',
    cols: 77,
    label: 'Step 3..4 — شیت مادر ۷۵ ستونی رزونانس، کانال‌های B/C/D و همزادهای بدون نشت داده',
    scopeNote: 'SELECTED_SEASON / کل',
    plainTextLock: 'GAME_ID (TEXT)',
  },
  {
    order: 11,
    key: 'ncaab_94col_tricode',
    tab: 'NCAAB_94COL_TRICODE',
    cols: 94,
    label: 'خروجی نهایی ۹۴ ستونی A..CP (حالت TRICODE مثل DUKE / UNC / KU / GONZ)',
    scopeNote: '۵ فصل (با گارد ۸.۵M)',
    plainTextLock: 'GEO-FIG ستون S (TEXT)',
  },
  {
    order: 12,
    key: 'ncaab_113col_tricode',
    tab: 'NCAAB_113COL_UPLOADER_TRICODE',
    cols: 113,
    label: 'خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتا شامل Is_Neutral_Site · TRICODE)',
    scopeNote: 'اولویت ۱ آپلودر',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 13,
    key: 'ncaab_94col_fullname',
    tab: 'NCAAB_94COL_FULLNAME',
    cols: 94,
    label: 'خروجی نهایی ۹۴ ستونی A..CP (حالت FULL_NAME مثل Duke Blue Devils)',
    scopeNote: '۵ فصل (با گارد ۸.۵M)',
    plainTextLock: 'GEO-FIG ستون S (TEXT)',
  },
  {
    order: 14,
    key: 'ncaab_113col_fullname',
    tab: 'NCAAB_113COL_UPLOADER_FULLNAME',
    cols: 113,
    label: 'خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتا شامل Is_Neutral_Site · FULL_NAME)',
    scopeNote: 'اولویت ۱ آپلودر',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 15,
    key: 'ncaab_94col_scenario_b',
    tab: 'NCAAB_94COL_SCENARIO_B',
    cols: 94,
    label: 'خروجی نهایی ۹۴ ستونی A..CP (مدل تفاضلی SCENARIO_B سالن برگزاری)',
    scopeNote: '۵ فصل (با گارد ۸.۵M)',
    plainTextLock: 'GEO-FIG ستون S (TEXT)',
  },
  {
    order: 16,
    key: 'ncaab_113col_scenario_b',
    tab: 'NCAAB_113COL_UPLOADER_SCENARIO_B',
    cols: 113,
    label: 'خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتا · SCENARIO_B)',
    scopeNote: 'اولویت ۱ آپلودر',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 17,
    key: 'ncaab_94col_scenario_c',
    tab: 'NCAAB_94COL_SCENARIO_C',
    cols: 94,
    label: 'خروجی نهایی ۹۴ ستونی A..CP (مدل تفاضلی SCENARIO_C سالن + ASC/DSC)',
    scopeNote: '۵ فصل (با گارد ۸.۵M)',
    plainTextLock: 'GEO-FIG ستون S (TEXT)',
  },
  {
    order: 18,
    key: 'ncaab_113col_scenario_c',
    tab: 'NCAAB_113COL_UPLOADER_SCENARIO_C',
    cols: 113,
    label: 'خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتا · SCENARIO_C)',
    scopeNote: 'اولویت ۱ آپلودر',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 19,
    key: 'ncaab_94col_player_j1',
    tab: 'NCAAB_94COL_PLAYER_J1',
    cols: 94,
    label: 'خروجی نهایی ۹۴ ستونی A..CP (حالت بازیکن‌محور ۱۲+۱ PLAYER_J1)',
    scopeNote: '۵ فصل (با گارد ۸.۵M)',
    plainTextLock: 'GEO-FIG ستون S (TEXT)',
  },
  {
    order: 20,
    key: 'ncaab_113col_player_j1',
    tab: 'NCAAB_113COL_UPLOADER_PLAYER_J1',
    cols: 113,
    label: 'خروجی ۱۱۳ ستونی آپلودر NCAAB-FILTER-PRIORITY (۹۴ ستون + ۱۹ متادیتا · PLAYER_J1)',
    scopeNote: 'اولویت ۱ آپلودر',
    plainTextLock: 'GEO-FIG + GAME_ID (TEXT)',
  },
  {
    order: 21,
    key: 'run_log',
    tab: 'NCAAB_Run_Log',
    cols: 8,
    label: 'لاگ استاندارد ۸ ستونی تاریخچه اجرا، گارد سقف ۸.۵M سلول و همگام‌سازی ۲۱ تبی NCAAB',
    scopeNote: 'LOG',
  },
];

interface SheetsConfigModalProps {
  isOpen: boolean;
  onClose: () => void;
  settings: SheetsSettings;
  sheetsConfigPath?: string;
  workbenchTabs?: WorkbenchTabStatusItem[];
  lastWorkbenchInitReport?: WorkbenchInitReport | null;
  lastSheetsSyncReport?: SheetsSyncReport | null;
  availableSeasons: string[];
  hasServiceAccount: boolean;
  serviceAccountEmail: string | null;
  exportToSheets: boolean;
  isPipelineRunning?: boolean;
  onToggleExportToSheets: (val: boolean) => void;
  onSave: (next: Partial<SheetsSettings>) => Promise<void>;
  onInitializeWorkbench: (next: Partial<SheetsSettings>) => Promise<WorkbenchInitReport>;
  onSyncAllSheets: (next: Partial<SheetsSettings>) => Promise<void>;
}

export const SheetsConfigModal: React.FC<SheetsConfigModalProps> = ({
  isOpen,
  onClose,
  settings,
  sheetsConfigPath,
  workbenchTabs,
  lastWorkbenchInitReport,
  lastSheetsSyncReport,
  availableSeasons,
  hasServiceAccount,
  serviceAccountEmail,
  exportToSheets,
  isPipelineRunning = false,
  onToggleExportToSheets,
  onSave,
  onInitializeWorkbench,
  onSyncAllSheets,
}) => {
  const [form, setForm] = useState<SheetsSettings>({
    ...DEFAULT_SHEETS_SETTINGS,
    ...(settings ?? {}),
    export_to_sheets: Boolean(exportToSheets),
    exportToSheets: Boolean(exportToSheets),
  });
  const [saving, setSaving] = useState(false);
  const [initializingWb, setInitializingWb] = useState(false);
  const [triggeringSyncAll, setTriggeringSyncAll] = useState(false);
  const [initBanner, setInitBanner] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setForm({
      ...DEFAULT_SHEETS_SETTINGS,
      ...(settings ?? {}),
      export_to_sheets: Boolean(exportToSheets),
      exportToSheets: Boolean(exportToSheets),
    });
    setErr(null);
    setInitBanner(null);
  }, [settings, exportToSheets, isOpen]);

  if (!isOpen) return null;

  const workbenchDirectUrl = buildSpreadsheetUrl(form.workbench_sheet_id);
  const syncScope: IntermediateSyncScope =
    (form.intermediateSyncScope || form.intermediate_sync_scope) === 'ALL_SEASONS'
      ? 'ALL_SEASONS'
      : 'SELECTED_SEASON';
  const syncSeason = safeStr(form.intermediateSyncSeason || form.intermediate_sync_season, '2026-27');

  const buildNormalizedPayload = (): Partial<SheetsSettings> => ({
    ...form,
    geomantic_input_id: safeStr(form.geomantic_input_id || form.step0_planetary_id),
    step0_planetary_id: safeStr(form.geomantic_input_id || form.step0_planetary_id),
    geomantic_input_tab: safeStr(
      form.geomantic_input_tab || form.step0_planetary_tab,
      'NCAAB_Step0_Geomantic_Input',
    ),
    step0_planetary_tab: safeStr(
      form.geomantic_input_tab || form.step0_planetary_tab,
      'NCAAB_Step0_Geomantic_Input',
    ),
    master_75col_id: safeStr(form.master_75col_id || form.step_r4_id),
    step_r4_id: safeStr(form.master_75col_id || form.step_r4_id),
    export_to_sheets: Boolean(form.exportToSheets ?? form.export_to_sheets),
    exportToSheets: Boolean(form.exportToSheets ?? form.export_to_sheets),
    intermediate_sync_scope: syncScope,
    intermediateSyncScope: syncScope,
    intermediate_sync_season: syncSeason,
    intermediateSyncSeason: syncSeason,
  });

  const hasAnySheetId =
    form.mode === 'workbench'
      ? Boolean(extractSpreadsheetId(form.workbench_sheet_id))
      : Boolean(
          extractSpreadsheetId(
            form.astro_workbench_id ||
              form.ncaab_games_input_id ||
              form.geomantic_input_id ||
              form.step0_planetary_id ||
              form.ncaab_94col_tricode_id ||
              form.ncaab_94col_fullname_id ||
              form.ncaab_94col_scenario_b_id ||
              form.ncaab_94col_scenario_c_id ||
              form.ncaab_94col_player_j1_id,
          ),
        );

  const handleCopyEmail = async () => {
    if (!serviceAccountEmail) return;
    await navigator.clipboard.writeText(serviceAccountEmail);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleInitializeClick = async () => {
    if (!hasAnySheetId) {
      setErr('ابتدا لینک یا شناسه Google Spreadsheet اختصاصی جدید NCAAB را وارد نمایید.');
      return;
    }
    setInitializingWb(true);
    setErr(null);
    setInitBanner(null);
    try {
      const rep = await onInitializeWorkbench(buildNormalizedPayload());
      setInitBanner(
        `هر ${formatNum(rep.totalTabsInitialized)} تب استاندارد با پیشوند NCAAB_ ساخته، مرتب‌سازی و با فرمت اجباری Plain Text روی GEO-FIG و Game_ID مقداردهی شدند (${rep.durationSec}s).`,
      );
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setInitializingWb(false);
    }
  };

  const handleSyncAllClick = async () => {
    if (!hasAnySheetId) {
      setErr('ابتدا لینک یا شناسه Google Spreadsheet اختصاصی جدید NCAAB را وارد نمایید.');
      return;
    }
    setTriggeringSyncAll(true);
    setErr(null);
    try {
      await onSyncAllSheets(buildNormalizedPayload());
      onClose();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setTriggeringSyncAll(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      await onSave(buildNormalizedPayload());
      onClose();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setSaving(false);
    }
  };

  const liveTabsByKey: Record<string, WorkbenchTabStatusItem> = {};
  for (const item of safeArr<WorkbenchTabStatusItem>(workbenchTabs)) {
    if (item?.key) liveTabsByKey[item.key] = item;
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="sheets-modal-title">
      <form className="modal-dialog" onSubmit={handleSubmit}>
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 id="sheets-modal-title" className="panel-title">
              <FileSpreadsheet size={18} />
              مدیریت Google Sheets اختصاصی NCAAB (۲۱ تب با پیشوند NCAAB_ + گارد سقف ۸.۵M/۱۰M سلول)
            </h2>
            <p className="panel-desc">
              شیت پیش‌فرض در کد خالی است (صفر تماس با شیت NBA)؛ تنظیمات منحصراً روی{' '}
              <span className="mono">{safeStr(sheetsConfigPath, '/app/data/sheets_config.json')}</span>{' '}
              ذخیره می‌شود و تمام ستون‌های GEO-FIG و Game_ID با فرمت اجباری Plain Text قفل می‌شوند.
            </p>
          </div>
          <button id="btn-close-sheets-modal" type="button" className="btn btn-sm" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <div className="banner banner-gold">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <ShieldAlert size={18} />
              <div>
                <strong>قانون قرمز شماره ۰ (Parquet Safe Mode):</strong> شناسه شیت پیش‌فرض خالی است و تحت هیچ شرایطی از شیت NBA استفاده نمی‌شود.
                فقط لینک شیت خام اختصاصی جدید NCAAB را در اینجا ثبت کنید.
              </div>
            </div>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 7, cursor: 'pointer', fontWeight: 700 }}>
              <input
                id="chk-modal-export-to-sheets"
                type="checkbox"
                checked={Boolean(form.exportToSheets ?? exportToSheets)}
                onChange={(e) => {
                  const next = e.target.checked;
                  setForm((f) => ({ ...f, export_to_sheets: next, exportToSheets: next }));
                  onToggleExportToSheets(next);
                }}
              />
              <span>سینک خودکار با Google Sheets هنگام اجرا</span>
            </label>
          </div>

          <div className="field">
            <span className="field-label">
              ایمیل Service Account (شیت اختصاصی جدید NCAAB را با دسترسی Editor با این ایمیل Share کنید):
            </span>
            {hasServiceAccount && serviceAccountEmail ? (
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  id="input-sa-email-readonly"
                  type="text"
                  readOnly
                  className="input mono"
                  value={safeStr(serviceAccountEmail)}
                />
                <button id="btn-copy-sa-email" type="button" className="btn" onClick={() => void handleCopyEmail()}>
                  {copied ? <Check size={15} /> : <Copy size={15} />}
                  <span>{copied ? 'کپی شد' : 'کپی ایمیل'}</span>
                </button>
              </div>
            ) : (
              <div className="banner banner-crimson">
                متغیر محیطی GOOGLE_SERVICE_ACCOUNT_JSON تنظیم نشده است؛ پایپ‌لاین با کش سریع داخلی DuckDB/Parquet کار می‌کند.
              </div>
            )}
          </div>

          {/* 8.5M / 10-Million-Cell Guard: Automatic Compact 5-Uploader Sync */}
          <div className="bodies-mode-section" style={{ marginBottom: 4 }}>
            <div className="field-label">
              <span>گارد خودکار سقف ۸.۵ میلیون سلول Google Sheets (محافظت ۱۰۰٪ از خطای ۱۰M سلول در مقیاس ۳۶۵ تیم D1):</span>
              <span className="chip chip-teal" style={{ fontSize: '0.7rem' }}>
                در صورت عبور ۲۱ تب از ۸.۵M سلول، حالت «سینک فشرده ۵ تب آپلودر ۱۱۳ ستونی / فصل‌های اخیر» خودکار اعمال می‌شود
              </span>
            </div>
            <div className="form-grid">
              <div className="field">
                <label className="field-label" htmlFor="select-intermediate-sync-scope">
                  محدوده سینک تب‌های میانی (NCAAB_Step0 تا NCAAB_Master_75Col)
                </label>
                <select
                  id="select-intermediate-sync-scope"
                  className="select"
                  value={syncScope}
                  onChange={(e) => {
                    const v = e.target.value as IntermediateSyncScope;
                    setForm((f) => ({ ...f, intermediate_sync_scope: v, intermediateSyncScope: v }));
                  }}
                >
                  <option value="SELECTED_SEASON">SELECTED_SEASON — فقط فصل انتخابی در تب‌های میانی (پیشنهادی)</option>
                  <option value="ALL_SEASONS">ALL_SEASONS — کل دیتاست چندفصله (همراه با گارد خودکار ۸.۵M سلول)</option>
                </select>
              </div>
              {syncScope === 'SELECTED_SEASON' && (
                <div className="field">
                  <label className="field-label" htmlFor="select-intermediate-sync-season">
                    فصل انتخابی برای تب‌های میانی
                  </label>
                  <select
                    id="select-intermediate-sync-season"
                    className="select mono"
                    value={syncSeason}
                    onChange={(e) => {
                      const s = e.target.value;
                      setForm((f) => ({ ...f, intermediate_sync_season: s, intermediateSyncSeason: s }));
                    }}
                  >
                    {availableSeasons.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                id="btn-sheets-mode-workbench"
                type="button"
                className={`preset-pill ${form.mode === 'workbench' ? 'selected' : ''}`}
                onClick={() => setForm((f) => ({ ...f, mode: 'workbench' }))}
              >
                حالت ۱: میز کار واحد ۲۱ تبی NCAAB (Single Workbench — پیشنهادی)
              </button>
              <button
                id="btn-sheets-mode-separate"
                type="button"
                className={`preset-pill ${form.mode === 'separate' ? 'selected' : ''}`}
                onClick={() => setForm((f) => ({ ...f, mode: 'separate' }))}
              >
                حالت ۲: شناسه شیت مجزا برای هر تب (Separate Sheet IDs)
              </button>
            </div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                id="btn-initialize-workbench"
                type="button"
                className="btn btn-teal btn-sm"
                disabled={initializingWb || saving || triggeringSyncAll || !hasAnySheetId}
                onClick={() => void handleInitializeClick()}
              >
                {initializingWb ? <Loader2 size={14} className="spin" /> : <Sparkles size={14} />}
                <span>ساخت خودکار ۲۱ تب NCAAB_ (Initialize Workbench)</span>
              </button>

              <button
                id="btn-sync-all-sheets"
                type="button"
                className="btn btn-emerald btn-sm"
                disabled={triggeringSyncAll || initializingWb || saving || isPipelineRunning || !hasAnySheetId}
                onClick={() => void handleSyncAllClick()}
              >
                {triggeringSyncAll ? <Loader2 size={14} className="spin" /> : <CloudUpload size={14} />}
                <span>سینک امن با گارد ۸.۵M سلول (Sync All)</span>
              </button>
            </div>
          </div>

          {initBanner && (
            <div className="banner banner-emerald">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <CheckCircle2 size={16} />
                <span>{initBanner}</span>
              </div>
            </div>
          )}

          {(lastSheetsSyncReport || lastWorkbenchInitReport) && (
            <div
              style={{
                padding: '8px 12px',
                background: 'var(--bg-inset)',
                border: '1px solid var(--border-hairline)',
                borderRadius: 'var(--radius-sm)',
                fontSize: '0.76rem',
                color: 'var(--text-secondary)',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                {lastWorkbenchInitReport && (
                  <span>
                    آخرین Initialize Workbench:{' '}
                    <strong className="mono">{formatNum(lastWorkbenchInitReport.totalTabsInitialized)}</strong> تب استاندارد NCAAB_
                  </span>
                )}
                {lastSheetsSyncReport && (
                  <span>
                    آخرین سینک کامل:{' '}
                    <strong className="mono">{formatNum(lastSheetsSyncReport.totalTabsSynced)}</strong> تب ·{' '}
                    <strong className="mono" style={{ color: 'var(--emerald-400)' }}>
                      {formatNum(lastSheetsSyncReport.totalRowsWritten)}
                    </strong>{' '}
                    ردیف کل ({formatNum(lastSheetsSyncReport.totalDataRowsWritten)} ردیف داده)
                    {typeof lastSheetsSyncReport.finalPlannedCells === 'number'
                      ? ` · ${formatNum(lastSheetsSyncReport.finalPlannedCells)} / 8,500,000 سلول`
                      : ''}
                  </span>
                )}
              </div>
              {lastSheetsSyncReport?.compactSyncApplied && lastSheetsSyncReport.compactSyncReason && (
                <div style={{ color: 'var(--gold-400)' }}>
                  گارد سقف سلول فعال شد: {lastSheetsSyncReport.compactSyncReason}
                </div>
              )}
            </div>
          )}

          {form.mode === 'workbench' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div className="field">
                <label className="field-label" htmlFor="input-workbench-sheet-id">
                  <span>شناسه یا لینک کامل Google Spreadsheet اختصاصی جدید NCAAB:</span>
                  <span className="mono" style={{ fontSize: '0.72rem' }}>
                    پیش‌فرض در کد: خالی (Parquet Safe Mode) · ذخیره در /app/data/sheets_config.json
                  </span>
                </label>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <input
                    id="input-workbench-sheet-id"
                    type="text"
                    className="input mono"
                    style={{ flex: '1 1 360px' }}
                    placeholder="لینک یا شناسه گوگل شیت اختصاصی جدید NCAAB را اینجا وارد کنید (یا برای Parquet Safe Mode خالی بگذارید)..."
                    value={safeStr(form.workbench_sheet_id)}
                    onChange={(e) => setForm((f) => ({ ...f, workbench_sheet_id: e.target.value }))}
                  />
                  {workbenchDirectUrl && (
                    <a
                      id="link-modal-open-workbench-sheet"
                      href={workbenchDirectUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-emerald"
                      style={{ textDecoration: 'none' }}
                    >
                      <ExternalLink size={15} />
                      <span>باز کردن در Google Sheets ↗</span>
                    </a>
                  )}
                </div>
              </div>

              <div>
                <div className="field-label" style={{ marginBottom: 8 }}>
                  ۲۱ تب استاندارد با پیشوند NCAAB_ که داخل همین اسپردشیت واحد ساخته و سینک می‌شوند:
                </div>
                <div className="form-grid">
                  {WORKBENCH_21_STANDARD_TABS.map((item) => {
                    const liveItem = liveTabsByKey[item.key];
                    const tabHref =
                      liveItem?.sheetUrl && liveItem.gid !== null ? liveItem.sheetUrl : '';
                    return (
                      <div
                        key={item.key}
                        style={{
                          padding: '7px 10px',
                          background: 'var(--bg-inset)',
                          border: '1px solid var(--border-hairline)',
                          borderRadius: 'var(--radius-sm)',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 3,
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                          <span className="mono" style={{ fontSize: '0.75rem', color: 'var(--gold-400)', fontWeight: 700 }}>
                            {item.order}. {item.tab} ({item.cols} col)
                          </span>
                          <span style={{ fontSize: '0.67rem', color: 'var(--teal-400)' }}>{item.scopeNote}</span>
                        </div>
                        <span style={{ fontSize: '0.73rem', color: 'var(--text-secondary)' }}>{item.label}</span>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                          {item.plainTextLock ? (
                            <span className="mono" style={{ fontSize: '0.66rem', color: 'var(--emerald-400)' }}>
                              Plain Text: {item.plainTextLock}
                            </span>
                          ) : (
                            <span />
                          )}
                          {tabHref && (
                            <a
                              href={tabHref}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="mono"
                              style={{ fontSize: '0.68rem', color: 'var(--gold-400)', textDecoration: 'none' }}
                            >
                              gid={liveItem.gid} ↗
                            </a>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="form-grid">
                <div className="field">
                  <label className="field-label" htmlFor="sep-workbench-index-id">
                    1. NCAAB_ASTRO_WORKBENCH Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-workbench-index-id"
                      className="input mono"
                      value={safeStr(form.astro_workbench_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, astro_workbench_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 190 }}
                      value={safeStr(form.astro_workbench_tab, 'NCAAB_ASTRO_WORKBENCH')}
                      onChange={(e) => setForm((f) => ({ ...f, astro_workbench_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-ncaab-input-id">
                    2. NCAAB_Games_Input Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-ncaab-input-id"
                      className="input mono"
                      value={safeStr(form.ncaab_games_input_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_games_input_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 185 }}
                      value={safeStr(form.ncaab_games_input_tab, 'NCAAB_Games_Input')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_games_input_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step0-id">
                    3. Step 0 (NCAAB_Step0_Geomantic_Input ID &amp; Tab)
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-step0-id"
                      className="input mono"
                      value={safeStr(form.geomantic_input_id || form.step0_planetary_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          geomantic_input_id: e.target.value,
                          step0_planetary_id: e.target.value,
                        }))
                      }
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 215 }}
                      value={safeStr(form.geomantic_input_tab || form.step0_planetary_tab, 'NCAAB_Step0_Geomantic_Input')}
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          geomantic_input_tab: e.target.value,
                          step0_planetary_tab: e.target.value,
                        }))
                      }
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step1-astro-id">
                    4. Step 1 (NCAAB_Astro_Input ID &amp; Tab)
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-step1-astro-id"
                      className="input mono"
                      value={safeStr(form.astro_input_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, astro_input_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 185 }}
                      value={safeStr(form.astro_input_tab, 'NCAAB_Astro_Input')}
                      onChange={(e) => setForm((f) => ({ ...f, astro_input_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step1-hdr-id">
                    5. Step 1 (NCAAB_Astro_Header_Input ID &amp; Tab)
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-step1-hdr-id"
                      className="input mono"
                      value={safeStr(form.astro_header_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, astro_header_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 205 }}
                      value={safeStr(form.astro_header_tab, 'NCAAB_Astro_Header_Input')}
                      onChange={(e) => setForm((f) => ({ ...f, astro_header_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step2-id">
                    6. Step 2 (NCAAB_Step2_Aspects ID &amp; Tab)
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-step2-id"
                      className="input mono"
                      value={safeStr(form.aspects_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, aspects_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 190 }}
                      value={safeStr(form.aspects_tab, 'NCAAB_Step2_Aspects')}
                      onChange={(e) => setForm((f) => ({ ...f, aspects_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step3-id">
                    7–8. Step 3 (NCAAB_Step3_Result_Degree &amp; NCAAB_Node_Output ID)
                  </label>
                  <input
                    id="sep-step3-id"
                    className="input mono"
                    value={safeStr(form.result_degree_id)}
                    placeholder="خالی (Sheet ID یا لینک)"
                    onChange={(e) => setForm((f) => ({ ...f, result_degree_id: e.target.value }))}
                  />
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-step4-id">
                    9 &amp; 21. Step 4 (NCAAB_Step4_Narrow_Search_Copy &amp; NCAAB_Run_Log ID)
                  </label>
                  <input
                    id="sep-step4-id"
                    className="input mono"
                    value={safeStr(form.decan_calc_id)}
                    placeholder="خالی (Sheet ID یا لینک)"
                    onChange={(e) => setForm((f) => ({ ...f, decan_calc_id: e.target.value }))}
                  />
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-master-75col-id">
                    10. NCAAB_Master_75Col Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-master-75col-id"
                      className="input mono"
                      value={safeStr(form.master_75col_id || form.step_r4_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) =>
                        setForm((f) => ({
                          ...f,
                          master_75col_id: e.target.value,
                          step_r4_id: e.target.value,
                        }))
                      }
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 185 }}
                      value={safeStr(form.master_75col_tab, 'NCAAB_Master_75Col')}
                      onChange={(e) => setForm((f) => ({ ...f, master_75col_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-94-tricode-id">
                    11. NCAAB_94COL_TRICODE Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-94-tricode-id"
                      className="input mono"
                      value={safeStr(form.ncaab_94col_tricode_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_tricode_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 195 }}
                      value={safeStr(form.ncaab_94col_tricode_tab, 'NCAAB_94COL_TRICODE')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_tricode_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-113-tricode-id">
                    12. NCAAB_113COL_UPLOADER_TRICODE Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-113-tricode-id"
                      className="input mono"
                      value={safeStr(form.ncaab_113col_tricode_id)}
                      placeholder="خالی (در صورت خالی بودن همان شیت 94COL)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_tricode_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 225 }}
                      value={safeStr(form.ncaab_113col_tricode_tab, 'NCAAB_113COL_UPLOADER_TRICODE')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_tricode_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-94-fullname-id">
                    13. NCAAB_94COL_FULLNAME Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-94-fullname-id"
                      className="input mono"
                      value={safeStr(form.ncaab_94col_fullname_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_fullname_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 205 }}
                      value={safeStr(form.ncaab_94col_fullname_tab, 'NCAAB_94COL_FULLNAME')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_fullname_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-113-fullname-id">
                    14. NCAAB_113COL_UPLOADER_FULLNAME Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-113-fullname-id"
                      className="input mono"
                      value={safeStr(form.ncaab_113col_fullname_id)}
                      placeholder="خالی (در صورت خالی بودن همان شیت 94COL)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_fullname_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 235 }}
                      value={safeStr(form.ncaab_113col_fullname_tab, 'NCAAB_113COL_UPLOADER_FULLNAME')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_fullname_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-94-scenariob-id">
                    15. NCAAB_94COL_SCENARIO_B Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-94-scenariob-id"
                      className="input mono"
                      value={safeStr(form.ncaab_94col_scenario_b_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_scenario_b_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 210 }}
                      value={safeStr(form.ncaab_94col_scenario_b_tab, 'NCAAB_94COL_SCENARIO_B')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_scenario_b_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-113-scenariob-id">
                    16. NCAAB_113COL_UPLOADER_SCENARIO_B Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-113-scenariob-id"
                      className="input mono"
                      value={safeStr(form.ncaab_113col_scenario_b_id)}
                      placeholder="خالی (در صورت خالی بودن همان شیت 94COL)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_scenario_b_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 245 }}
                      value={safeStr(form.ncaab_113col_scenario_b_tab, 'NCAAB_113COL_UPLOADER_SCENARIO_B')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_scenario_b_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-94-scenarioc-id">
                    17. NCAAB_94COL_SCENARIO_C Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-94-scenarioc-id"
                      className="input mono"
                      value={safeStr(form.ncaab_94col_scenario_c_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_scenario_c_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 210 }}
                      value={safeStr(form.ncaab_94col_scenario_c_tab, 'NCAAB_94COL_SCENARIO_C')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_scenario_c_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-113-scenarioc-id">
                    18. NCAAB_113COL_UPLOADER_SCENARIO_C Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-113-scenarioc-id"
                      className="input mono"
                      value={safeStr(form.ncaab_113col_scenario_c_id)}
                      placeholder="خالی (در صورت خالی بودن همان شیت 94COL)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_scenario_c_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 245 }}
                      value={safeStr(form.ncaab_113col_scenario_c_tab, 'NCAAB_113COL_UPLOADER_SCENARIO_C')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_scenario_c_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-94-playerj1-id">
                    19. NCAAB_94COL_PLAYER_J1 Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-94-playerj1-id"
                      className="input mono"
                      value={safeStr(form.ncaab_94col_player_j1_id)}
                      placeholder="خالی (Sheet ID یا لینک)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_player_j1_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 210 }}
                      value={safeStr(form.ncaab_94col_player_j1_tab, 'NCAAB_94COL_PLAYER_J1')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_94col_player_j1_tab: e.target.value }))}
                    />
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="sep-113-playerj1-id">
                    20. NCAAB_113COL_UPLOADER_PLAYER_J1 Sheet ID &amp; Tab
                  </label>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <input
                      id="sep-113-playerj1-id"
                      className="input mono"
                      value={safeStr(form.ncaab_113col_player_j1_id)}
                      placeholder="خالی (در صورت خالی بودن همان شیت 94COL)"
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_player_j1_id: e.target.value }))}
                    />
                    <input
                      className="input mono"
                      style={{ maxWidth: 245 }}
                      value={safeStr(form.ncaab_113col_player_j1_tab, 'NCAAB_113COL_UPLOADER_PLAYER_J1')}
                      onChange={(e) => setForm((f) => ({ ...f, ncaab_113col_player_j1_tab: e.target.value }))}
                    />
                  </div>
                </div>
              </div>
            </div>
          )}

          {err && <div className="banner banner-crimson">{err}</div>}
        </div>

        <div className="modal-footer">
          <button
            id="btn-clear-all-sheet-ids"
            type="button"
            className="btn btn-sm"
            onClick={() =>
              setForm((f) => ({
                ...f,
                workbench_sheet_id: '',
                astro_workbench_id: '',
                ncaab_games_input_id: '',
                geomantic_input_id: '',
                step0_planetary_id: '',
                astro_input_id: '',
                astro_header_id: '',
                aspects_id: '',
                result_degree_id: '',
                decan_calc_id: '',
                master_75col_id: '',
                step_r4_id: '',
                ncaab_94col_tricode_id: '',
                ncaab_113col_tricode_id: '',
                ncaab_94col_fullname_id: '',
                ncaab_113col_fullname_id: '',
                ncaab_94col_scenario_b_id: '',
                ncaab_113col_scenario_b_id: '',
                ncaab_94col_scenario_c_id: '',
                ncaab_113col_scenario_c_id: '',
                ncaab_94col_player_j1_id: '',
                ncaab_113col_player_j1_id: '',
              }))
            }
          >
            پاک کردن تمام شناسه‌های شیت (بازگشت به حالت ایزوله خالی)
          </button>

          <div style={{ display: 'flex', gap: 8 }}>
            <button id="btn-cancel-sheets-modal" type="button" className="btn" onClick={onClose}>
              انصراف
            </button>
            <button id="btn-save-sheets-modal" type="submit" className="btn btn-primary" disabled={saving}>
              <Save size={15} />
              <span>{saving ? 'در حال ذخیره...' : 'ذخیره در sheets_config.json'}</span>
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};
