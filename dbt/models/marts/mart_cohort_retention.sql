-- mart_cohort_retention：Cohort 留存矩陣，粒度為「一個 cohort × 首購後第幾個月」一列。
--
-- Cohort = 首購月份相同的已識別客戶（CONTEXT.md）。首購日取 dim_customer.first_purchase_date，
-- 定義只寫在維度一個地方（只看銷售明細，取消不算購買）。
-- 訪客交易不算（ADR 0006）：沒有 customer_id，無法判斷是不是同一個人回來。
-- 只有取消、沒有購買的客戶沒有首購日，不屬於任何 cohort。
--
-- 第 k 個月的留存率 = cohort 中在「首購月 + k 個月」那個月有下單的客戶數 ÷ cohort 人數。
--   - 第 0 個月就是首購月，每個人都有下單，所以一定是 100%
--   - 一個月買幾次都只算一人：問的是「還有沒有回來」，不是買了幾次
--   - 每個月看自己的，不要求連續：3 月沒來、4 月回來，4 月照樣算留存
--
-- 沒有人回來的月份也要有一列（customers = 0、留存 0%）：
-- 先用「cohort × 首購月之後的每個月」做出完整網格，再把實際有下單的人數接上去。
-- 少了這步，熱力圖會出現空格，看的人分不出是「0%」還是「沒有資料」。
--
-- is_complete_month：activity_month 這個月是否完整（dim_date）。資料最後一個月只到 12/9，
-- 那個月的留存一定偏低，Dashboard 要標示或排除，不能解讀成客戶流失。
--
-- 另一個解讀陷阱（左截斷）：資料從 2009-12-01 開始，第一個 cohort（2009-12）其實混了
-- 「更早以前就是客戶、只是資料裡第一次出現」的老客，所以它的留存明顯偏高
-- （真實資料第 1 個月 35%，其他 cohort 約 9%–32%），不能拿來當新客表現的標竿。

-- 月份一律取 dim_date.month_start（月份的算法只寫在 dim_date）

with identified_customers as (

    select
        dim_customer.customer_key,
        first_purchase_dates.month_start as cohort_month
    from {{ ref('dim_customer') }} as dim_customer
    inner join {{ ref('dim_date') }} as first_purchase_dates
        on dim_customer.first_purchase_date = first_purchase_dates.full_date

),

cohort_sizes as (

    select
        cohort_month,
        count(*) as cohort_size
    from identified_customers
    group by cohort_month

),

calendar_months as (

    select
        month_start as activity_month,
        -- 同一個月的每一天 is_complete_month 都相同，跨資料庫 macro（macros/bool_and.sql）把它收成一列
        -- （mart_kpi_monthly 用同一種寫法）
        {{ bool_and('is_complete_month') }} as is_complete_month
    from {{ ref('dim_date') }}
    group by month_start

),

monthly_buyers as (

    -- 每位客戶每個有下單的月份一列（distinct：一個月買幾次都只算一次）
    select distinct
        fact_sales.customer_key,
        dim_date.month_start as activity_month
    from {{ ref('fact_sales') }} as fact_sales
    inner join {{ ref('dim_date') }} as dim_date
        on fact_sales.date_key = dim_date.date_key
    where not fact_sales.is_guest

),

active_counts as (

    select
        identified_customers.cohort_month,
        monthly_buyers.activity_month,
        count(*) as customers
    from monthly_buyers
    inner join identified_customers
        on monthly_buyers.customer_key = identified_customers.customer_key
    group by
        identified_customers.cohort_month,
        monthly_buyers.activity_month

),

cohort_grid as (

    -- 每個 cohort 從首購月到資料最後一個月，每個月一列
    select
        cohort_sizes.cohort_month,
        cohort_sizes.cohort_size,
        calendar_months.activity_month,
        calendar_months.is_complete_month
    from cohort_sizes
    inner join calendar_months
        on calendar_months.activity_month >= cohort_sizes.cohort_month

)

select
    cohort_grid.cohort_month,
    cast({{ dbt.datediff('cohort_grid.cohort_month', 'cohort_grid.activity_month', 'month') }} as integer)
        as months_since_first,
    cohort_grid.activity_month,
    cohort_grid.cohort_size,
    coalesce(active_counts.customers, 0) as customers,
    -- numeric 相除，四捨五入到小數第 4 位（= 百分比到小數第 2 位）
    round(cast(coalesce(active_counts.customers, 0) as numeric) / cohort_grid.cohort_size, 4)
        as retention_rate,
    cohort_grid.is_complete_month
from cohort_grid
left join active_counts
    on cohort_grid.cohort_month = active_counts.cohort_month
    and cohort_grid.activity_month = active_counts.activity_month
