"""Loader seam（Ticket 01：首次載入）。

只透過對外的 load() / status() 驗證行為，再直接查資料庫下斷言。
每個測試都從「完全空的資料庫」開始（見 conftest.py 的 warehouse fixture）。
"""

from __future__ import annotations

import hashlib
from datetime import date

from conftest import reset_loader_schemas, sales_row

from retail_platform.loader import load, status
from retail_platform.source_schema import SOURCE_HEADER

DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)

SOURCE_COLUMNS = ", ".join(f'"{c}"' for c in SOURCE_HEADER)


def raw_rows(conn, columns: str = SOURCE_COLUMNS) -> list[tuple]:
    return conn.execute(
        f"SELECT {columns} FROM raw.retail_transactions ORDER BY _source_file, _row_number"
    ).fetchall()


# --- raw：原封不動 ---------------------------------------------------------


def test_every_row_of_every_new_file_is_loaded_into_raw(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), sales_row(invoice="2")])
    write_batch(DEC_02, [sales_row(invoice="3")])

    load(landing)

    assert [r[0] for r in raw_rows(warehouse)] == ["1", "2", "3"]


def test_values_are_stored_exactly_as_text_in_the_file(warehouse, write_batch, landing):
    dirty = sales_row(
        invoice="C536379",
        description=" PAPER CRAFT , LITTLE BIRDIE ",  # 前後空白、含逗號
        quantity="-80995",
        price="2.08",
        customer_id="",  # 訪客交易：空字串，不是 NULL
    )
    quoted = sales_row(description='12" BOX "XL"')  # 含雙引號
    write_batch(DEC_01, [dirty, quoted])

    load(landing)

    assert raw_rows(warehouse) == [tuple(dirty), tuple(quoted)]


def test_all_source_columns_are_text(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row()])

    load(landing)

    types = warehouse.execute(
        "SELECT column_name, data_type FROM information_schema.columns"
        " WHERE table_schema = 'raw' AND table_name = 'retail_transactions'"
    ).fetchall()
    source_types = {name: t for name, t in types if name in SOURCE_HEADER}
    assert source_types == dict.fromkeys(SOURCE_HEADER, "text")


# --- raw：追蹤欄位 --------------------------------------------------------


def test_each_row_carries_its_source_file_row_number_and_raw_row_id(
    warehouse, write_batch, landing
):
    write_batch(DEC_01, [sales_row(), sales_row()])

    load(landing)

    assert raw_rows(warehouse, "_raw_row_id, _source_file, _row_number") == [
        ("retail_2010-12-01.csv:1", "retail_2010-12-01.csv", 1),
        ("retail_2010-12-01.csv:2", "retail_2010-12-01.csv", 2),
    ]


def test_loaded_at_is_recorded(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row()])

    load(landing)

    (missing,) = warehouse.execute(
        "SELECT count(*) FROM raw.retail_transactions WHERE _loaded_at IS NULL"
    ).fetchone()
    assert missing == 0


def test_raw_row_id_is_stable_when_rebuilt_from_scratch(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), sales_row(invoice="2")])
    load(landing)
    first = raw_rows(warehouse, '_raw_row_id, "Invoice"')

    reset_loader_schemas(warehouse)  # 模擬「砍掉資料庫，從 Landing 區重建」
    load(landing)

    assert raw_rows(warehouse, '_raw_row_id, "Invoice"') == first


# --- Load Log -------------------------------------------------------------


def test_load_log_has_one_entry_per_loaded_file(warehouse, write_batch, landing):
    path = write_batch(DEC_01, [sales_row(), sales_row(), sales_row()])

    load(landing)

    [entry] = status()
    assert entry.source_file == "retail_2010-12-01.csv"
    assert entry.batch_date == DEC_01
    assert entry.checksum == hashlib.sha256(path.read_bytes()).hexdigest()
    assert entry.row_count == 3
    assert entry.status == "LOADED"
    assert entry.reason_code is None
    assert entry.started_at <= entry.finished_at


def test_status_lists_entries_in_load_order(warehouse, write_batch, landing):
    write_batch(DEC_02, [sales_row()])
    write_batch(DEC_01, [sales_row()])

    load(landing)

    entries = status()
    assert [e.source_file for e in entries] == ["retail_2010-12-01.csv", "retail_2010-12-02.csv"]
    assert entries[0].load_id < entries[1].load_id


def test_status_is_empty_after_loading_an_empty_landing_zone(warehouse, landing):
    assert load(landing) == []
    assert status() == []


# --- load() 回傳值與檔案挑選 ----------------------------------------------


def test_load_reports_result_per_file_in_date_order(warehouse, write_batch, landing):
    write_batch(DEC_02, [sales_row()])
    write_batch(DEC_01, [sales_row(), sales_row()])

    results = load(landing)

    assert [(r.source_file, r.status, r.row_count) for r in results] == [
        ("retail_2010-12-01.csv", "LOADED", 2),
        ("retail_2010-12-02.csv", "LOADED", 1),
    ]


def test_file_with_header_only_is_loaded_with_zero_rows(warehouse, write_batch, landing):
    write_batch(DEC_01, [])

    [result] = load(landing)

    assert (result.status, result.row_count) == ("LOADED", 0)
    assert status()[0].row_count == 0


def test_files_that_are_not_daily_batch_files_are_ignored(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row()])
    (landing / "retail_2010-12-02.csv.tmp").write_text("half written", encoding="utf-8")
    (landing / "notes.txt").write_text("not a batch file", encoding="utf-8")

    results = load(landing)

    assert [r.source_file for r in results] == ["retail_2010-12-01.csv"]
