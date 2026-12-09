"""每日進入點（Ticket 16）：Airflow DAG 的每個 task 各呼叫一個，這裡照 DAG 的順序直接呼叫。

DAG 本身只負責排程、retry 與把上一步的結果交給下一步（ADR 0005），
所以「偵測 → 載入當日 → dbt build → Run Summary」的行為都在這裡驗證，不需要安裝 Airflow。
"""

from __future__ import annotations

import json
from datetime import date

import pytest
from conftest import DBT_SCHEMAS, LOADER_SCHEMAS, sales_row

from retail_platform import daily, pipeline
from retail_platform.pipeline import PipelineError

DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)


def raw_files(conn) -> list[str]:
    return [
        name
        for (name,) in conn.execute(
            "SELECT DISTINCT _source_file FROM raw.retail_transactions ORDER BY 1"
        ).fetchall()
    ]


def test_detect_finds_only_that_days_batch_file(write_batch, landing):
    write_batch(DEC_01, [sales_row()])

    assert daily.find_batch_file(landing, DEC_01) == landing / "retail_2010-12-01.csv"
    # 資料集裡沒有交易的日子（例如週日）就沒有批次檔
    assert daily.find_batch_file(landing, DEC_02) is None


def test_load_day_loads_only_that_days_file(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="536365")])
    write_batch(DEC_02, [sales_row(invoice="536600", invoice_date="2010-12-02 09:00:00")])

    day_load = daily.load_day(landing, DEC_02)

    assert raw_files(warehouse) == ["retail_2010-12-02.csv"]
    assert day_load["results"] == [
        {"source_file": "retail_2010-12-02.csv", "status": "LOADED", "row_count": 1}
    ]
    # 要經過 Airflow 的 XCom 交給下一個 task：必須是 JSON 可以表示的內容
    assert json.loads(json.dumps(day_load)) == day_load


def reset_database(conn) -> None:
    for schema in DBT_SCHEMAS + LOADER_SCHEMAS:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


def run_day_like_the_dag(landing, day) -> None:
    """照 DAG 的 task 順序呼叫；沒有批次檔的日子，DAG 會跳過後面的 task。"""
    if daily.find_batch_file(landing, day) is None:
        return
    day_load = daily.load_day(landing, day)
    daily.build_day(day_load)
    daily.record_day(day_load)


def summaries(conn) -> list[tuple]:
    return conn.execute(
        "SELECT status, message, files_loaded, files_failed, files_skipped, input_rows"
        " FROM audit.pipeline_run_summary ORDER BY run_id"
    ).fetchall()


def test_each_day_appends_its_own_run_summary(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="536365")])
    write_batch(DEC_02, [sales_row(invoice="536600", invoice_date="2010-12-02 09:00:00")])

    run_day_like_the_dag(landing, DEC_01)
    run_day_like_the_dag(landing, DEC_02)

    # 檔案數是「這一天」做了什麼；input_rows 是跑完後整個倉儲的狀態
    assert summaries(warehouse) == [
        ("SUCCESS", None, 1, 0, 0, 1),
        ("SUCCESS", None, 1, 0, 0, 2),
    ]


def test_a_failed_dbt_build_is_recorded_with_its_reason_on_every_attempt(
    warehouse, write_batch, landing, tmp_path, monkeypatch
):
    write_batch(DEC_01, [sales_row()])
    day_load = daily.load_day(landing, DEC_01)
    # 模擬 dbt build 失敗：dbt 專案目錄是空的
    monkeypatch.setattr(pipeline, "DBT_DIR", tmp_path / "broken_dbt_project")

    # Airflow 的 retry 會再呼叫一次同一個進入點
    for _attempt in range(2):
        with pytest.raises(PipelineError, match="dbt build 失敗"):
            daily.build_day(day_load)

    # 每一次失敗的嘗試都留下一列，retry 的經過與原因都看得到；統計欄位留 NULL
    rows = summaries(warehouse)
    assert [(status, loaded, input_rows) for status, _, loaded, *_, input_rows in rows] == [
        ("FAILED", 1, None),
        ("FAILED", 1, None),
    ]
    assert all(message.startswith("dbt build 失敗") for _, message, *_ in rows)


def test_a_rejected_batch_file_fails_the_load_with_the_load_log_reason(
    warehouse, write_batch, landing
):
    # 上游格式改變：Loader 整檔不載入（SCHEMA_MISMATCH）
    write_batch(DEC_01, [sales_row()], header=["Invoice", "StockCode"])

    with pytest.raises(daily.DailyRunError, match="SCHEMA_MISMATCH"):
        daily.load_day(landing, DEC_01)

    ((status, message, loaded, failed, skipped, input_rows),) = summaries(warehouse)
    assert (status, loaded, failed, skipped, input_rows) == ("FAILED", 0, 1, 0, None)
    assert "retail_2010-12-01.csv" in message
    assert "SCHEMA_MISMATCH" in message
    assert "表頭不符" in message  # Load Log 的訊息原文


def test_retrying_the_load_after_the_file_is_fixed_succeeds(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row()], header=["Invoice", "StockCode"])
    with pytest.raises(daily.DailyRunError):
        daily.load_day(landing, DEC_01)

    # 上游補送正確的檔案後，Airflow 的 retry 重新呼叫同一個進入點
    write_batch(DEC_01, [sales_row()])
    run_day_like_the_dag(landing, DEC_01)

    assert [
        (status, failed, input_rows) for status, _, _, failed, _, input_rows in summaries(warehouse)
    ] == [("FAILED", 1, None), ("SUCCESS", 0, 1)]


def test_loading_a_day_without_a_batch_file_fails(warehouse, landing):
    # 偵測之後檔案又被移走：不能當作「載入成功、0 個檔案」
    with pytest.raises(daily.DailyRunError, match="找不到"):
        daily.load_day(landing, DEC_01)

    ((status, message, *_),) = summaries(warehouse)
    assert (status, message) == ("FAILED", "Loader 失敗：Landing 區找不到 2010-12-01 的批次檔")


# 載入 raw 的時間：兩種跑法載入的時刻本來就不同，比對時排除（其他每一欄都要相同）
LOAD_TIME_COLUMNS = ["loaded_at", "created_at"]


def snapshot_marts_without_load_times(conn) -> dict[str, list[tuple]]:
    tables = conn.execute(
        "SELECT table_name, string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position)"
        " FROM information_schema.columns"
        " WHERE table_schema = 'marts' AND NOT (column_name = ANY(%s))"
        " GROUP BY table_name ORDER BY table_name",
        (LOAD_TIME_COLUMNS,),
    ).fetchall()
    return {
        table: sorted(conn.execute(f"SELECT {columns} FROM marts.{table}").fetchall(), key=repr)
        for table, columns in tables
    }


def test_replaying_day_by_day_equals_one_pipeline_run(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536366", quantity="3", price="0.85", customer_id=""),
            sales_row(invoice="536367", stock_code="POST", quantity="1", price="18.00"),
        ],
    )
    # 12/02 沒有批次檔（沒有交易的日子）；12/03 的取消要對到 12/01 的銷售（跨檔案）
    write_batch(
        date(2010, 12, 3),
        [
            sales_row(invoice="536600", stock_code="22423", invoice_date="2010-12-03 10:00:00"),
            sales_row(
                invoice="C536601",
                stock_code="85123A",
                quantity="-2",
                price="2.55",
                invoice_date="2010-12-03 11:00:00",
            ),
        ],
    )

    for day in (DEC_01, DEC_02, date(2010, 12, 3)):
        run_day_like_the_dag(landing, day)
    replayed = snapshot_marts_without_load_times(warehouse)

    reset_database(warehouse)
    pipeline.run(landing)

    assert snapshot_marts_without_load_times(warehouse) == replayed
    assert all(replayed.values()), {table: len(rows) for table, rows in replayed.items()}
