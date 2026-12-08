-- Cohort 留存矩陣的兩個基本性質，在真實資料上也必須成立：
--   1. 第 0 個月（首購月）的留存率是 100%：cohort 的定義就是「這個月首購的人」，每個人當月都有下單。
--      不是 100% 代表首購日（dim_customer）和下單紀錄（fact_sales）對不起來。
--   2. 每個 cohort 每個月只有一列：重複的列會讓 Dashboard 的熱力圖加總出錯。
-- singular test：查詢回傳任何列就算失敗。

with month_zero_not_full as (

    select
        cohort_month,
        months_since_first,
        'month 0 retention is not 100%' as problem
    from {{ ref('mart_cohort_retention') }}
    where months_since_first = 0
        and (retention_rate <> 1 or customers <> cohort_size)

),

duplicated_cells as (

    select
        cohort_month,
        months_since_first,
        'more than one row for this cohort and month' as problem
    from {{ ref('mart_cohort_retention') }}
    group by cohort_month, months_since_first
    having count(*) > 1

)

select * from month_zero_not_full
union all
select * from duplicated_cells
