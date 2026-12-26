{#-
  跨資料庫數值範圍 generic data test（ADR 0002）。
  僅使用標準 ANSI SQL 比較運算子（<、<=、>、is not null），PostgreSQL 與 BigQuery 共用。

  參數：
    - min_value / max_value：下界與上界（至少須指定其一；未指定的一側不設限；上界固定含等號）
    - inclusive_min：下界是否含等號（預設 true，即 >= min_value；設為 false 時為嚴格 > min_value）

  NULL 值交由獨立的 not_null test 檢查，這裡只檢核非 NULL 列；
  若只需針對子集合檢查（例如 fact_cancellations.days_to_cancel 僅檢核 match_status = 'MATCHED'），
  請在 YAML 使用 dbt 內建的 config.where。
-#}
{% test numeric_range(
    model,
    column_name,
    min_value=none,
    max_value=none,
    inclusive_min=true
) %}
{%- if min_value is none and max_value is none -%}
    {{ exceptions.raise_compiler_error(
        "numeric_range test requires at least one of min_value or max_value"
    ) }}
{%- endif -%}

select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and (
    {%- if min_value is not none %}
      {{ column_name }} {{ '<' if inclusive_min else '<=' }} {{ min_value }}
    {%- endif %}
    {%- if min_value is not none and max_value is not none %}
      or
    {%- endif %}
    {%- if max_value is not none %}
      {{ column_name }} > {{ max_value }}
    {%- endif %}
  )
{% endtest %}
