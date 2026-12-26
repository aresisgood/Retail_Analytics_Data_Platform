"""Loader（Extract + Load）：把 Landing 區的每日批次檔原封不動載入 raw，並記錄 Load Log。

Pipeline 中唯一的 Python 模組。只負責「搬運」與「記帳」，不清洗、不轉型別、
不判斷資料對錯，那些都是 dbt 的工作（ADR 0001）。

對外只有兩個操作：
    load(landing_dir, date_range=None) -> list[FileResult]
    status() -> list[LoadLogEntry]

連線：使用 libpq 標準環境變數（PGHOST、PGPORT、PGDATABASE、PGUSER、PGPASSWORD），
程式中以 psycopg.connect("") 連線，本機、測試、CI、Docker 都不需要改程式。

每個檔案的處理（ADR 0003）：
    未載入過                    → 載入（LOADED）
    最新一筆 LOADED 的 checksum 相同 → 跳過（SKIPPED，不寫 Load Log）
    checksum 不同               → 同一個交易中刪除舊列後重新載入（LOADED）
    表頭不符                    → 整檔不載入（FAILED / SCHEMA_MISMATCH）
    載入途中失敗                → 整檔回滾（FAILED / LOAD_ERROR），繼續處理下一個檔案
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import partial
from pathlib import Path

import psycopg
from psycopg.rows import class_row

from retail_platform.source_schema import SOURCE_HEADER

RAW_TABLE = "raw.retail_transactions"
LOAD_LOG_TABLE = "audit.etl_load_log"

# COPY 寫入 raw 時的欄位順序：8 個來源欄位 + 3 個追蹤欄位（_loaded_at 由資料庫預設值 now() 填入）
COPY_COLUMNS = [*SOURCE_HEADER, "_raw_row_id", "_source_file", "_row_number"]

# 每日批次檔的檔名格式。其他檔案（例如來源模擬器寫到一半的 .csv.tmp）一律忽略。
BATCH_FILE_PATTERN = re.compile(r"retail_(\d{4}-\d{2}-\d{2})\.csv")


class LoadStatus(StrEnum):
    """Loader 對每日批次檔的處理狀態（ADR 0003）。"""

    LOADED = "LOADED"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class LoadReasonCode(StrEnum):
    """Loader 寫入 Load Log 的失敗原因碼（CONTEXT.md）。"""

    SCHEMA_MISMATCH = "SCHEMA_MISMATCH"
    LOAD_ERROR = "LOAD_ERROR"


@dataclass(frozen=True)
class FileResult:
    """load() 對單一檔案的處理結果。"""

    source_file: str
    status: LoadStatus
    row_count: int | None


@dataclass(frozen=True)
class LoadLogRecord:
    """準備寫入 audit.etl_load_log 的載入紀錄（不含資料庫產生的 load_id 與 finished_at）。"""

    source_file: str
    batch_date: date
    checksum: str
    started_at: datetime
    status: LoadStatus
    row_count: int | None = None
    reason_code: LoadReasonCode | None = None
    message: str | None = None


@dataclass(frozen=True)
class LoadLogEntry:
    """Load Log 的一列，也就是「一次載入嘗試」的紀錄（append-only）。"""

    load_id: int
    source_file: str
    batch_date: date
    checksum: str
    row_count: int | None
    status: LoadStatus
    reason_code: LoadReasonCode | None
    message: str | None
    started_at: datetime
    finished_at: datetime | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", LoadStatus(self.status))
        if self.reason_code is not None:
            object.__setattr__(self, "reason_code", LoadReasonCode(self.reason_code))


# ---------------------------------------------------------------------------
# 對外操作
# ---------------------------------------------------------------------------


def load(
    landing_dir: Path,
    date_range: tuple[date, date] | None = None,
) -> list[FileResult]:
    """掃描 Landing 區，載入需要載入的每日批次檔，回傳每個檔案的處理結果（依日期排序）。"""
    with psycopg.connect("", autocommit=True) as conn:
        ensure_tables(conn)
        results = []

        for path, batch_date in find_batch_files(landing_dir):
            if date_range is not None:
                start, end = date_range
                if not (start <= batch_date <= end):
                    # 不在指定日期範圍就不處理（不是 SKIPPED，也不出現在回傳結果）
                    continue

            checksum = file_checksum(path)
            latest_checksum = latest_loaded_checksum(conn, path.name)

            if latest_checksum == checksum:
                # 已載入過、且檔案沒變動，就跳過
                results.append(
                    FileResult(source_file=path.name, status=LoadStatus.SKIPPED, row_count=None)
                )
                continue

            results.append(load_file(conn, path, batch_date, checksum))

    return results


def status() -> list[LoadLogEntry]:
    """回傳 Load Log 的全部內容，依 load_id 排序。"""
    with psycopg.connect("") as conn:
        cur = conn.cursor(row_factory=class_row(LoadLogEntry))

        return cur.execute(
            "SELECT load_id, source_file, batch_date, checksum, row_count, status,"
            " reason_code, message, started_at, finished_at"
            " FROM audit.etl_load_log ORDER BY load_id"
        ).fetchall()


# ---------------------------------------------------------------------------
# 內部步驟（測試不直接呼叫，只透過 load() / status() 驗證行為）
# ---------------------------------------------------------------------------


def ensure_tables(conn: psycopg.Connection) -> None:
    """建立 raw / audit schema 與兩張資料表；已存在就跳過（IF NOT EXISTS）。"""
    conn.execute("CREATE SCHEMA IF NOT EXISTS raw")
    conn.execute("CREATE SCHEMA IF NOT EXISTS audit")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS raw.retail_transactions (
            "Invoice" TEXT,
            "StockCode" TEXT,
            "Description" TEXT,
            "Quantity" TEXT,
            "InvoiceDate" TEXT,
            "Price" TEXT,
            "Customer ID" TEXT,
            "Country" TEXT,
            _raw_row_id TEXT PRIMARY KEY,
            _source_file TEXT NOT NULL,
            _row_number INTEGER NOT NULL,
            _loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit.etl_load_log (
            load_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_file TEXT NOT NULL,
            batch_date DATE NOT NULL,
            checksum TEXT NOT NULL,
            row_count INTEGER,
            status TEXT NOT NULL,
            reason_code TEXT,
            message TEXT,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ
            )
    """)


def find_batch_files(landing_dir: Path) -> list[tuple[Path, date]]:
    """找出 Landing 區中檔名符合 BATCH_FILE_PATTERN 的檔案，回傳 (路徑, 批次日期)，依日期排序。"""
    files = []
    for path in landing_dir.iterdir():
        match = BATCH_FILE_PATTERN.fullmatch(path.name)
        if match is None:
            continue

        batch_date = date.fromisoformat(match.group(1))
        files.append((path, batch_date))

    return sorted(files, key=lambda item: item[1])


def file_checksum(path: Path) -> str:
    """檔案原始 bytes 的 SHA-256（64 個十六進位字元）。"""
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def latest_loaded_checksum(conn: psycopg.Connection, source_file: str) -> str | None:
    """該檔名最新一筆 LOADED 的 checksum；從未載入過就回傳 None。"""
    row = conn.execute(
        "SELECT checksum FROM audit.etl_load_log"
        " WHERE source_file = %s AND status = %s"
        " ORDER BY load_id DESC LIMIT 1",
        (source_file, LoadStatus.LOADED),
    ).fetchone()

    if row is None:
        return None
    return row[0]


def raw_row_id(source_file: str, row_number: int) -> str:
    """Raw Row ID：「檔名:列序」，列序從 1 開始、表頭不算。例：retail_2010-12-01.csv:1"""
    return f"{source_file}:{row_number}"


def write_load_log(conn: psycopg.Connection, record: LoadLogRecord) -> None:
    """新增一筆 Load Log。finished_at 就是寫入當下的時間，與 started_at 用同一個時鐘。"""
    conn.execute(
        "INSERT INTO audit.etl_load_log"
        " (source_file, batch_date, checksum, row_count, status,"
        " reason_code, message, started_at, finished_at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            record.source_file,
            record.batch_date,
            record.checksum,
            record.row_count,
            record.status,
            record.reason_code,
            record.message,
            record.started_at,
            datetime.now(UTC),
        ),
    )


def load_file(conn: psycopg.Connection, path: Path, batch_date: date, checksum: str) -> FileResult:
    """載入一個檔案。刪除舊列、寫入原始列、寫 LOADED 紀錄在同一個交易中；
    失敗時交易回滾，FAILED 紀錄寫在交易外，才不會跟著被回滾。"""
    started_at = datetime.now(UTC)
    source_file = path.name
    columns = ", ".join(f'"{col}"' for col in COPY_COLUMNS)
    row_count = 0
    make_record = partial(
        LoadLogRecord,
        source_file=source_file,
        batch_date=batch_date,
        checksum=checksum,
        started_at=started_at,
    )

    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)

        try:
            header = next(reader, None)
            if header != SOURCE_HEADER:
                write_load_log(
                    conn,
                    make_record(
                        status=LoadStatus.FAILED,
                        reason_code=LoadReasonCode.SCHEMA_MISMATCH,
                        message=f"表頭不符: 預期 {SOURCE_HEADER}，實際 {header}",
                    ),
                )
                return FileResult(source_file=source_file, status=LoadStatus.FAILED, row_count=None)

            with conn.transaction():
                conn.execute(
                    "DELETE FROM raw.retail_transactions WHERE _source_file = %s", (source_file,)
                )
                with conn.cursor().copy(f"COPY {RAW_TABLE} ({columns}) FROM STDIN") as copy:
                    for row_number, row in enumerate(reader, start=1):
                        copy.write_row(
                            [*row, raw_row_id(source_file, row_number), source_file, row_number]
                        )
                        row_count += 1

                write_load_log(
                    conn,
                    make_record(status=LoadStatus.LOADED, row_count=row_count),
                )

        except Exception as exc:
            write_load_log(
                conn,
                make_record(
                    status=LoadStatus.FAILED,
                    reason_code=LoadReasonCode.LOAD_ERROR,
                    message=str(exc),
                ),
            )
            return FileResult(source_file=source_file, status=LoadStatus.FAILED, row_count=None)

    return FileResult(source_file=source_file, status=LoadStatus.LOADED, row_count=row_count)
