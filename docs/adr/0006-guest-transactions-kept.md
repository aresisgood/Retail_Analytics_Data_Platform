# 0006 訪客交易保留於營收，但排除於客戶分析

- 狀態：Accepted
- 日期：2026-10-22

## 背景

來源資料有相當比例的明細沒有 Customer ID。若直接拒絕，營收會被低估；若當作一般客戶，RFM、Cohort、回購率會失真。

## 決策

- 缺少 Customer ID 的明細不拒絕，保留於 fact_sales，customer_key 指向 dim_customer 的「Unknown」成員，並在 data_quality_flags 記錄 MISSING_CUSTOMER。
- Gross Revenue、訂單數、AOV、商品分析包含訪客交易。
- Unique Customers、回購率、RFM、Cohort、客戶營收分布只計算已識別客戶。
- 訪客交易的營收占比在 Run Summary 與 Dashboard 中揭露。

## 後果

- 營收 KPI 與客戶 KPI 的母體不同，必須在 KPI 定義與 Dashboard 中標示。
