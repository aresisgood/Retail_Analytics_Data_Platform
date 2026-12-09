-- mart_country：國家別營收、客戶數、AOV，粒度為「一個國家一列」。回答「海外市場該把重點放在哪裡」。
--
-- 國家取「交易明細上的國家」（下單時寄送的國家），不是 dim_customer.country（客戶最新的國家）：
--   1. 訪客交易沒有客戶，dim_customer 的 Unknown 成員沒有國家；用客戶國家的話，
--      訪客營收全部會掉進「不明」，國家營收加總也對不上 Gross Revenue
--   2. 客戶搬家時，Type 1 的 dim_customer 會把舊訂單也算到新國家；交易上的國家才是當時賣到哪裡
-- 交易國家是明細本身的屬性，兩張 fact 都有 country（空白 → 'Unknown' 的規則在
-- macros/transaction_country.sql，只寫一次），這裡與 mart_cancellation_analysis 都直接讀 fact。
--
-- 母體（ADR 0006）：營收、訂單、AOV 含訪客交易；identified_customers 只算已識別客戶。
-- 同一位客戶在兩個國家下過單時，兩國各算一次（各國客戶數加總可能大於全體客戶數）。
--
-- 取消依取消明細上的國家歸屬。只有取消、沒有銷售的國家也列出來（Net 為負），不讓取消消失。

with sales_by_country as (

    select
        fact_sales.country,
        sum(fact_sales.sales_amount) as gross_revenue,
        count(distinct fact_sales.invoice_no) as orders,
        sum(fact_sales.quantity) as units_sold,
        -- Unknown 成員的 customer_id 是 NULL，count(distinct) 不會把訪客算成一位客戶
        count(distinct dim_customer.customer_id) as identified_customers,
        sum(case when fact_sales.is_guest then fact_sales.sales_amount else 0 end) as guest_gross_revenue
    from {{ ref('fact_sales') }} as fact_sales
    inner join {{ ref('dim_customer') }} as dim_customer
        on fact_sales.customer_key = dim_customer.customer_key
    group by fact_sales.country

),

cancellations_by_country as (

    select
        country,
        sum(cancelled_amount) as cancelled_revenue
    from {{ ref('fact_cancellations') }}
    group by country

),

countries as (

    select country from sales_by_country
    union
    select country from cancellations_by_country

),

by_country as (

    select
        countries.country,
        coalesce(sales_by_country.gross_revenue, 0) as gross_revenue,
        coalesce(cancellations_by_country.cancelled_revenue, 0) as cancelled_revenue,
        coalesce(sales_by_country.orders, 0) as orders,
        coalesce(sales_by_country.units_sold, 0) as units_sold,
        coalesce(sales_by_country.identified_customers, 0) as identified_customers,
        coalesce(sales_by_country.guest_gross_revenue, 0) as guest_gross_revenue
    from countries
    left join sales_by_country
        on countries.country = sales_by_country.country
    left join cancellations_by_country
        on countries.country = cancellations_by_country.country

)

select
    country,
    gross_revenue,
    cancelled_revenue,
    gross_revenue - cancelled_revenue as net_revenue,
    orders,
    round(gross_revenue / nullif(orders, 0), 2) as aov,
    units_sold,
    identified_customers,
    guest_gross_revenue,
    round(gross_revenue / nullif(sum(gross_revenue) over (), 0), 4) as share_of_gross_revenue,
    -- 名次相同時以國名排序，讓結果每次重建都一樣
    cast(row_number() over (order by gross_revenue desc, country) as integer) as gross_revenue_rank
from by_country
