# 0004 取消明細為獨立事實表，依取消發生日歸屬期間

- 狀態：Proposed（實作 W2 時以實際資料驗證後改為 Accepted 或修正）
- 日期：2026-10-22

## 背景

取消發票（Invoice 以 C 開頭）可能在原訂單數天後才出現，且來源資料沒有欄位直接指出原始發票。若把取消回頭沖銷原訂單日期的營收，已發佈的歷史 KPI 會在每次載入後被改寫，也讓 incremental model 必須重算過去的期間。

## 決策

- 取消明細不視為錯誤，進入 fact_cancellations，而非 rejected_transactions。
- Net Revenue = Gross Revenue − Cancelled Revenue，兩者各自依「事件發生日」歸屬期間，歷史 KPI 不因晚到取消而改寫。
- 取消對應（best effort）：同一 Customer ID、同一 stock_code、原始明細日期不晚於取消日、原始數量 ≥ 取消數量的絕對值，取最近一筆；找不到則為 UNMATCHED（例如原訂單早於資料集起始日或為訪客交易）。
- 另提供一個「依原訂單日期重述」的分析 mart，只用於取消分析（哪些商品、多久後被取消），不用於營運 KPI。

## 後果

- 營運 KPI 穩定可重現；取消分析仍能回答「訂單多久後被取消」。
- 對應規則是啟發式的，MATCHED 比例必須出現在 Run Summary 與 README 中，而不是宣稱完全對應。
