# 領域詞彙（CONTEXT）

本專案文件、程式命名與 commit 訊息一律使用以下詞彙。英文名稱為程式與資料表中使用的名稱。

## 資料來源與載入

| 詞彙 | 英文 | 定義 |
|---|---|---|
| 來源資料集 | Source Dataset | UCI Online Retail II，英國線上禮品零售商 2009/12–2011/12 的交易明細。 |
| 來源模擬器 | Source Simulator | 一次性工具，把來源資料集依 InvoiceDate 切成「每日批次檔」，模擬上游系統每天送檔。不屬於 Pipeline 本身。 |
| 每日批次檔 | Daily Batch File | 一個日期一個 CSV，放在 Landing 區，是 Pipeline 唯一的輸入。 |
| Landing 區 | Landing Zone | 存放待載入每日批次檔的目錄。 |
| 原始列 | Raw Row | 每日批次檔中的一列，原封不動（全部為文字）存入 raw schema，並帶有 Raw Row ID、來源檔名、載入時間。 |
| Raw Row ID | raw_row_id | 由「來源檔名＋檔內列序」決定的穩定識別碼；同一檔案重跑永遠得到相同 ID。 |
| 載入紀錄 | Load Log | 每個每日批次檔的載入狀態（檔名、checksum、列數、狀態、時間）。用來判斷哪些檔案尚未載入或已變更。 |
| Pipeline Run | Pipeline Run | 一次完整執行：載入新批次檔 → dbt build → 產出 Run Summary。 |
| Run Summary | Run Summary | 每一次 Pipeline Run 嘗試（成功或失敗、含 Airflow retry）一列的資料品質統計（輸入列數、接受、拒絕、各原因碼數量等），README 中的數字只能來自這裡。 |

## 交易與訂單

| 詞彙 | 英文 | 定義 |
|---|---|---|
| 交易明細 | Sales Line | 一張發票中的一個商品列（invoice × stock_code × 數量 × 單價）。fact_sales 的粒度。 |
| 訂單 | Order | 一張非取消發票（Invoice 不以 C 開頭），以 invoice_no 識別。 |
| 取消明細 | Cancellation Line | Invoice 以 C 開頭、數量為負的明細。不是錯誤資料，進 fact_cancellations。 |
| 取消對應 | Cancellation Match | 把取消明細對應回最可能的原始交易明細的結果；可能為 MATCHED 或 UNMATCHED。 |
| 晚到取消 | Late-arriving Cancellation | 取消明細出現在原訂單之後的其他日期批次中。 |
| 非商品明細 | Non-merchandise Line | 運費、手續費、折扣、壞帳調整、禮券等不是商品銷售的明細（如 POST、M、D、BANK CHARGES、GIFT_0001_10）。以 seed 清單定義；禮券的理由見 ADR 0007。 |
| 訪客交易 | Guest Transaction | 沒有 Customer ID 的交易明細。計入營收，但不納入任何客戶層級分析。 |
| 已識別客戶 | Identified Customer | 有 Customer ID 的客戶。RFM、Cohort、回購分析只看已識別客戶。 |

## 資料品質

| 詞彙 | 英文 | 定義 |
|---|---|---|
| 拒絕列 | Rejected Row | 不進入 fact 的原始列，存於 rejected_transactions，附原因碼與說明。 |
| 原因碼 | Reason Code | 拒絕或標記的原因，如 INVALID_PRICE、INVALID_QUANTITY、INVALID_DATE、DUPLICATE_RECORD、MISSING_INVOICE、MISSING_STOCK_CODE、NON_MERCHANDISE、SCHEMA_MISMATCH、LOAD_ERROR。 |
| 標記 | Data Quality Flag | 資料被保留但有疑慮（如 MISSING_CUSTOMER），存於 data_quality_flags。 |
| 不完整期間 | Incomplete Period | 資料未涵蓋整個月／週的期間（如資料集最後一個月只到 12/9）。比較型 KPI 必須排除或標示。 |

## 指標與分析

| 詞彙 | 英文 | 定義 |
|---|---|---|
| 銷售總額 | Gross Revenue | fact_sales 的 sales_amount 加總。 |
| 取消金額 | Cancelled Revenue | fact_cancellations 的金額加總（以正數表示）。 |
| 淨營收 | Net Revenue | Gross Revenue − Cancelled Revenue，各自依事件發生日歸屬期間。 |
| 客單價 | AOV | Gross Revenue ÷ 訂單數。 |
| MoM 成長 | MoM Growth | 本月 Net Revenue 相對上月的變化率；不完整期間不計算。 |
| 回購客 | Repeat Customer | 有兩張以上訂單的已識別客戶。 |
| Cohort | Cohort | 依首購月份分組的已識別客戶群。 |
| 留存率 | Retention Rate | Cohort 中於第 k 個月仍有下單的客戶比例。 |
| RFM 分數 | RFM Score | 依 Recency、Frequency、Monetary 各自五分位得到的 1–5 分。 |
| RFM 分群 | RFM Segment | VIP、Loyal、Potential、At Risk、Lost；由分數對應規則決定，規則以 seed 維護。 |
| ABC 分級 | ABC Class | 依商品累積營收占比分級：A（前 80%）、B（80–95%）、C（其餘）。門檻為 dbt 變數。 |
| 商業問題 | Business Question | 分析的出發點，以營業主管角度提問；每題必須產出 Key Finding 與建議行動。 |
| Key Finding | Key Finding | 由實際執行結果得到的結論，附數字與建議行動。 |
