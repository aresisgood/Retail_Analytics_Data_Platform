-- 每一列原始列只有一個去向：intermediate 的列數必須等於 raw 的列數。
-- （intermediate 的 raw_row_id 另有 unique 測試，所以列數相等 = 每列剛好一次，沒有漏也沒有重複。）
-- singular test：查詢回傳任何列就算失敗。

with raw_rows as (

    select count(*) as row_count from {{ source('raw', 'retail_transactions') }}

),

routed_rows as (

    select count(*) as row_count from {{ ref('int_transactions_routed') }}

)

select
    raw_rows.row_count as raw_row_count,
    routed_rows.row_count as routed_row_count
from raw_rows
cross join routed_rows
where raw_rows.row_count <> routed_rows.row_count
