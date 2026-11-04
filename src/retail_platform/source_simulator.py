"""來源模擬器（Source Simulator）：把 UCI Online Retail II 的 xlsx 切成每日批次檔。

一次性工具，不屬於 Pipeline（見 CONTEXT.md、docs/spec.md 模組 1）。
只負責切檔與把儲存格原樣轉成文字，不做任何清理。

用法：
    uv run python -m retail_platform.source_simulator \
        --source data/source/online_retail_II.xlsx --landing data/landing \
        [--start 2009-12-01] [--end 2010-01-31]
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import openpyxl

SOURCE_HEADER = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]
DATE_COLUMN = SOURCE_HEADER.index("InvoiceDate")
FILE_PATTERN = "retail_{:%Y-%m-%d}.csv"


def to_text(value: object) -> str:
    """儲存格值 → 來源文字。不做 trim、不做型別修正。"""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def read_sheets(source: Path) -> list[tuple[str, dict[date, list[list[str]]]]]:
    """依工作表順序回傳 [(sheet 名稱, {日期: [列, ...]})]，列序維持原始順序。"""
    wb = openpyxl.load_workbook(source, read_only=True, data_only=True)
    try:
        result = []
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            header = [to_text(v) for v in next(rows, ())]
            if header != SOURCE_HEADER:
                raise ValueError(f"Unexpected header in sheet {ws.title!r}: {header}")
            by_date: dict[date, list[list[str]]] = defaultdict(list)
            for values in rows:
                if all(v is None for v in values):
                    continue
                invoice_date = values[DATE_COLUMN]
                if not isinstance(invoice_date, datetime):
                    raise ValueError(
                        f"Sheet {ws.title!r}: InvoiceDate is not a datetime: {invoice_date!r}"
                    )
                by_date[invoice_date.date()].append([to_text(v) for v in values])
            result.append((ws.title, by_date))
        return result
    finally:
        wb.close()


def assemble(sheets: list[tuple[str, dict[date, list[list[str]]]]]) -> dict[date, list[list[str]]]:
    """工作表重疊規則：同一個日期出現在多張表時，只取最後面那張表。"""
    days: dict[date, list[list[str]]] = {}
    for _, by_date in sheets:
        days.update(by_date)  # 後面的工作表覆蓋前面的
    return days


def write_day(landing: Path, day: date, rows: list[list[str]]) -> Path:
    target = landing / FILE_PATTERN.format(day)
    tmp = target.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(SOURCE_HEADER)
        writer.writerows(rows)
    tmp.replace(target)  # 寫完整才出現在 Landing 區，Loader 不會讀到半個檔
    return target


def simulate(
    source: Path,
    landing: Path,
    start: date | None = None,
    end: date | None = None,
) -> list[Path]:
    """產生 [start, end] 區間內的每日批次檔（含頭尾），回傳寫出的檔案路徑。"""
    days = assemble(read_sheets(source))
    landing.mkdir(parents=True, exist_ok=True)
    written = []
    for day in sorted(days):
        if (start and day < start) or (end and day > end):
            continue
        written.append(write_day(landing, day, days[day]))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=Path("data/source/online_retail_II.xlsx"))
    parser.add_argument("--landing", type=Path, default=Path("data/landing"))
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args(argv)

    written = simulate(args.source, args.landing, args.start, args.end)
    print(f"Wrote {len(written)} daily batch files to {args.landing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
