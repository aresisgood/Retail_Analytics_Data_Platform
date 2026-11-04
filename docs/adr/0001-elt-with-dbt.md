# 0001 採用 ELT：Python 只做 Extract/Load，轉換全部交給 dbt

- 狀態：Accepted
- 日期：2026-10-22

## 背景

原始規劃以 Pandas 完成清理、驗證與轉換，再寫入 PostgreSQL，SQL 只用於 KPI。作者的既有作品（JustMarket、PTCG DataBrowser）已證明 Python Pipeline、Idempotent、Checkpoint 與 pytest 能力，但尚未證明資料建模、SQL 轉換與資料倉儲實務。

## 決策

- Python 只負責：驗證每日批次檔的 schema、以文字型別原封不動載入 raw schema、寫入 Load Log。
- 所有清理、型別轉換、拒絕判斷、star schema、KPI／分析 marts 皆以 dbt 實作。
- 資料品質規則以 dbt data tests 表達；商業規則（sales_amount、取消判斷、拒絕原因、RFM、ABC）以 dbt unit tests 驗證。

## 理由

- 同一條規則只寫一次（SQL），不會在 Pandas 與 SQL 各有一份。
- 原始資料完整保留，任何轉換錯誤都能從 raw 重建。
- dbt 的 lineage 與 docs 讓資料流可被檢視，符合台灣 DE 職缺常見需求。

## 後果

- Pandas 不再是核心技術；Python 端變薄，測試重點轉為載入的 Idempotent 行為。
- 需要學習 dbt incremental、unit tests 與 seeds。
