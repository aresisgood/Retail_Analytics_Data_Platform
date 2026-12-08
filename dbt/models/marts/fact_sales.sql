-- fact_sales：粒度為交易明細（Sales Line）。
--
-- 哪些列算銷售由 intermediate 決定（line_type = 'SALE'），這裡不再重複判斷規則，
-- 規則只寫在一個地方。缺少 Customer ID 的訪客交易照常收進來（ADR 0006）。
--
-- 之後的 ticket 會加寬：維度 key（05）、incremental（07）。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

)

select
    raw_row_id,
    invoice_no,
    stock_code,
    invoice_date,
    quantity,
    unit_price,
    quantity * unit_price as sales_amount
from routed
where line_type = 'SALE'
