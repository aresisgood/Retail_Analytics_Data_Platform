"""Idempotent 驗收（ADR 0003、Ticket 07）：整個平台最高層級的驗收測試。

ADR 0003 的承諾是「重跑不會讓結果變」。這裡用三種方式驗證：

1. 同一組檔案跑兩次 Pipeline Run，所有 marts 一模一樣（每一欄、每一列）。
2. 修改一個批次檔後重跑，只有與那個檔案相關的結果改變，其他檔案的列原封不動。
3. incremental 的結果與 full-refresh（從 raw 完整重建）的結果完全一致。
   fact_sales、fact_cancellations 是 incremental model：每次只處理「上次之後新載入的原始列」，
   最容易出錯的是「別的檔案」造成的連鎖變化（重複列、取消對應），所以這些情境各有一個測試。

只對 marts 下斷言，不看 intermediate 的內部結果。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from conftest import sales_row

from retail_platform.pipeline import run

DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)
DEC_03 = date(2010, 12, 3)
DEC_01_FILE = "retail_2010-12-01.csv"


def snapshot_marts(conn) -> dict[str, list[tuple]]:
    """marts schema 每一張表的完整內容（每一欄、每一列），排序後才能直接比對。"""
    tables = [
        name
        for (name,) in conn.execute(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'marts' ORDER BY table_name"
        ).fetchall()
    ]
    # 用 repr 排序：欄位裡有 NULL（None）時，tuple 之間無法直接比大小
    return {
        table: sorted(conn.execute(f"SELECT * FROM marts.{table}").fetchall(), key=repr)
        for table in tables
    }


def assert_incremental_equals_full_refresh(conn, landing) -> None:
    """目前（incremental 累積出來）的 marts，必須等於從 raw 完整重建的 marts。"""
    incremental = snapshot_marts(conn)
    run(landing, full_refresh=True)
    assert snapshot_marts(conn) == incremental


def a_day_of_every_kind_of_row() -> list[list[str]]:
    """一天的批次：銷售、訪客銷售、重複列、非商品、無效數量、同日取消。"""
    return [
        sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
        sales_row(
            invoice="536366", stock_code="22423", quantity="3", price="12.75", customer_id=""
        ),
        sales_row(invoice="536365", stock_code="85123A", quantity="6", price="2.55"),
        sales_row(invoice="536367", stock_code="POST", quantity="1", price="18.00"),
        sales_row(invoice="536368", stock_code="71053", quantity="0", price="3.39"),
        sales_row(
            invoice="C536369",
            stock_code="85123A",
            quantity="-2",
            price="2.55",
            invoice_date="2010-12-01 09:00:00",
        ),
    ]


def test_running_the_same_files_twice_leaves_every_mart_unchanged(warehouse, write_batch, landing):
    write_batch(DEC_01, a_day_of_every_kind_of_row())
    write_batch(
        DEC_02,
        [sales_row(invoice="536600", stock_code="22423", invoice_date="2010-12-02 10:00:00")],
    )

    run(landing)
    first = snapshot_marts(warehouse)
    run(landing)

    assert snapshot_marts(warehouse) == first
    # 確認比對的不是空表：每一張 mart 都要有資料，比對才有意義
    assert all(first.values()), {table: len(rows) for table, rows in first.items()}


# 有 raw_row_id 的 marts：每一列都追得回某個批次檔的某一列
TRACEABLE_MARTS = (
    "fact_sales",
    "fact_cancellations",
    "rejected_transactions",
    "data_quality_flags",
)


def rows_from_file(conn, source_file: str) -> dict[str, list[tuple]]:
    """各張 mart 中來自某個批次檔的列（Raw Row ID = 「檔名:列序」）。"""
    return {
        table: sorted(
            conn.execute(
                f"SELECT * FROM marts.{table} WHERE raw_row_id LIKE %s", (f"{source_file}:%",)
            ).fetchall(),
            key=repr,
        )
        for table in TRACEABLE_MARTS
    }


def test_modifying_one_file_changes_only_that_files_results(warehouse, write_batch, landing):
    write_batch(DEC_01, a_day_of_every_kind_of_row())
    write_batch(
        DEC_02,
        [
            sales_row(invoice="536600", stock_code="22423", quantity="2", price="12.75"),
            sales_row(invoice="536601", stock_code="71053", quantity="1", price="3.39"),
            sales_row(invoice="536602", stock_code="21212", quantity="1", price="0.55"),
        ],
    )

    run(landing)
    day_one_before = rows_from_file(warehouse, DEC_01_FILE)

    # 上游重送 12/2 的檔案：536600 數量更正為 5、536601 被刪掉、536602 單價變成 0。
    # Loader 發現 checksum 不同，刪掉這個檔案的舊原始列後重新載入（ADR 0003）
    write_batch(
        DEC_02,
        [
            sales_row(invoice="536600", stock_code="22423", quantity="5", price="12.75"),
            sales_row(invoice="536602", stock_code="21212", quantity="1", price="0"),
        ],
    )
    run(landing)

    # 12/1 的結果一列都沒變（包括 created_at）
    assert rows_from_file(warehouse, DEC_01_FILE) == day_one_before
    # 12/2 的結果換成新檔案的內容：舊的 536601 消失，536602 從銷售變成拒絕列
    assert warehouse.execute(
        "SELECT invoice_no, quantity, sales_amount FROM marts.fact_sales"
        " WHERE raw_row_id LIKE 'retail_2010-12-02.csv:%'"
    ).fetchall() == [("536600", 5, Decimal("63.75"))]
    assert warehouse.execute(
        "SELECT invoice_no, reason_code FROM marts.rejected_transactions"
        " WHERE raw_row_id LIKE 'retail_2010-12-02.csv:%'"
    ).fetchall() == [("536602", "INVALID_PRICE")]
    assert_incremental_equals_full_refresh(warehouse, landing)


def cancellations_with_original_sale(conn) -> list[tuple]:
    """每一筆取消對到哪張原訂單：(取消發票, 對應結果, 原訂單發票, days_to_cancel)。"""
    return conn.execute(
        "SELECT c.invoice_no, c.match_status, s.invoice_no, c.days_to_cancel"
        " FROM marts.fact_cancellations c"
        " LEFT JOIN marts.fact_sales s ON s.raw_row_id = c.matched_sales_key"
        " ORDER BY c.invoice_no"
    ).fetchall()


def test_late_cancellation_matches_a_sale_loaded_in_an_earlier_run(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="536365", stock_code="22423", quantity="6")])
    run(landing)

    # 兩天後的批次檔才送來取消；原訂單在上一次 Pipeline Run 就已經進了 fact_sales
    write_batch(
        DEC_03,
        [
            sales_row(
                invoice="C536900",
                stock_code="22423",
                quantity="-2",
                invoice_date="2010-12-03 09:00:00",
            )
        ],
    )
    run(landing)

    assert cancellations_with_original_sale(warehouse) == [("C536900", "MATCHED", "536365", 2)]
    assert_incremental_equals_full_refresh(warehouse, landing)


# ---------------------------------------------------------------------------
# 「別的檔案」造成的連鎖變化：incremental 最容易和 full refresh 不一致的地方
# ---------------------------------------------------------------------------


def sales_by_raw_row_id(conn) -> list[tuple]:
    return conn.execute(
        "SELECT raw_row_id, invoice_no FROM marts.fact_sales ORDER BY raw_row_id"
    ).fetchall()


def rejected_reason_counts(conn) -> dict[str, int]:
    return dict(
        conn.execute(
            "SELECT reason_code, count(*) FROM marts.rejected_transactions GROUP BY 1"
        ).fetchall()
    )


def test_duplicate_becomes_a_sale_when_its_first_occurrence_is_removed(
    warehouse, write_batch, landing
):
    repeated = sales_row(invoice="536365", stock_code="85123A", invoice_date="2010-12-01 08:26:00")
    write_batch(DEC_01, [repeated, sales_row(invoice="536366", stock_code="22423")])
    # 12/2 的檔案又送了一次完全相同的列：第一次出現在 12/1，所以 12/2 這列是重複列
    write_batch(DEC_02, [repeated])
    # 12/3 比 12/2 晚載入，fact_sales 的水位線（最新的 loaded_at）因此在 12/2 之後
    write_batch(DEC_03, [sales_row(invoice="536900", stock_code="71053")])
    run(landing)
    assert rejected_reason_counts(warehouse) == {"DUPLICATE_RECORD": 1}

    # 12/1 的檔案修改後不再有那一列：12/2 的檔案沒動，但那列現在是第一次出現，要變成銷售
    write_batch(DEC_01, [sales_row(invoice="536366", stock_code="22423")])
    run(landing)

    assert rejected_reason_counts(warehouse) == {}
    assert sales_by_raw_row_id(warehouse) == [
        ("retail_2010-12-01.csv:1", "536366"),
        ("retail_2010-12-02.csv:1", "536365"),
        ("retail_2010-12-03.csv:1", "536900"),
    ]
    assert_incremental_equals_full_refresh(warehouse, landing)


def test_cancellation_is_rematched_when_its_original_sale_is_changed(
    warehouse, write_batch, landing
):
    write_batch(DEC_01, [sales_row(invoice="536365", stock_code="22423", quantity="6")])
    write_batch(
        DEC_02,
        [
            sales_row(
                invoice="536500",
                stock_code="22423",
                quantity="6",
                invoice_date="2010-12-02 10:00:00",
            )
        ],
    )
    write_batch(
        DEC_03,
        [
            sales_row(
                invoice="C536900",
                stock_code="22423",
                quantity="-2",
                invoice_date="2010-12-03 09:00:00",
            )
        ],
    )
    run(landing)
    # 兩筆候選取時間最近的：12/2 的 536500
    assert cancellations_with_original_sale(warehouse) == [("C536900", "MATCHED", "536500", 1)]

    # 12/2 的檔案修改：同一個位置（retail_2010-12-02.csv:1）換成另一個商品。
    # 12/3 的取消沒有重新載入，但它對到的那列已經不是原訂單了，必須改對到 12/1 的 536365
    write_batch(
        DEC_02,
        [
            sales_row(
                invoice="536500",
                stock_code="71053",
                quantity="6",
                invoice_date="2010-12-02 10:00:00",
            )
        ],
    )
    run(landing)

    assert cancellations_with_original_sale(warehouse) == [("C536900", "MATCHED", "536365", 2)]
    assert_incremental_equals_full_refresh(warehouse, landing)


def test_backfilled_earlier_file_updates_results_of_later_files(warehouse, write_batch, landing):
    write_batch(
        DEC_03,
        [
            sales_row(
                invoice="C536900",
                stock_code="22423",
                quantity="-2",
                invoice_date="2010-12-03 09:00:00",
            ),
            sales_row(invoice="536901", stock_code="85123A", invoice_date="2010-12-03 10:00:00"),
        ],
    )
    run(landing)
    assert cancellations_with_original_sale(warehouse) == [("C536900", "UNMATCHED", None, None)]

    # 補跑（backfill）較早的 12/1 批次：裡面有取消的原訂單，還有一列與 12/3 的 536901 完全相同。
    # 依載入順序（檔名、列序）12/1 在前，所以 12/3 那列從銷售變成重複列
    write_batch(
        DEC_01,
        [
            sales_row(invoice="536365", stock_code="22423", quantity="6"),
            sales_row(invoice="536901", stock_code="85123A", invoice_date="2010-12-03 10:00:00"),
        ],
    )
    run(landing)

    assert cancellations_with_original_sale(warehouse) == [("C536900", "MATCHED", "536365", 2)]
    assert sales_by_raw_row_id(warehouse) == [
        ("retail_2010-12-01.csv:1", "536365"),
        ("retail_2010-12-01.csv:2", "536901"),
    ]
    assert rejected_reason_counts(warehouse) == {"DUPLICATE_RECORD": 1}
    assert_incremental_equals_full_refresh(warehouse, landing)
