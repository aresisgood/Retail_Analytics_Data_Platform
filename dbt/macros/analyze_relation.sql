{#-
  跨資料庫資料表統計更新（ADR 0002）：
  - PostgreSQL（default）：intermediate 重建後執行 ANALYZE，讓 planner 取得最新列數統計，
    避免 incremental fact join 退化成逐列 nested loop（Ticket 07：0.5 s 對 2.2 s）。
  - BigQuery（bigquery）：沒有 ANALYZE 指令，直接回傳空字串（dbt 會略過空白 hook）。
-#}
{% macro analyze_relation() -%}
    {{ return(adapter.dispatch('analyze_relation', 'retail_platform')()) }}
{%- endmacro %}

{% macro default__analyze_relation() -%}
    analyze {{ this }}
{%- endmacro %}

{% macro bigquery__analyze_relation() -%}
{%- endmacro %}
