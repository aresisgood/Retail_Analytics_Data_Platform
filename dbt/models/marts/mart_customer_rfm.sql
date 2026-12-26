-- mart_customer_rfm：RFM 分數與分群，粒度為「一位已識別客戶一列」。
--
-- 母體：有購買過（fact_sales 有銷售明細）的已識別客戶。
--   - 訪客交易不算（ADR 0006）：沒有 customer_id，無法知道是不是同一個人回來買
--   - 只有取消、沒有購買的客戶不算：沒有最後購買日，Recency 無從算起
--
-- 三個指標（spec 的 KPI 定義）：
--   - Recency（R）：參考日 − 最後購買日（天）。越小越好
--   - Frequency（F）：不同訂單數（invoice_no）。一張發票買 10 樣商品仍是 1 次購買
--   - Monetary（M）：客戶的 Net Revenue = 銷售金額 − 取消金額
--
-- 為什麼 Monetary 用 Net Revenue，而不是 Gross Revenue？（作者的學習題，答案寫在這裡）
--   RFM 要回答的是「這位客戶實際帶來多少錢」，用來決定把行銷預算花在誰身上。
--   Gross 只看下單，取消的部分也算進去：下了大單又整筆取消的客戶，用 Gross 會被排成 VIP，
--   但店裡一毛錢也沒收到。真實資料就有：客戶 16446 在 2011-12-09 下了一張 80,995 件、
--   168,469.60 的訂單，12 分鐘後整筆取消。只看 Gross，他是全部客戶中第 8 高、穩穩的 VIP；
--   用 Net，他實際只帶來 2.90，M = 1，分群為 Potential（2026-12 實測）。
--   經常「下單再退」的批發客也會被高估。營業現場的直覺也一樣：業績要看扣掉退貨後的淨額。
--   代價：取消依「取消發生日」歸屬（ADR 0004），參考日之前的取消會扣掉，
--   即使原訂單早於資料起始日（對不到原訂單）。所以少數客戶的 Net 會 ≤ 0，處理方式見下方。
--
-- 分數：三項各依資料分布切成五等分給 1–5 分（門檻不手寫，spec）。
--   作法：percent_rank()（0 到 1 的排名百分位）× 5，無條件捨去後 + 1，最高封頂 5。
--   為什麼不用 ntile(5)：ntile 硬切成人數相同的五組，同樣值的客戶可能被切到不同組
--   （例如上千位「只買過 1 次」的客戶，有人拿 1 分、有人拿 2 分），而且每次執行切法可能不同。
--   percent_rank 對同樣的值給同樣的百分位，所以同值一定同分，結果可重現。
--   代價：值大量重複時，某些分數可能沒有人（例如超過 20% 的客戶只買 1 次，F 就不會有 2 分）。
--   Recency 越小越好，所以依「天數由大到小」排名：最久沒來的拿 1 分。
--
-- Net Revenue ≤ 0 的客戶：M 一律為 1，而且不參與排名。
--   他們沒有帶來營收，「最低分」是唯一合理的分數；把他們排除在排名外，
--   其他客戶的 M 才是在「有貢獻營收的客戶」之間比較，不會被一群負數客戶擠壓。
--
-- 分群：分數組合對應到五個分群的規則放在 seed rfm_segment_rules（調整規則只改 CSV，不改 SQL）。
--   每條規則是 R、F、M 各自的分數範圍；一位客戶可能同時符合多條，取 priority 最小的那條。
--
-- 營收集中度（Ticket 14，商業問題 1「前 20% 客戶貢獻多少營收」）：
--   net_revenue_rank：Net Revenue 由高到低的名次，同額依 customer_key，結果可重現。
--   net_revenue_decile：依名次切成 10 組，1 = 營收最高的 10%。前 d 組恰好是名次 ≤ ceil(人數 × d/10)
--   的客戶（人數不整除時前面的組多一人），所以「decile ≤ 2」就是 Key Findings 的「前 20% 客戶」。
--   Power BI 只能加總與篩選，排名和分組必須在這裡先算好。

with reference as (

    {% if var('rfm_reference_date') is not none -%}
    -- dbt 變數有設定：回到那一天重算（例如 dbt build --vars '{rfm_reference_date: 2011-09-01}'）
    select cast('{{ var("rfm_reference_date") }}' as date) as reference_date
    {%- else -%}
    -- 預設：資料最後一天的隔天，最後一天有買的客戶 Recency = 1，不會是 0
    select cast({{ dbt.dateadd('day', 1, 'max(full_date)') }} as date) as reference_date
    from {{ ref('dim_date') }}
    {%- endif %}

),

-- 只看參考日「之前」發生的事：設定較早的參考日時，等於站在那一天看客戶，
-- 之後的購買與取消當時還沒發生。預設參考日在資料之後，所以全部都算。
sales as (

    select
        fact_sales.customer_key,
        fact_sales.invoice_no,
        fact_sales.sales_amount,
        dim_date.full_date
    from {{ ref('fact_sales') }} as fact_sales
    inner join {{ ref('dim_date') }} as dim_date
        on fact_sales.date_key = dim_date.date_key
    cross join reference
    where not fact_sales.is_guest
        and dim_date.full_date < reference.reference_date

),

cancellations as (

    select
        fact_cancellations.customer_key,
        fact_cancellations.cancelled_amount,
        dim_date.full_date
    from {{ ref('fact_cancellations') }} as fact_cancellations
    inner join {{ ref('dim_date') }} as dim_date
        on fact_cancellations.date_key = dim_date.date_key
    cross join reference
    where not fact_cancellations.is_guest
        and dim_date.full_date < reference.reference_date

),

customer_sales as (

    select
        customer_key,
        max(full_date) as last_purchase_date,
        count(distinct invoice_no) as frequency,
        sum(sales_amount) as gross_revenue
    from sales
    group by customer_key

),

customer_cancellations as (

    select
        customer_key,
        sum(cancelled_amount) as cancelled_revenue
    from cancellations
    group by customer_key

),

customer_metrics as (

    -- 從有購買的客戶出發（left join 取消）：只有取消的客戶自然不會出現
    select
        customer_sales.customer_key,
        reference.reference_date,
        customer_sales.last_purchase_date,
        {{ dbt.datediff('customer_sales.last_purchase_date', 'reference.reference_date', 'day') }}
            as recency_days,
        customer_sales.frequency,
        customer_sales.gross_revenue
        - coalesce(customer_cancellations.cancelled_revenue, 0) as net_revenue
    from customer_sales
    cross join reference
    left join customer_cancellations
        on customer_sales.customer_key = customer_cancellations.customer_key

),

scored as (

    select
        *,
        {{ rfm_quintile_score('percent_rank() over (order by recency_days desc)') }} as r_score,
        {{ rfm_quintile_score('percent_rank() over (order by frequency)') }} as f_score,
        case
            when net_revenue <= 0 then 1
            -- partition 把 ≤ 0 與 > 0 分開排名；≤ 0 那組的結果被上面的 when 蓋掉
            else {{ rfm_quintile_score('percent_rank() over (partition by net_revenue > 0 order by net_revenue)') }}
        end as m_score,
        row_number() over (order by net_revenue desc, customer_key) as net_revenue_rank,
        count(*) over () as customer_count
    from customer_metrics

),

matched_rules as (

    select
        scored.customer_key,
        rules.segment,
        row_number() over (partition by scored.customer_key order by rules.priority) as rule_rank
    from scored
    inner join {{ ref('rfm_segment_rules') }} as rules
        on scored.r_score between rules.r_min and rules.r_max
        and scored.f_score between rules.f_min and rules.f_max
        and scored.m_score between rules.m_min and rules.m_max

)

select
    scored.customer_key,
    dim_customer.customer_id,
    scored.reference_date,
    scored.last_purchase_date,
    scored.recency_days,
    scored.frequency,
    scored.net_revenue,
    scored.r_score,
    scored.f_score,
    scored.m_score,
    scored.net_revenue_rank,
    -- 名次 r 落在第 floor((r − 1) × 10 ÷ 人數) + 1 組：前 d 組恰好有 ceil(人數 × d/10) 人
    cast(floor((scored.net_revenue_rank - 1) * 10.0 / scored.customer_count) + 1 as integer)
        as net_revenue_decile,
    -- 例如 '545'：Dashboard 上一眼看出三項分數
    {{ dbt.concat([
        "cast(scored.r_score as " ~ dbt.type_string() ~ ")",
        "cast(scored.f_score as " ~ dbt.type_string() ~ ")",
        "cast(scored.m_score as " ~ dbt.type_string() ~ ")"
    ]) }} as rfm_cell,
    matched_rules.segment
from scored
inner join {{ ref('dim_customer') }} as dim_customer
    on scored.customer_key = dim_customer.customer_key
left join matched_rules
    on scored.customer_key = matched_rules.customer_key
    and matched_rules.rule_rank = 1
