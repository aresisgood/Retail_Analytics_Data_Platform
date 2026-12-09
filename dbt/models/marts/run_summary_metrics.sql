-- run_summary_metrics：Run Summary 的統計數字，粒度為「一列」= 這次 dbt build 後整個倉儲的狀態。
--
-- 為什麼統計寫在 dbt、寫入 audit 交給 Python（docs/spec.md「Run Summary」）：
--   - 統計是「怎麼數」的規則，放在 dbt 才會出現在 lineage、有 data test，數字與 marts 永遠同一個口徑
--   - Run Summary 本身是「每次執行留一列」的稽核紀錄（append-only，像 Load Log）。
--     dbt 的 table 每次 build 都整張重建、--full-refresh 也會清掉 incremental 表，歷史會不見；
--     執行失敗時 dbt 也沒機會寫入。所以由 Pipeline（Python）在 build 之後把這一列快照
--     複製進 audit.pipeline_run_summary。
--
-- 數的是「marts 裡實際有的列」，不是 intermediate 的判斷結果：
-- Input Rows（raw 的列數）= 銷售 + 取消 + 拒絕，這個等式才能抓到「規則判對了，但列在進 mart
-- 時掉了或重複了」的問題（例如 incremental 出錯）。由 tests/assert_run_summary_rows_add_up.sql 把關。
--
-- Duplicate Rows 就是 rejected_duplicate_record（重複列一律拒絕），不另外存一欄。
-- Missing Customer Rows 是標記（data_quality_flags），不是另一個去向，所以不加進等式。

with raw_rows as (

    select count(*) as input_rows
    from {{ source('raw', 'retail_transactions') }}

),

sales as (

    select
        count(*) as accepted_sales_lines,
        sum(sales_amount) as gross_revenue,
        sum(case when is_guest then sales_amount else 0 end) as guest_gross_revenue
    from {{ ref('fact_sales') }}

),

cancellations as (

    select
        count(*) as cancellation_lines,
        count(case when match_status = 'MATCHED' then 1 end) as matched_lines,
        sum(cancelled_amount) as cancelled_revenue,
        sum(case when match_status = 'MATCHED' then cancelled_amount else 0 end) as matched_amount
    from {{ ref('fact_cancellations') }}

),

rejected as (

    select
        count(*) as rejected_rows,
        count(case when reason_code = 'MISSING_INVOICE' then 1 end) as rejected_missing_invoice,
        count(case when reason_code = 'MISSING_STOCK_CODE' then 1 end) as rejected_missing_stock_code,
        count(case when reason_code = 'INVALID_DATE' then 1 end) as rejected_invalid_date,
        count(case when reason_code = 'DUPLICATE_RECORD' then 1 end) as rejected_duplicate_record,
        count(case when reason_code = 'NON_MERCHANDISE' then 1 end) as rejected_non_merchandise,
        count(case when reason_code = 'INVALID_QUANTITY' then 1 end) as rejected_invalid_quantity,
        count(case when reason_code = 'INVALID_PRICE' then 1 end) as rejected_invalid_price
    from {{ ref('rejected_transactions') }}

),

flags as (

    select
        count(case when reason_code = 'MISSING_CUSTOMER' then 1 end) as missing_customer_rows
    from {{ ref('data_quality_flags') }}

)

select
    raw_rows.input_rows,
    sales.accepted_sales_lines,
    cancellations.cancellation_lines,
    rejected.rejected_rows,
    rejected.rejected_missing_invoice,
    rejected.rejected_missing_stock_code,
    rejected.rejected_invalid_date,
    rejected.rejected_duplicate_record,
    rejected.rejected_non_merchandise,
    rejected.rejected_invalid_quantity,
    rejected.rejected_invalid_price,
    flags.missing_customer_rows,
    -- 取消對應是推測（ADR 0004），所以必須揭露對到多少：以列數、以金額各一個比例。
    -- 沒有取消時分母為 0 → NULL（「沒有資料」不等於「0% 對到」）
    round(cast(cancellations.matched_lines as numeric) / nullif(cancellations.cancellation_lines, 0), 6)
        as cancellation_matched_ratio,
    round(cancellations.matched_amount / nullif(cancellations.cancelled_revenue, 0), 6)
        as cancellation_matched_amount_ratio,
    -- 訪客交易算營收、不算客戶分析（ADR 0006）：揭露它占 Gross Revenue 多少，
    -- 讀者才知道客戶層級分析涵蓋了多少營收
    round(sales.guest_gross_revenue / nullif(sales.gross_revenue, 0), 6) as guest_revenue_share
from raw_rows
cross join sales
cross join cancellations
cross join rejected
cross join flags
