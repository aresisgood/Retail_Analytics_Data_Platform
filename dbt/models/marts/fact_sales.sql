-- fact_sales（Ticket 03 最簡版）：粒度為交易明細（Sales Line）。
--
-- 只收：invoice_no 不以 C 開頭、quantity > 0、unit_price > 0。
-- quantity 或 unit_price 為 NULL（無法轉型）的列，比較結果是「不知道」，where 不會收。
--
-- 之後的 ticket 會加寬：拒絕分流（04）、維度 key（05）、incremental（07）。

with staged as (

    select * from {{ ref('stg_retail_transactions') }}

)

select
    raw_row_id,
    invoice_no,
    stock_code,
    invoice_date,
    quantity,
    unit_price,
    quantity * unit_price as sales_amount
from staged
where
    invoice_no not like 'C%'
    and quantity > 0
    and unit_price > 0
