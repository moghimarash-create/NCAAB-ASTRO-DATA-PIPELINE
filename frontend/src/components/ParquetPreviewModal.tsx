import React, { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Database, Loader2, Search, X } from 'lucide-react';
import { api } from '../lib/api';
import { formatNum, safeArr, safeStr, toSafeNumber } from '../lib/format';
import type { TablePreviewResponse } from '../types/api';

interface ParquetPreviewModalProps {
  tableName: string | null;
  title?: string;
  availableSeasons?: string[];
  onClose: () => void;
}

export const ParquetPreviewModal: React.FC<ParquetPreviewModalProps> = ({
  tableName,
  title,
  availableSeasons = [],
  onClose,
}) => {
  const [data, setData] = useState<TablePreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [season, setSeason] = useState('');
  const [rowFilter, setRowFilter] = useState<'ALL' | 'SETTLED' | 'PENDING'>('ALL');
  const [offset, setOffset] = useState(0);
  const limit = 60;

  const fetchPreview = useCallback(async () => {
    if (!tableName) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.previewTable({
        tableName,
        limit,
        offset,
        search,
        season,
        rowFilter,
      });
      setData(res);
    } catch (ex) {
      setError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setLoading(false);
    }
  }, [tableName, offset, search, season, rowFilter]);

  useEffect(() => {
    setOffset(0);
  }, [tableName, search, season, rowFilter]);

  useEffect(() => {
    void fetchPreview();
  }, [fetchPreview]);

  if (!tableName) return null;

  const headers = safeArr<string>(data?.headers);
  const rows = safeArr<(string | number | null)[]>(data?.rows);
  const total = toSafeNumber(data?.totalDataRows) ?? 0;
  const geoColIdx = headers.findIndex((h) => safeStr(h).trim().toUpperCase() === 'GEO-FIG');
  const dirColIdx = headers.findIndex((h) => safeStr(h) === 'Actual_Dir');
  const is94Table = tableName.startsWith('ncaab_94col_') || tableName.startsWith('ncaab_113col_meta_');

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-dialog modal-wide">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Database size={17} />
              <span>پیش‌نمایش سریع DuckDB / Parquet:</span>
              <span className="mono">{title || tableName}</span>
            </h2>
            <p className="panel-desc">
              {formatNum(total)} ردیف داده · {formatNum(headers.length)} ستون
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div style={{ position: 'relative' }}>
              <input
                id="input-parquet-modal-search"
                type="text"
                className="input mono"
                style={{ width: 210, paddingInlineStart: 30 }}
                placeholder="جستجوی Game_ID / دانشگاه / تاریخ..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <Search
                size={14}
                style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }}
              />
            </div>

            {availableSeasons.length > 0 && (
              <select
                id="select-parquet-modal-season"
                className="select mono"
                style={{ width: 130 }}
                value={season}
                onChange={(e) => setSeason(e.target.value)}
              >
                <option value="">همه فصل‌ها</option>
                {availableSeasons.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            )}

            <select
              id="select-parquet-modal-filter"
              className="select"
              style={{ width: 165 }}
              value={rowFilter}
              onChange={(e) => setRowFilter(e.target.value as 'ALL' | 'SETTLED' | 'PENDING')}
            >
              <option value="ALL">همه بازی‌ها</option>
              <option value="SETTLED">فقط پایان‌یافته (Final)</option>
              <option value="PENDING">فقط آینده (PENDING)</option>
            </select>

            <button id="btn-close-parquet-modal" type="button" className="btn btn-sm" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="modal-body" style={{ padding: 0 }}>
          {loading ? (
            <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-secondary)' }}>
              <Loader2 size={20} className="spin" style={{ verticalAlign: 'middle', marginInlineEnd: 8 }} />
              در حال کوئری مستقیم DuckDB از فایل Parquet روی /app/data...
            </div>
          ) : error ? (
            <div style={{ padding: 20 }}>
              <div className="banner banner-crimson">{error}</div>
            </div>
          ) : rows.length === 0 ? (
            <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
              هیچ ردیفی برای این جدول یا فیلتر یافت نشد.
            </div>
          ) : (
            <div className="table-scroll" style={{ maxHeight: '66vh' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>#</th>
                    {headers.map((h, idx) => (
                      <th key={idx} className={is94Table && idx < 19 ? 'col-19' : ''}>
                        {safeStr(h) || `[SEP_${idx + 1}]`}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((rawRow, rIdx) => {
                    const r = safeArr<string | number | null>(rawRow);
                    return (
                      <tr key={rIdx}>
                        <td>{offset + rIdx + 1}</td>
                        {headers.map((_, cIdx) => {
                          const cell = r[cIdx];
                          const strVal = cell === null || cell === undefined ? '' : String(cell);
                          let cls = '';
                          if (cIdx === geoColIdx && strVal) cls = 'cell-geo';
                          else if (cIdx === dirColIdx || strVal === 'PENDING') {
                            if (strVal === 'UP') cls = 'cell-up';
                            else if (strVal === 'DOWN') cls = 'cell-down';
                            else if (strVal === 'PENDING') cls = 'cell-pending';
                          }
                          return (
                            <td key={cIdx} className={cls}>
                              {strVal}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="modal-footer">
          <span className="mono" style={{ fontSize: '0.77rem', color: 'var(--text-secondary)' }}>
            نمایش {total === 0 ? 0 : offset + 1} تا {Math.min(offset + limit, total)} از {formatNum(total)}
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              id="btn-parquet-prev-page"
              type="button"
              className="btn btn-sm"
              disabled={offset === 0 || loading}
              onClick={() => setOffset((o) => Math.max(0, o - limit))}
            >
              <ChevronRight size={14} />
              صفحه قبل
            </button>
            <button
              id="btn-parquet-next-page"
              type="button"
              className="btn btn-sm"
              disabled={offset + limit >= total || loading}
              onClick={() => setOffset((o) => o + limit)}
            >
              صفحه بعد
              <ChevronLeft size={14} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
