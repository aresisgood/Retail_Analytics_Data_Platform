-- dim_product：商品維度，粒度為「一個 stock_code 一列」。Type 1，只保留現況。
--
-- 商品名稱（product_name）：同一個代碼在來源裡會有好幾種描述（錯字、改名、大小寫不同），
-- 取「最常出現」的那一個；次數相同時取最新出現的（商品改名時，新名字才是現況）。
-- 空白描述不投票。
--
-- 粒度受 staging「StockCode 轉大寫」影響（docs/spec.md）：85123a 與 85123A 合併成同一列，
-- 兩者的描述一起投票。
--
-- 商品的來源是銷售與取消明細（被拒絕的列不算，所以運費、禮券等非商品不會出現）。
-- 只出現在取消明細的商品也要有一列，否則取消 fact（Ticket 06）指不到商品。

with accepted_lines as (

    select * from {{ ref('int_transactions_routed') }}
    where line_type in ('SALE', 'CANCELLATION')

),

products as (

    select distinct stock_code
    from accepted_lines

),

description_votes as (

    select
        stock_code,
        description,
        count(*) as occurrences,
        max(invoice_date) as last_seen_at
    from accepted_lines
    where description is not null
    group by stock_code, description

),

most_frequent_description as (

    select
        stock_code,
        description
    from (
        select
            stock_code,
            description,
            row_number() over (
                partition by stock_code
                -- 最後再依描述文字排序，完全平手時結果仍然固定
                order by occurrences desc, last_seen_at desc, description
            ) as vote_rank
        from description_votes
    ) as ranked
    where vote_rank = 1

)

select
    {{ product_key('products.stock_code') }} as product_key,
    products.stock_code,
    most_frequent_description.description as product_name
from products
left join most_frequent_description
    on products.stock_code = most_frequent_description.stock_code
