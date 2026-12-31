"""Thread-Safe DuckDB + Parquet Storage Engine with Execution Stamps & Phase 2 Columnar Parquet Exporter.

Stores on `/app/data`:
- Locked Step 0 NCAAB configuration (`step0_config.json`)
- Two-mode Google Sheets configuration (`sheets_config.json` — empty Sheet IDs & Parquet Safe Mode by default!)
- Lossless 2D matrices in Zstandard-compressed Parquet (`raw_json` + up to 115 SQL columns `c0..c114`)
- Clean columnar Zstandard-compressed Parquet exports (`NCAAB_113COL_UPLOADER_<MODE>.parquet` & `NCAAB_94COL_<MODE>.parquet`)
  for direct high-speed Phase 2 (`NCAAB-FILTER-PRIORITY`) consumption via `GET /api/export/parquet/{mode}`
- Per-table and per-step `ExecutionStamp` (`stamp_json`) in DuckDB (`ncaab_astro_data_pipeline.duckdb`)
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from backend.config import (
    SheetsSettings,
    Step0Config,
    default_sheets_settings_from_env,
    extract_spreadsheet_id,
    resolve_data_dir,
)
from backend.json_sanitizer import dumps_safe_json, sanitize_json_payload


def write_clean_columnar_parquet(rows: list[list[Any]], out_path: Path) -> dict[str, Any]:
    """Write a 2D matrix (`rows[0]` headers, `rows[1:]` data) as a clean named-column Zstd Parquet file.

    Preserves 100% of positional column order (`0..W-1`), disambiguates blank separator headers
    (`SEP_COL_4`, `SEP_COL_9`, `SEP_COL_14`) and case-colliding SQL names while embedding exact
    canonical headers in Parquet schema metadata (`canonical_headers_json`), and stores `GEO-FIG`
    and `GAME_ID` strictly as UTF-8 strings (`pa.string()`) so leading zeros (`"0010"`) never drop.
    """
    if not rows:
        empty_tbl = pa.table({})
        pq.write_table(empty_tbl, out_path, compression="zstd")
        return {"rows": 0, "cols": 0, "sizeBytes": out_path.stat().st_size}

    raw_headers = [str(c) if c is not None else "" for c in rows[0]]
    width = len(raw_headers)
    data_rows = rows[1:]

    col_names: list[str] = []
    seen_casefold: set[str] = set()
    for idx, h in enumerate(raw_headers):
        clean = h.strip()
        if not clean:
            cand = f"SEP_COL_{idx + 1}"
        else:
            cand = clean
        if cand.casefold() in seen_casefold:
            # Keep exact case when distinct (e.g. `DATE` vs `Date`), only disambiguate identical strings
            if cand in col_names:
                cand = f"{cand}_{idx + 1}"
        seen_casefold.add(cand.casefold())
        col_names.append(cand)

    fields: list[pa.Field] = []
    columns_data: list[pa.Array] = []
    for c_i in range(width):
        h_up = raw_headers[c_i].strip().upper()
        is_geo = "GEO-FIG" in h_up or "GEO_FIG" in h_up
        vals: list[str] = []
        for r in data_rows:
            v = r[c_i] if c_i < len(r) else ""
            if v is None:
                vals.append("")
            elif is_geo and str(v).strip():
                vals.append(str(v).strip().lstrip("'").zfill(4))
            else:
                vals.append(str(v))
        fields.append(pa.field(col_names[c_i], pa.string()))
        columns_data.append(pa.array(vals, type=pa.string()))

    schema = pa.schema(
        fields,
        metadata={
            b"canonical_headers_json": dumps_safe_json(raw_headers).encode("utf-8"),
            b"service": b"ncaab-astro-data-pipeline",
        },
    )
    tbl = pa.Table.from_arrays(columns_data, schema=schema)
    tmp = out_path.with_suffix(".parquet.tmp")
    pq.write_table(tbl, tmp, compression="zstd")
    tmp.replace(out_path)
    return {
        "rows": len(data_rows),
        "cols": width,
        "sizeBytes": int(out_path.stat().st_size),
    }


class LocalStorage:
    """Thread-safe DuckDB + Parquet storage for NCAAB-ASTRO-DATA-PIPELINE."""

    def __init__(self, base_dir: Path | str | None = None) -> None:
        self.base_dir = (
            Path(base_dir).expanduser().resolve()
            if base_dir is not None
            else resolve_data_dir()
        )
        self.parquet_dir = self.base_dir / "parquet"
        self.artifacts_dir = self.base_dir / "artifacts"
        self.logs_dir = self.base_dir / "logs"
        self.exports_dir = self.base_dir / "exports"
        for d in (self.base_dir, self.parquet_dir, self.artifacts_dir, self.logs_dir, self.exports_dir):
            d.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._step0_cfg_path = self.base_dir / "step0_config.json"
        self._sheets_cfg_path = self.base_dir / "sheets_config.json"
        self._legacy_sheets_cfg_path = self.base_dir / "sheets_settings.json"
        self._db_path = self.base_dir / "ncaab_astro_data_pipeline.duckdb"
        self._init_db()
        self._ensure_settings_files()

    @property
    def sheets_config_path(self) -> Path:
        return self._sheets_cfg_path

    def _init_db(self) -> None:
        with self._lock:
            con = duckdb.connect(str(self._db_path))
            try:
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS step_runs (
                        step_key VARCHAR PRIMARY KEY,
                        status VARCHAR,
                        started_at VARCHAR,
                        finished_at VARCHAR,
                        duration_ms BIGINT,
                        rows_written BIGINT,
                        message VARCHAR,
                        error VARCHAR,
                        stamp_json VARCHAR,
                        extra_json VARCHAR
                    );
                    CREATE TABLE IF NOT EXISTS dataset_meta (
                        table_name VARCHAR PRIMARY KEY,
                        row_count BIGINT,
                        col_count INTEGER,
                        source VARCHAR,
                        updated_at VARCHAR,
                        stamp_json VARCHAR
                    );
                    """
                )
            finally:
                con.close()

    def _ensure_settings_files(self) -> None:
        with self._lock:
            if not self._step0_cfg_path.exists():
                self._write_json_atomic(self._step0_cfg_path, Step0Config().to_dict())
            if not self._sheets_cfg_path.exists():
                if self._legacy_sheets_cfg_path.exists():
                    try:
                        raw_legacy = json.loads(self._legacy_sheets_cfg_path.read_text(encoding="utf-8"))
                        migrated = SheetsSettings.from_dict(raw_legacy)
                        self._write_json_atomic(self._sheets_cfg_path, migrated.to_dict())
                    except Exception:
                        self._write_json_atomic(self._sheets_cfg_path, default_sheets_settings_from_env().to_dict())
                else:
                    self._write_json_atomic(self._sheets_cfg_path, default_sheets_settings_from_env().to_dict())

    @staticmethod
    def _write_json_atomic(path: Path, payload: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(dumps_safe_json(payload, indent=2), encoding="utf-8")
        tmp.replace(path)

    def get_step0_config(self) -> Step0Config:
        with self._lock:
            if self._step0_cfg_path.exists():
                try:
                    raw = json.loads(self._step0_cfg_path.read_text(encoding="utf-8"))
                    return Step0Config.from_dict(raw)
                except Exception:
                    pass
            return Step0Config()

    def update_step0_config(self, updates: dict[str, Any]) -> Step0Config:
        with self._lock:
            cur = self.get_step0_config()
            updated = Step0Config.from_dict(updates, base=cur)
            self._write_json_atomic(self._step0_cfg_path, updated.to_dict())
            return updated

    def get_sheets_settings(self) -> SheetsSettings:
        with self._lock:
            for candidate_p in (self._sheets_cfg_path, self._legacy_sheets_cfg_path):
                if candidate_p.exists():
                    try:
                        raw = json.loads(candidate_p.read_text(encoding="utf-8"))
                        return SheetsSettings.from_dict(raw)
                    except Exception:
                        pass
            return default_sheets_settings_from_env()

    def update_sheets_settings(self, updates: dict[str, Any]) -> SheetsSettings:
        with self._lock:
            cur = self.get_sheets_settings()
            updated = SheetsSettings.from_dict(updates, base=cur)
            self._write_json_atomic(self._sheets_cfg_path, updated.to_dict())
            return updated

    def record_sheet_tab_gid(self, spreadsheet_id: str, tab_name: str, gid: int) -> None:
        clean_sid = extract_spreadsheet_id(spreadsheet_id)
        clean_tab = str(tab_name or "").strip()
        if not clean_sid or not clean_tab:
            return
        with self._lock:
            cur = self.get_sheets_settings()
            gids = dict(cur.tab_gids or {})
            key = f"{clean_sid}:{clean_tab}"
            gid_int = int(gid)
            if gids.get(key) != gid_int:
                gids[key] = gid_int
                cur.tab_gids = gids
                self._write_json_atomic(self._sheets_cfg_path, cur.to_dict())

    def parquet_path(self, table_name: str) -> Path:
        return self.parquet_dir / f"{table_name}.parquet"

    def has_table(self, table_name: str) -> bool:
        return self.parquet_path(table_name).exists()

    def save_matrix(
        self,
        table_name: str,
        rows: list[list[Any]],
        *,
        source: str = "pipeline",
        stamp: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically persist a 2D matrix to Parquet (`raw_json` + up to 115 SQL columns) + register stamp in DuckDB."""
        width = max((len(r) for r in rows), default=0)
        row_indices = list(range(len(rows)))
        raw_json_col = [dumps_safe_json(r) for r in rows]

        arrays: dict[str, Any] = {
            "row_idx": pa.array(row_indices, type=pa.int32()),
            "raw_json": pa.array(raw_json_col, type=pa.large_string()),
        }
        sql_cols = min(width, 115)
        for col_i in range(sql_cols):
            arrays[f"c{col_i}"] = pa.array(
                ["" if col_i >= len(r) or r[col_i] is None else str(r[col_i]) for r in rows],
                type=pa.string(),
            )

        table = pa.table(arrays)
        target = self.parquet_path(table_name)
        tmp = target.with_suffix(".parquet.tmp")
        pq.write_table(table, tmp, compression="zstd")

        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        stamp_str = dumps_safe_json(stamp or {})
        with self._lock:
            tmp.replace(target)
            con = duckdb.connect(str(self._db_path))
            try:
                con.execute(
                    """
                    INSERT OR REPLACE INTO dataset_meta
                    (table_name, row_count, col_count, source, updated_at, stamp_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [table_name, len(rows), width, source, now_iso, stamp_str],
                )
            finally:
                con.close()

        headers_preview = [str(c) if c is not None else "" for c in (rows[0][:12] if rows else [])]
        return self._build_table_meta_dict(
            table_name=table_name,
            row_count=len(rows),
            col_count=width,
            source=source,
            updated_at=now_iso,
            stamp=stamp,
            headers_preview=headers_preview,
        )

    @staticmethod
    def _build_table_meta_dict(
        *,
        table_name: Any,
        row_count: Any,
        col_count: Any,
        source: Any,
        updated_at: Any,
        stamp: Any,
        headers_preview: list[str] | None = None,
    ) -> dict[str, Any]:
        total_rows = max(0, int(row_count or 0))
        data_rows = max(0, total_rows - 1)
        cols = max(0, int(col_count or 0))
        tname = str(table_name or "")
        return {
            "table": tname,
            "tableName": tname,
            "rowCount": total_rows,
            "totalRows": total_rows,
            "dataRows": data_rows,
            "colCount": cols,
            "columnsCount": cols,
            "headersPreview": list(headers_preview) if isinstance(headers_preview, list) else [],
            "source": str(source or "pipeline"),
            "updatedAt": str(updated_at or ""),
            "stamp": stamp if isinstance(stamp, dict) else {},
        }

    def load_matrix(self, table_name: str) -> list[list[Any]]:
        """Load exact lossless 2D matrix from Parquet."""
        target = self.parquet_path(table_name)
        if not target.exists():
            return []
        with self._lock:
            tbl = pq.read_table(target, columns=["raw_json"])
        col = tbl.column("raw_json").to_pylist()
        return [json.loads(item) for item in col]

    def query_parquet(
        self,
        table_name: str,
        where_sql: str = "1=1",
        params: list[Any] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[list[Any]]:
        """Run a fast DuckDB SQL query directly over a Parquet table."""
        target = self.parquet_path(table_name)
        if not target.exists():
            return []
        con = duckdb.connect(":memory:")
        try:
            q = f"SELECT raw_json FROM read_parquet(?) WHERE {where_sql} ORDER BY row_idx LIMIT ? OFFSET ?"
            all_params = [str(target), *(params or []), limit, offset]
            res = con.execute(q, all_params).fetchall()
            return [json.loads(r[0]) for r in res]
        finally:
            con.close()

    def count_parquet(
        self,
        table_name: str,
        where_sql: str = "1=1",
        params: list[Any] | None = None,
    ) -> int:
        target = self.parquet_path(table_name)
        if not target.exists():
            return 0
        con = duckdb.connect(":memory:")
        try:
            q = f"SELECT COUNT(*) FROM read_parquet(?) WHERE {where_sql}"
            row = con.execute(q, [str(target), *(params or [])]).fetchone()
            return int(row[0]) if row else 0
        finally:
            con.close()

    def list_dataset_meta(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            con = duckdb.connect(str(self._db_path))
            try:
                rows = con.execute(
                    """
                    SELECT table_name, row_count, col_count, source, updated_at, stamp_json
                    FROM dataset_meta
                    """
                ).fetchall()
            finally:
                con.close()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            stamp = {}
            if r[5]:
                try:
                    stamp = json.loads(r[5])
                except Exception:
                    stamp = {}
            tname = str(r[0] or "")
            out[tname] = self._build_table_meta_dict(
                table_name=tname,
                row_count=r[1],
                col_count=r[2],
                source=r[3],
                updated_at=r[4],
                stamp=stamp,
            )
        return out

    def get_table_stamp(self, table_name: str) -> dict[str, Any] | None:
        meta = self.list_dataset_meta().get(table_name)
        if not meta:
            return None
        stamp = meta.get("stamp")
        return stamp if isinstance(stamp, dict) and stamp else None

    def get_step_runs(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            con = duckdb.connect(str(self._db_path))
            try:
                rows = con.execute(
                    """
                    SELECT step_key, status, started_at, finished_at, duration_ms,
                           rows_written, message, error, stamp_json, extra_json
                    FROM step_runs
                    """
                ).fetchall()
            finally:
                con.close()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            stamp = {}
            extra = {}
            if r[8]:
                try:
                    stamp = json.loads(r[8])
                except Exception:
                    stamp = {}
            if r[9]:
                try:
                    extra = json.loads(r[9])
                except Exception:
                    extra = {}
            out[str(r[0])] = {
                "stepKey": str(r[0]),
                "status": str(r[1] or "idle"),
                "startedAt": r[2],
                "finishedAt": r[3],
                "durationMs": int(r[4]) if r[4] is not None else None,
                "rowsWritten": int(r[5]) if r[5] is not None else None,
                "message": r[6],
                "error": r[7],
                "stamp": stamp if isinstance(stamp, dict) else {},
                "extra": extra if isinstance(extra, dict) else {},
            }
        return out

    def save_step_run(
        self,
        step_key: str | int,
        *,
        status: str,
        started_at: str | None = None,
        finished_at: str | None = None,
        duration_ms: int | None = None,
        rows_written: int | None = None,
        message: str | None = None,
        error: str | None = None,
        stamp: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        skey = str(step_key)
        stamp_str = dumps_safe_json(stamp or {})
        extra_str = dumps_safe_json(extra or {})
        with self._lock:
            con = duckdb.connect(str(self._db_path))
            try:
                con.execute(
                    """
                    INSERT OR REPLACE INTO step_runs
                    (step_key, status, started_at, finished_at, duration_ms,
                     rows_written, message, error, stamp_json, extra_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        skey,
                        status,
                        started_at,
                        finished_at,
                        duration_ms,
                        rows_written,
                        message,
                        error,
                        stamp_str,
                        extra_str,
                    ],
                )
            finally:
                con.close()

    def save_json_artifact(self, name: str, payload: Any) -> Path:
        p = self.artifacts_dir / f"{name}.json"
        with self._lock:
            self._write_json_atomic(p, payload)
        return p

    def load_json_artifact(self, name: str) -> Any | None:
        p = self.artifacts_dir / f"{name}.json"
        if not p.exists():
            return None
        with self._lock:
            try:
                return sanitize_json_payload(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                return None

    def write_step_logs(self, step_key: str | int, lines: list[str]) -> None:
        skey = str(step_key).lower()
        p = self.logs_dir / f"step_{skey}.log"
        tmp = p.with_suffix(".log.tmp")
        with self._lock:
            tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            tmp.replace(p)

    def read_step_logs(self, step_key: str | int, max_lines: int = 500) -> list[str]:
        skey = str(step_key).lower()
        p = self.logs_dir / f"step_{skey}.log"
        if not p.exists():
            return []
        with self._lock:
            lines = p.read_text(encoding="utf-8").splitlines()
        return lines[-max_lines:]


storage = LocalStorage()
