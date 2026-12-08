-- fact_cancellations：粒度為取消明細（Cancellation Line），一列 C 發票的明細一列。
--
-- 取消不是錯誤，也不回頭沖銷原訂單（ADR 0004）：它是另一個事件，依「取消發生日」歸屬期間。
-- 所以 date_key 是取消那天，Net Revenue = Gross − Cancelled 時，過去已發佈的月份不會被改寫。
--
-- 哪些列是取消、取消對應到哪筆銷售，都由 intermediate 決定（int_cancellations_matched），
-- 這裡只挑欄位、算鍵與金額，規則只寫在一個地方。
-- 鍵與 fact_sales 共用 macros/dimension_keys.sql：訪客取消的 customer_key 指向 Unknown 成員。
--
-- 之後的 ticket 會加寬：incremental（07）。

with matched as (

    select * from {{ ref('int_cancellations_matched') }}

)

select
    raw_row_id,
    invoice_no,
    {{ customer_key('customer_id') }} as customer_key,
    {{ product_key('stock_code') }} as product_key,
    {{ date_key('invoice_date') }} as date_key,
    -- 來源的取消數量是負數；fact 存正數，加總時不用處處記得加負號
    -quantity as cancelled_quantity,
    unit_price,
    -quantity * unit_price as cancelled_amount,
    is_missing_customer as is_guest,
    match_status,
    -- 原訂單那列銷售明細的 raw_row_id（= fact_sales 的 unique key）；UNMATCHED 為 NULL
    matched_sales_key,
    days_to_cancel
from matched
