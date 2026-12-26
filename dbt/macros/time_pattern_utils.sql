{#-
  時間切法共用工具 macro：供 mart_time_patterns（四種時間切法）與
  mart_weekday_hour（星期 × 小時熱力圖）共用，避免星期名稱、數字序列與小時標籤重複定義。
-#}

{#- 產生 0 到 count - 1 的整數列（欄位名為 n），用來展開完整的月份／週次／星期／小時清單（跨資料庫）。 -#}
{% macro number_series(count=100) -%}
    select cast(generated_number - 1 as {{ dbt.type_int() }}) as n
    from ({{ dbt.generate_series(count) }}) as series
{%- endmacro %}

{#- ISO 星期數值（1 = Monday … 7 = Sunday）轉成英文星期名稱。 -#}
{% macro iso_day_name(day_of_week_expr) -%}
    {%- set day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] -%}
    case {{ day_of_week_expr }}
        {%- for name in day_names %}
        when {{ loop.index }} then '{{ name }}'
        {%- endfor %}
    end
{%- endmacro %}

{#- 整點小時（0–23）格式化為兩位數標籤，例如 0 → '00:00'、8 → '08:00'、13 → '13:00'。 -#}
{% macro hour_label(hour_expr) -%}
    lpad(cast({{ hour_expr }} as {{ dbt.type_string() }}), 2, '0') || ':00'
{%- endmacro %}
