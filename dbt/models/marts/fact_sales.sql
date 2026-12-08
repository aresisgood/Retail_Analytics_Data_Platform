-- fact_sales：粒度為交易明細（Sales Line），star schema 的中心。
--
-- 哪些列算銷售由 intermediate 決定（line_type = 'SALE'），這裡不再重複判斷規則，
-- 規則只寫在一個地方。
--
-- fact 只放「鍵」與「數字」：商品名稱、客戶國家、星期幾這些描述，都到維度去查
-- （product_key → dim_product、customer_key → dim_customer、date_key → dim_date）。
-- 鍵的算法在 macros/dimension_keys.sql，與維度共用，所以不必 join 維度就能算出鍵；
-- 對不對得上由 _marts.yml 的 relationships 測試把關。
--
-- 訪客交易照常收進來（ADR 0006）：customer_key 指向 dim_customer 的 Unknown 成員，is_guest 為 true。
-- invoice_no 留在 fact（退化維度）：發票沒有其他屬性，不值得獨立成一張維度，但算訂單數要用它。
--
-- 之後的 ticket 會加寬：incremental（07）。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

)

select
    raw_row_id,
    invoice_no,
    {{ customer_key('customer_id') }} as customer_key,
    {{ product_key('stock_code') }} as product_key,
    {{ date_key('invoice_date') }} as date_key,
    -- 時段分析（mart_time_patterns）用；日期以下的時間不放進 dim_date，否則維度會大 24 倍
    cast(extract(hour from invoice_date) as integer) as transaction_hour,
    quantity,
    unit_price,
    quantity * unit_price as sales_amount,
    is_missing_customer as is_guest
from routed
where line_type = 'SALE'
