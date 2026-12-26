{#
    dbt 預設會把 schema 組成「<target schema>_<自訂 schema>」，例如 analytics_staging。
    - PostgreSQL（dev）：本專案希望每一層就是自己的名字（staging、intermediate、marts），
      所以有自訂 schema 時直接使用它。
    - BigQuery（bigquery，ADR 0002）：schema 對應 project 層級的 dataset，為避免與同專案
      其他工作衝突，加上 BQ_DATASET 前綴（<BQ_DATASET>_staging、_intermediate、_marts）。
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- elif target.type == 'bigquery' -%}
        {{ target.schema }}_{{ custom_schema_name | trim }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
