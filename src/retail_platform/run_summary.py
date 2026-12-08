"""Run Summary：每次 Pipeline Run 在 audit.pipeline_run_summary 新增一列（append-only）。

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

import psycopg

from retail_platform.loader import FileResult

RUN_SUMMARY_TABLE = "audit.pipeline_run_summary"

# 從 marts.run_summary_metrics 複製的欄位（名稱兩邊相同）
METRIC_COLUMNS = (
    "input_rows",
    "accepted_sales_lines",
    "cancellation_lines",
    "rejected_rows",
    "rejected_missing_invoice",
    "rejected_missing_stock_code",
    "rejected_invalid_date",
    "rejected_duplicate_record",
    "rejected_non_merchandise",
    "rejected_invalid_quantity",
    "rejected_invalid_price",
    "missing_customer_rows",
    "cancellation_matched_ratio",
    "cancellation_matched_amount_ratio",
    "guest_revenue_share",
)


def record(started_at: datetime, results: list[FileResult], failure: str | None = None) -> None:
    """寫入本次 Pipeline Run 的 Run Summary。failure 不是 None 表示這次執行失敗。"""
    files = {
        status: sum(1 for result in results if result.status == status)
        for status in ("LOADED", "FAILED", "SKIPPED")
    }
    run_columns = {
        "started_at": started_at,
        "finished_at": datetime.now(UTC),
        "status": "SUCCESS" if failure is None else "FAILED",
        "message": failure,
        "files_loaded": files["LOADED"],
        "files_failed": files["FAILED"],
        "files_skipped": files["SKIPPED"],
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
            rejected_missing_invoice BIGINT,
            rejected_missing_stock_code BIGINT,
            rejected_invalid_date BIGINT,
            rejected_duplicate_record BIGINT,
            rejected_non_merchandise BIGINT,
            rejected_invalid_quantity BIGINT,
            rejected_invalid_price BIGINT,
            missing_customer_rows BIGINT,
            cancellation_matched_ratio NUMERIC,
            cancellation_matched_amount_ratio NUMERIC,
            guest_revenue_share NUMERIC
            )
    """)
