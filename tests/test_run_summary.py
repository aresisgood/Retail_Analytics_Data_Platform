"""端到端 Pipeline seam：一次 Pipeline Run → audit.pipeline_run_summary 新增一列 Run Summary。

Run Summary 是 README 數字的唯一來源（CONTEXT.md），所以這裡的期望值一律手算，
不從程式的算法推回來。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from conftest import sales_row

from retail_platform import pipeline, report
from retail_platform.pipeline import PipelineError, run

DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)

SUMMARY_COLUMNS = (
    "status",
    "files_loaded",
    "files_failed",
    "files_skipped",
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
    "guest_revenue_share",
)


def run_summaries(conn) -> list[dict]:
    rows = conn.execute(
        f"SELECT {', '.join(SUMMARY_COLUMNS)} FROM audit.pipeline_run_summary ORDER BY run_id"
    ).fetchall()
    return [dict(zip(SUMMARY_COLUMNS, row, strict=True)) for row in rows]


def write_one_of_each_destination(write_batch) -> None:
    """每一種去向至少一列的 fixture：12 列原始列。"""
    write_batch(
        DEC_01,
        [
            # 1 銷售 15.30／2 訪客銷售 2.55／3 與第 1 列完全相同／4 運費
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536366", quantity="3", price="0.85", customer_id=""),
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536367", stock_code="POST", quantity="1", price="18.00"),
            # 5 取消，對得到第 1 列（同客戶、同商品、時間較晚、數量夠）
            sales_row(
                invoice="C536379",
                stock_code="85123A",
                quantity="-2",
                price="2.55",
                invoice_date="2010-12-01 09:00:00",
            ),
            # 6 C 發票數量為正／7 數量為 0／8 單價為負
            sales_row(invoice="C536380", stock_code="22423", quantity="3", price="12.75"),
            sales_row(invoice="536381", stock_code="22424", quantity="0", price="0"),
            sales_row(invoice="536382", stock_code="22425", quantity="1", price="-11.06"),
            # 9 缺發票號／10 缺商品代碼／11 日期無法解析
            sales_row(invoice=""),
            sales_row(invoice="536383", stock_code=""),
            sales_row(invoice="536384", invoice_date="2010-13-45 08:26:00"),
        ],
    )
    write_batch(
        DEC_02,
        [
            # 12 銷售 25.50／13 訪客取消（沒有 Customer ID，一定 UNMATCHED）
            sales_row(invoice="536600", stock_code="22423", quantity="2", price="12.75"),
            sales_row(
                invoice="C536601",
                stock_code="22423",
                quantity="-1",
                price="12.75",
                customer_id="",
                invoice_date="2010-12-02 10:00:00",
            ),
        ],
    )


def test_a_pipeline_run_appends_one_run_summary(warehouse, write_batch, landing):
    write_one_of_each_destination(write_batch)

    run(landing)

    assert run_summaries(warehouse) == [
        {
            "status": "SUCCESS",
            "files_loaded": 2,
            "files_failed": 0,
            "files_skipped": 0,
            "input_rows": 13,
            "accepted_sales_lines": 3,
            "cancellation_lines": 2,
            "rejected_rows": 8,
            "rejected_missing_invoice": 1,
            "rejected_missing_stock_code": 1,
            "rejected_invalid_date": 1,
            "rejected_duplicate_record": 1,
            "rejected_non_merchandise": 1,
            "rejected_invalid_quantity": 2,
            "rejected_invalid_price": 1,
            # 訪客銷售 1 列 + 訪客取消 1 列（標記，不是另一個去向）
            "missing_customer_rows": 2,
            # 2 列取消中 1 列 MATCHED
            "cancellation_matched_ratio": Decimal("0.5"),
            # 訪客營收 2.55 ÷ Gross Revenue (15.30 + 2.55 + 25.50 = 43.35) = 0.058823...
            "guest_revenue_share": Decimal("0.058824"),
        }
    ]


def test_input_rows_equal_the_sum_of_every_destination(warehouse, write_batch, landing):
    write_one_of_each_destination(write_batch)

    run(landing)

    (summary,) = run_summaries(warehouse)
    # 每一列原始列剛好一個去向：銷售、取消、或拒絕（各原因碼）
    assert summary["input_rows"] == (
        summary["accepted_sales_lines"] + summary["cancellation_lines"] + summary["rejected_rows"]
    )
    assert summary["rejected_rows"] == sum(
        value
        for key, value in summary.items()
        if key.startswith("rejected_") and key != "rejected_rows"
    )


def test_every_run_appends_a_new_row_and_keeps_the_old_ones(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="536365")])
    run(landing)
    (first,) = run_summaries(warehouse)

    # 第二次：12/01 沒變（跳過）、12/02 是新檔、12/03 表頭錯誤（整檔不載入）
    write_batch(DEC_02, [sales_row(invoice="536600", invoice_date="2010-12-02 09:00:00")])
    write_batch(date(2010, 12, 3), [sales_row()], header=["Invoice", "StockCode"])
    run(landing)

    old, new = run_summaries(warehouse)
    assert old == first  # append-only：舊的一列不會被改寫
    assert (new["files_loaded"], new["files_failed"], new["files_skipped"]) == (1, 1, 1)
    # 列數是「跑完後整個倉儲」的狀態，不是這次新增的列數
    assert (new["input_rows"], new["accepted_sales_lines"]) == (2, 2)


def test_a_failed_run_is_recorded_without_statistics(
    warehouse, write_batch, landing, tmp_path, monkeypatch
):
    write_batch(DEC_01, [sales_row()])
    # 模擬 dbt build 失敗：dbt 專案目錄是空的
    monkeypatch.setattr(pipeline, "DBT_DIR", tmp_path / "broken_dbt_project")

    with pytest.raises(PipelineError):
        run(landing)

    (summary,) = run_summaries(warehouse)
    assert (summary["status"], summary["files_loaded"]) == ("FAILED", 1)
    # marts 可能是上一次的舊資料，失敗的那次不能拿它當統計
    assert summary["input_rows"] is None
    (message,) = warehouse.execute("SELECT message FROM audit.pipeline_run_summary").fetchone()
    assert message.startswith("dbt build 失敗")


def test_report_exports_the_latest_run_summary_and_kpis_as_markdown(
    warehouse, write_batch, landing, tmp_path
):
    write_one_of_each_destination(write_batch)
    run(landing)
    output = tmp_path / "run-summary.md"

    report.main(["--output", str(output)])

    lines = output.read_text(encoding="utf-8").splitlines()
    # 手算見 test_a_pipeline_run_appends_one_run_summary；占比的分母是 Input Rows 13
    for expected in [
        "| Input Rows | 13 | 100.00% |",
        "| Accepted Sales Lines | 3 | 23.08% |",
        "| Cancellation Lines | 2 | 15.38% |",
        "| Rejected Rows | 8 | 61.54% |",
        "| Rejected：INVALID_QUANTITY | 2 | 15.38% |",
        "| Duplicate Rows（Rejected：DUPLICATE_RECORD） | 1 | 7.69% |",
        "| Missing Customer Rows（標記，不是去向） | 2 | 15.38% |",
        # 列數 1 ÷ 2；金額 5.10 ÷ (5.10 + 12.75)
        "| Cancellation MATCHED 比例（列數） | 50.00% |",
        "| Cancellation MATCHED 比例（金額） | 28.57% |",
        "| 訪客交易營收占比 | 5.88% |",
        # 15.30 + 2.55 + 25.50；取消 5.10 + 12.75；訂單 536365、536366、536600
        "| Gross Revenue | 43.35 |",
        "| Cancelled Revenue | 17.85 |",
        "| Net Revenue | 25.50 |",
        "| Orders | 3 |",
        "| AOV | 14.45 |",
        "| Units Sold | 11 |",
        "| Unique Customers（已識別客戶） | 1 |",
    ]:
        assert expected in lines
    assert any("2010-12-01 ～ 2010-12-02" in line for line in lines)


def test_report_says_so_when_the_latest_run_failed(
    warehouse, write_batch, landing, tmp_path, monkeypatch
):
    write_one_of_each_destination(write_batch)
    run(landing)
    # 第二次 dbt build 失敗：marts 可能停在失敗前、甚至一半新一半舊的狀態
    monkeypatch.setattr(pipeline, "DBT_DIR", tmp_path / "broken_dbt_project")
    with pytest.raises(PipelineError):
        run(landing)
    output = tmp_path / "run-summary.md"

    report.main(["--output", str(output)])

    text = output.read_text(encoding="utf-8")
    # 不能默默把「上一次成功的統計」和「可能過期的 marts」當成最新結果：開頭就要寫清楚
    warning = next(line for line in text.splitlines() if line.startswith(">"))
    assert "最新一次 Pipeline Run #2 失敗" in warning
    assert "dbt build 失敗" in warning
    assert "最新一次成功的 Pipeline Run：#1" in text
