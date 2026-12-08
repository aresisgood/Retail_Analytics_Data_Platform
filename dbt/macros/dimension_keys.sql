{#-
  維度鍵（dimension key）：fact 與維度用同一個 macro 算鍵，算法只寫在這一個地方。

  為什麼不用 row_number() 編號：每次重建，編號都可能換人；fact 之後改成 incremental（Ticket 07）
  只處理新的列，舊列的鍵若跟著變，就會指到錯的客戶。用自然鍵（customer_id、stock_code）
  算 hash，同一個客戶永遠得到同一把鍵，fact 不必先 join 維度也能算出鍵。

  dbt.hash 是 dbt 內建的跨資料庫 macro（Postgres 用 md5，BigQuery 用 to_hex(md5(...))），
  第二階段搬到 BigQuery 時不用改。
-#}

{#- 訪客交易沒有 customer_id：hash(NULL) 是 NULL，改指向 Unknown 成員的固定鍵 '-1'（ADR 0006）。
    dim_customer 的 Unknown 成員也用 customer_key('null') 產生，兩邊一定一致。 -#}
{% macro customer_key(customer_id) -%}
    coalesce({{ dbt.hash(customer_id) }}, '-1')
{%- endmacro %}

{% macro product_key(stock_code) -%}
    {{ dbt.hash(stock_code) }}
{%- endmacro %}

{#- 日期鍵用人看得懂的整數 YYYYMMDD（例如 20101201），是維度建模對日期的慣例。
    用 extract 而不是 to_char，Postgres 與 BigQuery 都能跑。 -#}
{% macro date_key(date_expression) -%}
    cast(
        extract(year from {{ date_expression }}) * 10000
        + extract(month from {{ date_expression }}) * 100
        + extract(day from {{ date_expression }})
        as integer
    )
{%- endmacro %}
