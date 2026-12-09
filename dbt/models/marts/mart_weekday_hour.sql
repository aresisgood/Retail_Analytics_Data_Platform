-- mart_weekday_hour：星期 × 小時的銷售，粒度為「一個星期幾的一個小時一列」（7 × 24 = 168 列）。
-- Product & Sales Analysis 的時段熱力圖讀這張表（商業問題 5：最忙的星期與時段）。
--
-- 為什麼不用 mart_time_patterns：那張表的星期與小時是兩種「各自獨立」的切法，
-- 看得出「週四最忙」「12 點最忙」，但看不出「週四 12 點」這一格。熱力圖要的是兩者交叉。
--
-- 每一格都有一列（即使完全沒有交易）：星期六幾乎不營業、清晨與深夜沒有訂單，
-- 這些格子是 0，熱力圖上才會是「空白的格子」，而不是整列或整欄消失。
-- 訂單歸在發票第一列的時間（macros/sales_by_day_hour.sql），所以 168 格的訂單數相加 = Orders KPI。
-- 只看銷售（Gross Revenue，含訪客交易），與 mart_time_patterns 相同。

{%- set day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] %}

with sales as (

    {{ sales_by_day_hour() }}

),

-- 0–99 的數字，用來產生完整的 7 × 24 格（dbt 內建 macro，跨資料庫）
numbers as (

    select cast(generated_number - 1 as integer) as n
    from ({{ dbt.generate_series(100) }}) as series

),

cells as (

    select
        days.n as day_of_week,
        hours.n as transaction_hour
    from numbers as days
    cross join numbers as hours
    where days.n between 1 and 7
        and hours.n between 0 and 23

),

sales_by_cell as (

    select
        dim_date.day_of_week,
        sales.transaction_hour,
        sum(sales.gross_revenue) as gross_revenue,
        sum(sales.orders) as orders,
        sum(sales.units_sold) as units_sold
    from sales
    inner join {{ ref('dim_date') }} as dim_date
        on sales.date_key = dim_date.date_key
    group by dim_date.day_of_week, sales.transaction_hour

),

filled as (

    select
        cells.day_of_week,
        cells.transaction_hour,
        coalesce(sales_by_cell.gross_revenue, 0) as gross_revenue,
        coalesce(sales_by_cell.orders, 0) as orders,
        coalesce(sales_by_cell.units_sold, 0) as units_sold
    from cells
    left join sales_by_cell
        on cells.day_of_week = sales_by_cell.day_of_week
        and cells.transaction_hour = sales_by_cell.transaction_hour

)

select
    day_of_week,
    case day_of_week
        {%- for name in day_names %}
        when {{ loop.index }} then '{{ name }}'
        {%- endfor %}
    end as day_name,
    transaction_hour,
    lpad(cast(transaction_hour as {{ dbt.type_string() }}), 2, '0') || ':00' as hour_label,
    gross_revenue,
    orders,
    units_sold,
    round(gross_revenue / nullif(sum(gross_revenue) over (), 0), 4) as gross_revenue_share
from filled
