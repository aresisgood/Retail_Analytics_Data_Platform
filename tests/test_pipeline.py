"""端到端 Pipeline seam：fixture 批次檔 → 一次 Pipeline Run（Loader + dbt build）→ 對 marts 下斷言。

金額一律用 Decimal 比對：金額欄位必須是 numeric，不能是浮點數（浮點數加總會有誤差）。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from conftest import sales_row

from retail_platform.pipeline import run

DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)


def fact_sales(conn) -> list[tuple]:
    return conn.execute(
        "SELECT invoice_no, stock_code, quantity, unit_price, sales_amount"
        " FROM marts.fact_sales ORDER BY invoice_no, stock_code"
    ).fetchall()


def gross_revenue(conn) -> Decimal:
    (total,) = conn.execute("SELECT sum(sales_amount) FROM marts.fact_sales").fetchone()
    return total


def test_valid_sales_lines_reach_fact_sales(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536365", stock_code="71053", quantity="6", price="3.39"),
        ],
    )
    write_batch(
        DEC_02, [sales_row(invoice="536600", stock_code="22423", quantity="2", price="12.75")]
    )

    run(landing)

    assert fact_sales(warehouse) == [
        ("536365", "71053", 6, Decimal("3.39"), Decimal("20.34")),
        ("536365", "85123A", 6, Decimal("2.55"), Decimal("15.30")),
        ("536600", "22423", 2, Decimal("12.75"), Decimal("25.50")),
    ]
    # 手算：6 × 2.55 + 6 × 3.39 + 2 × 12.75 = 15.30 + 20.34 + 25.50
    assert gross_revenue(warehouse) == Decimal("61.14")


def test_only_non_cancelled_lines_with_positive_quantity_and_price_are_sales(
    warehouse, write_batch, landing
):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),  # 收
            sales_row(invoice="C536379", stock_code="D", quantity="-1", price="27.50"),  # 取消
            sales_row(invoice="C536390", stock_code="22941", quantity="2", price="8.50"),  # C 開頭
            sales_row(invoice="536380", stock_code="22423", quantity="-5", price="12.75"),  # 負數量
            sales_row(invoice="536381", stock_code="22424", quantity="0", price="12.75"),  # 零數量
            sales_row(invoice="536382", stock_code="22425", quantity="3", price="0"),  # 零單價
            sales_row(invoice="536383", stock_code="22426", quantity="1", price="-11.06"),  # 負單價
        ],
    )

    run(landing)

    assert [(invoice, stock) for invoice, stock, *_ in fact_sales(warehouse)] == [
        ("536365", "85123A")
    ]
    assert gross_revenue(warehouse) == Decimal("15.30")


def test_unparseable_values_do_not_stop_the_pipeline(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice=" 536365 ", stock_code=" 85123A ", quantity="6", price="2.55"),
            sales_row(invoice="536366", stock_code="22423", quantity="abc", price="2.55"),
            sales_row(invoice="536367", stock_code="22424", quantity="2", price="2,55"),
            # Postgres 轉型接受 NaN；若漏進來，Gross Revenue 會整個變成 NaN
            sales_row(invoice="536368", stock_code="22425", quantity="2", price="NaN"),
        ],
    )

    run(landing)  # 一個壞值不能讓整個 dbt build 失敗

    # 前後空白已去除；無法轉型的列（數量、單價為 NULL）不算銷售
    assert [(invoice, stock) for invoice, stock, *_ in fact_sales(warehouse)] == [
        ("536365", "85123A")
    ]
    assert gross_revenue(warehouse) == Decimal("15.30")
