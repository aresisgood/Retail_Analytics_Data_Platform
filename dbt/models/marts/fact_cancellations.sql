-- fact_cancellations：粒度為取消明細（Cancellation Line），一列 C 發票的明細一列。
--
-- 取消不是錯誤，也不回頭沖銷原訂單（ADR 0004）：它是另一個事件，依「取消發生日」歸屬期間。
-- 所以 date_key 是取消那天，Net Revenue = Gross − Cancelled 時，過去已發佈的月份不會被改寫。
--
-- 哪些列是取消、取消對應到哪筆銷售，都由 intermediate 決定（int_cancellations_matched），
-- 這裡只挑欄位、算鍵與金額，規則只寫在一個地方。
-- country（交易國家）與 fact_sales 相同，是明細本身的屬性，規則在 macros/transaction_country.sql。
-- 鍵與 fact_sales 共用 macros/dimension_keys.sql：訪客取消的 customer_key 指向 Unknown 成員。
--
-- incremental（Ticket 07）：設定與 fact_sales 相同（unique key = raw_row_id、delete+insert、
-- pre_hook 刪掉已不再是取消明細的列），詳細說明見 fact_sales.sql。差別在「哪些列要寫」：
--   1. 上次之後新載入的原始列（loaded_at 比 fact 裡最新的還新），與 fact_sales 相同
--   2. fact 裡沒有、或「取消對應的結果」和 fact 裡不一樣的列
-- 第 2 點是 fact_sales 沒有的：取消對應要看「別的檔案」的銷售列，取消自己沒變，結果也可能變。
--   - 晚到取消（最常見）：新的取消對到之前批次已載入的銷售。取消列本身是新載入的，第 1 點就涵蓋，
--     而 intermediate 每次都拿全部的銷售列來比對，所以對得到之前的批次
--   - 原訂單的檔案被修改：原本對到的銷售被刪掉或改了，取消要改對別筆或變成 UNMATCHED，
--     否則 matched_sales_key 會指向不存在、甚至是換了內容的列
--   - 補跑較早的批次檔（backfill）：原本 UNMATCHED 的取消，現在找得到原訂單了
-- 取消明細只有約 1.8 萬列，每次和 fact 逐列比對對應結果很便宜。

{{ config(
    materialized='incremental',
    unique_key='raw_row_id',
    incremental_strategy='delete+insert',
    on_schema_change='fail',
    pre_hook="{{ delete_fact_rows_without_source(ref('int_cancellations_matched')) }}",
    indexes=[{'columns': ['raw_row_id'], 'unique': True}]
) }}

with matched as (

    select * from {{ ref('int_cancellations_matched') }}

),

cancellation_lines as (

    select
        raw_row_id,
        invoice_no,
        {{ customer_key('customer_id') }} as customer_key,
        {{ product_key('stock_code') }} as product_key,
        {{ date_key('invoice_date') }} as date_key,
        -- 來源的取消數量是負數；fact 存正數，加總時不用處處記得加負號
        {{ transaction_country('country') }} as country,
        -quantity as cancelled_quantity,
        unit_price,
        -quantity * unit_price as cancelled_amount,
        is_missing_customer as is_guest,
        match_status,
        -- 原訂單那列銷售明細的 raw_row_id（= fact_sales 的 unique key）；UNMATCHED 為 NULL
        matched_sales_key,
        days_to_cancel,
        -- 原始列載入 raw 的時間：incremental 的水位線
        loaded_at
    from matched

)

-- 欄位已在 cancellation_lines 列出；incremental 時要 join fact 自己，所以這裡只取它的欄位
select cancellation_lines.*
from cancellation_lines
{% if is_incremental() %}
-- 用 left join 比對 fact 目前的內容（理由見 fact_sales.sql）。
-- match_status 由 matched_sales_key 決定，不用另外比；is distinct from 把 NULL 與 NULL 視為相同
left join {{ this }} as existing
    on existing.raw_row_id = cancellation_lines.raw_row_id
where
    cancellation_lines.loaded_at > (select max(loaded_at) from {{ this }})
    or existing.raw_row_id is null
    or existing.matched_sales_key is distinct from cancellation_lines.matched_sales_key
    or existing.days_to_cancel is distinct from cancellation_lines.days_to_cancel
{% endif %}
