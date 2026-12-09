{#-
  每天每小時一列的銷售：date_key、transaction_hour、gross_revenue、orders、units_sold（含訪客交易）。
  mart_time_patterns（四種時間切法）與 mart_weekday_hour（星期 × 小時熱力圖）都從這裡往上加總，
  所以兩張表的「訂單歸在哪個時段」是同一個規則。

  訂單時間 = 發票「第一列」的時間（最早的日期與小時）。
  來源的時間戳記在明細上，同一張發票的明細可能跨過整點（真實資料 549245：11 點 27 列、12 點 6 列）。
  若依明細的時間分組，這張發票在 11 點、12 點各算一張訂單，各格的訂單數加總就會比
  Orders KPI 多。所以先把每張發票歸到一個時間點，營收、件數也跟著發票走：
  同一格的「營收 ÷ 訂單數」才是那個時段真正的客單價。
  每張發票只在一格出現，所以各格的訂單數相加 = Orders KPI（tests/test_kpi_marts.py 把關）。
-#}
{% macro sales_by_day_hour() -%}
    with invoice_times as (

        select
            invoice_no,
            date_key,
            transaction_hour
        from (
            select
                invoice_no,
                date_key,
                transaction_hour,
                row_number() over (
                    partition by invoice_no
                    order by date_key, transaction_hour
                ) as line_order
            from {{ ref('fact_sales') }}
        ) as lines
        where line_order = 1

    )

    select
        invoice_times.date_key,
        invoice_times.transaction_hour,
        sum(fact_sales.sales_amount) as gross_revenue,
        count(distinct fact_sales.invoice_no) as orders,
        sum(fact_sales.quantity) as units_sold
    from {{ ref('fact_sales') }} as fact_sales
    inner join invoice_times
        on fact_sales.invoice_no = invoice_times.invoice_no
    group by invoice_times.date_key, invoice_times.transaction_hour
{%- endmacro %}
