"""來源模擬器的對外行為：給定 xlsx → Landing 區產生的檔案內容。"""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pytest

from retail_platform.source_schema import SOURCE_HEADER
from retail_platform.source_simulator import simulate

S1 = "Year 2009-2010"
S2 = "Year 2010-2011"


def make_xlsx(path: Path, sheets: dict[str, list[tuple]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        ws.append(SOURCE_HEADER)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


def read_csv(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def row(invoice, day: datetime, stock="85123A", qty=6, price=2.55, cust=17850):
    return (invoice, stock, "WHITE HANGING HEART", qty, day, price, cust, "United Kingdom")


@pytest.fixture
def landing(tmp_path: Path) -> Path:
    return tmp_path / "landing"


def test_one_file_per_invoice_date_with_source_header(tmp_path, landing):
    src = make_xlsx(
        tmp_path / "src.xlsx",
        {
            S1: [
                row(1, datetime(2010, 1, 4, 9, 0)),
                row(2, datetime(2010, 1, 4, 15, 30)),
                row(3, datetime(2010, 1, 5, 10, 0)),
            ],
            S2: [],
        },
    )

    simulate(src, landing)

    files = sorted(p.name for p in landing.iterdir())
    assert files == ["retail_2010-01-04.csv", "retail_2010-01-05.csv"]
    rows = read_csv(landing / "retail_2010-01-04.csv")
    assert rows[0] == SOURCE_HEADER
    assert [r[0] for r in rows[1:]] == ["1", "2"]


def test_dates_present_in_later_sheet_are_taken_only_from_later_sheet(tmp_path, landing):
    overlap = datetime(2010, 12, 1, 8, 26)
    src = make_xlsx(
        tmp_path / "src.xlsx",
        {
            S1: [row(10, datetime(2010, 11, 30, 9, 0)), row(11, overlap)],
            S2: [row(11, overlap), row(12, datetime(2010, 12, 2, 9, 0))],
        },
    )

    simulate(src, landing)

    assert len(read_csv(landing / "retail_2010-12-01.csv")) == 1 + 1  # header + 1，不是 2
    assert len(read_csv(landing / "retail_2010-11-30.csv")) == 1 + 1


def test_duplicates_within_a_sheet_are_kept(tmp_path, landing):
    day = datetime(2010, 3, 1, 10, 0)
    src = make_xlsx(tmp_path / "src.xlsx", {S1: [row(5, day), row(5, day)], S2: []})

    simulate(src, landing)

    assert len(read_csv(landing / "retail_2010-03-01.csv")) == 1 + 2


def test_cell_values_are_written_as_source_text(tmp_path, landing):
    day = datetime(2010, 3, 1, 7, 45)
    src = make_xlsx(
        tmp_path / "src.xlsx",
        {
            S1: [
                ("C489449", 22087, " PAPER BUNTING ", -12, day, 6.95, 13085, "EIRE"),
                (489450, "POST", None, 1, day, 18.5, None, "Germany"),
            ],
            S2: [],
        },
    )

    simulate(src, landing)

    _, cancel, guest = read_csv(landing / "retail_2010-03-01.csv")
    assert cancel == [
        "C489449", "22087", " PAPER BUNTING ", "-12",
        "2010-03-01 07:45:00", "6.95", "13085", "EIRE",
    ]  # fmt: skip
    assert guest[1:3] == ["POST", ""]
    assert guest[5:7] == ["18.5", ""]


def test_date_range_limits_which_files_are_written(tmp_path, landing):
    src = make_xlsx(
        tmp_path / "src.xlsx",
        {S1: [row(i, datetime(2010, 1, d, 9, 0)) for i, d in enumerate([4, 5, 6, 7])], S2: []},
    )

    simulate(src, landing, start=date(2010, 1, 5), end=date(2010, 1, 6))

    assert sorted(p.name for p in landing.iterdir()) == [
        "retail_2010-01-05.csv",
        "retail_2010-01-06.csv",
    ]


def test_output_is_byte_identical_across_runs(tmp_path):
    src = make_xlsx(
        tmp_path / "src.xlsx",
        {S1: [row(1, datetime(2010, 1, 4, 9, 0))], S2: [row(2, datetime(2011, 1, 4, 9, 0))]},
    )

    simulate(src, tmp_path / "a")
    simulate(src, tmp_path / "b")

    for f in (tmp_path / "a").iterdir():
        assert f.read_bytes() == (tmp_path / "b" / f.name).read_bytes()


def test_unexpected_header_is_rejected(tmp_path, landing):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = S1
    ws.append(["Invoice", "StockCode"])
    wb.save(tmp_path / "bad.xlsx")

    with pytest.raises(ValueError, match="header"):
        simulate(tmp_path / "bad.xlsx", landing)
