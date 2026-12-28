"""Run Summary：每一次 Pipeline Run 嘗試在 audit.pipeline_run_summary 新增一列（append-only）。

「一次嘗試」：單一指令的一次 pipeline.run()，或每日 DAG 裡 load／dbt build 的每一次失敗
（含 Airflow retry）與最後成功的那一次。所以同一天可能有好幾列，最新的 SUCCESS 才是統計依據。

分工（docs/spec.md「Run Summary」）：
    - 「怎麼數」寫在 dbt 的 marts.run_summary_metrics（一列，這次 build 後整個倉儲的狀態），
      和 marts 同一個口徑，有 lineage 與 data test。
    - 「每次執行留一列」由這裡負責。理由和 Load Log 一樣：稽核紀錄只新增、不改寫。
      dbt 的表每次 build 都重建（--full-refresh 連 incremental 表也會清掉），歷史會不見；
      dbt build 失敗時也沒有機會寫入，而失敗的那次更需要被記下來（Airflow 的 retry 要看）。

所以 Pipeline 在 dbt build 之後呼叫 record()：
    成功 → 把 marts.run_summary_metrics 那一列複製進來，加上本次的時間與檔案數
    失敗 → 只寫時間、檔案數與失敗原因，統計欄位留 NULL（marts 可能是上一次的舊資料，不能拿來用）

檔案數描述「這一次」做了什麼；列數與比例描述「這一次跑完後」整個倉儲的狀態
（README 引用的是整份資料集的數字）。兩次之間的差就是這次新增的部分。
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

import psycopg

from retail_platform.loader import FileResult, LoadStatus

RUN_SUMMARY_TABLE = "audit.pipeline_run_summary"


class RunStatus(StrEnum):
    """Pipeline Run 的執行結果狀態（寫入 audit.pipeline_run_summary.status）。"""

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


# dbt 的拒絕原因碼，依 spec 的判斷順序排列（int_transactions_routed）。
# Python 這一側只在這裡定義一次：下面的欄位清單、audit 表的 DDL、report 的表格都從它衍生。
# 判斷規則本身只在 dbt；兩邊的清單是否一致由 tests/test_reason_codes.py 把關。
REJECT_REASONS = (
    "MISSING_INVOICE",
    "MISSING_STOCK_CODE",
    "INVALID_DATE",
    "DUPLICATE_RECORD",
    "NON_MERCHANDISE",
    "INVALID_QUANTITY",
    "INVALID_PRICE",
)

# 每個原因碼在 Run Summary 的欄位名，例如 MISSING_INVOICE → rejected_missing_invoice
REJECTED_REASON_COLUMNS = tuple(f"rejected_{reason.lower()}" for reason in REJECT_REASONS)

# 從 marts.run_summary_metrics 複製的欄位（名稱兩邊相同）
METRIC_COLUMNS = (
    "input_rows",
    "accepted_sales_lines",
    "cancellation_lines",
    "rejected_rows",
    *REJECTED_REASON_COLUMNS,
    "missing_customer_rows",
    "cancellation_matched_ratio",
    "cancellation_matched_amount_ratio",
    "guest_revenue_share",
)


def record(started_at: datetime, results: list[FileResult], failure: str | None = None) -> None:
    """寫入本次 Pipeline Run 的 Run Summary。failure 不是 None 表示這次執行失敗。"""
    files = {
        status: sum(1 for result in results if result.status == status) for status in LoadStatus
    }
    run_columns = {
        "started_at": started_at,
        "finished_at": datetime.now(UTC),
        "status": RunStatus.SUCCESS if failure is None else RunStatus.FAILED,
        "message": failure,
        "files_loaded": files[LoadStatus.LOADED],
        "files_failed": files[LoadStatus.FAILED],
        "files_skipped": files[LoadStatus.SKIPPED],
    }
    names = ", ".join(run_columns)
    placeholders = ", ".join(["%s"] * len(run_columns))
    values = tuple(run_columns.values())

    with psycopg.connect("", autocommit=True) as conn:
        ensure_table(conn)
        if failure is None:
            metrics = ", ".join(METRIC_COLUMNS)
            conn.execute(
                f"INSERT INTO {RUN_SUMMARY_TABLE} ({names}, {metrics})"
                f" SELECT {placeholders}, {metrics} FROM marts.run_summary_metrics",
                values,
            )
        else:
            conn.execute(
                f"INSERT INTO {RUN_SUMMARY_TABLE} ({names}) VALUES ({placeholders})", values
            )


def ensure_table(conn: psycopg.Connection) -> None:
    """建立 audit.pipeline_run_summary；已存在就跳過（誰寫入，誰定義，同 Loader）。"""
    conn.execute("CREATE SCHEMA IF NOT EXISTS audit")
    reason_columns = "".join(f"{column} BIGINT, " for column in REJECTED_REASON_COLUMNS)
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {RUN_SUMMARY_TABLE} (
            run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            files_loaded INTEGER NOT NULL,
            files_failed INTEGER NOT NULL,
            files_skipped INTEGER NOT NULL,
            input_rows BIGINT,
            accepted_sales_lines BIGINT,
            cancellation_lines BIGINT,
            rejected_rows BIGINT,
            {reason_columns}
            missing_customer_rows BIGINT,
            cancellation_matched_ratio NUMERIC,
            cancellation_matched_amount_ratio NUMERIC,
            guest_revenue_share NUMERIC
            )
    """)
