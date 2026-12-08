{#-
  RFM 五分位分數：把 0 到 1 的排名百分位（percent_rank）換成 1–5 分。

    百分位 0    ～ 0.2 未滿 → 1 分
    百分位 0.2  ～ 0.4 未滿 → 2 分
    ……
    百分位 0.8  ～ 1        → 5 分（剛好 1 時 floor 會得到 6，用 least 封頂）

  percent_rank 對同樣的值給同樣的百分位，所以同值一定同分（理由見 mart_customer_rfm 開頭）。
  R、F、M 三項用同一個公式，所以寫成 macro，只寫在這一個地方。
-#}
{% macro rfm_quintile_score(percent_rank_expression) -%}
    cast(least(5, floor({{ percent_rank_expression }} * 5) + 1) as integer)
{%- endmacro %}
