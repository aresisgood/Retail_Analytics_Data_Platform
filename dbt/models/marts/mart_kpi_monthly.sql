-- mart_kpi_monthly：月度 KPI，粒度為「一個月一列」。Executive Overview 的 KPI 卡片與月營收趨勢讀這張表。
--
-- KPI 口徑依 docs/spec.md 的 KPI 定義表，算式在 macros/kpi.sql，與全期間的 mart_kpi_overall、
-- 國家別的 mart_country 共用（Power BI 與 report 指令都只讀 marts，不自己算）：
--   - 營收類（Gross、Cancelled、Net、Orders、AOV、Units Sold）含訪客交易（ADR 0006）
--   - 客戶類（identified_customers）只算已識別客戶：訪客沒有 customer_id，無法知道是幾個人。
--     兩種母體不同，所以「AOV × 客戶數」不會等於營收，欄位名稱與說明都標清楚
--
-- Net Revenue = Gross − Cancelled，兩者各自依「事件發生日」歸屬（ADR 0004）：
-- 1 月取消 12 月的訂單，算在 1 月的 Cancelled，12 月的數字不會被改寫。
--
-- MoM 只在「本月與上月都是完整月份」時計算。2011-12 只有 9 天，若拿來跟 11 月比，
-- 看起來像業績崩盤（CONTEXT.md：不完整期間）。不完整月份照樣列出數字，但 mom_growth 為 NULL。
--
-- 月份來自 dim_date（date spine），所以資料範圍內「整個月都沒交易」的月份也會有一列（金額為 0），
-- lag() 取到的一定是「上一個日曆月」，不會跳過空月份。

with dates as (

    select
        date_key,
        month_start,
        is_complete_month
    from {{ ref('dim_date') }}

),

months as (

    select
        month_start,
        -- 同一個月的每一天 is_complete_month 都相同，跨資料庫 macro（macros/bool_and.sql）把它收成一列
        -- （mart_cohort_retention 用同一種寫法）
        {{ bool_and('is_complete_month') }} as is_complete_month
    from dates
    group by month_start

),

sales_by_month as (

    select
        dates.month_start,
        {{ kpi_sales_measures('fact_sales', 'dim_customer') }}
    from {{ ref('fact_sales') }} as fact_sales
    inner join dates
        on fact_sales.date_key = dates.date_key
    inner join {{ ref('dim_customer') }} as dim_customer
        on fact_sales.customer_key = dim_customer.customer_key
    group by dates.month_start

),

cancellations_by_month as (

    select
        dates.month_start,
        {{ kpi_cancellation_measures('fact_cancellations') }}
    from {{ ref('fact_cancellations') }} as fact_cancellations
    inner join dates
        on fact_cancellations.date_key = dates.date_key  -- 取消發生日，不是原訂單日
    group by dates.month_start

),

monthly as (

    select
        months.month_start,
        months.is_complete_month,
        coalesce(sales_by_month.gross_revenue, 0) as gross_revenue,
        coalesce(cancellations_by_month.cancelled_revenue, 0) as cancelled_revenue,
        coalesce(sales_by_month.gross_revenue, 0)
            - coalesce(cancellations_by_month.cancelled_revenue, 0) as net_revenue,
        coalesce(sales_by_month.orders, 0) as orders,
        coalesce(sales_by_month.units_sold, 0) as units_sold,
        coalesce(sales_by_month.identified_customers, 0) as identified_customers,
        coalesce(sales_by_month.guest_gross_revenue, 0) as guest_gross_revenue
    from months
    left join sales_by_month
        on months.month_start = sales_by_month.month_start
    left join cancellations_by_month
        on months.month_start = cancellations_by_month.month_start

),

with_previous_month as (

    select
        *,
        lag(net_revenue) over (order by month_start) as previous_month_net_revenue,
        lag(is_complete_month) over (order by month_start) as is_previous_month_complete
    from monthly

)

select
    month_start,
    cast(extract(year from month_start) as integer) as year,
    cast(extract(month from month_start) as integer) as month,
    is_complete_month,
    -- 月營收趨勢圖的圖例：不完整月份用不同顏色標示，讀者才不會把 2011-12 看成業績下滑
    case when is_complete_month then 'Complete month' else 'Incomplete month' end as month_status,
    gross_revenue,
    cancelled_revenue,
    net_revenue,
    orders,
    -- 沒有訂單的月份 AOV 為 NULL（不是 0：0 元客單價是錯的資訊）
    {{ kpi_aov('gross_revenue', 'orders') }} as aov,
    units_sold,
    identified_customers,
    guest_gross_revenue,
    previous_month_net_revenue,
    case
        when is_complete_month and is_previous_month_complete
            then round((net_revenue - previous_month_net_revenue) / nullif(previous_month_net_revenue, 0), 4)
    end as mom_growth
from with_previous_month
