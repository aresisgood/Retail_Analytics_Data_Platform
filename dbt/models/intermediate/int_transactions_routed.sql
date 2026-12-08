-- intermediate：判斷每一列原始列的去向。一列 staging → 一列結果，不多不少。
--
-- 去向（line_type）只有三種：SALE（交易明細）、CANCELLATION（取消明細）、REJECTED（拒絕列）。
-- spec 的第四種「保留但加標記」= SALE／CANCELLATION 再加上 is_missing_customer。
--
-- 判斷順序（docs/spec.md）：同一列符合多個條件時，取「最先」符合的原因碼。
--   1. MISSING_INVOICE → MISSING_STOCK_CODE → INVALID_DATE
--   2. DUPLICATE_RECORD
--   3. NON_MERCHANDISE（seeds/non_merchandise_stock_codes.csv）
--   4. 取消判斷：C 發票數量必須為負，否則 INVALID_QUANTITY
--   5. 非取消明細數量必須為正，否則 INVALID_QUANTITY
--   6. 單價必須為正，否則 INVALID_PRICE
--   7. 通過但缺少 Customer ID → 照常保留，另外標記 MISSING_CUSTOMER（ADR 0006）
--
-- 為什麼重複排在非商品之前：DUPLICATE_RECORD 要回答「來源系統送了幾列重複資料」。
-- 若非商品先判斷，重複的 POST 列兩列都會算成 NON_MERCHANDISE，重複數被低估、非商品數被高估。
-- 兩種都是拒絕，所以 fact_sales 與 Gross Revenue 不受影響，變的是各原因碼的數量（Run Summary）。

with staged as (

    select * from {{ ref('stg_retail_transactions') }}

),

non_merchandise as (

    select * from {{ ref('non_merchandise_stock_codes') }}

),

with_rule_inputs as (

    select
        staged.*,

        -- 重複：所有來源欄位都相同。依載入順序（檔名、列序）編號，第 1 次出現的保留，其餘拒絕。
        -- 列序要用數字排序，不能用 raw_row_id（文字排序 :10 會排在 :9 前面）
        row_number() over duplicate_group as occurrence,
        first_value(staged.raw_row_id) over duplicate_group as first_raw_row_id,

        non_merchandise.stock_code is not null as is_non_merchandise,
        non_merchandise.category as non_merchandise_category,

        staged.invoice_no like 'C%' as is_cancellation_invoice

    from staged
    left join non_merchandise
        on staged.stock_code = non_merchandise.stock_code

    window duplicate_group as (
        -- 一律比對 trim 後的文字（前後空白看不見，不算不同）。文字欄位用 staging 整理後的值；
        -- 數字與日期比對原始文字：轉型失敗的 'abc' 與 'xyz' 都是 NULL，用轉型後的值比會被誤判為重複
        partition by
            staged.invoice_no, staged.stock_code, staged.description,
            staged.customer_id, staged.country,
            trim(staged.quantity_raw), trim(staged.invoice_date_raw), trim(staged.unit_price_raw)
        order by staged.source_file, staged.row_number
    )

),

with_reason_code as (

    select
        *,
        case
            when invoice_no is null then 'MISSING_INVOICE'
            when stock_code is null then 'MISSING_STOCK_CODE'
            when invoice_date is null then 'INVALID_DATE'
            when occurrence > 1 then 'DUPLICATE_RECORD'
            when is_non_merchandise then 'NON_MERCHANDISE'
            -- is not true 同時擋掉 false 與 NULL（無法轉型）：只寫 = false 的話，NULL 會悄悄溜過所有條件
            when is_cancellation_invoice and (quantity < 0) is not true then 'INVALID_QUANTITY'
            when not is_cancellation_invoice and (quantity > 0) is not true then 'INVALID_QUANTITY'
            when (unit_price > 0) is not true then 'INVALID_PRICE'
        end as reason_code
    from with_rule_inputs

)

select
    raw_row_id,
    source_file,
    row_number,
    -- 原始列載入 raw 的時間：incremental fact 的水位線（Ticket 07），也是 rejected／flags 的 created_at
    loaded_at,
    invoice_no,
    stock_code,
    description,
    customer_id,
    country,
    quantity,
    invoice_date,
    unit_price,

    case
        when reason_code is not null then 'REJECTED'
        when is_cancellation_invoice then 'CANCELLATION'
        else 'SALE'
    end as line_type,

    reason_code,

    case reason_code
        when 'MISSING_INVOICE' then '缺少發票號碼'
        when 'MISSING_STOCK_CODE' then '缺少商品代碼'
        when 'INVALID_DATE' then 'InvoiceDate 無法解析：' || coalesce(invoice_date_raw, '（空白）')
        when 'DUPLICATE_RECORD' then '所有來源欄位與 ' || first_raw_row_id || ' 完全相同'
        when 'NON_MERCHANDISE' then '非商品代碼（' || non_merchandise_category || '）：' || stock_code
        when 'INVALID_QUANTITY' then
            case
                when is_cancellation_invoice then '取消發票的數量必須為負數：'
                else '數量必須為正數：'
            end || coalesce(quantity_raw, '（空白）')
        when 'INVALID_PRICE' then '單價必須為正數：' || coalesce(unit_price_raw, '（空白）')
    end as reason_message,

    reason_code is null and customer_id is null as is_missing_customer

from with_reason_code
