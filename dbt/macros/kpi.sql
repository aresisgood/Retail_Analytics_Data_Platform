{#-
  KPI 的算式（docs/spec.md 的 KPI 定義表），只寫在這裡一次。
  mart_kpi_monthly（每月）、mart_kpi_overall（全期間）、mart_country（每國）都用它，
  差別只在 group by 什麼；所以三張表的 Gross、Orders、AOV… 一定是同一個口徑。

  為什麼用 macro，而不是先做一張共用的 intermediate：
    「全期間的已識別客戶數」不能由各月加總（同一位客戶在兩個月都買，會被算兩次），
    各國的也一樣。COUNT(DISTINCT) 一定要在最終的分組上算，所以共用的是「算式」，不是「結果」。
-#}

{#- 銷售類 KPI：需要 fact_sales 與 dim_customer 的別名（join 由呼叫的 model 自己寫）。
    母體（ADR 0006）：營收、訂單、件數含訪客交易；identified_customers 只算已識別客戶，
    Unknown 成員的 customer_id 是 NULL，count(distinct) 不會把訪客算成一位客戶。 -#}
{% macro kpi_sales_measures(sales='fact_sales', customers='dim_customer') -%}
    sum({{ sales }}.sales_amount) as gross_revenue,
    count(distinct {{ sales }}.invoice_no) as orders,
    sum({{ sales }}.quantity) as units_sold,
    count(distinct {{ customers }}.customer_id) as identified_customers,
    sum(case when {{ sales }}.is_guest then {{ sales }}.sales_amount else 0 end) as guest_gross_revenue
{%- endmacro %}

{#- 取消類 KPI：Cancelled Revenue，依取消發生日歸屬（ADR 0004），含訪客取消。 -#}
{% macro kpi_cancellation_measures(cancellations='fact_cancellations') -%}
    sum({{ cancellations }}.cancelled_amount) as cancelled_revenue
{%- endmacro %}

{#- 取消率 = Cancelled Revenue ÷ Gross Revenue，四捨五入到 4 位（0.0365 = 3.65%）。
    商業問題 4「取消率最高的商品與國家」；Power BI 只能加總與篩選，比例必須在 mart 先算好
    （比例不能加總：兩個商品的取消率相加沒有意義）。沒有銷售時為 NULL（分母為 0，不是 0%）。 -#}
{% macro kpi_cancellation_rate(cancelled_revenue='cancelled_revenue', gross_revenue='gross_revenue') -%}
    round({{ cancelled_revenue }} / nullif({{ gross_revenue }}, 0), 4)
{%- endmacro %}

{#- AOV = Gross Revenue ÷ Orders，四捨五入到 2 位。沒有訂單時為 NULL（0 元客單價是錯的資訊）。 -#}
{% macro kpi_aov(gross_revenue='gross_revenue', orders='orders') -%}
    round({{ gross_revenue }} / nullif({{ orders }}, 0), 2)
{%- endmacro %}
