-- mart_time_patterns：營收的時間分布，回答「旺季從哪個月開始？營收集中在哪些星期與時段？」
--
-- 粒度：「一種時間切法（pattern_type）的一個值（period_value）」一列。四種切法放在同一張長表，
-- Power BI 用 pattern_type 篩選就能畫四張圖，欄位意義完全相同：
--   MONTH_OF_YEAR 1–12、ISO_WEEK 1–53、DAY_OF_WEEK 1–7（ISO，1 = 週一）、HOUR 0–23
--
-- 為什麼每個值都要有一列（即使沒有交易）：
--   來源幾乎沒有星期六的交易（docs/source-profile.md）。如果只從交易 group by，
--   星期六要嘛消失、要嘛只剩一天的數字，報表很容易被讀成「星期六業績差」。
--   實際上是「星期六不營業」。所以每列同時給：
--     - calendar_days：資料範圍內有幾個日曆日屬於這個值（從 dim_date 算，含沒有交易的日子）
--     - trading_days：其中有銷售的天數；0 就是「沒開」
--     - avg_gross_revenue_per_trading_day：只除以營業日，沒開時為 NULL（不是 0 元）
--   比較不同值時要用「平均每營業日」，因為各值的天數不同（例如 2011-12 只有 9 天，12 月總額會被低估）。
--
-- 只看銷售（Gross Revenue，含訪客交易）：這張表問的是「客人什麼時候買」。
-- 取消是另一個事件，另有取消分析 mart；fact_cancellations 也沒有小時。

{%- set month_names = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
                       'August', 'September', 'October', 'November', 'December'] %}
{%- set day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] %}

{#- 每種切法：值的範圍，以及它在 dim_date 上對應的欄位（HOUR 不在 dim_date 上，每天都有 24 小時） -#}
{%- set patterns = [
    {'type': 'MONTH_OF_YEAR', 'date_column': 'month', 'sales_column': 'dates.month', 'first': 1, 'last': 12},
    {'type': 'ISO_WEEK', 'date_column': 'iso_week', 'sales_column': 'dates.iso_week', 'first': 1, 'last': 53},
    {'type': 'DAY_OF_WEEK', 'date_column': 'day_of_week', 'sales_column': 'dates.day_of_week', 'first': 1, 'last': 7},
    {'type': 'HOUR', 'date_column': none, 'sales_column': 'sales.transaction_hour', 'first': 0, 'last': 23},
] %}

with dates as (

    select
        date_key,
        month,
        iso_week,
        day_of_week
    from {{ ref('dim_date') }}

),

-- 訂單時間 = 發票「第一列」的時間（最早的日期與小時）。
-- 來源的時間戳記在明細上，同一張發票的明細可能跨過整點（真實資料 549245：11 點 27 列、12 點 6 列）。
-- 若依明細的時間分組，這張發票在 11 點、12 點各算一張訂單，各切法的訂單數加總就會比
-- Orders KPI 多。所以先把每張發票歸到一個時間點，營收、件數也跟著發票走：
-- 同一格的「營收 ÷ 訂單數」才是那個時段真正的客單價。
invoice_times as (

    select
        invoice_no,
        date_key,
        transaction_hour
    from (
        select
            invoice_no,
            date_key,
            transaction_hour,
            row_number() over (
                partition by invoice_no
                order by date_key, transaction_hour
            ) as line_order
        from {{ ref('fact_sales') }}
    ) as lines
    where line_order = 1

),

-- 收成「一天一小時一列」，各切法再往上加總。每張發票只在一格出現，
-- 所以各格的訂單數相加 = Orders KPI（tests/test_kpi_marts.py 把關）
sales as (

    select
        invoice_times.date_key,
        invoice_times.transaction_hour,
        sum(fact_sales.sales_amount) as gross_revenue,
        count(distinct fact_sales.invoice_no) as orders,
        sum(fact_sales.quantity) as units_sold
    from {{ ref('fact_sales') }} as fact_sales
    inner join invoice_times
        on fact_sales.invoice_no = invoice_times.invoice_no
    group by invoice_times.date_key, invoice_times.transaction_hour

),

-- 0–99 的數字，用來產生每種切法的完整值清單（dbt 內建 macro，跨資料庫）
numbers as (

    select cast(generated_number - 1 as integer) as n
    from ({{ dbt.generate_series(100) }}) as series

),

{%- for p in patterns %}

{{ p.type | lower }}_values as (

    select n as period_value
    from numbers
    where n between {{ p.first }} and {{ p.last }}

),

{{ p.type | lower }}_calendar as (

    {%- if p.date_column %}
    select
        {{ p.date_column }} as period_value,
        count(*) as calendar_days
    from dates
    group by {{ p.date_column }}
    {%- else %}
    -- 每個日曆日都有這個小時
    select
        {{ p.type | lower }}_values.period_value,
        (select count(*) from dates) as calendar_days
    from {{ p.type | lower }}_values
    {%- endif %}

),

{{ p.type | lower }}_sales as (

    select
        {{ p.sales_column }} as period_value,
        count(distinct sales.date_key) as trading_days,
        sum(sales.gross_revenue) as gross_revenue,
        sum(sales.orders) as orders,
        sum(sales.units_sold) as units_sold
    from sales
    inner join dates
        on sales.date_key = dates.date_key
    group by {{ p.sales_column }}

),

{{ p.type | lower }}_pattern as (

    select
        '{{ p.type }}' as pattern_type,
        v.period_value,
        coalesce(c.calendar_days, 0) as calendar_days,
        coalesce(s.trading_days, 0) as trading_days,
        coalesce(s.gross_revenue, 0) as gross_revenue,
        coalesce(s.orders, 0) as orders,
        coalesce(s.units_sold, 0) as units_sold
    from {{ p.type | lower }}_values as v
    left join {{ p.type | lower }}_calendar as c
        on v.period_value = c.period_value
    left join {{ p.type | lower }}_sales as s
        on v.period_value = s.period_value

),
{%- endfor %}

all_patterns as (

    {%- for p in patterns %}
    select * from {{ p.type | lower }}_pattern
    {%- if not loop.last %}
    union all
    {%- endif %}
    {%- endfor %}

)

select
    pattern_type,
    period_value,
    case pattern_type
        when 'MONTH_OF_YEAR' then
            case period_value
                {%- for name in month_names %}
                when {{ loop.index }} then '{{ name }}'
                {%- endfor %}
            end
        when 'DAY_OF_WEEK' then
            case period_value
                {%- for name in day_names %}
                when {{ loop.index }} then '{{ name }}'
                {%- endfor %}
            end
        when 'ISO_WEEK' then 'W' || lpad(cast(period_value as {{ dbt.type_string() }}), 2, '0')
        when 'HOUR' then lpad(cast(period_value as {{ dbt.type_string() }}), 2, '0') || ':00'
    end as period_label,
    calendar_days,
    trading_days,
    round(cast(trading_days as numeric) / nullif(calendar_days, 0), 4) as trading_day_ratio,
    gross_revenue,
    orders,
    units_sold,
    round(gross_revenue / nullif(trading_days, 0), 2) as avg_gross_revenue_per_trading_day,
    round(
        gross_revenue / nullif(sum(gross_revenue) over (partition by pattern_type), 0), 4
    ) as share_of_gross_revenue
from all_patterns
