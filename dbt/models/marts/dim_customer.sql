-- dim_customer：客戶維度，粒度為「一位客戶一列」，另加一列 Unknown 成員。
--
-- Type 1（只保留現況，不留歷史，spec Out of Scope：不做 SCD Type 2）：
--   - country：取這位客戶「最新一筆」明細的國家。客戶搬家時，舊訂單也會算到新國家，這是 Type 1 的取捨
--   - first_purchase_date／last_purchase_date：只看銷售明細（取消不算購買），Cohort 與 RFM 會用到
--
-- 客戶的來源是銷售與取消明細（被拒絕的列不算）。只出現在取消明細的客戶也要有一列，
-- 否則取消 fact（Ticket 06）指不到客戶；這種客戶沒有購買日（NULL）。
--
-- Unknown 成員：訪客交易沒有 customer_id，fact 的 customer_key 指向這一列（ADR 0006），
-- 所以 fact 對 dim_customer 的 relationships 測試永遠成立，Power BI 也不會出現對不到的列。
-- 它的 customer_id 是 NULL：COUNT(DISTINCT customer_id) 自然不會把它算成一位客戶。

with accepted_lines as (

    select * from {{ ref('int_transactions_routed') }}
    where line_type in ('SALE', 'CANCELLATION')
        and customer_id is not null

),

latest_country as (

    select
        customer_id,
        country
    from (
        select
            customer_id,
            country,
            -- 最新的一筆排第 1；同一時間的多筆，以載入順序最後的為準，結果才會固定
            row_number() over (
                partition by customer_id
                order by
                    country is null,  -- 有國家的列優先，空白國家不會蓋掉已知國家
                    invoice_date desc,
                    source_file desc,
                    row_number desc
            ) as recency_rank
        from accepted_lines
    ) as ranked
    where recency_rank = 1

),

purchase_dates as (

    select
        customer_id,
        cast(min(case when line_type = 'SALE' then invoice_date end) as date) as first_purchase_date,
        cast(max(case when line_type = 'SALE' then invoice_date end) as date) as last_purchase_date
    from accepted_lines
    group by customer_id

),

identified_customers as (

    select
        {{ customer_key('purchase_dates.customer_id') }} as customer_key,
        purchase_dates.customer_id,
        latest_country.country,
        purchase_dates.first_purchase_date,
        purchase_dates.last_purchase_date
    from purchase_dates
    inner join latest_country
        on purchase_dates.customer_id = latest_country.customer_id

),

unknown_member as (

    select
        {{ customer_key('null') }} as customer_key,
        cast(null as {{ dbt.type_string() }}) as customer_id,
        cast(null as {{ dbt.type_string() }}) as country,
        cast(null as date) as first_purchase_date,
        cast(null as date) as last_purchase_date

)

select
    customer_key,
    customer_id,
    country,
    first_purchase_date,
    last_purchase_date
from identified_customers

union all

select
    customer_key,
    customer_id,
    country,
    first_purchase_date,
    last_purchase_date
from unknown_member
