-- 全期間 KPI（mart_kpi_overall）與月度 KPI（mart_kpi_monthly）必須是同一個口徑：
--   1. mart_kpi_overall 恰好一列
--   2. 可以相加的 KPI（Gross、Cancelled、Net、Orders、Units Sold、訪客營收），全期間 = 各月加總
-- identified_customers 不在這裡比：同一位客戶在好幾個月都有買，各月相加本來就會比全期間大。
-- 回傳任何一列就是失敗。

with overall as (

    select
        count(*) over () as row_count,
        gross_revenue,
        cancelled_revenue,
        net_revenue,
        orders,
        units_sold,
        guest_gross_revenue
    from {{ ref('mart_kpi_overall') }}

),

monthly as (

    select
        coalesce(sum(gross_revenue), 0) as gross_revenue,
        coalesce(sum(cancelled_revenue), 0) as cancelled_revenue,
        coalesce(sum(net_revenue), 0) as net_revenue,
        coalesce(sum(orders), 0) as orders,
        coalesce(sum(units_sold), 0) as units_sold,
        coalesce(sum(guest_gross_revenue), 0) as guest_gross_revenue
    from {{ ref('mart_kpi_monthly') }}

)

select
    overall.*
from overall
cross join monthly
where
    overall.row_count <> 1
    or overall.gross_revenue <> monthly.gross_revenue
    or overall.cancelled_revenue <> monthly.cancelled_revenue
    or overall.net_revenue <> monthly.net_revenue
    or overall.orders <> monthly.orders
    or overall.units_sold <> monthly.units_sold
    or overall.guest_gross_revenue <> monthly.guest_gross_revenue

union all

-- 一列都沒有也算失敗（上面的 cross join 在 overall 為空時不會回傳任何列）
-- 加上虛擬 FROM 子句，符合 BigQuery GoogleSQL 規定（不允許無 FROM 的 WHERE）
select
    0, null, null, null, null, null, null
from (select 1 as _dummy) as _check
where not exists (select 1 from {{ ref('mart_kpi_overall') }})
