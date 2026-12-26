{#-
  跨資料庫布林 AND 聚合：群組內所有非 NULL 列皆為 true 時回傳 true，有任一 false 回傳 false，
  全為 NULL 時回傳 NULL（ADR 0002）。

  PostgreSQL（default）使用 bool_and()，BigQuery 使用 logical_and()。
  供 mart_kpi_monthly 與 mart_cohort_retention 收斂同月份各日的 is_complete_month。
-#}
{% macro bool_and(expression) -%}
    {{ return(adapter.dispatch('bool_and', 'retail_platform')(expression)) }}
{%- endmacro %}

{% macro default__bool_and(expression) -%}
    bool_and({{ expression }})
{%- endmacro %}

{% macro bigquery__bool_and(expression) -%}
    logical_and({{ expression }})
{%- endmacro %}
