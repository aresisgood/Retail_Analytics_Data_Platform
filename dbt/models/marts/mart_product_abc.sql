-- mart_product_abc：商品組合分析（ABC／Pareto），粒度為「一個有銷售的商品一列」。
-- 回答商業問題 3：A 級商品占多少 SKU、貢獻多少營收？C 級長尾的 SKU 數與營收占比是多少？
--
-- 規則（docs/spec.md「ABC」）：
--   1. 每個商品的 Gross Revenue = SUM(fact_sales.sales_amount)。只看銷售，取消不扣（ABC 問的是
--      「誰賣得動」；取消另有 mart_cancellation_analysis）
--   2. 由高到低排序，算「累積占比」= 到這個商品為止（含自己）的累積營收 ÷ 全部 Gross Revenue
--   3. 依 dbt 變數分級，門檻「含等號」：
--        累積占比 ≤ abc_class_a_max_share（預設 0.80）→ A
--        累積占比 ≤ abc_class_b_max_share（預設 0.95）→ B
--        其餘 → C
--      所以累積占比「剛好」0.80 的商品是 A，剛好 0.95 的是 B。
--      副作用：如果第一名商品自己就占 85%，它會是 B（累積占比已超過 0.80），這是「依累積占比
--      切線」定義的必然結果，不是錯誤。
--
-- 營收相同的商品：依 stock_code 排序決定先後，排名與分級每次重建都一樣。
-- 若只依營收排序，視窗函數預設的 range 會讓同額商品拿到「相同」的累積值，
-- 兩個同額商品會一起跨過門檻；加上 stock_code 後順序唯一，再寫明 rows between（逐列累加）表達意圖。
--
-- 只有出現在取消、從沒賣出的商品不在這張表（沒有營收，談不上占比）。
-- 門檻不寫死：改 dbt_project.yml 的 vars，或執行時加 --vars 即可。

with sales as (

    select * from {{ ref('fact_sales') }}

),

products as (

    select * from {{ ref('dim_product') }}

),

product_revenue as (

    select
        products.product_key,
        products.stock_code,
        products.product_name,
        sum(sales.sales_amount) as gross_revenue,
        sum(sales.quantity) as units_sold,
        count(distinct sales.invoice_no) as orders
    from sales
    inner join products
        on sales.product_key = products.product_key
    group by products.product_key, products.stock_code, products.product_name

),

ranked as (

    select
        *,
        row_number() over revenue_order as gross_revenue_rank,
        gross_revenue / sum(gross_revenue) over () as gross_revenue_share,
        sum(gross_revenue) over (
            revenue_order rows between unbounded preceding and current row
        ) / sum(gross_revenue) over () as cumulative_gross_revenue_share
    from product_revenue
    window revenue_order as (order by gross_revenue desc, stock_code)

)

select
    product_key,
    stock_code,
    product_name,
    gross_revenue,
    units_sold,
    orders,
    gross_revenue_rank,
    gross_revenue_share,
    cumulative_gross_revenue_share,
    case
        when cumulative_gross_revenue_share <= {{ var('abc_class_a_max_share') }} then 'A'
        when cumulative_gross_revenue_share <= {{ var('abc_class_b_max_share') }} then 'B'
        else 'C'
    end as abc_class
from ranked
