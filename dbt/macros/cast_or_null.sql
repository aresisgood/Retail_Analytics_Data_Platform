{#-
  安全轉型（跨資料庫，ADR 0002）：能轉就轉，不能轉給 NULL，不會讓整個查詢報錯。

  兩道關卡缺一不可：
    1. 格式（pattern）：先確認長得像「一般的數字／日期」。
       Postgres 的轉型會接受一些特殊字：numeric 收 'NaN'、'Infinity'，
       timestamp 收 'now'、'today'、'infinity'。這些不是真的交易資料，必須擋掉，
       否則 'NaN' 會通過 unit_price > 0（Postgres 把 NaN 排在所有數字之上），
       讓 Gross Revenue 變成 NaN。
    2. 合法性：格式對了，值也要合法，例如 '2010-13-45' 格式像日期，但沒有 13 月。
       - PostgreSQL（default）：使用 ~ 比對格式，搭配 pg_input_is_valid()（Postgres 16+）。
       - BigQuery（bigquery）：使用 regexp_contains() 比對格式，搭配 safe_cast()。

  不能取名 safe_cast：dbt 內建同名 macro，unit test 用它轉 fixture 的型別，
  專案裡的同名 macro 會把它蓋掉，讓所有 unit test 壞掉。
-#}
{% macro cast_or_null(column, data_type, pattern) -%}
    {{ return(adapter.dispatch('cast_or_null', 'retail_platform')(column, data_type, pattern)) }}
{%- endmacro %}

{% macro default__cast_or_null(column, data_type, pattern) %}
    case
        when trim({{ column }}) ~ '{{ pattern }}'
            and pg_input_is_valid(trim({{ column }}), '{{ data_type }}')
            then trim({{ column }})::{{ data_type }}
    end
{% endmacro %}

{% macro bigquery__cast_or_null(column, data_type, pattern) %}
    {%- set bq_types = {'integer': 'int64', 'numeric': 'numeric', 'timestamp': 'timestamp'} -%}
    {%- set bq_type = bq_types.get(data_type | lower, data_type) -%}
    case
        when regexp_contains(trim({{ column }}), r'{{ pattern }}')
            then safe_cast(trim({{ column }}) as {{ bq_type }})
    end
{% endmacro %}
