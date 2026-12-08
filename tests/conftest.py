"""共用測試環境：連接真實 Postgres 的測試資料庫，以及 fixture 批次檔產生工具。

- 測試資料庫 `retail_test`（可用 RETAIL_TEST_DB 改名）與開發用的 `retail_dw` 分開，
  測試永遠不會動到開發資料。
- 連線設定沿用 .env 的 POSTGRES_* 變數（預設 localhost:5433 retail/retail）。
- 每個用到 `warehouse` 的測試都從「完全空的資料庫」開始：Loader 的 raw / audit 與
  dbt 的各層 schema 整個刪掉。schema 與資料表由寫入的一方自己建立（誰寫入，誰定義），
  測試不預先建立任何東西。
- 同時設定 libpq 標準環境變數 PG*，讓被測程式不需要傳參數也連得到測試資料庫。
"""

from __future__ import annotations

import csv
import os
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import psycopg
import pytest

from retail_platform.source_schema import SOURCE_HEADER

# 可用 RETAIL_TEST_DB 換名字：多個 worktree 同時跑測試時，各自用自己的測試資料庫，互不覆蓋
TEST_DB = os.environ.get("RETAIL_TEST_DB", "retail_test")
LOADER_SCHEMAS = ("raw", "audit")
# dbt 每一層一個 schema；intermediate 從 Ticket 04 才會出現，刪除不存在的 schema 不會出錯
DBT_SCHEMAS = ("analytics", "staging", "intermediate", "marts")


def _settings() -> dict[str, str]:
    return {
        "host": os.environ.get("POSTGRES_HOST", "localhost"),
        "port": os.environ.get("POSTGRES_PORT", "5433"),
        "user": os.environ.get("POSTGRES_USER", "retail"),
        "password": os.environ.get("POSTGRES_PASSWORD", "retail"),
        "admin_db": os.environ.get("POSTGRES_DB", "retail_dw"),
    }


def _dsn(s: dict[str, str], dbname: str) -> str:
    return psycopg.conninfo.make_conninfo(
        host=s["host"], port=s["port"], user=s["user"], password=s["password"], dbname=dbname
    )


@pytest.fixture(scope="session")
def warehouse_dsn() -> Iterator[str]:
    """建立全新的測試資料庫，回傳它的 DSN；整個測試 session 共用。"""
    s = _settings()
    try:
        admin = psycopg.connect(_dsn(s, s["admin_db"]), autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as e:
        pytest.fail(
            f"連不到 Postgres（{s['host']}:{s['port']}）。"
            f"先執行 `docker compose up -d warehouse`。\n{e}",
            pytrace=False,
        )
    with admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {TEST_DB}")
    yield _dsn(s, TEST_DB)


@pytest.fixture
def warehouse(warehouse_dsn: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[psycopg.Connection]:
    """乾淨的測試資料庫連線（autocommit），供測試下斷言用。"""
    s = _settings()
    for key, value in {
        "PGHOST": s["host"],
        "PGPORT": s["port"],
        "PGUSER": s["user"],
        "PGPASSWORD": s["password"],
        "PGDATABASE": TEST_DB,
    }.items():
        monkeypatch.setenv(key, value)

    with psycopg.connect(warehouse_dsn, autocommit=True) as conn:
        _drop_schemas(conn, DBT_SCHEMAS)
        reset_loader_schemas(conn)
        yield conn


def reset_loader_schemas(conn: psycopg.Connection) -> None:
    """把資料庫還原成「Loader 從來沒跑過」的狀態。"""
    _drop_schemas(conn, LOADER_SCHEMAS)


def _drop_schemas(conn: psycopg.Connection, schemas: tuple[str, ...]) -> None:
    for schema in schemas:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


@pytest.fixture
def landing(tmp_path: Path) -> Path:
    path = tmp_path / "landing"
    path.mkdir()
    return path


BatchWriter = Callable[..., Path]


@pytest.fixture
def write_batch(landing: Path) -> BatchWriter:
    """在 Landing 區寫一個每日批次檔，格式與來源模擬器的輸出相同。

    write_batch(date(2010, 12, 1), [sales_row(...), ...])
    write_batch(date(2010, 12, 1), rows, header=[...])   # 模擬上游格式改變
    """

    def _write(day: date, rows: list[list[str]], header: list[str] | None = None) -> Path:
        path = landing / f"retail_{day:%Y-%m-%d}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(SOURCE_HEADER if header is None else header)
            writer.writerows(rows)
        return path

    return _write


def sales_row(
    invoice: str = "536365",
    stock_code: str = "85123A",
    description: str = "WHITE HANGING HEART T-LIGHT HOLDER",
    quantity: str = "6",
    invoice_date: str = "2010-12-01 08:26:00",
    price: str = "2.55",
    customer_id: str = "17850",
    country: str = "United Kingdom",
) -> list[str]:
    """一個原始列（全部是文字，與每日批次檔相同）。只改需要的欄位即可。"""
    return [invoice, stock_code, description, quantity, invoice_date, price, customer_id, country]
