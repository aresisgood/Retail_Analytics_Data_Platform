"""端到端：fixture 批次檔 → 一次 Pipeline Run → 商品與取消分析 marts（Ticket 12）。

- mart_product_abc：商品依 Gross Revenue 排序、累積占比、ABC 分級（門檻為 dbt 變數）
- mart_cancellation_analysis：每筆取消明細依「原訂單日期」重述，只用於分析（ADR 0004）

金額與占比一律用 Decimal 比對（numeric 欄位）。Decimal 以「數值」比較，
所以 Decimal("0.80000000") == Decimal("0.80")。
"""

from __future__ import annotations

from decimal import Decimal

from conftest import sales_row
from helpers import DEC_01, DEC_03

from retail_platform.pipeline import run


def product_abc(conn) -> list[tuple]:
    return conn.execute(
        "SELECT stock_code, gross_revenue, cumulative_gross_revenue_share, abc_class"
        " FROM marts.mart_product_abc ORDER BY gross_revenue_rank"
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


def cancellation_analysis(conn) -> list[tuple]:
    return conn.execute(
        "SELECT invoice_no, stock_code, country, cancel_date, match_status,"
        " original_invoice_no, original_order_date, days_to_cancel, days_to_cancel_bucket,"
        " cancelled_amount"
        " FROM marts.mart_cancellation_analysis ORDER BY invoice_no"
    ).fetchall()


def test_cancellations_are_restated_to_the_original_order_date(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="22423", quantity="6", price="12.75"),
            sales_row(
                invoice="536370",
                stock_code="85123A",
                quantity="12",
                price="2.55",
                invoice_date="2010-12-01 10:00:00",
                customer_id="13047",
                country="France",
            ),
            # 同日取消：下單 15 分鐘後整筆取消
            sales_row(
                invoice="C536371",
                stock_code="85123A",
                quantity="-12",
                price="2.55",
                invoice_date="2010-12-01 10:15:00",
                customer_id="13047",
                country="France",
            ),
        ],
    )
    write_batch(
        DEC_03,
        [
            # 晚到取消：重述回 12/1 的原訂單 536365
            sales_row(
                invoice="C536900",
                stock_code="22423",
                quantity="-2",
                price="12.75",
                invoice_date="2010-12-03 09:00:00",
            ),
            # 找不到原訂單：沒有原訂單日，也沒有 days_to_cancel
            sales_row(
                invoice="C536901",
                stock_code="71053",
                quantity="-1",
                price="3.39",
                invoice_date="2010-12-03 09:10:00",
                customer_id="12583",
                country="Germany",
            ),
            # 訪客取消：沒有客戶可比對，但國家取自明細本身，仍可做國家別分析
            sales_row(
                invoice="C536902",
                stock_code="22423",
                quantity="-1",
                price="12.75",
                invoice_date="2010-12-03 09:20:00",
                customer_id="",
                country="EIRE",
            ),
        ],
    )

    run(landing)

    dec_03 = DEC_03
    assert cancellation_analysis(warehouse) == [
        (
            "C536371",
            "85123A",
            "France",
            DEC_01,
            "MATCHED",
            "536370",
            DEC_01,
            0,
            "0 天（同日）",
            Decimal("30.60"),
        ),
        (
            "C536900",
            "22423",
            "United Kingdom",
            dec_03,
            "MATCHED",
            "536365",
            DEC_01,
            2,
            "2–7 天",
            Decimal("25.50"),
        ),
        (
            "C536901",
            "71053",
            "Germany",
            dec_03,
            "UNMATCHED",
            None,
            None,
            None,
            "無法對應（UNMATCHED）",
            Decimal("3.39"),
        ),
        (
            "C536902",
            "22423",
            "EIRE",
            dec_03,
            "UNMATCHED",
            None,
            None,
            None,
            "無法對應（UNMATCHED）",
            Decimal("12.75"),
        ),
    ]


def test_cancellation_rate_by_product_and_country(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            # 85123A：賣 10 × 2.00 = 20.00，取消 5 × 2.00 = 10.00
            sales_row(invoice="536365", stock_code="85123A", quantity="10", price="2.00"),
            sales_row(
                invoice="C536366",
                stock_code="85123A",
                quantity="-5",
                price="2.00",
                invoice_date="2010-12-01 09:00:00",
            ),
            # 22423：賣 4 × 5.00 = 20.00，沒有取消
            sales_row(invoice="536367", stock_code="22423", quantity="4", price="5.00"),
            # 71053：只有取消 1 × 3.00（原訂單早於資料起始日），沒有銷售，談不上取消率
            sales_row(invoice="C536368", stock_code="71053", quantity="-1", price="3.00"),
        ],
    )

    run(landing)

    # 取消率 = Cancelled Revenue ÷ Gross Revenue（四捨五入到 4 位），Power BI 只排序、不自己除
    assert warehouse.execute(
        "SELECT stock_code, gross_revenue, cancelled_revenue, cancellation_rate"
        " FROM marts.mart_product_abc ORDER BY cancellation_rate DESC, stock_code"
    ).fetchall() == [
        ("85123A", Decimal("20.00"), Decimal("10.00"), Decimal("0.5000")),
        ("22423", Decimal("20.00"), Decimal("0"), Decimal("0.0000")),
    ]
    # 淨額給 Top 商品排名用：85123A 淨額 20.00 − 10.00 = 10.00、淨數量 10 − 5 = 5
    assert warehouse.execute(
        "SELECT stock_code, net_revenue, cancelled_units, net_units_sold"
        " FROM marts.mart_product_abc ORDER BY stock_code"
    ).fetchall() == [("22423", Decimal("20.00"), 0, 4), ("85123A", Decimal("10.00"), 5, 5)]
    # 國家：(10.00 + 3.00) ÷ 40.00 = 0.325
    assert warehouse.execute(
        "SELECT country, cancelled_revenue, cancellation_rate FROM marts.mart_country"
    ).fetchall() == [("United Kingdom", Decimal("13.00"), Decimal("0.3250"))]
