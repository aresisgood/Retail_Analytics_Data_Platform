{#-
  incremental fact 的「刪除」步驟（Ticket 07），在 fact 的 pre_hook 執行。

  incremental 的 unique key 只能做到「新增」與「取代」：新的一批列中有同一個 raw_row_id，
  就先刪掉舊列再寫入（delete+insert）。但有些列根本不會出現在新的一批裡，舊列就會一直留著：
    - 批次檔被修改後重新載入，某一列被刪掉了（raw 已經沒有這列）
    - 某一列的去向變了：銷售變成拒絕列（例如單價被改成 0），或因為別的檔案多了一列
      一模一樣的資料，自己變成重複列
  所以每次 incremental 執行前，先刪掉「intermediate 已經不再把它算成這張 fact 的列」。

  為什麼比對 intermediate、而不是只看「這次重新載入的檔案」：重複列的判斷跨檔案，
  12/1 的檔案改了，可能讓 12/2 的某一列變成重複列。只看重新載入的檔案會漏掉這種連鎖變化，
  incremental 的結果就會和 full refresh 不一樣。

  第一次執行與 full refresh 時 is_incremental() 為 false，fact 是整張重建的，不需要刪。

  參數：
    current_rows  這張 fact 現在「應該有哪些列」的來源（intermediate 模型）
    row_filter    來源中只有符合條件的列才屬於這張 fact，例如 line_type = 'SALE'；不需要就留空
-#}
{% macro delete_fact_rows_without_source(current_rows, row_filter=none) %}
    {%- if is_incremental() %}
        delete from {{ this }} as existing
        where not exists (
            select 1
            from {{ current_rows }} as current_rows
            where current_rows.raw_row_id = existing.raw_row_id
            {%- if row_filter %}
                and {{ row_filter }}
            {%- endif %}
        )
    {%- endif %}
{%- endmacro %}
