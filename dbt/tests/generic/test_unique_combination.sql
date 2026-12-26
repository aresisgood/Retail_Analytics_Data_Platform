{#-
  跨資料庫複合主鍵唯一性 generic test（ADR 0002）：
  直接以標準 ANSI SQL 的 GROUP BY + HAVING count(*) > 1 檢查多欄組合唯一性，
  避免在 unique test 的 column_name 中以 || 串接整數（BigQuery 不支援 INT64 隱式轉 STRING，
  且 schema test 的 column_name 不展開 Jinja 巨集）。
-#}
{% test unique_combination(model, combination_of_columns) %}

select
    {{ combination_of_columns | join(', ') }}
from {{ model }}
group by {{ combination_of_columns | join(', ') }}
having count(*) > 1

{% endtest %}
