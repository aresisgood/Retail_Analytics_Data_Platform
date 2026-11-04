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

## 後果

- Airflow 可用 catchup 逐日重播整段歷史，作為 Demo。
- 「同一檔案跑兩次，結果不變」成為最高層級的驗收測試。
