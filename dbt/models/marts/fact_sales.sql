-- fact_sales：粒度為交易明細（Sales Line），star schema 的中心。
--
-- 哪些列算銷售由 intermediate 決定（line_type = 'SALE'），這裡不再重複判斷規則，
-- 規則只寫在一個地方。
--
-- fact 只放「鍵」與「數字」：商品名稱、客戶國家、星期幾這些描述，都到維度去查
-- （product_key → dim_product、customer_key → dim_customer、date_key → dim_date）。
-- 例外是「明細本身的屬性」：invoice_no 與 country（交易國家）。它們屬於這一列交易，
-- 不屬於任何維度成員（訪客交易沒有客戶卻有國家；客戶搬家後，舊交易的國家也不該跟著變），
-- 所以留在 fact（退化維度）。空白國家 → 'Unknown' 的規則在 macros/transaction_country.sql，
-- 與 fact_cancellations 共用；國家別 marts 直接讀 fact 的 country。
-- 鍵的算法在 macros/dimension_keys.sql，與維度共用，所以不必 join 維度就能算出鍵；
-- 對不對得上由 _marts.yml 的 relationships 測試把關。
--
-- 訪客交易照常收進來（ADR 0006）：customer_key 指向 dim_customer 的 Unknown 成員，is_guest 為 true。
-- invoice_no 留在 fact（退化維度）：發票沒有其他屬性，不值得獨立成一張維度，但算訂單數要用它。
--
-- incremental（Ticket 07，ADR 0003）：每次只寫需要寫的列，不必整張重建。
--   unique key = raw_row_id（「檔名:列序」，重建幾次都一樣）。
--   strategy = delete+insert：新的一批列中有同一個 raw_row_id，先刪舊列再寫入，重跑不會重複。
--
--   哪些列要寫（下方 is_incremental() 區塊）：
--     1. 上次之後新載入的原始列：loaded_at 比 fact 裡最新的還新。批次檔被修改時，Loader 會
--        刪掉這個檔案的舊列再重新載入，整個檔案的 loaded_at 都變新，所以「被修改的列」也在這裡。
--     2. fact 裡還沒有的銷售列：沒有重新載入，卻因為「別的檔案」而變成銷售的列。
--        例：12/2 有一列和 12/1 完全相同，原本被拒絕為重複列；12/1 修改後那列不見了，
--        12/2 這列變成「第一次出現」，要補進來。
--   哪些列要刪：pre_hook（macros/delete_fact_rows_without_source.sql）刪掉 intermediate
--     已經不再算成銷售的列（檔案中被刪掉的列、變成拒絕列或重複列的列）。
--
--   為什麼只看這兩種列就夠：fact_sales 的每一欄（鍵、數量、金額）都只由「這一列原始資料」算出來，
--     不依賴其他列。自己的原始列沒有重新載入、去向也沒變，內容就不可能變。
--   水位線取自 fact 自己的 max(loaded_at)，而不是「上次執行的時間」：某次 dbt build 中途失敗、
--     fact 沒寫成，下次的水位線還是舊的，那些列自然會再處理一次，不會漏。
--   full refresh（pipeline --full-refresh）時整張從 raw 重建；規則或欄位改變後要用它
--     （例：整合審查替兩張 fact 加上 country，既有的資料庫第一次執行要 --full-refresh）。
--   on_schema_change='fail'：欄位改了卻沒有 full refresh 就直接失敗，而不是悄悄留下少欄位的舊表。
--   intermediate 與維度仍是每次整張重建（table）：重複判斷、取消對應、維度的「最新國家」
--     都需要看全部的列，拆成 incremental 反而容易算錯；它們的成本見 docs/spec.md 的實測。

{{ config(
    materialized='incremental',
    unique_key='raw_row_id',
    incremental_strategy='delete+insert',
    on_schema_change='fail',
    pre_hook="{{ delete_fact_rows_without_source(ref('int_transactions_routed'), \"current_rows.line_type = 'SALE'\") }}",
    indexes=[{'columns': ['raw_row_id'], 'unique': True}]
) }}

with routed as (

    select * from {{ ref('int_transactions_routed') }}

),

sales_lines as (

    select
        raw_row_id,
        invoice_no,
        {{ customer_key('customer_id') }} as customer_key,
        {{ product_key('stock_code') }} as product_key,
        {{ date_key('invoice_date') }} as date_key,
        -- 時段分析（mart_time_patterns）用；日期以下的時間不放進 dim_date，否則維度會大 24 倍
        cast(extract(hour from invoice_date) as integer) as transaction_hour,
        {{ transaction_country('country') }} as country,
        quantity,
        unit_price,
        quantity * unit_price as sales_amount,
        is_missing_customer as is_guest,
        -- 原始列載入 raw 的時間：incremental 的水位線
        loaded_at
    from routed
    where line_type = 'SALE'

)

-- 欄位已在 sales_lines 列出；incremental 時要 join fact 自己，所以這裡只取 sales_lines 的欄位
select sales_lines.*
from sales_lines
{% if is_incremental() %}
-- 用 left join 找「fact 裡還沒有的列」，不用 not exists：not exists 和 or 寫在一起時，
-- Postgres 只能逐列查索引（真實資料 100 萬次，約 5 秒）；left join 可以整批 hash join（約 0.3 秒）
left join {{ this }} as existing
    on existing.raw_row_id = sales_lines.raw_row_id
where
    sales_lines.loaded_at > (select max(loaded_at) from {{ this }})
    -- fact 是空表時 max 為 NULL，上一行永遠不成立；這一行讓每一列都成立，所以不會漏
    or existing.raw_row_id is null
{% endif %}
