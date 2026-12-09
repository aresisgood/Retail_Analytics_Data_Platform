-- mart_kpi_overall：整個資料期間的 headline KPI，粒度為「一列」。
-- report 指令（docs/run-summary.md）與 Executive Overview 的 KPI 卡片讀這張表。
--
-- 為什麼不直接加總 mart_kpi_monthly：
--   金額、訂單數、件數可以逐月相加，但 identified_customers 不行：同一位客戶在 12 月與 1 月
--   都有買，逐月各算一次，加起來就變兩位。所以全期間要在全部明細上重新 COUNT(DISTINCT)。
--   （訂單數其實也一樣：一張發票只有一個日期，逐月相加剛好相等，但這裡同樣直接算，不依賴這個巧合。）
--
-- 算式與 mart_kpi_monthly、mart_country 共用 macros/kpi.sql，這裡只決定「不分組」。
-- 母體：營收類含訪客交易；identified_customers 只算已識別客戶（ADR 0006）。
--
-- first_date、last_date：資料涵蓋期間（dim_date 的第一天與最後一天），讀者才知道 KPI 是哪段期間的。

with sales as (

    select
        {{ kpi_sales_measures('fact_sales', 'dim_customer') }}
    from {{ ref('fact_sales') }} as fact_sales
    inner join {{ ref('dim_customer') }} as dim_customer
        on fact_sales.customer_key = dim_customer.customer_key

),

cancellations as (

    select
        {{ kpi_cancellation_measures('fact_cancellations') }}
    from {{ ref('fact_cancellations') }} as fact_cancellations

),

period as (

    select
        min(full_date) as first_date,
        max(full_date) as last_date
    from {{ ref('dim_date') }}

),

overall as (

    -- 沒有任何銷售或取消時，sum 是 NULL；KPI 是 0，不是「不知道」
    select
        period.first_date,
        period.last_date,
        coalesce(sales.gross_revenue, 0) as gross_revenue,
        coalesce(cancellations.cancelled_revenue, 0) as cancelled_revenue,
        sales.orders,
        coalesce(sales.units_sold, 0) as units_sold,
        sales.identified_customers,
        coalesce(sales.guest_gross_revenue, 0) as guest_gross_revenue
    from period
    cross join sales
    cross join cancellations

)

select
    first_date,
    last_date,
    gross_revenue,
    cancelled_revenue,
    gross_revenue - cancelled_revenue as net_revenue,
    orders,
    {{ kpi_aov('gross_revenue', 'orders') }} as aov,
    units_sold,
    identified_customers,
    guest_gross_revenue,
    -- 訪客交易營收占比（0.1465 = 14.65%），Executive Overview 的卡片讀這欄：
    -- 讓讀者知道客戶分析（RFM、Cohort）只涵蓋其餘的營收。Power BI 只做加總，比例在這裡先算
    round(guest_gross_revenue / nullif(gross_revenue, 0), 4) as guest_gross_revenue_share
from overall
