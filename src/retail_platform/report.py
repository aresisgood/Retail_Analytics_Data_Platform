"""報表指令：把最新一次成功的 Run Summary 與 headline KPI 匯出成 Markdown。

用法：uv run python -m retail_platform.report [--output docs/run-summary.md]

README 不手寫任何資料統計數字（docs/spec.md「Run Summary」），只連結或貼上這個檔案。
數字變了就重跑 Pipeline 與這個指令，不要手改輸出的 Markdown。

只讀、不寫資料庫，也不算任何東西，只負責排版：
    - Run Summary 讀 audit.pipeline_run_summary 最新一筆 SUCCESS（失敗的那次沒有統計）
    - KPI 讀 marts.mart_kpi_overall（全期間一列）。KPI 的算式只在 dbt（macros/kpi.sql），
      這裡和 Power BI 一樣只讀結果，欄位名稱也與 mart 相同
    - 最新一次 Pipeline Run 若是 FAILED，開頭先寫一段警告：這時 marts 可能停在失敗前、
      甚至一半新一半舊，不能把「上一次成功的統計」和「現在的 marts」當成最新結果
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from retail_platform.pipeline import PROJECT_ROOT, use_dev_connection_defaults

DEFAULT_OUTPUT = PROJECT_ROOT / "docs" / "run-summary.md"

# 原因碼依 spec 的判斷順序排列（int_transactions_routed）；DUPLICATE_RECORD 另外標成 Duplicate Rows
REJECT_REASONS = (
    "MISSING_INVOICE",
    "MISSING_STOCK_CODE",
    "INVALID_DATE",
    "DUPLICATE_RECORD",
    "NON_MERCHANDISE",
    "INVALID_QUANTITY",
    "INVALID_PRICE",
)

LATEST_SUCCESS_SQL = """
    SELECT *
    FROM audit.pipeline_run_summary
    WHERE status = 'SUCCESS'
    ORDER BY run_id DESC
    LIMIT 1
"""

# 不分狀態的最新一次：用來判斷「最新那次是不是失敗了」
LATEST_RUN_SQL = """
    SELECT run_id, status, message, finished_at
    FROM audit.pipeline_run_summary
    ORDER BY run_id DESC
    LIMIT 1
"""

HEADLINE_KPI_SQL = """
    SELECT
        first_date,
        last_date,
        gross_revenue,
        cancelled_revenue,
        net_revenue,
        orders,
        aov,
        units_sold,
        identified_customers
    FROM marts.mart_kpi_overall
"""


class ReportError(RuntimeError):
    """沒有可以匯出的 Run Summary。"""


@dataclass(frozen=True)
class HeadlineKpis:
    gross_revenue: Decimal
    cancelled_revenue: Decimal
    net_revenue: Decimal
    orders: int
    aov: Decimal | None
    units_sold: int
    identified_customers: int
    first_date: date | None
    last_date: date | None


def render_markdown() -> str:
    """查詢資料庫，回傳最新 Run Summary 與 headline KPI 的 Markdown。"""
    with psycopg.connect("") as conn:
        cur = conn.cursor(row_factory=dict_row)
        summary = cur.execute(LATEST_SUCCESS_SQL).fetchone()
        if summary is None:
            raise ReportError("audit.pipeline_run_summary 沒有成功的 Pipeline Run，先執行 pipeline")
        latest = cur.execute(LATEST_RUN_SQL).fetchone()
        kpis = HeadlineKpis(**cur.execute(HEADLINE_KPI_SQL).fetchone())

    lines = [HEADER, ""]
    if latest["status"] != "SUCCESS":
        lines += _failed_run_warning(latest) + [""]
    lines += _summary_section(summary) + [""] + _kpi_section(kpis)
    return "\n".join(lines) + "\n"


HEADER = "<!-- 由 `uv run python -m retail_platform.report` 自動產生，請勿手動修改 -->"


def _failed_run_warning(latest: dict) -> list[str]:
    finished_at: datetime = latest["finished_at"]
    return [
        f"> **注意：最新一次 Pipeline Run #{latest['run_id']} 失敗**"
        f"（{finished_at:%Y-%m-%d %H:%M} UTC）：{latest['message']}",
        ">",
        "> 下方的 Run Summary 是更早那次成功的結果；KPI 讀自目前的 marts，"
        "可能停在失敗前、甚至只更新了一部分。修好問題、重跑 Pipeline 後再匯出一次。",
    ]


def _summary_section(s: dict) -> list[str]:
    finished_at: datetime = s["finished_at"]
    input_rows = s["input_rows"]

    def row(label: str, count: int) -> str:
        return f"| {label} | {_int(count)} | {_pct(Decimal(count) / input_rows)} |"

    reason_rows = [
        row(
            "Duplicate Rows（Rejected：DUPLICATE_RECORD）"
            if reason == "DUPLICATE_RECORD"
            else f"Rejected：{reason}",
            s[f"rejected_{reason.lower()}"],
        )
        for reason in REJECT_REASONS
    ]

    return [
        "### Run Summary",
        "",
        f"最新一次成功的 Pipeline Run：#{s['run_id']}，"
        f"完成於 {finished_at:%Y-%m-%d %H:%M} UTC。"
        f"本次載入 {s['files_loaded']} 個檔案、失敗 {s['files_failed']} 個、"
        f"跳過 {s['files_skipped']} 個（未變更）；以下列數為整個倉儲的累計。",
        "",
        "| 項目 | 列數 | 占 Input Rows |",
        "|---|---:|---:|",
        row("Input Rows", input_rows),
        row("Accepted Sales Lines", s["accepted_sales_lines"]),
        row("Cancellation Lines", s["cancellation_lines"]),
        row("Rejected Rows", s["rejected_rows"]),
        *reason_rows,
        row("Missing Customer Rows（標記，不是去向）", s["missing_customer_rows"]),
        "",
        "Input Rows = Accepted Sales Lines + Cancellation Lines + Rejected Rows"
        "（dbt test `assert_run_summary_rows_add_up` 把關）。",
        "",
        "| 揭露項目 | 值 |",
        "|---|---:|",
        f"| Cancellation MATCHED 比例（列數） | {_pct(s['cancellation_matched_ratio'])} |",
        f"| Cancellation MATCHED 比例（金額） | {_pct(s['cancellation_matched_amount_ratio'])} |",
        f"| 訪客交易營收占比 | {_pct(s['guest_revenue_share'])} |",
        "",
        "取消對應是推測（ADR 0004）；訪客交易計入營收、不計入客戶分析（ADR 0006）。",
    ]


def _kpi_section(k: HeadlineKpis) -> list[str]:
    return [
        "### Headline KPIs",
        "",
        f"資料期間 {_date(k.first_date)} ～ {_date(k.last_date)}；"
        "定義見 docs/spec.md 的 KPI 表，數字讀自 marts.mart_kpi_overall。",
        "",
        "| KPI | 值 |",
        "|---|---:|",
        f"| Gross Revenue | {_money(k.gross_revenue)} |",
        f"| Cancelled Revenue | {_money(k.cancelled_revenue)} |",
        f"| Net Revenue | {_money(k.net_revenue)} |",
        f"| Orders | {_int(k.orders)} |",
        f"| AOV | {_money(k.aov)} |",
        f"| Units Sold | {_int(k.units_sold)} |",
        f"| Unique Customers（已識別客戶） | {_int(k.identified_customers)} |",
    ]


# 顯示格式：千分位；金額兩位小數；比例轉成百分比兩位小數。沒有資料（NULL）顯示 —


def _int(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def _date(value: date | None) -> str:
    return "—" if value is None else f"{value:%Y-%m-%d}"


def _money(value: Decimal | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


def _pct(ratio: Decimal | None) -> str:
    return "—" if ratio is None else f"{ratio * 100:.2f}%"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="把最新 Run Summary 與 KPI 匯出成 Markdown")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="輸出的 Markdown 檔")
    args = parser.parse_args(argv)

    use_dev_connection_defaults()  # 與 pipeline 同一組開發預設值

    markdown = render_markdown()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n"：Windows 上也寫 LF，與 repo 的 .gitattributes 一致
    args.output.write_text(markdown, encoding="utf-8", newline="\n")
    print(f"已匯出 {args.output}")


if __name__ == "__main__":
    main()
