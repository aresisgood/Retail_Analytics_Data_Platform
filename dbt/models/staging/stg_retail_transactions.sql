-- staging：一對一對應 raw.retail_transactions，一列原始列 → 一列 staging。
-- 只做「整理」，不做「判斷」（判斷每一列的去向是 intermediate 的工作，Ticket 04）。
--
--   1. 改名為 snake_case
--   2. 文字欄位 trim 前後空白，空字串轉 NULL；Customer ID 由浮點字串正規化為整數字串；
--      StockCode 轉大寫
--   3. 數字與時間安全轉型（macros/cast_or_null.sql）：能轉就轉，不能轉給 NULL；
--      原始文字原封不動保留在 *_raw

{%- set integer_pattern = '^[+-]?[0-9]+$' %}
{%- set decimal_pattern = '^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$' %}
{%- set timestamp_pattern = '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}(:[0-9]{2})?$' %}

with source as (

    select * from {{ source('raw', 'retail_transactions') }}

)

select
    -- 追蹤欄位
    _raw_row_id as raw_row_id,
    _source_file as source_file,
    _row_number as row_number,
    _loaded_at as loaded_at,

    -- 文字欄位
    nullif(trim({{ adapter.quote('Invoice') }}), '') as invoice_no,
    -- 轉大寫：來源有 173 個小寫代碼（85123a），其中 172 個也有大寫版本（85123A），是同一個商品。
    -- 不轉的話 dim_product 會把同一商品拆成兩列，ABC 分級與商品排行都會失真（docs/spec.md）
    upper(nullif(trim({{ adapter.quote('StockCode') }}), '')) as stock_code,
    nullif(trim({{ adapter.quote('Description') }}), '') as description,
    -- 上游若經過試算表，客戶編號可能變成 '17850.0'，去掉小數點後的 0
    nullif(regexp_replace(trim({{ adapter.quote('Customer ID') }}), '[.]0+$', ''), '') as customer_id,
    nullif(trim({{ adapter.quote('Country') }}), '') as country,

    -- 數字與時間
    {{ cast_or_null(adapter.quote('Quantity'), 'integer', integer_pattern) }} as quantity,
    {{ adapter.quote('Quantity') }} as quantity_raw,

    {{ cast_or_null(adapter.quote('InvoiceDate'), 'timestamp', timestamp_pattern) }} as invoice_date,
    {{ adapter.quote('InvoiceDate') }} as invoice_date_raw,

    {{ cast_or_null(adapter.quote('Price'), 'numeric', decimal_pattern) }} as unit_price,
    {{ adapter.quote('Price') }} as unit_price_raw

from source
