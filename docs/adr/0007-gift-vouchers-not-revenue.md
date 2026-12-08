# 0007 禮券（Gift Voucher）不算商品營收

- 狀態：Proposed（Ticket 04 由 Claude 先依建議實作，待作者確認後改為 Accepted）
- 日期：2026-12-09

## 背景

來源資料中有 `gift_0001_10` 到 `gift_0001_90` 與 `GIFT` 共 11 個禮券代碼，約 100 列。賣出禮券時店家收到現金，但商品還沒有交出去：顧客之後用禮券買東西時，才算真正的商品銷售。若在賣出禮券時就計入 Gross Revenue，同一筆錢在顧客兌換時可能再被算一次。資料中也看不到兌換的明細，無法沖銷。

## 決策

- 禮券代碼列入非商品 seed（`category = gift_voucher`），在 intermediate 拒絕為 `NON_MERCHANDISE`，不進入 fact_sales。
- seed 以「完全相同的代碼」比對，不用 `gift%` 這類模式：規則一眼看得懂，也不會誤傷未來剛好以 gift 開頭的實體商品。

## 後果

- Gross Revenue、AOV、商品分析只反映實體商品，與零售業「禮券為預收款」的會計處理一致。
- 禮券金額仍可在 rejected_transactions 以 `NON_MERCHANDISE` 查到，不會消失。
- 上游若新增新面額的禮券代碼，必須手動加進 seed；漏加時會被當成商品銷售。Run Summary 的 NON_MERCHANDISE 數量與 Top 商品清單可以幫忙發現。
