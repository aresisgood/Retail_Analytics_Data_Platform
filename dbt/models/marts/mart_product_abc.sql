-- mart_product_abc：商品組合分析（ABC／Pareto）與商品別取消率，粒度為「一個有銷售的商品一列」。
-- 回答商業問題 3：A 級商品占多少 SKU、貢獻多少營收？C 級長尾的 SKU 數與營收占比是多少？
-- 以及商業問題 4 的一半：取消率最高的商品是哪些？（國家那一半在 mart_country）
--
-- 規則（docs/spec.md「ABC」）：
--   1. 每個商品的 Gross Revenue = SUM(fact_sales.sales_amount)。ABC 只看銷售，取消不扣
--      （ABC 問的是「誰賣得動」）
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
-- 取消率（cancelled_revenue、cancellation_rate）為什麼放在這張表：
--   取消率的分母是這個商品的 Gross Revenue，粒度剛好是「一個有銷售的商品」，與 ABC 相同；
--   放在同一列，Dashboard 可以直接看「A 級商品裡誰的取消率高」。算式與 mart_country 共用
--   macros/kpi.sql。取消依取消發生日歸屬（ADR 0004），這裡是全期間，所以不受歸屬方式影響。
--   解讀注意：銷售額很小的商品，一筆取消就能讓取消率很高，排名時請搭配 gross_revenue 或 abc_class 篩選。
--
-- 淨額（net_revenue、net_units_sold，Ticket 14）：Dashboard 的「Top 商品」用淨額排名。
--   ABC 依 Gross 分級（誰賣得動），但給主管看的暢銷榜若用 Gross，會被整張作廢的大單誤導：
--   真實資料的 PAPER CRAFT , LITTLE BIRDIE 一張訂單 80,995 件、12 分鐘後整筆取消，
--   用 Gross 是營收第 4 名、數量第 6 名，實際上一件也沒賣出。Power BI 只能加總，相減在這裡做。
--
-- 只有出現在取消、從沒賣出的商品不在這張表（沒有營收，談不上占比與取消率；多半是原訂單早於
-- 資料起始日）。所以這張表的 cancelled_revenue 加總會略小於 Cancelled Revenue KPI，
-- 那些取消仍在 mart_cancellation_analysis 與 fact_cancellations 裡。
-- 門檻不寫死：改 dbt_project.yml 的 vars，或執行時加 --vars 即可。

with sales as (

    select * from {{ ref('fact_sales') }}

),

cancellations as (

    select * from {{ ref('fact_cancellations') }}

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

product_cancellations as (

    select
        cancellations.product_key,
        {{ kpi_cancellation_measures('cancellations') }},
        sum(cancellations.cancelled_quantity) as cancelled_units
    from cancellations
    group by cancellations.product_key

),

ranked as (

    select
        product_revenue.*,
        coalesce(product_cancellations.cancelled_revenue, 0) as cancelled_revenue,
        coalesce(product_cancellations.cancelled_units, 0) as cancelled_units,
        row_number() over revenue_order as gross_revenue_rank,
        product_revenue.gross_revenue / sum(product_revenue.gross_revenue) over () as gross_revenue_share,
        sum(product_revenue.gross_revenue) over (
            revenue_order rows between unbounded preceding and current row
        ) / sum(product_revenue.gross_revenue) over () as cumulative_gross_revenue_share
    from product_revenue
    left join product_cancellations
        on product_revenue.product_key = product_cancellations.product_key
    window revenue_order as (order by product_revenue.gross_revenue desc, product_revenue.stock_code)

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
    end as abc_class,
    cancelled_revenue,
    {{ kpi_cancellation_rate('cancelled_revenue', 'gross_revenue') }} as cancellation_rate,
    gross_revenue - cancelled_revenue as net_revenue,
    cancelled_units,
    units_sold - cancelled_units as net_units_sold
from ranked
