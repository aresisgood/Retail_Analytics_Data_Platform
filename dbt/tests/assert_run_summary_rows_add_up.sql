-- Run Summary 的列數必須對得起來（Ticket 08）：
--   Input Rows = Accepted Sales Lines + Cancellation Lines + Rejected Rows
--   Rejected Rows = 各原因碼數量的加總
-- 對不起來就代表有原始列在進 marts 的途中掉了、重複了，或出現了沒列在這裡的新原因碼。
-- dbt build 失敗 → Pipeline Run 記為 FAILED，錯誤的數字不會進 audit.pipeline_run_summary。
-- singular test：查詢回傳任何列就算失敗。

select *
from {{ ref('run_summary_metrics') }}
where input_rows <> accepted_sales_lines + cancellation_lines + rejected_rows
    or rejected_rows <> rejected_missing_invoice
        + rejected_missing_stock_code
        + rejected_invalid_date
        + rejected_duplicate_record
        + rejected_non_merchandise
        + rejected_invalid_quantity
        + rejected_invalid_price
