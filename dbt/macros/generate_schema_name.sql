{#
    dbt 預設會把 schema 組成「<target schema>_<自訂 schema>」，例如 analytics_staging。
    本專案希望每一層就是自己的名字（staging、marts），所以有自訂 schema 時直接使用它。
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
