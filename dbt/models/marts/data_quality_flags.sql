-- data_quality_flags：資料被保留，但有疑慮（Data Quality Flag）。
-- 一列一個標記；目前只有 MISSING_CUSTOMER（ADR 0006），之後新增標記時用 union all 接在下面。
-- 欄位與 rejected_transactions 一致（reason_code、reason_message），兩張表可以一起查。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

)

select
    raw_row_id,
    invoice_no,
    stock_code,
    'MISSING_CUSTOMER' as reason_code,
    '缺少 Customer ID：保留於營收，排除於客戶分析（ADR 0006）' as reason_message,
    source_file,
    current_timestamp as created_at
from routed
where is_missing_customer
