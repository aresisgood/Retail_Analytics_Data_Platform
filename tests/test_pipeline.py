"""端到端 Pipeline seam：fixture 批次檔 → 一次 Pipeline Run（Loader + dbt build）→ 對 marts 下斷言。

金額一律用 Decimal 比對：金額欄位必須是 numeric，不能是浮點數（浮點數加總會有誤差）。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from conftest import sales_row
from helpers import DEC_01, DEC_02, DEC_03, run_summaries

from retail_platform import loader
from retail_platform.pipeline import main, run


def fact_sales(conn) -> list[tuple]:
    # fact 只存 product_key，商品代碼要透過 dim_product 查（star schema）
    return conn.execute(
        "SELECT f.invoice_no, p.stock_code, f.quantity, f.unit_price, f.sales_amount"
        " FROM marts.fact_sales f JOIN marts.dim_product p USING (product_key)"
        " ORDER BY f.invoice_no, p.stock_code"
    ).fetchall()


def gross_revenue(conn) -> Decimal:
    (total,) = conn.execute("SELECT sum(sales_amount) FROM marts.fact_sales").fetchone()
    return total


def reason_counts(conn, table: str) -> dict[str, int]:
    return dict(conn.execute(f"SELECT reason_code, count(*) FROM {table} GROUP BY 1").fetchall())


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


def test_every_raw_row_gets_exactly_one_destination(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            # 1 銷售／2 訪客銷售／3 與第 1 列完全相同／4 運費／5 取消
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536366", quantity="3", price="0.85", customer_id=""),
            sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
            sales_row(invoice="536367", stock_code="POST", quantity="1", price="18.00"),
            sales_row(invoice="C536379", stock_code="22423", quantity="-2", price="12.75"),
            # 6 C 發票數量為正／7 數量為 0／8 單價為負
            sales_row(invoice="C536380", stock_code="22423", quantity="3", price="12.75"),
            sales_row(invoice="536381", stock_code="22424", quantity="0", price="0"),
            sales_row(invoice="536382", stock_code="22425", quantity="1", price="-11.06"),
            # 9 缺發票號／10 缺商品代碼／11 日期無法解析（真實資料都沒有，只能靠 fixture）
            sales_row(invoice=""),
            sales_row(invoice="536383", stock_code=""),
            sales_row(invoice="536384", invoice_date="2010-13-45 08:26:00"),
        ],
    )
    write_batch(
        DEC_02, [sales_row(invoice="536600", stock_code="22423", quantity="2", price="12.75")]
    )

    run(landing)

    assert reason_counts(warehouse, "marts.rejected_transactions") == {
        "DUPLICATE_RECORD": 1,
        "INVALID_DATE": 1,
        "INVALID_PRICE": 1,
        "INVALID_QUANTITY": 2,  # C 發票數量為正、一般發票數量為 0
        "MISSING_INVOICE": 1,
        "MISSING_STOCK_CODE": 1,
        "NON_MERCHANDISE": 1,
    }
    # 12 列 = 3 銷售 + 8 拒絕 + 1 取消。
    # 「每列剛好一個去向」由 dbt 的 singular test 把關，失敗時 run() 會丟 PipelineError
    assert len(fact_sales(warehouse)) == 3
    assert len(fact_cancellations(warehouse)) == 1
    # 訪客交易照常算營收，只加標記（ADR 0006）
    assert reason_counts(warehouse, "marts.data_quality_flags") == {"MISSING_CUSTOMER": 1}
    # 手算：6 × 2.55 + 3 × 0.85 + 2 × 12.75 = 15.30 + 2.55 + 25.50
    assert gross_revenue(warehouse) == Decimal("43.35")


def test_rejected_rows_can_be_traced_back_to_the_raw_row(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="85123A"),
            sales_row(invoice="536366", quantity="abc"),
            sales_row(invoice="536365", stock_code="85123A"),
        ],
    )

    run(landing)

    assert warehouse.execute(
        "SELECT raw_row_id, invoice_no, stock_code, reason_code, reason_message, source_file"
        " FROM marts.rejected_transactions ORDER BY raw_row_id"
    ).fetchall() == [
        (
            "retail_2010-12-01.csv:2",
            "536366",
            "85123A",
            "INVALID_QUANTITY",
            "數量必須為正數：abc",
            "retail_2010-12-01.csv",
        ),
        (
            "retail_2010-12-01.csv:3",
            "536365",
            "85123A",
            "DUPLICATE_RECORD",
            "所有來源欄位與 retail_2010-12-01.csv:1 完全相同",
            "retail_2010-12-01.csv",
        ),
    ]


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


def test_lowercase_non_merchandise_codes_are_still_rejected(warehouse, write_batch, landing):
    # staging 把 StockCode 轉大寫後，seed 清單也必須是大寫，否則禮券與手動調整會悄悄變成銷售
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="gift_0001_20", quantity="1", price="17.02"),
            sales_row(invoice="536366", stock_code="m", quantity="1", price="2.55"),
            sales_row(invoice="536367", stock_code="85123a", quantity="6", price="2.55"),
        ],
    )

    run(landing)

    assert reason_counts(warehouse, "marts.rejected_transactions") == {"NON_MERCHANDISE": 2}
    assert gross_revenue(warehouse) == Decimal("15.30")


def test_guest_sales_point_to_the_unknown_customer(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", customer_id="17850"),
            sales_row(invoice="536366", customer_id=""),
        ],
    )

    run(landing)

    # 訪客交易不丟掉：customer_key 指向 Unknown 成員（沒有 customer_id），
    # 並標示 is_guest（ADR 0006）
    assert warehouse.execute(
        "SELECT f.invoice_no, f.is_guest, c.customer_id"
        " FROM marts.fact_sales f JOIN marts.dim_customer c USING (customer_key)"
        " ORDER BY f.invoice_no"
    ).fetchall() == [("536365", False, "17850"), ("536366", True, None)]


def test_sales_lines_join_to_product_and_date_dimensions(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="85123A", invoice_date="2010-12-01 08:26:00"),
            # 同一個商品，來源寫成小寫：轉大寫後是同一個商品，不會在 dim_product 拆成兩列
            sales_row(invoice="536366", stock_code="85123a", invoice_date="2010-12-01 15:02:00"),
        ],
    )

    run(landing)

    assert warehouse.execute(
        "SELECT f.invoice_no, p.stock_code, d.full_date, f.transaction_hour"
        " FROM marts.fact_sales f"
        " JOIN marts.dim_product p USING (product_key)"
        " JOIN marts.dim_date d USING (date_key)"
        " ORDER BY f.invoice_no"
    ).fetchall() == [
        ("536365", "85123A", DEC_01, 8),
        ("536366", "85123A", DEC_01, 15),
    ]
    assert warehouse.execute("SELECT count(*) FROM marts.dim_product").fetchone() == (1,)


def test_month_cut_off_by_the_last_batch_is_marked_incomplete(warehouse, write_batch, landing):
    # 與真實資料同樣的情況：最後一個批次在月中（真實資料是 2011-12-09）
    write_batch(DEC_01, [sales_row(invoice="536365", invoice_date="2010-12-01 08:26:00")])
    write_batch(
        date(2011, 1, 15), [sales_row(invoice="541000", invoice_date="2011-01-15 10:00:00")]
    )

    run(landing)

    # 沒有交易的日子也有一列（date spine）：12 月 31 天全部在，1 月只到 15 日
    assert warehouse.execute(
        "SELECT year, month, count(*), bool_and(is_complete_month)"
        " FROM marts.dim_date GROUP BY year, month ORDER BY year, month"
    ).fetchall() == [(2010, 12, 31, True), (2011, 1, 15, False)]


def fact_cancellations(conn) -> list[tuple]:
    return conn.execute(
        "SELECT f.invoice_no, p.stock_code, d.full_date, f.cancelled_quantity,"
        " f.cancelled_amount, f.is_guest"
        " FROM marts.fact_cancellations f"
        " JOIN marts.dim_product p USING (product_key)"
        " JOIN marts.dim_date d USING (date_key)"
        " ORDER BY f.invoice_no"
    ).fetchall()


def test_cancellation_lines_reach_fact_cancellations_on_the_cancel_date(
    warehouse, write_batch, landing
):
    write_batch(
        DEC_01, [sales_row(invoice="536365", stock_code="22423", quantity="6", price="12.75")]
    )
    write_batch(
        DEC_02,
        [
            sales_row(
                invoice="C536600",
                stock_code="22423",
                quantity="-2",
                price="12.75",
                invoice_date="2010-12-02 10:00:00",
            ),
            # 訪客的取消也照常收進來（ADR 0006）
            sales_row(
                invoice="C536601",
                stock_code="22423",
                quantity="-1",
                price="12.75",
                invoice_date="2010-12-02 11:00:00",
                customer_id="",
            ),
        ],
    )

    run(landing)

    # 取消金額是正數，歸屬「取消發生日」而不是原訂單日（ADR 0004）
    assert fact_cancellations(warehouse) == [
        ("C536600", "22423", DEC_02, 2, Decimal("25.50"), False),
        ("C536601", "22423", DEC_02, 1, Decimal("12.75"), True),
    ]
    # 取消不沖銷原訂單日的營收：Gross Revenue 不變（6 × 12.75）
    assert gross_revenue(warehouse) == Decimal("76.50")


def test_cancellations_are_matched_to_their_original_sales_line(warehouse, write_batch, landing):
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="22423", quantity="6", customer_id="17850"),
            sales_row(
                invoice="536370",
                stock_code="85123A",
                quantity="12",
                invoice_date="2010-12-01 10:00:00",
                customer_id="13047",
            ),
            # 同日取消：下單 15 分鐘後整筆取消（真實資料的大單取消就是這樣）
            sales_row(
                invoice="C536371",
                stock_code="85123A",
                quantity="-12",
                invoice_date="2010-12-01 10:15:00",
                customer_id="13047",
            ),
        ],
    )
    write_batch(
        DEC_03,
        [
            # 晚到取消：兩天後的批次檔才出現，對到 12/1 的 536365
            sales_row(
                invoice="C536900",
                stock_code="22423",
                quantity="-2",
                invoice_date="2010-12-03 09:00:00",
                customer_id="17850",
            ),
            # 原訂單早於資料起始日：找不到
            sales_row(
                invoice="C536901",
                stock_code="71053",
                quantity="-1",
                invoice_date="2010-12-03 09:10:00",
                customer_id="12583",
            ),
            # 訪客取消：沒有客戶可比對
            sales_row(
                invoice="C536902",
                stock_code="22423",
                quantity="-1",
                invoice_date="2010-12-03 09:20:00",
                customer_id="",
            ),
        ],
    )

    run(landing)

    # matched_sales_key 是 fact_sales 的 raw_row_id，可以直接 join 回原訂單
    assert warehouse.execute(
        "SELECT c.invoice_no, c.match_status, s.invoice_no, c.days_to_cancel"
        " FROM marts.fact_cancellations c"
        " LEFT JOIN marts.fact_sales s ON s.raw_row_id = c.matched_sales_key"
        " ORDER BY c.invoice_no"
    ).fetchall() == [
        ("C536371", "MATCHED", "536370", 0),
        ("C536900", "MATCHED", "536365", 2),
        ("C536901", "UNMATCHED", None, None),
        ("C536902", "UNMATCHED", None, None),
    ]


# --- 日期區間 backfill（US 40） ---------------------------------------------


def loader_schemas(conn) -> list[tuple]:
    return conn.execute(
        "SELECT schema_name FROM information_schema.schemata WHERE schema_name IN ('raw', 'audit')"
    ).fetchall()


def write_four_days(write_batch) -> None:
    write_batch(DEC_01, [sales_row(invoice="536365", invoice_date="2010-12-01 09:00:00")])
    write_batch(DEC_02, [sales_row(invoice="536600", invoice_date="2010-12-02 09:00:00")])
    write_batch(DEC_03, [sales_row(invoice="536900", invoice_date="2010-12-03 09:00:00")])
    write_batch(
        date(2010, 12, 4), [sales_row(invoice="537100", invoice_date="2010-12-04 09:00:00")]
    )


def test_run_with_date_range_loads_only_files_in_range_and_records_run_summary(
    warehouse, write_batch, landing
):
    write_four_days(write_batch)

    results = run(landing, date_range=(DEC_02, DEC_03))

    in_range = ["retail_2010-12-02.csv", "retail_2010-12-03.csv"]
    assert [(r.source_file, r.status, r.row_count) for r in results] == [
        ("retail_2010-12-02.csv", "LOADED", 1),
        ("retail_2010-12-03.csv", "LOADED", 1),
    ]
    assert [invoice for invoice, *_ in fact_sales(warehouse)] == ["536600", "536900"]
    assert [entry.source_file for entry in loader.status()] == in_range
    assert run_summaries(
        warehouse, ("status", "files_loaded", "files_failed", "files_skipped", "input_rows")
    ) == [
        {
            "status": "SUCCESS",
            "files_loaded": 2,
            "files_failed": 0,
            "files_skipped": 0,
            "input_rows": 2,
        }
    ]


def test_run_rejects_inverted_date_range(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="536365")])

    with pytest.raises(ValueError, match="2010-12-03"):
        run(landing, date_range=(DEC_03, DEC_02))

    # 參數驗證失敗不該碰資料庫，也不該寫入 Run Summary
    assert loader_schemas(warehouse) == []


def test_cli_start_and_end_backfills_inclusive_range(warehouse, write_batch, landing, capsys):
    write_four_days(write_batch)

    main(["--landing", str(landing), "--start", "2010-12-02", "--end", "2010-12-03"])

    output = capsys.readouterr().out
    assert "retail_2010-12-02.csv" in output
    assert "retail_2010-12-03.csv" in output
    assert "retail_2010-12-01.csv" not in output
    assert "retail_2010-12-04.csv" not in output
    assert [invoice for invoice, *_ in fact_sales(warehouse)] == ["536600", "536900"]
    assert [entry.source_file for entry in loader.status()] == [
        "retail_2010-12-02.csv",
        "retail_2010-12-03.csv",
    ]
    assert run_summaries(
        warehouse, ("status", "files_loaded", "files_failed", "files_skipped", "input_rows")
    ) == [
        {
            "status": "SUCCESS",
            "files_loaded": 2,
            "files_failed": 0,
            "files_skipped": 0,
            "input_rows": 2,
        }
    ]


@pytest.mark.parametrize(
    ("extra_args", "expected_invoices", "expected_files"),
    [
        (
            ["--start", "2010-12-02"],
            ["536600", "536900"],
            ["retail_2010-12-02.csv", "retail_2010-12-03.csv"],
        ),
        (
            ["--end", "2010-12-02"],
            ["536365", "536600"],
            ["retail_2010-12-01.csv", "retail_2010-12-02.csv"],
        ),
        (
            [],
            ["536365", "536600", "536900"],
            ["retail_2010-12-01.csv", "retail_2010-12-02.csv", "retail_2010-12-03.csv"],
        ),
    ],
    ids=["start-only", "end-only", "no-bounds-default"],
)
def test_cli_single_bound_and_default_date_ranges(
    warehouse, write_batch, landing, extra_args, expected_invoices, expected_files
):
    write_batch(DEC_01, [sales_row(invoice="536365", invoice_date="2010-12-01 09:00:00")])
    write_batch(DEC_02, [sales_row(invoice="536600", invoice_date="2010-12-02 09:00:00")])
    write_batch(DEC_03, [sales_row(invoice="536900", invoice_date="2010-12-03 09:00:00")])

    main(["--landing", str(landing), *extra_args])

    assert [invoice for invoice, *_ in fact_sales(warehouse)] == expected_invoices
    assert [entry.source_file for entry in loader.status()] == expected_files
    assert run_summaries(warehouse, ("status", "files_loaded", "input_rows")) == [
        {
            "status": "SUCCESS",
            "files_loaded": len(expected_files),
            "input_rows": len(expected_files),
        }
    ]


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--start", "2010/12/01"),
        ("--start", "20101201"),
        ("--start", "2010-13-01"),
        ("--end", "not-a-date"),
        ("--end", "2010-02-30"),
    ],
    ids=["slash", "compact", "invalid-month", "non-date", "invalid-day"],
)
def test_cli_rejects_invalid_date_format(warehouse, landing, capsys, flag, value):
    with pytest.raises(SystemExit) as exc_info:
        main(["--landing", str(landing), flag, value])

    assert exc_info.value.code != 0
    stderr = capsys.readouterr().err
    assert "YYYY-MM-DD" in stderr
    assert value in stderr
    assert loader_schemas(warehouse) == []


def test_cli_rejects_start_after_end(warehouse, landing, capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--landing", str(landing), "--start", "2010-12-03", "--end", "2010-12-02"])

    assert exc_info.value.code != 0
    stderr = capsys.readouterr().err
    assert "--start" in stderr
    assert "--end" in stderr
    assert loader_schemas(warehouse) == []
