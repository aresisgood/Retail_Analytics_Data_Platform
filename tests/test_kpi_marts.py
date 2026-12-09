"""端到端 Pipeline seam：KPI、國家、時段 marts（Ticket 10）。

fixture 批次檔 → 一次 Pipeline Run → 對 mart_kpi_monthly、mart_country、mart_time_patterns 下斷言。
期望值一律手算（註解寫出算式），不從 fact 再算一次，否則測試會跟著程式一起錯。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from conftest import sales_row

from retail_platform.pipeline import run


def write_two_complete_months_and_a_partial_one(write_batch) -> None:
    """2010-12、2011-01 兩個完整月份，加上只到 2011-02-01 的不完整月份。

    資料涵蓋 2010-12-01 ~ 2011-02-01，所以 12 月、1 月完整，2 月只有 1 天（不完整）。
    """
    write_batch(
        date(2010, 12, 1),
        [
            # 已識別客戶 17850：6 × 2.55 + 2 × 12.75 = 15.30 + 25.50 = 40.80
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536365", stock_code="22423", quantity="2", price="12.75"),
            # 訪客：3 × 0.85 = 2.55
            sales_row(
                invoice="536366", stock_code="84879", quantity="3", price="0.85", customer_id=""
            ),
        ],
    )
    write_batch(
        date(2011, 1, 10),
        [
            # 17850：10 × 2.55 = 25.50；13047：4 × 12.75 = 51.00
            sales_row(
                invoice="540000",
                stock_code="85123A",
                quantity="10",
                invoice_date="2011-01-10 09:00:00",
            ),
            sales_row(
                invoice="540001",
                stock_code="22423",
                quantity="4",
                price="12.75",
                invoice_date="2011-01-10 10:00:00",
                customer_id="13047",
            ),
            # 晚到取消：取消的是 12 月的訂單，但依取消發生日歸屬 1 月（ADR 0004）：2 × 12.75 = 25.50
            sales_row(
                invoice="C540002",
                stock_code="22423",
                quantity="-2",
                price="12.75",
                invoice_date="2011-01-10 11:00:00",
            ),
        ],
    )
    write_batch(
        date(2011, 2, 1),
        [sales_row(invoice="541000", quantity="1", invoice_date="2011-02-01 09:00:00")],
    )


def test_monthly_kpis_follow_the_kpi_definitions(warehouse, write_batch, landing):
    write_two_complete_months_and_a_partial_one(write_batch)

    run(landing)

    rows = warehouse.execute(
        "SELECT month_start, is_complete_month, gross_revenue, cancelled_revenue, net_revenue,"
        " orders, aov, units_sold, identified_customers, guest_gross_revenue, mom_growth"
        " FROM marts.mart_kpi_monthly ORDER BY month_start"
    ).fetchall()

    assert rows == [
        # 12 月：Gross 40.80 + 2.55 = 43.35；2 張訂單，AOV 43.35 ÷ 2 = 21.675 → 21.68；
        # 件數 6 + 2 + 3 = 11；已識別客戶只有 17850（訪客不算）；沒有上個月，MoM 為 NULL
        (
            date(2010, 12, 1),
            True,
            Decimal("43.35"),
            Decimal("0"),
            Decimal("43.35"),
            2,
            Decimal("21.68"),
            11,
            1,
            Decimal("2.55"),
            None,
        ),
        # 1 月：Gross 25.50 + 51.00 = 76.50；Cancelled 25.50；Net 51.00；AOV 76.50 ÷ 2 = 38.25；
        # 件數 10 + 4 = 14；客戶 17850、13047；MoM (51.00 − 43.35) ÷ 43.35 = 0.17647… → 0.1765
        (
            date(2011, 1, 1),
            True,
            Decimal("76.50"),
            Decimal("25.50"),
            Decimal("51.00"),
            2,
            Decimal("38.25"),
            14,
            2,
            Decimal("0"),
            Decimal("0.1765"),
        ),
        # 2 月只有 1 天：照樣列出數字，但標示不完整、不計算 MoM（否則看起來像業績崩盤）
        (
            date(2011, 2, 1),
            False,
            Decimal("2.55"),
            Decimal("0"),
            Decimal("2.55"),
            1,
            Decimal("2.55"),
            1,
            1,
            Decimal("0"),
            None,
        ),
    ]
    # 趨勢圖的圖例：不完整的 2 月要用不同顏色標示
    assert warehouse.execute(
        "SELECT month_status FROM marts.mart_kpi_monthly ORDER BY month_start"
    ).fetchall() == [("Complete month",), ("Complete month",), ("Incomplete month",)]


def test_whole_period_kpis_count_each_customer_once(warehouse, write_batch, landing):
    write_two_complete_months_and_a_partial_one(write_batch)

    run(landing)

    assert warehouse.execute(
        "SELECT first_date, last_date, gross_revenue, cancelled_revenue, net_revenue, orders, aov,"
        " units_sold, identified_customers, guest_gross_revenue, guest_gross_revenue_share"
        " FROM marts.mart_kpi_overall"
    ).fetchall() == [
        (
            date(2010, 12, 1),
            date(2011, 2, 1),
            # 43.35 + 76.50 + 2.55；取消 25.50；Net 122.40 − 25.50
            Decimal("122.40"),
            Decimal("25.50"),
            Decimal("96.90"),
            # 536365、536366、540000、540001、541000；AOV 122.40 ÷ 5
            5,
            Decimal("24.48"),
            # 11 + 14 + 1
            26,
            # 17850 與 13047：各月相加是 1 + 2 + 1 = 4，全期間同一位客戶只算一次
            2,
            Decimal("2.55"),
            # 訪客占比 2.55 ÷ 122.40 = 0.02083… → 0.0208
            Decimal("0.0208"),
        )
    ]


def test_country_mart_uses_the_country_on_each_transaction(warehouse, write_batch, landing):
    write_batch(
        date(2010, 12, 1),
        [
            # 英國：已識別 6 × 2.55 = 15.30，訪客 3 × 0.85 = 2.55
            sales_row(invoice="536365", quantity="6", price="2.55"),
            sales_row(invoice="536366", quantity="3", price="0.85", customer_id=""),
            # 法國客戶 12583 兩張訂單：10 × 3.00 = 30.00、2 × 5.00 = 10.00；再取消 1 × 5.00
            sales_row(
                invoice="536370",
                stock_code="22728",
                quantity="10",
                price="3.00",
                customer_id="12583",
                country="France",
            ),
            sales_row(
                invoice="536371",
                stock_code="22727",
                quantity="2",
                price="5.00",
                customer_id="12583",
                country="France",
                invoice_date="2010-12-01 09:00:00",
            ),
            sales_row(
                invoice="C536372",
                stock_code="22727",
                quantity="-1",
                price="5.00",
                customer_id="12583",
                country="France",
                invoice_date="2010-12-01 10:00:00",
            ),
            # 德國只有取消（原訂單在資料起始日之前）：2 × 4.00 = 8.00
            sales_row(
                invoice="C536373",
                stock_code="22326",
                quantity="-2",
                price="4.00",
                customer_id="12662",
                country="Germany",
            ),
        ],
    )

    run(landing)

    assert warehouse.execute(
        "SELECT country, gross_revenue, cancelled_revenue, net_revenue, orders, aov, units_sold,"
        " identified_customers, guest_gross_revenue, gross_revenue_share, gross_revenue_rank"
        " FROM marts.mart_country ORDER BY gross_revenue_rank"
    ).fetchall() == [
        # 全體 Gross = 17.85 + 40.00 = 57.85
        # 法國：Net 40.00 − 5.00；AOV 40.00 ÷ 2；占比 40.00 ÷ 57.85 = 0.69144… → 0.6914
        (
            "France",
            Decimal("40.00"),
            Decimal("5.00"),
            Decimal("35.00"),
            2,
            Decimal("20.00"),
            12,
            1,
            Decimal("0"),
            Decimal("0.6914"),
            1,
        ),
        # 英國：訪客營收算在國家營收裡，但訪客不算客戶；AOV 17.85 ÷ 2 = 8.925 → 8.93；
        # 占比 17.85 ÷ 57.85 = 0.30855… → 0.3086
        (
            "United Kingdom",
            Decimal("17.85"),
            Decimal("0"),
            Decimal("17.85"),
            2,
            Decimal("8.93"),
            9,
            1,
            Decimal("2.55"),
            Decimal("0.3086"),
            2,
        ),
        # 德國只有取消：仍列出（Net 為負），沒有訂單所以 AOV 為 NULL
        (
            "Germany",
            Decimal("0"),
            Decimal("8.00"),
            Decimal("-8.00"),
            0,
            None,
            0,
            0,
            Decimal("0"),
            Decimal("0.0000"),
            3,
        ),
    ]


def write_a_week_with_a_closed_saturday(write_batch) -> None:
    """2010-12-01（週三）~ 2010-12-07（週二）每天都有批次檔，只有週六 12-04 沒有任何交易。

    全週 Gross = 15.30 + 25.50 + 2.55 + 5.10 + 10.20 + 12.75 + 2.55 = 73.95
    """

    def day(d: int, rows: list[list[str]]) -> None:
        write_batch(date(2010, 12, d), rows)

    day(
        1,
        [
            # 週三：08 時 6 × 2.55 = 15.30；13 時 2 × 12.75 = 25.50
            sales_row(invoice="536365", quantity="6", price="2.55"),
            sales_row(
                invoice="536366",
                stock_code="22423",
                quantity="2",
                price="12.75",
                invoice_date="2010-12-01 13:00:00",
            ),
        ],
    )
    day(2, [sales_row(invoice="536400", quantity="1", invoice_date="2010-12-02 08:10:00")])
    day(3, [sales_row(invoice="536500", quantity="2", invoice_date="2010-12-03 15:00:00")])
    # 12-04 是星期六：來源照樣送了檔案，但只有一列被拒絕的運費（不營業，沒有銷售）
    day(
        4,
        [
            sales_row(
                invoice="536550",
                stock_code="POST",
                quantity="1",
                price="18.00",
                invoice_date="2010-12-04 09:00:00",
            )
        ],
    )
    day(5, [sales_row(invoice="536600", quantity="4", invoice_date="2010-12-05 10:00:00")])
    day(
        6,
        [
            sales_row(
                invoice="536700",
                stock_code="22423",
                quantity="1",
                price="12.75",
                invoice_date="2010-12-06 13:30:00",
            )
        ],
    )
    day(7, [sales_row(invoice="536800", quantity="1", invoice_date="2010-12-07 09:00:00")])


def time_pattern(conn, pattern_type: str) -> list[tuple]:
    return conn.execute(
        "SELECT period_value, period_label, calendar_days, trading_days, trading_day_ratio,"
        " gross_revenue, avg_gross_revenue_per_trading_day"
        " FROM marts.mart_time_patterns WHERE pattern_type = %s ORDER BY period_value",
        (pattern_type,),
    ).fetchall()


def test_saturday_shows_up_as_closed_not_as_weak(warehouse, write_batch, landing):
    write_a_week_with_a_closed_saturday(write_batch)

    run(landing)

    one, zero = Decimal("1.0000"), Decimal("0.0000")
    assert time_pattern(warehouse, "DAY_OF_WEEK") == [
        (1, "Monday", 1, 1, one, Decimal("12.75"), Decimal("12.75")),
        (2, "Tuesday", 1, 1, one, Decimal("2.55"), Decimal("2.55")),
        (3, "Wednesday", 1, 1, one, Decimal("40.80"), Decimal("40.80")),
        (4, "Thursday", 1, 1, one, Decimal("2.55"), Decimal("2.55")),
        (5, "Friday", 1, 1, one, Decimal("5.10"), Decimal("5.10")),
        # 星期六有一列、有 1 個日曆日，但營業天數是 0：報表看得出是「沒開」，
        # 平均每營業日營收是 NULL，而不是 0 元（0 元會被讀成「星期六業績最差」）
        (6, "Saturday", 1, 0, zero, Decimal("0"), None),
        (7, "Sunday", 1, 1, one, Decimal("10.20"), Decimal("10.20")),
    ]


def test_hours_and_seasons_list_every_value_even_without_sales(warehouse, write_batch, landing):
    write_a_week_with_a_closed_saturday(write_batch)

    run(landing)

    hours = time_pattern(warehouse, "HOUR")
    assert [value for value, *_ in hours] == list(range(24))
    by_hour = {value: row for value, *row in hours}
    # 凌晨 3 點：7 個日曆日都有這個小時，但沒有一天有交易
    assert by_hour[3] == ["03:00", 7, 0, Decimal("0.0000"), Decimal("0"), None]
    # 13 點：12-01 的 25.50 與 12-06 的 12.75，兩個營業日，平均 38.25 ÷ 2 = 19.125 → 19.13
    assert by_hour[13] == ["13:00", 7, 2, Decimal("0.2857"), Decimal("38.25"), Decimal("19.13")]

    months = time_pattern(warehouse, "MONTH_OF_YEAR")
    assert [value for value, *_ in months] == list(range(1, 13))
    # 12 月：7 個日曆日、6 個營業日（週六沒開）；平均 73.95 ÷ 6 = 12.325 → 12.33
    assert months[11] == (
        12,
        "December",
        7,
        6,
        Decimal("0.8571"),
        Decimal("73.95"),
        Decimal("12.33"),
    )
    # 資料範圍外的月份也有一列，但日曆日為 0：比例與平均都無法計算
    assert months[0] == (1, "January", 0, 0, None, Decimal("0"), None)

    weeks = time_pattern(warehouse, "ISO_WEEK")
    assert [value for value, *_ in weeks] == list(range(1, 54))
    # 2010-12-01 ~ 12-05 是 ISO 第 48 週，12-06、12-07 是第 49 週
    assert weeks[47][:6] == (48, "W48", 5, 4, Decimal("0.8000"), Decimal("58.65"))
    assert weeks[48][:6] == (49, "W49", 2, 2, Decimal("1.0000"), Decimal("15.30"))


def test_blank_country_is_unknown_in_every_country_breakdown(warehouse, write_batch, landing):
    write_batch(
        date(2010, 12, 1),
        [
            # 國家空白的銷售 2 × 5.00 = 10.00，以及同一位客戶 1 小時後取消 1 × 5.00
            sales_row(invoice="536365", stock_code="22727", quantity="2", price="5.00", country=""),
            sales_row(
                invoice="C536366",
                stock_code="22727",
                quantity="-1",
                price="5.00",
                invoice_date="2010-12-01 09:26:00",
                country="",
            ),
        ],
    )

    run(landing)

    # 「空白國家 → Unknown」只定義一次：國家別營收與取消分析看到的是同一個國家
    assert warehouse.execute(
        "SELECT country, gross_revenue, cancelled_revenue FROM marts.mart_country"
    ).fetchall() == [("Unknown", Decimal("10.00"), Decimal("5.00"))]
    assert warehouse.execute(
        "SELECT invoice_no, country FROM marts.mart_cancellation_analysis"
    ).fetchall() == [("C536366", "Unknown")]


def test_an_invoice_spanning_two_hours_is_one_order_at_its_first_line(
    warehouse, write_batch, landing
):
    write_batch(
        date(2010, 12, 1),
        [
            # 同一張發票 536365 的明細跨過整點：08:59 一列 15.30、09:01 一列 25.50
            sales_row(
                invoice="536365", quantity="6", price="2.55", invoice_date="2010-12-01 08:59:00"
            ),
            sales_row(
                invoice="536365",
                stock_code="22423",
                quantity="2",
                price="12.75",
                invoice_date="2010-12-01 09:01:00",
            ),
            # 另一張 09 點的訂單 2.55
            sales_row(invoice="536366", quantity="1", invoice_date="2010-12-01 09:30:00"),
        ],
    )

    run(landing)

    # 每種切法的訂單數加總 = Orders KPI（2 張），不能因為跨整點而變成 3 張
    (orders_kpi,) = warehouse.execute("SELECT orders FROM marts.mart_kpi_overall").fetchone()
    assert orders_kpi == 2
    assert warehouse.execute(
        "SELECT pattern_type, sum(orders) FROM marts.mart_time_patterns"
        " GROUP BY pattern_type ORDER BY pattern_type"
    ).fetchall() == [("DAY_OF_WEEK", 2), ("HOUR", 2), ("ISO_WEEK", 2), ("MONTH_OF_YEAR", 2)]
    # 整張發票歸在第一列的時間（08 點）：營收與件數跟著訂單走，該時段的客單價才算得對
    assert warehouse.execute(
        "SELECT period_value, orders, gross_revenue, units_sold FROM marts.mart_time_patterns"
        " WHERE pattern_type = 'HOUR' AND orders > 0 ORDER BY period_value"
    ).fetchall() == [(8, 1, Decimal("40.80"), 8), (9, 1, Decimal("2.55"), 1)]

    # 星期 × 小時熱力圖用同一個規則：2010-12-01 是週三（ISO 3），整張 536365 在 08 點那一格
    assert warehouse.execute(
        "SELECT count(*), sum(orders) FROM marts.mart_weekday_hour"
    ).fetchone() == (
        7 * 24,
        orders_kpi,
    )
    assert warehouse.execute(
        "SELECT day_name, hour_label, orders, gross_revenue, units_sold"
        " FROM marts.mart_weekday_hour"
        " WHERE orders > 0 ORDER BY transaction_hour"
    ).fetchall() == [
        ("Wednesday", "08:00", 1, Decimal("40.80"), 8),
        ("Wednesday", "09:00", 1, Decimal("2.55"), 1),
    ]
