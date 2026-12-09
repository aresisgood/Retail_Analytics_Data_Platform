-- intermediate：每一筆取消明細，找出它「最可能」取消的是哪一筆銷售明細（取消對應，ADR 0004）。
-- 粒度：一筆取消明細一列（左邊是全部取消明細，找不到原訂單的也在，標成 UNMATCHED）。
--
-- 來源沒有欄位指出 C 發票取消的是哪張原始發票，所以只能用規則猜（best effort）。
-- 候選銷售明細必須同時符合：
--   1. 同一個 customer_id（訪客沒有 customer_id，無從比對，一律 UNMATCHED）
--   2. 同一個 stock_code
--   3. 銷售時間不晚於取消時間（比的是時間，不只是日期：同一天下午的訂單，不可能被上午的取消取消掉）
--   4. 銷售數量 ≥ 取消數量的絕對值（買 1 個不可能取消 10 個）
-- 多筆候選時取時間最近的一筆；時間也相同，取載入順序較晚的（檔名、列序較大），讓結果每次都一樣。
--
-- 刻意不做「一筆銷售只能被取消一次」：那需要依序分配（先到先得），規則會複雜很多，
-- 而這只是分析用的推測。所以同一筆銷售可能被多筆取消對到。
--
-- matched_sales_key 存的是那筆銷售明細的 raw_row_id，也就是 fact_sales 的 unique key：
-- 它永遠不會因重建而改變（incremental 也一樣），可以直接 join 回 fact_sales。
--
-- days_to_cancel 以「日曆天」計算：同日取消為 0，跨過午夜就算 1 天，與「依日期歸屬期間」一致。
-- 用 dbt.datediff 而不是 Postgres 的日期相減，第二階段搬到 BigQuery 時不用改。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

),

cancellations as (

    select * from routed
    where line_type = 'CANCELLATION'

),

sales as (

    select * from routed
    where line_type = 'SALE'

),

candidates as (

    select
        cancellations.raw_row_id as cancellation_raw_row_id,
        sales.raw_row_id as sales_raw_row_id,
        sales.invoice_date as sales_invoice_date,
        row_number() over (
            partition by cancellations.raw_row_id
            order by sales.invoice_date desc, sales.source_file desc, sales.row_number desc
        ) as recency_rank
    from cancellations
    -- 等號比對 NULL 永遠不成立，所以訪客取消（customer_id 為 NULL）自然找不到候選
    inner join sales
        on sales.customer_id = cancellations.customer_id
        and sales.stock_code = cancellations.stock_code
        and sales.invoice_date <= cancellations.invoice_date
        and sales.quantity >= -cancellations.quantity

),

best_match as (

    select * from candidates
    where recency_rank = 1

)

select
    cancellations.raw_row_id,
    cancellations.source_file,
    cancellations.row_number,
    cancellations.loaded_at,
    cancellations.invoice_no,
    cancellations.stock_code,
    cancellations.customer_id,
    cancellations.quantity,
    cancellations.invoice_date,
    cancellations.unit_price,
    cancellations.is_missing_customer,
    cancellations.country,

    case
        when best_match.sales_raw_row_id is null then 'UNMATCHED'
        else 'MATCHED'
    end as match_status,

    best_match.sales_raw_row_id as matched_sales_key,

    {{ dbt.datediff('best_match.sales_invoice_date', 'cancellations.invoice_date', 'day') }}
        as days_to_cancel

from cancellations
left join best_match
    on cancellations.raw_row_id = best_match.cancellation_raw_row_id
