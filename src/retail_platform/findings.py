"""Key Findings 指令：查 marts，把數字填進 Key Findings 模板，匯出成 Markdown。

用法：uv run python -m retail_platform.findings [--output docs/key-findings.md]

分工（Ticket 13，「所有數字都能追溯到 marts 查詢」）：
    - 文字（結論、建議行動）寫在模板 docs/key-findings.template.md，由作者撰寫與修改
    - 數字只來自這裡的 SQL，模板裡用 {{ 名稱 }} 引用，不准手寫：
      模板出現百分比、千分位數字或小數時直接報錯（_reject_handwritten_numbers）
    - 每個 SQL 只讀 marts，回傳一列；欄位名稱就是模板的 {{ 名稱 }}，
      名稱的結尾決定顯示格式（見 _format）
    - 比較型的數字排除不完整期間：資料起始月（2009-12，新客混著老客）的 cohort、
      最後一個不完整月份（2011-12）、取消分析的 warmup 期間

數字變了就重跑 Pipeline 與這個指令，不要手改輸出的 Markdown。
"""

from __future__ import annotations

import argparse
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from retail_platform.pipeline import PROJECT_ROOT, use_dev_connection_defaults

DEFAULT_TEMPLATE = PROJECT_ROOT / "docs" / "key-findings.template.md"
DEFAULT_OUTPUT = PROJECT_ROOT / "docs" / "key-findings.md"

# 旺季月份（9–11 月）：第 5 題的 MONTH_OF_YEAR 與逐月 MoM 看得出來，第 2 題拿它分組比較
PEAK_MONTHS = "(9, 10, 11)"

# --- 第 1 題：營收集中度與流失風險（mart_customer_rfm，已識別客戶） ---
# 名次與十分位在 mart 上（net_revenue_rank、net_revenue_decile），Dashboard 的客戶營收分布讀同兩欄：
# decile ≤ 2 恰好是名次 ≤ ceil(人數 × 0.2) 的客戶，兩邊的「前 20%」一定是同一群人
Q1_CUSTOMER_CONCENTRATION = """
    WITH ranked AS (
        SELECT
            *,
            count(*) OVER () AS customer_total,
            sum(net_revenue) OVER () AS net_total
        FROM marts.mart_customer_rfm
    )
    SELECT
        max(reference_date) AS rfm_reference_date,
        count(*) AS identified_customers_count,
        count(*) FILTER (WHERE net_revenue_decile <= 2) AS top20_customers_count,
        sum(net_revenue) FILTER (WHERE net_revenue_decile <= 2)
            / nullif(max(net_total), 0) AS top20_net_revenue_share,
        count(*) FILTER (WHERE net_revenue_rank <= ceil(customer_total * 0.01))
            AS top1_customers_count,
        sum(net_revenue) FILTER (WHERE net_revenue_rank <= ceil(customer_total * 0.01))
            / nullif(max(net_total), 0) AS top1_net_revenue_share,
        count(*) FILTER (WHERE segment = 'VIP') AS vip_count,
        count(*) FILTER (WHERE segment = 'VIP')::numeric / nullif(count(*), 0)
            AS vip_customer_share,
        sum(net_revenue) FILTER (WHERE segment = 'VIP') / nullif(max(net_total), 0)
            AS vip_net_revenue_share,
        count(*) FILTER (WHERE segment = 'At Risk') AS at_risk_count,
        sum(net_revenue) FILTER (WHERE segment = 'At Risk') / nullif(max(net_total), 0)
            AS at_risk_net_revenue_share,
        -- At Risk = R ≤ 2 且 F ≥ 3；再加上 M ≥ 4，就是「曾經是 VIP／Loyal 等級、最近沒來」的客戶
        count(*) FILTER (WHERE segment = 'At Risk' AND m_score >= 4)
            AS at_risk_high_value_count,
        sum(net_revenue) FILTER (WHERE segment = 'At Risk' AND m_score >= 4)
            AS at_risk_high_value_net_revenue_amount,
        min(recency_days) FILTER (WHERE r_score <= 2) AS low_recency_min_days
    FROM ranked
"""

# --- 第 2 題：回購與留存（mart_cohort_retention、mart_repeat_purchase） ---
# 排除資料起始月的 cohort：2009-12 的「新客」其實混著資料開始前就有的老客
Q2_MONTH_ONE_RETENTION = f"""
    WITH month_one AS (
        SELECT
            cohort_month,
            cohort_size,
            customers,
            customers::numeric / nullif(cohort_size, 0) AS rate,
            extract(month FROM cohort_month + interval '1 month') IN {PEAK_MONTHS}
                AS next_month_is_peak
        FROM marts.mart_cohort_retention
        WHERE months_since_first = 1
          AND is_complete_month
          AND cohort_month > (SELECT min(cohort_month) FROM marts.mart_cohort_retention)
    )
    SELECT
        count(*) AS month1_cohort_count,
        sum(customers)::numeric / nullif(sum(cohort_size), 0) AS month1_retention_rate,
        sum(customers) FILTER (WHERE next_month_is_peak)::numeric
            / nullif(sum(cohort_size) FILTER (WHERE next_month_is_peak), 0)
            AS month1_retention_before_peak_rate,
        sum(customers) FILTER (WHERE NOT next_month_is_peak)::numeric
            / nullif(sum(cohort_size) FILTER (WHERE NOT next_month_is_peak), 0)
            AS month1_retention_other_rate,
        (array_agg(cohort_month ORDER BY rate DESC, cohort_month))[1] AS best_month1_cohort_month,
        max(rate) AS best_month1_cohort_rate,
        (array_agg(cohort_month ORDER BY rate, cohort_month))[1] AS worst_month1_cohort_month,
        min(rate) AS worst_month1_cohort_rate
    FROM month_one
"""

# 旺季首購的 cohort：第 3 個月與第 12 個月（隔年旺季）的留存。只取第 12 個月已完整的 cohort
Q2_PEAK_COHORTS = f"""
    WITH mature AS (
        SELECT cohort_month
        FROM marts.mart_cohort_retention
        WHERE months_since_first = 12
          AND is_complete_month
          AND cohort_month > (SELECT min(cohort_month) FROM marts.mart_cohort_retention)
    ),
    peak_cohorts AS (
        SELECT r.*
        FROM marts.mart_cohort_retention AS r
        JOIN mature USING (cohort_month)
        WHERE extract(month FROM r.cohort_month) IN {PEAK_MONTHS}
    )
    SELECT
        count(DISTINCT cohort_month) AS peak_cohort_count,
        min(cohort_month) AS peak_cohort_first_month,
        max(cohort_month) AS peak_cohort_last_month,
        sum(customers) FILTER (WHERE months_since_first = 3)::numeric
            / nullif(sum(cohort_size) FILTER (WHERE months_since_first = 3), 0)
            AS peak_cohort_month3_rate,
        sum(customers) FILTER (WHERE months_since_first = 12)::numeric
            / nullif(sum(cohort_size) FILTER (WHERE months_since_first = 12), 0)
            AS peak_cohort_month12_rate
    FROM peak_cohorts
"""

# 回購率只看觀察期滿 12 個月的 cohort：越晚首購，觀察期越短，回購率天生偏低
# （mart_repeat_purchase 計算的是整個資料期間是否回購，不限首購後一年內）
Q2_REPEAT_PURCHASE = """
    WITH mature AS (
        SELECT cohort_month
        FROM marts.mart_cohort_retention
        WHERE months_since_first = 12
          AND is_complete_month
          AND cohort_month > (SELECT min(cohort_month) FROM marts.mart_cohort_retention)
    )
    SELECT
        count(*) AS mature_cohort_count,
        sum(repeat_customers)::numeric / nullif(sum(new_customers), 0)
            AS mature_repeat_purchase_rate
    FROM marts.mart_repeat_purchase
    JOIN mature USING (cohort_month)
"""

# --- 第 3 題：商品組合（mart_product_abc） ---
Q3_PRODUCT_ABC = """
    SELECT
        count(*) AS sku_count,
        count(*) FILTER (WHERE abc_class = 'A') AS a_sku_count,
        count(*) FILTER (WHERE abc_class = 'A')::numeric / nullif(count(*), 0) AS a_sku_share,
        sum(gross_revenue) FILTER (WHERE abc_class = 'A') / nullif(sum(gross_revenue), 0)
            AS a_gross_revenue_share,
        count(*) FILTER (WHERE abc_class = 'B') AS b_sku_count,
        sum(gross_revenue) FILTER (WHERE abc_class = 'B') / nullif(sum(gross_revenue), 0)
            AS b_gross_revenue_share,
        count(*) FILTER (WHERE abc_class = 'C') AS c_sku_count,
        count(*) FILTER (WHERE abc_class = 'C')::numeric / nullif(count(*), 0) AS c_sku_share,
        sum(gross_revenue) FILTER (WHERE abc_class = 'C') / nullif(sum(gross_revenue), 0)
            AS c_gross_revenue_share,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY gross_revenue)
            FILTER (WHERE abc_class = 'C') AS c_median_gross_revenue_amount,
        count(*) FILTER (WHERE abc_class = 'C' AND orders <= 5) AS c_low_order_sku_count,
        -- 依 Gross 分級的盲點：營收被一張大單撐起來、之後又被取消一半以上的 A 級商品
        count(*) FILTER (WHERE abc_class = 'A' AND cancellation_rate >= 0.5)
            AS a_mostly_cancelled_sku_count
    FROM marts.mart_product_abc
"""

# --- 第 4 題：取消與退貨（mart_kpi_overall、fact_cancellations、mart_cancellation_analysis、
#     mart_country、mart_product_abc） ---
# 「整張作廢的大單」：取消金額最大的兩張取消發票，都是下單當天整張取消（ADR 0004）
Q4_CANCELLATION_OVERVIEW = """
    WITH big_invoices AS (
        SELECT invoice_no, sum(cancelled_amount) AS amount
        FROM marts.fact_cancellations
        GROUP BY invoice_no
        ORDER BY amount DESC, invoice_no
        LIMIT 2
    )
    SELECT
        o.cancelled_revenue / nullif(o.gross_revenue, 0) AS overall_cancellation_rate,
        (SELECT sum(amount) FROM big_invoices) / nullif(o.cancelled_revenue, 0)
            AS top2_invoices_cancelled_share,
        (o.cancelled_revenue - coalesce((SELECT sum(amount) FROM big_invoices), 0))
            / nullif(o.gross_revenue, 0) AS without_top2_cancellation_rate
    FROM marts.mart_kpi_overall AS o
"""

Q4_DAYS_TO_CANCEL = """
    WITH analysis AS (
        SELECT * FROM marts.mart_cancellation_analysis WHERE NOT is_in_warmup_period
    )
    SELECT
        count(*) FILTER (WHERE days_to_cancel = 0)::numeric / nullif(count(*), 0)
            AS same_day_line_share,
        sum(cancelled_amount) FILTER (WHERE days_to_cancel = 0)
            / nullif(sum(cancelled_amount), 0) AS same_day_amount_share,
        count(*) FILTER (WHERE match_status = 'UNMATCHED')::numeric / nullif(count(*), 0)
            AS after_warmup_unmatched_share,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY days_to_cancel)
            FILTER (WHERE match_status = 'MATCHED') AS matched_median_days,
        percentile_cont(0.75) WITHIN GROUP (ORDER BY days_to_cancel)
            FILTER (WHERE match_status = 'MATCHED') AS matched_p75_days,
        avg((days_to_cancel <= 30)::int) FILTER (WHERE match_status = 'MATCHED')
            AS within_30_days_share
    FROM analysis
"""

# 國家：只比營收前六大的市場，小國家幾筆取消就能讓取消率失真
Q4_COUNTRY = """
    WITH top_markets AS (
        SELECT * FROM marts.mart_country ORDER BY gross_revenue DESC, country LIMIT 6
    )
    SELECT
        (array_agg(country ORDER BY cancellation_rate DESC, country))[1]
            AS top_cancel_country_name,
        max(cancellation_rate) AS top_cancel_country_rate,
        max(cancellation_rate) FILTER (WHERE country = 'United Kingdom') AS uk_cancellation_rate,
        max(gross_revenue_share) FILTER (WHERE country = 'United Kingdom')
            AS uk_gross_revenue_share
    FROM top_markets
"""

# 商品：扣掉兩張整張作廢的大單後，營收至少 10,000 的商品裡取消率最高的
Q4_PRODUCT = """
    WITH big_invoices AS (
        SELECT invoice_no
        FROM marts.fact_cancellations
        GROUP BY invoice_no
        ORDER BY sum(cancelled_amount) DESC, invoice_no
        LIMIT 2
    ),
    cancelled AS (
        SELECT stock_code, sum(cancelled_amount) AS amount
        FROM marts.mart_cancellation_analysis
        WHERE invoice_no NOT IN (SELECT invoice_no FROM big_invoices)
        GROUP BY stock_code
    ),
    rated AS (
        SELECT p.product_name, p.gross_revenue, c.amount / p.gross_revenue AS rate
        FROM marts.mart_product_abc AS p
        JOIN cancelled AS c USING (stock_code)
        WHERE p.gross_revenue >= 10000
    )
    SELECT
        (array_agg(product_name ORDER BY rate DESC, product_name))[1]
            AS top_cancel_product_name,
        max(rate) AS top_cancel_product_rate
    FROM rated
"""

# --- 第 5 題：檔期與時段（mart_kpi_monthly、mart_time_patterns） ---
# 旺季占比只看「12 個月都完整」的年份（真實資料只有 2010）
Q5_SEASON = f"""
    WITH complete_years AS (
        SELECT year
        FROM marts.mart_kpi_monthly
        GROUP BY year
        HAVING count(*) FILTER (WHERE is_complete_month) = 12
    ),
    months AS (
        SELECT * FROM marts.mart_kpi_monthly WHERE year = (SELECT min(year) FROM complete_years)
    ),
    month_of_year AS (
        SELECT * FROM marts.mart_time_patterns WHERE pattern_type = 'MONTH_OF_YEAR'
    )
    SELECT
        (SELECT min(year) FROM complete_years)::text AS complete_year_label,
        sum(gross_revenue) FILTER (WHERE month IN {PEAK_MONTHS}) / nullif(sum(gross_revenue), 0)
            AS complete_year_peak_share,
        (SELECT min(mom_growth) FROM marts.mart_kpi_monthly WHERE month = 9 AND is_complete_month)
            AS september_min_mom_rate,
        (SELECT period_label FROM month_of_year
            ORDER BY avg_gross_revenue_per_trading_day DESC NULLS LAST LIMIT 1) AS top_month_label,
        (SELECT max(avg_gross_revenue_per_trading_day) FROM month_of_year)
            / nullif(
                (SELECT sum(gross_revenue) / nullif(sum(trading_days), 0) FROM month_of_year), 0
            ) - 1 AS top_month_uplift_rate
    FROM months
"""

Q5_WEEK_AND_HOUR = """
    WITH weekday AS (
        SELECT * FROM marts.mart_time_patterns WHERE pattern_type = 'DAY_OF_WEEK'
    ),
    hour AS (
        SELECT * FROM marts.mart_time_patterns WHERE pattern_type = 'HOUR'
    )
    SELECT
        (SELECT period_label FROM weekday
            ORDER BY avg_gross_revenue_per_trading_day DESC NULLS LAST LIMIT 1)
            AS top_weekday_label,
        (SELECT max(avg_gross_revenue_per_trading_day) FROM weekday) AS top_weekday_avg_amount,
        (SELECT avg_gross_revenue_per_trading_day FROM weekday WHERE period_label = 'Sunday')
            AS sunday_avg_amount,
        (SELECT avg_gross_revenue_per_trading_day FROM weekday WHERE period_label = 'Sunday')
            / nullif((SELECT max(avg_gross_revenue_per_trading_day) FROM weekday), 0)
            AS sunday_vs_top_weekday_share,
        (SELECT calendar_days FROM weekday WHERE period_label = 'Saturday')
            AS saturday_calendar_count,
        (SELECT trading_days FROM weekday WHERE period_label = 'Saturday')
            AS saturday_trading_count,
        (SELECT sum(gross_revenue_share) FROM hour WHERE period_value BETWEEN 10 AND 15)
            AS core_hours_share,
        (SELECT period_label FROM hour ORDER BY gross_revenue DESC LIMIT 1) AS peak_hour_label,
        (SELECT max(gross_revenue_share) FROM hour) AS peak_hour_share,
        (SELECT sum(gross_revenue_share) FROM hour WHERE period_value >= 18) AS evening_share
"""

QUERIES = (
    Q1_CUSTOMER_CONCENTRATION,
    Q2_MONTH_ONE_RETENTION,
    Q2_PEAK_COHORTS,
    Q2_REPEAT_PURCHASE,
    Q3_PRODUCT_ABC,
    Q4_CANCELLATION_OVERVIEW,
    Q4_DAYS_TO_CANCEL,
    Q4_COUNTRY,
    Q4_PRODUCT,
    Q5_SEASON,
    Q5_WEEK_AND_HOUR,
)

HEADER = (
    "<!-- 由 `uv run python -m retail_platform.findings` 自動產生，請勿手動修改。"
    "文字改 docs/key-findings.template.md，數字改 src/retail_platform/findings.py 的 SQL -->"
)

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
# 模板裡不准手寫的數字：百分比、千分位、小數（「R ≤ 2」「9–11 月」「10:00」這類規則與標籤不算）
HANDWRITTEN_NUMBER = re.compile(r"\d+(?:\.\d+)?\s*%|\d{1,3}(?:,\d{3})+|\d+\.\d+")


class FindingsError(RuntimeError):
    """模板與查詢結果對不上，或模板裡有手寫數字。"""


def collect_metrics(conn: psycopg.Connection) -> dict[str, object]:
    """執行每個查詢，把各自那一列的欄位合併成一個 dict（名稱不可重複）。"""
    metrics: dict[str, object] = {}
    cur = conn.cursor(row_factory=dict_row)
    for sql in QUERIES:
        row = cur.execute(sql).fetchone()
        duplicated = metrics.keys() & row.keys()
        if duplicated:
            raise FindingsError(f"指標名稱重複：{sorted(duplicated)}")
        metrics.update(row)
    return metrics


def render(template: str, metrics: dict[str, object]) -> str:
    """把模板的 {{ 名稱 }} 換成格式化後的數字。

    名稱不存在、指標沒被模板用到、模板裡有手寫數字，都直接報錯：
    前兩種代表 SQL 和文字已經對不上，最後一種違反「數字只來自 marts」。
    """
    template = _strip_comments(template)
    handwritten = HANDWRITTEN_NUMBER.findall(PLACEHOLDER.sub("", template))
    if handwritten:
        raise FindingsError(f"模板裡有手寫數字，請改成 {{{{ 名稱 }}}}：{handwritten}")

    used = set(PLACEHOLDER.findall(template))
    unknown = used - metrics.keys()
    if unknown:
        raise FindingsError(f"模板引用了不存在的指標：{sorted(unknown)}")
    unused = metrics.keys() - used
    if unused:
        raise FindingsError(f"這些指標沒有出現在模板裡，刪掉 SQL 欄位或補進文字：{sorted(unused)}")

    filled = PLACEHOLDER.sub(lambda m: _format(m.group(1), metrics[m.group(1)]), template)
    return f"{HEADER}\n\n{filled.strip()}\n"


def _strip_comments(text: str) -> str:
    """模板的 HTML 註解是寫給作者的說明，不輸出、也不檢查手寫數字。"""
    return re.sub(r"<!--.*?-->\s*", "", text, flags=re.DOTALL)


def _format(name: str, value: object) -> str:
    """依名稱結尾決定格式；沒有資料（NULL）顯示 —。"""
    if value is None:
        return "—"
    if name.endswith(("_share", "_rate")):
        return f"{Decimal(str(value)) * 100:.2f}%"
    if name.endswith("_amount"):
        return f"{Decimal(str(value)):,.0f}"
    if name.endswith(("_count", "_days")):
        return f"{round(Decimal(str(value))):,}"
    if name.endswith("_month"):
        assert isinstance(value, date)
        return f"{value:%Y-%m}"
    if name.endswith("_date"):
        assert isinstance(value, date)
        return f"{value:%Y-%m-%d}"
    if name.endswith(("_name", "_label")):
        return str(value)
    raise FindingsError(f"指標 {name} 的結尾無法決定顯示格式")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="把 Key Findings 的數字填進模板，匯出 Markdown")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="Key Findings 模板")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="輸出的 Markdown 檔")
    args = parser.parse_args(argv)

    use_dev_connection_defaults()  # 與 pipeline 同一組開發預設值

    with psycopg.connect("") as conn:
        metrics = collect_metrics(conn)
    markdown = render(args.template.read_text(encoding="utf-8"), metrics)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown, encoding="utf-8", newline="\n")
    print(f"已匯出 {args.output}")


if __name__ == "__main__":
    main()
