"""Pipeline Run：Loader 載入 Landing 區的每日批次檔 → dbt build。

用法：
    uv run python -m retail_platform.pipeline [--landing data/landing] \
        [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--full-refresh]

--start / --end 皆含頭尾，只載入指定日期區間的每日批次檔（區間外檔案不處理、不出現在結果中）；
只指定其一時為單邊開放區間（只給 --start 則載入該日起全部檔案；只給 --end 則載入至該日為止
全部檔案），與 source_simulator.py 的行為一致。兩者皆省略時載入 Landing 區全部檔案。

最後一步寫入 Run Summary（audit.pipeline_run_summary，見 run_summary.py）：
成功與失敗都會留下一列，失敗時同時丟出 PipelineError。

連線：Loader 與 dbt 都讀 libpq 標準環境變數（PG*），而且只在 run() 這一處補上
開發預設值，兩個步驟一定連到同一個資料庫。測試由 conftest 先設好 PG*，預設值不會蓋掉它。
"""

from __future__ import annotations

import argparse
import os
import re
from datetime import UTC, date, datetime
from pathlib import Path

from dbt.cli.main import dbtRunner

from retail_platform import run_summary
from retail_platform.loader import FileResult, LoadStatus, load

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DBT_DIR = PROJECT_ROOT / "dbt"
DEFAULT_LANDING = PROJECT_ROOT / "data" / "landing"

# 與 .env.example / docker-compose.yml 一致的開發預設值
DEV_CONNECTION_DEFAULTS = {
    "PGHOST": "localhost",
    "PGPORT": "5433",
    "PGUSER": "retail",
    "PGPASSWORD": "retail",
    "PGDATABASE": "retail_dw",
}
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


class PipelineError(RuntimeError):
    """Pipeline Run 中某個步驟失敗。"""


def run(
    landing_dir: Path,
    *,
    full_refresh: bool = False,
    date_range: tuple[date, date] | None = None,
) -> list[FileResult]:
    """執行一次 Pipeline Run，回傳 Loader 對每個檔案的處理結果。

    不論成功或失敗，都在 audit.pipeline_run_summary 新增恰好一列 Run Summary
    （一次呼叫 = 一次嘗試 = 一列，docs/spec.md「Run Summary」）。

    date_range 為 (起日, 迄日)（頭尾皆包含），僅載入區間內的每日批次檔，區間外檔案不處理、
    不出現在回傳結果中；None 表示處理 Landing 區全部每日批次檔。起始日晚於結束日時丟出
    ValueError（不執行載入、不寫入 Run Summary）。

    full_refresh=True 時，incremental 的 fact（fact_sales、fact_cancellations）不接著上次的結果
    往下做，而是丟掉重建，從 raw 完整算一次（dbt 的 --full-refresh，Ticket 07）。
    用在規則或欄位改變之後，或懷疑 incremental 結果有誤、想對照時。raw 不受影響。

    dbt build 失敗（模型錯誤或 data test 未通過）時丟出 PipelineError。
    """
    if date_range is not None:
        start, end = date_range
        if start > end:
            raise ValueError(f"date_range 起始日（{start}）不能晚於結束日（{end}）")

    use_dev_connection_defaults()

    started_at = datetime.now(UTC)
    results = load(landing_dir, date_range=date_range)
    try:
        dbt_build(full_refresh=full_refresh)
    except PipelineError as error:
        run_summary.record(started_at, results, failure=str(error))
        raise

    run_summary.record(started_at, results)
    return results


def use_dev_connection_defaults() -> None:
    """沒設定的 PG* 環境變數補上開發預設值；已設定的（測試、容器）不會被蓋掉。"""
    for name, value in DEV_CONNECTION_DEFAULTS.items():
        os.environ.setdefault(name, value)


def dbt_build(*, full_refresh: bool = False) -> None:
    """執行一次 dbt build（seeds、models、data tests、unit tests）。

    失敗時丟出 PipelineError，訊息就是寫進 Run Summary 的失敗原因。
    run() 與每日 DAG 的 dbt build task（daily.build_day）共用這一個進入點。
    """
    args = ["build", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    if full_refresh:
        args.append("--full-refresh")
    build = dbtRunner().invoke(args)
    if not build.success:
        reason = build.exception or "有模型或 data test 未通過，詳見上方 dbt 輸出"
        raise PipelineError(f"dbt build 失敗：{reason}")


def _parse_iso_date(value: str) -> date:
    """驗證並解析嚴格 YYYY-MM-DD 格式的日期（排除 20101201 等其他 ISO 變體）。"""
    if not ISO_DATE_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(f"日期格式須為 YYYY-MM-DD：{value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"無效日期（格式須為 YYYY-MM-DD）：{value!r}") from error


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="執行一次 Pipeline Run（Loader → dbt build）")
    parser.add_argument("--landing", type=Path, default=DEFAULT_LANDING, help="Landing 區目錄")
    parser.add_argument(
        "--start",
        type=_parse_iso_date,
        metavar="YYYY-MM-DD",
        help="只載入此日期（含）之後的每日批次檔；省略時不設起日下限",
    )
    parser.add_argument(
        "--end",
        type=_parse_iso_date,
        metavar="YYYY-MM-DD",
        help="只載入此日期（含）之前的每日批次檔；省略時不設迄日上限",
    )
    parser.add_argument(
        "--full-refresh",
        action="store_true",
        help="incremental fact 從 raw 完整重建（規則或欄位改變後使用）",
    )
    args = parser.parse_args(argv)

    if args.start is not None and args.end is not None and args.start > args.end:
        parser.error(f"--start（{args.start}）不能晚於 --end（{args.end}）")

    date_range: tuple[date, date] | None = None
    if args.start is not None or args.end is not None:
        date_range = (args.start or date.min, args.end or date.max)

    for result in run(args.landing, full_refresh=args.full_refresh, date_range=date_range):
        if result.status != LoadStatus.SKIPPED:
            print(f"{result.source_file}  {result.status}  rows={result.row_count}")


if __name__ == "__main__":
    main()
