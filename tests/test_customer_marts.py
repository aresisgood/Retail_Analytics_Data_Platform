"""客戶 marts（Ticket 11）的端到端測試：fixture 批次檔 → Pipeline Run → 對客戶 marts 下斷言。

個別規則（五分位、並列、Net ≤ 0、分群對應、參考日變數）由 dbt unit tests 驗證
（dbt/models/marts/_marts_customer.yml）；這裡確認整條 Pipeline 接起來後，
客戶 marts 只看已識別客戶、金額用 Net Revenue、分群來自真正的 seed。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from conftest import sales_row
from helpers import DEC_01, DEC_02, DEC_03

from retail_platform.pipeline import run

JAN_15 = date(2011, 1, 15)


def test_guest_transactions_never_reach_customer_marts(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", customer_id="17850"),
            sales_row(invoice="536366", customer_id="", invoice_date="2010-12-01 09:00:00"),
        ],
    )
    write_batch(
        JAN_15,
        [
            # 17850 一月回來；13047 一月首購；訪客一月也有交易
            sales_row(invoice="541000", customer_id="17850", invoice_date="2011-01-15 10:00:00"),
            sales_row(invoice="541001", customer_id="", invoice_date="2011-01-15 11:00:00"),
            sales_row(invoice="541002", customer_id="13047", invoice_date="2011-01-15 12:00:00"),
        ],
    )

    run(landing)

    assert warehouse.execute(
        "SELECT customer_id FROM marts.mart_customer_rfm ORDER BY customer_id"
    ).fetchall() == [("13047",), ("17850",)]

    # 訪客不會被算成任何 cohort 的人：12 月 cohort 只有 17850 一人，1 月 cohort 只有 13047
    assert warehouse.execute(
        "SELECT cohort_month, months_since_first, cohort_size, customers, retention_rate,"
        " is_complete_month"
        " FROM marts.mart_cohort_retention ORDER BY cohort_month, months_since_first"
    ).fetchall() == [
        (date(2010, 12, 1), 0, 1, 1, Decimal("1.0000"), True),
        (date(2010, 12, 1), 1, 1, 1, Decimal("1.0000"), False),  # 資料只到 1/15
        (date(2011, 1, 1), 0, 1, 1, Decimal("1.0000"), False),
    ]

    assert warehouse.execute(
        "SELECT cohort_month, new_customers, repeat_customers, repeat_purchase_rate"
        " FROM marts.mart_repeat_purchase ORDER BY cohort_month"
    ).fetchall() == [
        (date(2010, 12, 1), 1, 1, Decimal("1.0000")),
        (date(2011, 1, 1), 1, 0, Decimal("0.0000")),
    ]


def test_rfm_uses_net_revenue_and_segments_from_the_seed(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="22423", quantity="6", price="12.75"),
            sales_row(
                invoice="536370",
                stock_code="85123A",
                quantity="2",
                price="2.55",
                customer_id="13047",
                invoice_date="2010-12-01 10:00:00",
            ),
        ],
    )
    write_batch(
        DEC_02,
        [
            # 17850 隔天取消 2 個：Monetary 要扣掉
            sales_row(
                invoice="C536600",
                stock_code="22423",
                quantity="-2",
                price="12.75",
                invoice_date="2010-12-02 10:00:00",
            ),
            sales_row(
                invoice="536601",
                stock_code="85123A",
                quantity="1",
                price="2.55",
                customer_id="13047",
                invoice_date="2010-12-02 11:00:00",
            ),
        ],
    )

    run(landing)

    # 參考日 = 資料最後一天（12/02）的隔天。
    # 17850：Net = 6 × 12.75 − 2 × 12.75 = 51.00；最後購買 12/01 → 2 天；1 張訂單
    # 13047：Net = 2 × 2.55 + 1 × 2.55 = 7.65；最後購買 12/02 → 1 天；2 張訂單
    # 兩人各項都分高低 → 1 分或 5 分；seed：R1 F1 → Lost；R5 F5 M1 → Loyal（M 不到 VIP）
    assert warehouse.execute(
        "SELECT customer_id, reference_date, recency_days, frequency, net_revenue,"
        " r_score, f_score, m_score, segment"
        " FROM marts.mart_customer_rfm ORDER BY customer_id"
    ).fetchall() == [
        ("13047", DEC_03, 1, 2, Decimal("7.65"), 5, 5, 1, "Loyal"),
        ("17850", DEC_03, 2, 1, Decimal("51.00"), 1, 1, 5, "Lost"),
    ]
    # 營收集中度：名次依 Net 由高到低；2 人分 10 組，名次 r 在第 floor((r − 1) × 10 ÷ 2) + 1 組
    assert warehouse.execute(
        "SELECT customer_id, net_revenue_rank, net_revenue_decile"
        " FROM marts.mart_customer_rfm ORDER BY net_revenue_rank"
    ).fetchall() == [("17850", 1, 1), ("13047", 2, 6)]
