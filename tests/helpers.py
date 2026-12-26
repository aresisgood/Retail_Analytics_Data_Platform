"""測試共用的小工具：常用日期、資料庫重置、marts 快照、Run Summary 查詢。

fixture（資料庫連線、write_batch、sales_row）在 conftest.py；這裡只放「普通函式與常數」，
各測試檔用 `from helpers import ...` 匯入，不再各自複製一份。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg

CI_LANDING = Path(__file__).parent / "fixtures" / "ci_landing"

LOADER_SCHEMAS = ("raw", "audit")
# dbt 每一層一個 schema；刪除不存在的 schema 不會出錯
DBT_SCHEMAS = ("analytics", "staging", "intermediate", "marts")

# fixture 批次檔最常用的日期（2010-12-01 是週三，資料集的第一個完整月份）
DEC_01 = date(2010, 12, 1)
DEC_02 = date(2010, 12, 2)
DEC_03 = date(2010, 12, 3)


def _drop_schemas(conn: psycopg.Connection, schemas: Sequence[str]) -> None:
    for schema in schemas:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


def reset_loader_schemas(conn: psycopg.Connection) -> None:
    """把資料庫還原成「Loader 從來沒跑過」的狀態（只刪除 raw / audit）。"""
    _drop_schemas(conn, LOADER_SCHEMAS)


def reset_database(conn: psycopg.Connection) -> None:
    """清空測試資料庫裡所有 dbt 與 Loader schema，還原成完全空的狀態。"""
    _drop_schemas(conn, DBT_SCHEMAS + LOADER_SCHEMAS)


def snapshot_marts(
    conn: psycopg.Connection, exclude_columns: Sequence[str] = ()
) -> dict[str, list[tuple]]:
    """marts schema 每一張表的完整內容（每一欄、每一列），排序後才能直接比對。

    exclude_columns：比對時要排除的欄位，例如兩種跑法載入 raw 的時刻本來就不同（loaded_at）。
    """
    tables = conn.execute(
        "SELECT table_name, string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position)"
        " FROM information_schema.columns"
        " WHERE table_schema = 'marts' AND NOT (column_name = ANY(%s))"
        " GROUP BY table_name ORDER BY table_name",
        (list(exclude_columns),),
    ).fetchall()
    # 用 repr 排序：欄位裡有 NULL（None）時，tuple 之間無法直接比大小
    return {
        table: sorted(conn.execute(f"SELECT {columns} FROM marts.{table}").fetchall(), key=repr)
        for table, columns in tables
    }


def run_summaries(conn: psycopg.Connection, columns: Sequence[str]) -> list[dict]:
    """audit.pipeline_run_summary 依 run_id 排序，每一列只取指定的欄位（dict）。"""
    rows = conn.execute(
        f"SELECT {', '.join(columns)} FROM audit.pipeline_run_summary ORDER BY run_id"
    ).fetchall()
    return [dict(zip(columns, row, strict=True)) for row in rows]
