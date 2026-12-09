{#-
  交易國家（明細上的國家，下單當時寄送的國家）：fact_sales 與 fact_cancellations 共用。

  為什麼空白要變成 'Unknown'，而不是留 NULL：
    國家別報表（mart_country、mart_cancellation_analysis）用國家分組，NULL 那一組在 Power BI
    會顯示成空白，也很容易被篩選器漏掉，營收或取消就「從國家表上消失」。
    真實資料沒有空白國家，這是防範上游哪天送來空白。

  規則只寫在這裡：兩張 fact 都用它，所以銷售與取消的「不明國家」一定是同一個值，
  國家別的取消率不會因為兩邊寫法不同而對不上。
-#}
{% macro transaction_country(country) -%}
    coalesce({{ country }}, 'Unknown')
{%- endmacro %}
