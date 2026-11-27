"""確認測試環境本身可用：測試資料庫、schema 重置、批次檔產生工具。"""

from __future__ import annotations

import csv
import os
from datetime import date

from conftest import TEST_DB, sales_row

from retail_platform.source_schema import SOURCE_HEADER


def _loader_schemas(conn) -> set[str]:
    rows = conn.execute(
        "SELECT schema_name FROM information_schema.schemata WHERE schema_name IN ('raw', 'audit')"
    )
    return {r[0] for r in rows}


def test_warehouse_is_isolated_test_database(warehouse):
    assert warehouse.execute("SELECT current_database()").fetchone()[0] == TEST_DB
    assert os.environ["PGDATABASE"] == TEST_DB


def test_each_test_starts_without_loader_schemas(warehouse):
    assert _loader_schemas(warehouse) == set()
    warehouse.execute("CREATE SCHEMA raw")  # 故意留下殘留，下一個測試要看不到


def test_previous_test_leftovers_are_gone(warehouse):
    assert _loader_schemas(warehouse) == set()


def test_write_batch_matches_simulator_format(write_batch):
    path = write_batch(date(2010, 12, 1), [sales_row(), sales_row(customer_id="")])

    assert path.name == "retail_2010-12-01.csv"
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == SOURCE_HEADER
    assert rows[2][6] == ""
