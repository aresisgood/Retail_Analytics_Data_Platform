"""Loader seam（Ticket 01：首次載入；Ticket 02：重跑、重載、錯誤處理）。

只透過對外的 load() / status() 驗證行為，再直接查資料庫下斷言。
每個測試都從「完全空的資料庫」開始（見 conftest.py 的 warehouse fixture）。
"""

from __future__ import annotations

import hashlib
from datetime import date

import pytest
from conftest import sales_row
from helpers import DEC_01, DEC_02, DEC_03, reset_loader_schemas

from retail_platform.loader import LoadReasonCode, LoadStatus, load, status
from retail_platform.source_schema import SOURCE_HEADER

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
    assert entry.status is LoadStatus.LOADED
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


# --- Ticket 02：重跑（Idempotent） -----------------------------------------


def test_unchanged_files_are_skipped_on_second_load(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1")])
    write_batch(DEC_02, [sales_row(invoice="2")])
    load(landing)
    # 含 _loaded_at：如果「跳過」其實偷偷刪掉重載，載入時間會變，這裡就會抓到
    before = raw_rows(warehouse, '_raw_row_id, "Invoice", _loaded_at')

    results = load(landing)

    assert [(r.source_file, r.status, r.row_count) for r in results] == [
        ("retail_2010-12-01.csv", "SKIPPED", None),
        ("retail_2010-12-02.csv", "SKIPPED", None),
    ]
    assert raw_rows(warehouse, '_raw_row_id, "Invoice", _loaded_at') == before
    assert len(status()) == 2  # 跳過不寫入 Load Log


def test_changed_file_replaces_only_its_own_rows(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), sales_row(invoice="2"), sales_row(invoice="3")])
    write_batch(DEC_02, [sales_row(invoice="9")])
    load(landing)
    dec_02_before = raw_rows(warehouse, '_raw_row_id, "Invoice", _loaded_at')[3:]

    # 來源修正了 12/01：改了一列、少了一列（舊的第 3 列必須消失）
    write_batch(DEC_01, [sales_row(invoice="1"), sales_row(invoice="2-fixed")])
    results = load(landing)

    assert [(r.source_file, r.status, r.row_count) for r in results] == [
        ("retail_2010-12-01.csv", "LOADED", 2),
        ("retail_2010-12-02.csv", "SKIPPED", None),
    ]
    assert raw_rows(warehouse, '_raw_row_id, "Invoice"') == [
        ("retail_2010-12-01.csv:1", "1"),
        ("retail_2010-12-01.csv:2", "2-fixed"),
        ("retail_2010-12-02.csv:1", "9"),
    ]
    # 12/02 沒被碰過：連載入時間都一樣
    assert raw_rows(warehouse, '_raw_row_id, "Invoice", _loaded_at')[2:] == dec_02_before
    # Load Log 是 append-only：舊紀錄保留，重載新增一筆
    assert [(e.source_file, e.row_count) for e in status()] == [
        ("retail_2010-12-01.csv", 3),
        ("retail_2010-12-02.csv", 1),
        ("retail_2010-12-01.csv", 2),
    ]


# --- Ticket 02：表頭驗證（SCHEMA_MISMATCH） ---------------------------------

RENAMED_HEADER = [*SOURCE_HEADER[:-1], "Region"]  # 最後一欄改名
REORDERED_HEADER = [SOURCE_HEADER[1], SOURCE_HEADER[0], *SOURCE_HEADER[2:]]  # 前兩欄對調
MISSING_COLUMN_HEADER = SOURCE_HEADER[:-1]  # 少一欄
EXTRA_COLUMN_HEADER = [*SOURCE_HEADER, "Region"]  # 多一欄


@pytest.mark.parametrize(
    "header",
    [RENAMED_HEADER, REORDERED_HEADER, MISSING_COLUMN_HEADER, EXTRA_COLUMN_HEADER],
    ids=["renamed", "reordered", "missing-column", "extra-column"],
)
def test_file_with_unexpected_header_is_not_loaded(warehouse, write_batch, landing, header):
    write_batch(DEC_01, [sales_row()[: len(header)]], header=header)

    [result] = load(landing)

    assert (result.status, result.row_count) == ("FAILED", None)
    assert raw_rows(warehouse) == []
    [entry] = status()
    assert entry.status is LoadStatus.FAILED
    assert entry.reason_code is LoadReasonCode.SCHEMA_MISMATCH
    assert (entry.status, entry.reason_code, entry.row_count) == ("FAILED", "SCHEMA_MISMATCH", None)
    assert entry.message  # 要寫出哪裡不符，方便 Operator 排查


def test_empty_file_is_a_schema_mismatch(warehouse, landing):
    (landing / "retail_2010-12-01.csv").write_bytes(b"")  # 連表頭都沒有

    [result] = load(landing)

    assert result.status == "FAILED"
    assert status()[0].reason_code == "SCHEMA_MISMATCH"


def test_bad_header_on_reload_keeps_previously_loaded_rows(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1")])
    load(landing)

    write_batch(DEC_01, [sales_row(invoice="2")], header=RENAMED_HEADER)  # 上游送來格式壞掉的新版本
    [result] = load(landing)

    assert result.status == "FAILED"
    assert raw_rows(warehouse, '"Invoice"') == [("1",)]  # 上一次成功載入的資料還在


# --- Ticket 02：載入途中失敗（LOAD_ERROR） ----------------------------------

# 表頭正確，但某一列只有 3 個欄位：COPY 寫到這一列時資料庫會報錯
BROKEN_ROW = sales_row()[:3]


def test_failure_mid_file_rolls_back_that_file_and_continues(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), BROKEN_ROW])  # 第 1 列是好的
    write_batch(DEC_02, [sales_row(invoice="9")])

    results = load(landing)

    assert [(r.source_file, r.status, r.row_count) for r in results] == [
        ("retail_2010-12-01.csv", "FAILED", None),
        ("retail_2010-12-02.csv", "LOADED", 1),  # 一個檔案失敗，不影響其他檔案
    ]
    # 12/01 的第 1 列不能殘留在 raw
    assert raw_rows(warehouse, '_source_file, "Invoice"') == [("retail_2010-12-02.csv", "9")]
    entries = status()
    assert [(e.source_file, e.status, e.reason_code) for e in entries] == [
        ("retail_2010-12-01.csv", "FAILED", "LOAD_ERROR"),
        ("retail_2010-12-02.csv", "LOADED", None),
    ]
    assert entries[0].message  # 要留下資料庫的錯誤訊息


def test_failed_reload_keeps_previously_loaded_rows(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1")])
    load(landing)

    write_batch(DEC_01, [sales_row(invoice="2"), BROKEN_ROW])  # 新版本寫到一半出錯
    [result] = load(landing)

    assert result.status == "FAILED"
    assert raw_rows(warehouse, '"Invoice"') == [("1",)]  # 刪除也一起回滾了


def test_failed_file_is_retried_on_next_load(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), BROKEN_ROW])
    load(landing)

    write_batch(DEC_01, [sales_row(invoice="1"), sales_row(invoice="2")])  # 上游修好重送
    [result] = load(landing)

    assert (result.status, result.row_count) == ("LOADED", 2)  # FAILED 不算載入過
    assert [e.status for e in status()] == ["FAILED", "LOADED"]


def test_failed_file_is_attempted_again_even_if_unchanged(warehouse, write_batch, landing):
    write_batch(DEC_01, [sales_row(invoice="1"), BROKEN_ROW])
    load(landing)

    [result] = load(landing)  # 檔案沒改，checksum 跟上次一樣

    # 上次的 checksum 只出現在 FAILED 紀錄裡，不能被當成「已載入」而 SKIPPED
    assert result.status == "FAILED"
    assert [e.status for e in status()] == ["FAILED", "FAILED"]


def test_unreadable_file_fails_without_stopping_other_files(warehouse, write_batch, landing):
    (landing / "retail_2010-12-01.csv").write_bytes(b"\xff\xfe not utf-8")  # 連表頭都解不開
    write_batch(DEC_02, [sales_row(invoice="9")])

    results = load(landing)

    assert [(r.source_file, r.status) for r in results] == [
        ("retail_2010-12-01.csv", "FAILED"),
        ("retail_2010-12-02.csv", "LOADED"),
    ]
    assert [(e.status, e.reason_code) for e in status()] == [
        ("FAILED", "LOAD_ERROR"),
        ("LOADED", None),
    ]


# --- Ticket 02：日期區間（backfill） ---------------------------------------


def test_date_range_only_processes_files_within_it(warehouse, write_batch, landing):
    for day in (1, 2, 3, 4):
        write_batch(date(2010, 12, day), [sales_row()])

    results = load(landing, date_range=(DEC_02, DEC_03))

    in_range = ["retail_2010-12-02.csv", "retail_2010-12-03.csv"]  # 頭尾兩天都包含
    assert [r.source_file for r in results] == in_range
    assert [r[0] for r in raw_rows(warehouse, "_source_file")] == in_range
    assert [e.source_file for e in status()] == in_range
