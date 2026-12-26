-- dim_date：日期維度，粒度為「一天一列」。
--
-- 用 date spine（日期骨架）產生：從資料的第一天到最後一天，每一天都有一列，
-- 包括沒有交易的日子（例如星期六幾乎沒有交易）。若只從交易明細取 distinct 日期，
-- 沒交易的日子會消失，「每日平均」與時間序列圖就會算錯。
--
-- is_complete_month：這個月的每一天是否都在資料涵蓋範圍內。
-- 資料集最後一天是 2011-12-09，所以 2011-12 只有 9 天，標示為不完整（CONTEXT.md：不完整期間）。
-- MoM 與月營收趨勢必須排除或標示不完整月份，否則 12 月看起來像業績崩盤。
--
-- 涵蓋範圍取所有日期可解析的原始列（含被拒絕的列）：問的是「來源有送資料的期間」，
-- 不是「有銷售的期間」。
--
-- 跨資料庫處理（ADR 0002）：日期序列、月份名稱、ISO 週次與星期包裝於 macros/date_utils.sql，
-- 月初與月底使用 dbt 內建跨資料庫 macro（dbt.date_trunc、dbt.last_day）。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

),

data_coverage as (

    select
        cast(min(invoice_date) as date) as first_data_date,
        cast(max(invoice_date) as date) as last_data_date
    from routed
    where invoice_date is not null

),

date_spine as (

    select
        cast(calendar_day as date) as full_date,
        data_coverage.first_data_date,
        data_coverage.last_data_date
    from data_coverage
    cross join {{ generate_date_series(
        'data_coverage.first_data_date',
        'data_coverage.last_data_date',
        'calendar_day'
    ) }}

),

with_month_bounds as (

    select
        *,
        cast({{ dbt.date_trunc('month', 'full_date') }} as date) as month_start,
        {{ dbt.last_day('full_date', 'month') }} as month_end
    from date_spine

)

select
    {{ date_key('full_date') }} as date_key,
    full_date,
    cast(extract(year from full_date) as integer) as year,
    cast(extract(quarter from full_date) as integer) as quarter,
    cast(extract(month from full_date) as integer) as month,
    {{ month_name('full_date') }} as month_name,
    -- 月份的第一天（例如 2010-12-01）：月度 marts 以它當「月份」，月份的算法只寫在這裡
    month_start,
    -- ISO 週：週一開始；年初幾天可能屬於前一年的最後一週
    {{ iso_week('full_date') }} as iso_week,
    cast(extract(day from full_date) as integer) as day,
    -- ISO 星期：1 = 週一 … 7 = 週日
    {{ iso_day_of_week('full_date') }} as day_of_week,
    {{ iso_day_of_week('full_date') }} in (6, 7) as is_weekend,
    month_start >= first_data_date and month_end <= last_data_date as is_complete_month
from with_month_bounds
