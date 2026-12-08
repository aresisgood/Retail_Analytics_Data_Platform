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
    -- 不用 current_timestamp：它每次重建都會變，「同一組檔案跑兩次，marts 完全相同」就不成立。
    -- 改用原始列載入 raw 的時間：同一列重跑幾次都一樣；檔案修改後重新載入，
    -- 只有那個檔案的列會換成新的時間（Ticket 07）
    loaded_at as created_at
from routed
where line_type = 'REJECTED'
