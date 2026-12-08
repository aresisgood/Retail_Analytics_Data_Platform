"""端到端：fixture 批次檔 → 一次 Pipeline Run → 商品與取消分析 marts（Ticket 12）。

- mart_product_abc：商品依 Gross Revenue 排序、累積占比、ABC 分級（門檻為 dbt 變數）
- mart_cancellation_analysis：每筆取消明細依「原訂單日期」重述，只用於分析（ADR 0004）

金額與占比一律用 Decimal 比對（numeric 欄位）。Decimal 以「數值」比較，
所以 Decimal("0.80000000") == Decimal("0.80")。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from conftest import sales_row

from retail_platform.pipeline import run

DEC_01 = date(2010, 12, 1)


def product_abc(conn) -> list[tuple]:
    return conn.execute(
        "SELECT stock_code, gross_revenue, cumulative_revenue_share, abc_class"
        " FROM marts.mart_product_abc ORDER BY revenue_rank"
    ).fetchall()


def test_products_are_ranked_by_gross_revenue_and_classified_abc(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            # 85123A：兩列合計 8 × 10.00 = 80.00
            sales_row(invoice="536365", stock_code="85123A", quantity="5", price="10.00"),
            sales_row(invoice="536366", stock_code="85123A", quantity="3", price="10.00"),
            # 22423：3 × 5.00 = 15.00
            sales_row(invoice="536365", stock_code="22423", quantity="3", price="5.00"),
            # 71053：1 × 5.00 = 5.00
            sales_row(invoice="536367", stock_code="71053", quantity="1", price="5.00"),
            # 取消不影響 ABC：ABC 只看 Gross Revenue
            sales_row(invoice="C536368", stock_code="71053", quantity="-1", price="5.00"),
        ],
    )

    run(landing)

    # 總額 100.00：累積占比剛好落在預設門檻 0.80、0.95 上 → 門檻含等號，分別是 A、B
    assert product_abc(warehouse) == [
        ("85123A", Decimal("80.00"), Decimal("0.80"), "A"),
        ("22423", Decimal("15.00"), Decimal("0.95"), "B"),
        ("71053", Decimal("5.00"), Decimal("1"), "C"),
    ]
