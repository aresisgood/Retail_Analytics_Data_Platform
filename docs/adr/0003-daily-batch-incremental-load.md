# 0003 以每日批次檔模擬增量來源，載入與轉換皆為 Idempotent

- 狀態：Accepted
- 日期：2026-10-22

## 背景

UCI Online Retail II 是單一靜態檔案，一次匯入無法展示真實 Pipeline 需處理的增量、重跑與補跑問題。

## 決策

- 來源模擬器依 InvoiceDate 把資料集切成每日批次檔，放入 Landing 區。來源模擬器不屬於 Pipeline。
- Load Log 以檔名＋checksum 記錄每個檔案：
  - 未出現過 → 載入。
  - 已載入且 checksum 相同 → 跳過。
  - 已載入但 checksum 不同 → 在同一個交易中刪除該檔的原始列後重新載入。
  - schema 不符 → 整檔不載入，Load Log 記為 FAILED，原因碼 SCHEMA_MISMATCH。
- Raw Row ID 由「來源檔名＋檔內列序」決定，重跑結果穩定。
- fact_sales、fact_cancellations 為 dbt incremental model，以穩定的明細鍵為 unique key，重跑不產生重複列。

### 實作補充（Ticket 07，作者已確認 2026-12-09）

以下是 Ticket 07 實作時加上的範圍，原決策只寫了「incremental、unique key、重跑不重複」；作者已確認這些細節，並接受下方的已知限制：

- 「只處理新載入的原始列」不夠：重複判斷與取消對應都跨檔案，一個檔案修改或補跑，可能改變「沒有重新載入的檔案」的結果。因此 incremental fact 另外寫入「fact 裡還沒有的列」與「取消對應結果改變的列」（重寫），並刪除 intermediate 已不再歸入該 fact 的列（孤兒列）。細節見 docs/spec.md 的 incremental 策略。
- intermediate（`int_transactions_routed`、`int_cancellations_matched`）、維度與稽核表仍是每次整張重建：重複判斷、取消對應、維度的「最新國家」都要看全部的列。
- **已知限制**：因為 intermediate 每次整張重建，每日 `dbt build` 的時間仍會隨歷史資料量大致線性成長，與原本的 User Story 39「每日執行時間不會隨歷史資料線性成長」衝突。incremental 只省下 fact 本身的寫入（真實資料 fact_sales 約 1.3 s 對 6 s），intermediate 約 8 s 每次都要付。整份資料集（約 100 萬列）下單次 build 約 11–12 s，對 Demo 可以接受；若要真正符合 User Story 39，需要把重複判斷與取消對應改成只看「受影響的發票／客戶」的 incremental intermediate，代價是規則更複雜、更容易與 full refresh 不一致。**作者決定（2026-12-09）**：接受這個取捨，User Story 39 改寫為「fact 層只處理新載入與受影響的資料」；資料量成長約十倍時再改做 incremental intermediate。
- 欄位改變時（例如整合審查替兩張 fact 加上 `country`），既有的資料庫要執行一次 `uv run python -m retail_platform.pipeline --full-refresh`（`on_schema_change='fail'` 會擋下沒有 full refresh 的執行）。
- 驗收標準是「incremental 的 marts = full refresh 的 marts」，由 tests/test_idempotency.py 逐一情境比對。
- `rejected_transactions`、`data_quality_flags` 的 created_at 改為原始列的載入時間，重跑不會變（作者已確認 2026-12-09）。

## 後果

- Airflow 可用 catchup 逐日重播整段歷史，作為 Demo。
- 「同一檔案跑兩次，結果不變」成為最高層級的驗收測試。
