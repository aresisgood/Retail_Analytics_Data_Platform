{#-
  跨資料庫 incremental fact 設定（ADR 0002）：
  fact_sales 與 fact_cancellations 共用同一組策略與索引設定，避免重複撰寫 target.type 分支。
  - PostgreSQL（default）：delete+insert 搭配 raw_row_id unique index。
  - BigQuery（bigquery）：merge（dbt-bigquery 不支援 delete+insert），不建立 Postgres 索引。
-#}
{% macro fact_incremental_strategy() -%}
    {{ return(adapter.dispatch('fact_incremental_strategy', 'retail_platform')()) }}
{%- endmacro %}

{% macro default__fact_incremental_strategy() -%}
    {{ return('delete+insert') }}
{%- endmacro %}

{% macro bigquery__fact_incremental_strategy() -%}
    {{ return('merge') }}
{%- endmacro %}

{% macro fact_unique_indexes(column_name='raw_row_id') -%}
    {{ return(adapter.dispatch('fact_unique_indexes', 'retail_platform')(column_name)) }}
{%- endmacro %}

{% macro default__fact_unique_indexes(column_name='raw_row_id') -%}
    {{ return([{'columns': [column_name], 'unique': True}]) }}
{%- endmacro %}

{% macro bigquery__fact_unique_indexes(column_name='raw_row_id') -%}
    {{ return([]) }}
{%- endmacro %}
