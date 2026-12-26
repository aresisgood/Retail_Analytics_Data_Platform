{#-
  跨資料庫日期工具 macro（ADR 0002）：包裝 PostgreSQL 與 BigQuery 方言不同的日期函式，
  供 dim_date 建立日期骨架與衍生欄位。

  未包裝的標準項目（extract year/quarter/month/day）與 dbt 內建 macro（dbt.date_trunc、
  dbt.last_day、dbt.dateadd、dbt.datediff）由模型直接呼叫。
-#}

{#- 依起訖日期欄位（含頭尾）產生「一天一列」的日期序列，用於 CROSS JOIN 展開 date spine。
    不用 dbt.date_spine：該 macro 在編譯期先查表取範圍，無法對動態 CTE 或 dbt unit test mock 運作。 -#}
{% macro generate_date_series(start_date, end_date, alias='calendar_day') -%}
    {{ return(adapter.dispatch('generate_date_series', 'retail_platform')(start_date, end_date, alias)) }}
{%- endmacro %}

{% macro default__generate_date_series(start_date, end_date, alias='calendar_day') -%}
    generate_series({{ start_date }}, {{ end_date }}, interval '1 day') as {{ alias }}
{%- endmacro %}

{% macro bigquery__generate_date_series(start_date, end_date, alias='calendar_day') -%}
    unnest(generate_date_array({{ start_date }}, {{ end_date }}, interval 1 day)) as {{ alias }}
{%- endmacro %}

{#- 英文月份全名（不補空白，例如 'January'、'December'）。 -#}
{% macro month_name(date_expression) -%}
    {{ return(adapter.dispatch('month_name', 'retail_platform')(date_expression)) }}
{%- endmacro %}

{% macro default__month_name(date_expression) -%}
    to_char({{ date_expression }}, 'FMMonth')
{%- endmacro %}

{% macro bigquery__month_name(date_expression) -%}
    format_date('%B', {{ date_expression }})
{%- endmacro %}

{#- ISO 8601 週次（1–53，週一開始）。
    Postgres 的 extract(week) 即為 ISO 週；BigQuery 的 extract(week) 從週日起算，必須用 isoweek。 -#}
{% macro iso_week(date_expression) -%}
    {{ return(adapter.dispatch('iso_week', 'retail_platform')(date_expression)) }}
{%- endmacro %}

{% macro default__iso_week(date_expression) -%}
    cast(extract(week from {{ date_expression }}) as {{ dbt.type_int() }})
{%- endmacro %}

{% macro bigquery__iso_week(date_expression) -%}
    cast(extract(isoweek from {{ date_expression }}) as {{ dbt.type_int() }})
{%- endmacro %}

{#- ISO 星期（1 = 週一 … 7 = 週日）。
    Postgres 用 extract(isodow)；BigQuery 的 dayofweek 為 1 = 週日 … 7 = 週六，平移為 ISO。 -#}
{% macro iso_day_of_week(date_expression) -%}
    {{ return(adapter.dispatch('iso_day_of_week', 'retail_platform')(date_expression)) }}
{%- endmacro %}

{% macro default__iso_day_of_week(date_expression) -%}
    cast(extract(isodow from {{ date_expression }}) as {{ dbt.type_int() }})
{%- endmacro %}

{% macro bigquery__iso_day_of_week(date_expression) -%}
    cast(mod(extract(dayofweek from {{ date_expression }}) + 5, 7) + 1 as {{ dbt.type_int() }})
{%- endmacro %}
