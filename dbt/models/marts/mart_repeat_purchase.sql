-- mart_repeat_purchase：回購率，粒度為「一個首購月份（cohort）一列」。
--
-- 回購客（Repeat Customer，CONTEXT.md）= 有兩張以上訂單的已識別客戶。
--   - 訂單 = 不同的 invoice_no：一張發票買 10 樣商品仍是 1 張訂單
--   - 看整個資料期間：問的是「這位客戶後來有沒有再買」
-- 母體 = 有購買過的已識別客戶（與 RFM、Cohort 相同）。訪客不算（ADR 0006）；
-- 只有取消、沒有購買的客戶連一張訂單都沒有，也不算進分母。
--
-- 依首購月份分組（spec User Story 49：各月份新客的後續回購率），所以這個 mart 是
-- 「拉新活動的長期效果」：某個月的新客回購率特別低，代表那批客人可能是一次性的促銷客。
-- 全體回購率（spec KPI 定義的 Repeat Purchase Rate）= SUM(repeat_customers) ÷ SUM(new_customers)，
-- 不要對各月的 repeat_purchase_rate 取平均（每個月人數不同，平均會失真）。
--
-- 解讀注意：越晚首購的 cohort 觀察期越短，回購率天生偏低（2011-12 的新客只有幾天可以回購）。
-- 要比較不同 cohort 的「同樣時間內」回購表現，請看 mart_cohort_retention。

with customer_orders as (

    select
        customer_key,
        count(distinct invoice_no) as orders
    from {{ ref('fact_sales') }}
    where not is_guest
    group by customer_key

),

identified_customers as (

    select
        dim_customer.customer_key,
        -- 月份取 dim_date.month_start（月份的算法只寫在 dim_date，與 mart_cohort_retention 相同）
        first_purchase_dates.month_start as cohort_month,
        customer_orders.orders >= 2 as is_repeat_customer
    from {{ ref('dim_customer') }} as dim_customer
    inner join customer_orders
        on dim_customer.customer_key = customer_orders.customer_key
    -- inner join：沒有首購日（只有取消）的客戶對不到日期，自然被排除
    inner join {{ ref('dim_date') }} as first_purchase_dates
        on dim_customer.first_purchase_date = first_purchase_dates.full_date

)

select
    cohort_month,
    count(*) as new_customers,
    sum(case when is_repeat_customer then 1 else 0 end) as repeat_customers,
    round(
        cast(sum(case when is_repeat_customer then 1 else 0 end) as numeric) / count(*),
        4
    ) as repeat_purchase_rate
from identified_customers
group by cohort_month
