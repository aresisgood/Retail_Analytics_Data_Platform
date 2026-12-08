-- 取消分析的「原訂單」欄位只能出現在 MATCHED 的取消上（ADR 0004）。
-- days_to_cancel、original_order_date 是用猜出來的原訂單算的：
--   - MATCHED 卻沒有天數 → 對應結果沒有傳到 mart（join 斷了），天數分布會少算
--   - UNMATCHED 卻有天數 → 不知從哪來的原訂單，平均／中位數會被污染
-- singular test：查詢回傳任何列就算失敗。

select
    raw_row_id,
    match_status,
    days_to_cancel,
    original_order_date
from {{ ref('mart_cancellation_analysis') }}
where
    (match_status = 'MATCHED' and (days_to_cancel is null or original_order_date is null))
    or (match_status = 'UNMATCHED' and (days_to_cancel is not null or original_order_date is not null))
