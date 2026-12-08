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

### 實作補充（Ticket 07）

- 「只處理新載入的原始列」不夠：重複判斷與取消對應都跨檔案，一個檔案修改或補跑，可能改變「沒有重新載入的檔案」的結果。因此 incremental fact 另外寫入「fact 裡還沒有的列」與「取消對應結果改變的列」，並刪除 intermediate 已不再歸入該 fact 的列。細節見 docs/spec.md 的 incremental 策略。
- 驗收標準是「incremental 的 marts = full refresh 的 marts」，由 tests/test_idempotency.py 逐一情境比對。
- `rejected_transactions`、`data_quality_flags` 的 created_at 改為原始列的載入時間，重跑不會變（Proposed，待作者確認）。

## 後果

- Airflow 可用 catchup 逐日重播整段歷史，作為 Demo。
- 「同一檔案跑兩次，結果不變」成為最高層級的驗收測試。
