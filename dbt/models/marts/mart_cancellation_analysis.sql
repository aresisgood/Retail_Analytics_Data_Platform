-- mart_cancellation_analysis：取消分析，粒度為「一筆取消明細一列」，依原訂單日期重述。
-- 回答商業問題 4：哪些商品與國家取消最多？取消多半在下單後幾天內發生？
--
-- 只用於分析，不用於營運 KPI（ADR 0004）：
--   - 營運 KPI（Cancelled Revenue、Net Revenue）一律依「取消發生日」，用 fact_cancellations
--   - 這裡把取消「重述」回原訂單日期（original_order_date），回答「某天賣出的東西，後來被取消多少、
--     隔多久」。原訂單是規則猜出來的（best effort），所以不能拿來改寫已發佈的 KPI
--
-- MATCHED 與 UNMATCHED 都在表裡，不刪掉找不到原訂單的取消：
--   - original_*、days_to_cancel 只有 MATCHED 才有值（singular test 把關）；
--     「平均／中位數幾天」只能用 MATCHED 算，否則等於把找不到的當成 0 天或丟掉不說
--   - days_to_cancel_bucket 把 UNMATCHED 單獨列成一組，任何天數分布圖都會看到它的占比，
--     不會被默默排除（UNMATCHED 占比 = 這一組 ÷ 全部）
--
-- 國家取自「取消明細本身」，不是 dim_customer 的最新國家：
--   - 訪客取消沒有客戶，dim_customer 給不出國家，但明細上有
--   - dim_customer 是 Type 1（搬家後舊交易也算新國家），分析「這筆取消發生在哪」用明細較準
--
-- is_in_warmup_period：資料前 N 個月（dbt 變數 cancellation_warmup_months，預設 3）的取消。
-- 那段期間的原訂單多半早於資料集起始日，UNMATCHED 比例反映的是資料邊界而不是取消行為（ADR 0004）。
-- 分析 UNMATCHED 占比或做跨期比較時應排除或分開看。

with cancellations as (

    select * from {{ ref('fact_cancellations') }}

),

sales as (

    select * from {{ ref('fact_sales') }}

),

dates as (

    select * from {{ ref('dim_date') }}

),

products as (

    select * from {{ ref('dim_product') }}

),

-- 國家不在 fact 裡（fact 只放鍵與數字），用 raw_row_id 回 intermediate 取明細上的國家
line_country as (

    select
        raw_row_id,
        country
    from {{ ref('int_transactions_routed') }}
    where line_type = 'CANCELLATION'

),

warmup as (

    select
        {{ dbt.dateadd('month', var('cancellation_warmup_months'), 'min(full_date)') }}
            as warmup_ends_before
    from dates

),

enriched as (

    select
        cancellations.raw_row_id,
        cancellations.invoice_no,
        cancellations.date_key as cancel_date_key,
        cancel_dates.full_date as cancel_date,
        cancellations.match_status,
        cancellations.matched_sales_key,
        original_sales.invoice_no as original_invoice_no,
        original_sales.date_key as original_date_key,
        original_dates.full_date as original_order_date,
        cancellations.days_to_cancel,

        -- 天數分組（只在這裡定義一次，標籤由它對應）：同日取消（多半是下單後立刻整張作廢）
        -- 與晚到取消（一般退貨）要分開看（ADR 0004）。數字也給圖表排序用，
        -- 文字排序會把「91 天以上」排在「8–30 天」前面
        case
            when cancellations.days_to_cancel is null then 99
            when cancellations.days_to_cancel = 0 then 1
            when cancellations.days_to_cancel = 1 then 2
            when cancellations.days_to_cancel <= 7 then 3
            when cancellations.days_to_cancel <= 30 then 4
            when cancellations.days_to_cancel <= 90 then 5
            else 6
        end as days_to_cancel_bucket_order,

        cancellations.product_key,
        products.stock_code,
        products.product_name,
        cancellations.customer_key,
        cancellations.is_guest,
        line_country.country,
        cancellations.cancelled_quantity,
        cancellations.unit_price,
        cancellations.cancelled_amount,
        cancel_dates.full_date < warmup.warmup_ends_before as is_in_warmup_period

    from cancellations
    inner join dates as cancel_dates
        on cancellations.date_key = cancel_dates.date_key
    inner join products
        on cancellations.product_key = products.product_key
    inner join line_country
        on cancellations.raw_row_id = line_country.raw_row_id
    cross join warmup
    left join sales as original_sales
        on cancellations.matched_sales_key = original_sales.raw_row_id
    left join dates as original_dates
        on original_sales.date_key = original_dates.date_key

)

select
    raw_row_id,
    invoice_no,
    cancel_date_key,
    cancel_date,
    match_status,
    matched_sales_key,
    original_invoice_no,
    original_date_key,
    original_order_date,
    days_to_cancel,
    case days_to_cancel_bucket_order
        when 1 then '0 天（同日）'
        when 2 then '1 天'
        when 3 then '2–7 天'
        when 4 then '8–30 天'
        when 5 then '31–90 天'
        when 6 then '91 天以上'
        when 99 then '無法對應（UNMATCHED）'
    end as days_to_cancel_bucket,
    days_to_cancel_bucket_order,
    product_key,
    stock_code,
    product_name,
    customer_key,
    is_guest,
    country,
    cancelled_quantity,
    unit_price,
    cancelled_amount,
    is_in_warmup_period
from enriched
