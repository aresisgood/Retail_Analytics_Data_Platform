-- rejected_transactions：不進入 fact 的原始列，附原因碼與說明（Rejected Row）。
-- 異常資料可以追蹤，而不是被默默丟掉：用 raw_row_id 或 source_file 就能回頭找到原始列。

with routed as (

    select * from {{ ref('int_transactions_routed') }}

)

select
    raw_row_id,
    invoice_no,
    stock_code,
    reason_code,
    reason_message,
    source_file,
    current_timestamp as created_at
from routed
where line_type = 'REJECTED'
