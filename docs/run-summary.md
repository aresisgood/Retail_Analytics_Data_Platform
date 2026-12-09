<!-- 由 `uv run python -m retail_platform.report` 自動產生，請勿手動修改 -->

### Run Summary

最新一次成功的 Pipeline Run：#1，完成於 2026-12-09 03:06 UTC。本次載入 604 個檔案、失敗 0 個、跳過 0 個（未變更）；以下列數為整個倉儲的累計。

| 項目 | 列數 | 占 Input Rows |
|---|---:|---:|
| Input Rows | 1,044,848 | 100.00% |
| Accepted Sales Lines | 1,003,357 | 96.03% |
| Cancellation Lines | 17,915 | 1.71% |
| Rejected Rows | 23,576 | 2.26% |
| Rejected：MISSING_INVOICE | 0 | 0.00% |
| Rejected：MISSING_STOCK_CODE | 0 | 0.00% |
| Rejected：INVALID_DATE | 0 | 0.00% |
| Duplicate Rows（Rejected：DUPLICATE_RECORD） | 11,812 | 1.13% |
| Rejected：NON_MERCHANDISE | 5,801 | 0.56% |
| Rejected：INVALID_QUANTITY | 3,391 | 0.32% |
| Rejected：INVALID_PRICE | 2,572 | 0.25% |
| Missing Customer Rows（標記，不是去向） | 227,089 | 21.73% |

Input Rows = Accepted Sales Lines + Cancellation Lines + Rejected Rows（dbt test `assert_run_summary_rows_add_up` 把關）。

| 揭露項目 | 值 |
|---|---:|
| Cancellation MATCHED 比例（列數） | 88.54% |
| Cancellation MATCHED 比例（金額） | 93.09% |
| 訪客交易營收占比 | 13.11% |

取消對應是推測（ADR 0004）；訪客交易計入營收、不計入客戶分析（ADR 0006）。

### Headline KPIs

資料期間 2009-12-01 ～ 2011-12-09；定義見 docs/spec.md 的 KPI 表，數字讀自 marts.mart_kpi_overall。

| KPI | 值 |
|---|---:|
| Gross Revenue | 19,643,861.64 |
| Cancelled Revenue | 716,462.57 |
| Net Revenue | 18,927,399.07 |
| Orders | 39,516 |
| AOV | 497.11 |
| Units Sold | 11,188,061 |
| Unique Customers（已識別客戶） | 5,852 |
