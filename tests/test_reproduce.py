"""單一指令重現（Ticket 15）的對外行為：資料目錄裡有資料集 → 印出 Run Summary。

Reviewer 在容器裡下的就是這個指令（docker compose run pipeline），所以這裡用同一個進入點
`reproduce.main()`，只把資料目錄換成 tmp_path 裡的小型合成 xlsx。
資料集已經在資料目錄裡，所以不會連網下載（真的下載只在 README 的實測步驟驗證）。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from conftest import DBT_SCHEMAS, LOADER_SCHEMAS
from test_source_simulator import S1, S2, make_xlsx, row

from retail_platform import reproduce


def write_dataset(data_dir: Path) -> None:
    """兩張工作表、兩個日期、4 列：2 筆銷售（其中 1 筆訪客）、1 筆取消、1 筆運費（拒絕）。"""
    source = data_dir / "source"
    source.mkdir(parents=True)
    make_xlsx(
        source / "online_retail_II.xlsx",
        {
            S1: [row("536365", datetime(2010, 12, 1, 8, 26))],
            S2: [
                row("536366", datetime(2010, 12, 2, 9, 0), qty=3, price=0.85, cust=None),
                row("C536379", datetime(2010, 12, 2, 10, 0), qty=-2),
                row("536367", datetime(2010, 12, 2, 11, 0), stock="POST", qty=1, price=18.0),
            ],
        },
    )


def summary_tables(output: str) -> list[str]:
    """Run Summary 裡的表格列（不含 run_id 與完成時間那一行，那兩個每次都不同）。"""
    return [line for line in output.splitlines() if line.startswith("|")]


def empty_database(conn) -> None:
    for schema in DBT_SCHEMAS + LOADER_SCHEMAS:
        conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


@pytest.mark.usefixtures("warehouse")
def test_one_command_builds_everything_and_prints_run_summary(tmp_path, capsys):
    data_dir = tmp_path / "data"
    write_dataset(data_dir)

    reproduce.main(["--data-dir", str(data_dir)])

    output = capsys.readouterr().out
    assert sorted(p.name for p in (data_dir / "landing").iterdir()) == [
        "retail_2010-12-01.csv",
        "retail_2010-12-02.csv",
    ]
    tables = summary_tables(output)
    assert "| Input Rows | 4 | 100.00% |" in tables
    assert "| Accepted Sales Lines | 2 | 50.00% |" in tables
    assert "| Cancellation Lines | 1 | 25.00% |" in tables
    assert "| Rejected：NON_MERCHANDISE | 1 | 25.00% |" in tables
    # 15.30 + 2.55 → 訪客 2.55 / 17.85
    assert "| 訪客交易營收占比 | 14.29% |" in tables
    assert "| Gross Revenue | 17.85 |" in tables


def test_rerun_from_empty_database_prints_identical_numbers(tmp_path, capsys, warehouse):
    data_dir = tmp_path / "data"
    write_dataset(data_dir)

    reproduce.main(["--data-dir", str(data_dir)])
    first = summary_tables(capsys.readouterr().out)
    empty_database(warehouse)
    reproduce.main(["--data-dir", str(data_dir)])
    second = summary_tables(capsys.readouterr().out)

    assert first
    assert second == first
