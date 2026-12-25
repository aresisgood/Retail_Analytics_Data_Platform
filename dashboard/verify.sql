-- Dashboard 數字核對：每段查詢對應 Dashboard 上的一張圖，結果應與圖上的數字完全相同。
-- 只讀 marts，篩選條件與 dashboard/README.md 各圖的設定一致。
-- 執行（PowerShell，需 warehouse 正在執行）：
--   Get-Content dashboard/verify.sql | docker exec -i retail_warehouse psql -U retail -d retail_dw

\echo '=== 1-1 KPI 卡片（mart_kpi_overall）'
SELECT first_date, last_date, net_revenue, orders, identified_customers, aov,
       guest_gross_revenue_share
FROM marts.mart_kpi_overall;

\echo '=== 1-1 MoM 卡片：最後一個完整月份'
SELECT month_start, net_revenue, mom_growth
FROM marts.mart_kpi_monthly
WHERE is_complete_month
ORDER BY month_start DESC
LIMIT 1;

\echo '=== 1-2 月營收趨勢（不完整月份）'
SELECT month_start, net_revenue, month_status
FROM marts.mart_kpi_monthly
WHERE month_status = 'Incomplete month';

\echo '=== 1-3 國家別營收 Top 10'
SELECT gross_revenue_rank, country, gross_revenue, gross_revenue_share, aov
FROM marts.mart_country
WHERE gross_revenue_rank <= 10
ORDER BY gross_revenue_rank;

\echo '=== 1-4 Net Revenue Top 10 商品（扣掉取消）'
SELECT stock_code, product_name, net_revenue
FROM marts.mart_product_abc
ORDER BY net_revenue DESC, stock_code
LIMIT 10;

\echo '=== 2-1 RFM 分群'
SELECT segment, count(*) AS customers, sum(net_revenue) AS net_revenue
FROM marts.mart_customer_rfm
GROUP BY segment
ORDER BY customers DESC;

\echo '=== 2-2 Cohort 留存（以 2010-12 cohort 為例，只含完整月份）'
SELECT months_since_first, customers, retention_rate
FROM marts.mart_cohort_retention
WHERE cohort_month = '2010-12-01' AND is_complete_month AND months_since_first >= 1
ORDER BY months_since_first;

\echo '=== 2-3 各首購月份回購率（排除資料起始月 2009-12）'
SELECT cohort_month, new_customers, repeat_customers, repeat_purchase_rate
FROM marts.mart_repeat_purchase
WHERE cohort_month > '2009-12-01'
ORDER BY cohort_month;

\echo '=== 2-4 客戶營收分布：各十分位占全體 Net Revenue 的比例'
SELECT net_revenue_decile,
       count(*) AS customers,
       round(sum(net_revenue) / sum(sum(net_revenue)) OVER (), 4) AS net_revenue_share
FROM marts.mart_customer_rfm
GROUP BY net_revenue_decile
ORDER BY net_revenue_decile;

\echo '=== 2-5 客戶數 Top 10 國家'
SELECT country, identified_customers
FROM marts.mart_country
ORDER BY identified_customers DESC, country
LIMIT 10;

\echo '=== 3-1 ABC 分級：商品數占比與營收占比'
SELECT abc_class,
       count(*) AS products,
       round(count(*)::numeric / sum(count(*)) OVER (), 4) AS product_share,
       round(sum(gross_revenue) / sum(sum(gross_revenue)) OVER (), 4) AS gross_revenue_share
FROM marts.mart_product_abc
GROUP BY abc_class
ORDER BY abc_class;

\echo '=== 3-2 淨銷售數量 Top 10 商品（扣掉取消）'
SELECT stock_code, product_name, net_units_sold
FROM marts.mart_product_abc
ORDER BY net_units_sold DESC, stock_code
LIMIT 10;

\echo '=== 3-3 星期 × 小時熱力圖：訂單最多的 5 格'
SELECT day_name, hour_label, orders
FROM marts.mart_weekday_hour
ORDER BY orders DESC, day_of_week, transaction_hour
LIMIT 5;

\echo '=== 3-4 季節性：各月份平均每營業日營收'
SELECT period_label, avg_gross_revenue_per_trading_day
FROM marts.mart_time_patterns
WHERE pattern_type = 'MONTH_OF_YEAR'
ORDER BY period_value;

\echo '=== 3-5 前六大市場的取消率'
SELECT country, cancellation_rate
FROM marts.mart_country
WHERE gross_revenue_rank <= 6
ORDER BY cancellation_rate DESC, country;

\echo '=== 3-6 取消金額 Top 10 商品（排除取消金額最大的兩張整單作廢發票）'
WITH big_invoices AS (
    SELECT invoice_no
    FROM marts.mart_cancellation_analysis
    GROUP BY invoice_no
    ORDER BY sum(cancelled_amount) DESC, invoice_no
    LIMIT 2
)
SELECT (SELECT string_agg(invoice_no, ', ' ORDER BY invoice_no) FROM big_invoices)
           AS excluded_invoices,
       product_name,
       sum(cancelled_amount) AS cancelled_amount
FROM marts.mart_cancellation_analysis
WHERE invoice_no NOT IN (SELECT invoice_no FROM big_invoices)
GROUP BY product_name
ORDER BY cancelled_amount DESC, product_name
LIMIT 10;

\echo '=== 3-7 取消距下單天數（排除 warmup 期間）'
SELECT days_to_cancel_bucket,
       sum(cancelled_amount) AS cancelled_amount,
       round(sum(cancelled_amount) / sum(sum(cancelled_amount)) OVER (), 4) AS amount_share
FROM marts.mart_cancellation_analysis
WHERE NOT is_in_warmup_period
GROUP BY days_to_cancel_bucket, days_to_cancel_bucket_order
ORDER BY days_to_cancel_bucket_order;
