<!--
Key Findings 模板（Ticket 13）。這個檔案由作者撰寫與修改，數字一律用 {{ 名稱 }} 引用。
產生：uv run python -m retail_platform.findings  →  docs/key-findings.md
- {{ 名稱 }} 對應 src/retail_platform/findings.py 裡 SQL 的欄位名稱
- 不准手寫百分比、千分位數字或小數（指令會報錯）；比例的門檻請用文字寫，例如「前兩成」
- 這段註解不會輸出
-->

## Key Findings

以營業主管的角度回答五個商業問題。所有數字由 `uv run python -m retail_platform.findings` 從 marts 查詢後填入（模板：`docs/key-findings.template.md`），定義見 [docs/spec.md](spec.md) 的 KPI 表。

- 客戶分析只含已識別客戶（{{ identified_customers_count }} 位），訪客交易計入營收、不計入客戶分析（ADR 0006）
- 比較型的數字排除不完整期間：資料起始月 2009-12 的 cohort（混著資料開始前就有的老客）、最後一個不完整月份 2011-12、取消分析資料最初的 warmup 月份
- RFM 的參考日為 {{ rfm_reference_date }}

### 1. 營收集中度與流失風險

- Net Revenue 前兩成的客戶（{{ top20_customers_count }} 位）貢獻 **{{ top20_net_revenue_share }}** 的 Net Revenue；光是前百分之一（{{ top1_customers_count }} 位）就占 {{ top1_net_revenue_share }}
- VIP 有 {{ vip_count }} 位（客戶數的 {{ vip_customer_share }}），貢獻 {{ vip_net_revenue_share }} 的 Net Revenue
- At Risk（以前常買、最近沒來）有 {{ at_risk_count }} 位，占 Net Revenue {{ at_risk_net_revenue_share }}；其中消費額也在前段（M ≥ 4）、等同過去 VIP／Loyal 等級的有 **{{ at_risk_high_value_count }} 位**，累計 Net Revenue {{ at_risk_high_value_net_revenue_amount }}，最後一次購買都在 {{ low_recency_min_days }} 天以前

**結論**：營收高度集中在少數批發型客戶，掉一位大客戶的影響遠大於掉一群小客戶；而已經有一批高價值客戶超過半年沒有回購。

**建議行動**：由業務對 {{ at_risk_high_value_count }} 位高價值 At Risk 客戶逐一聯繫（不是群發 EDM），確認流失原因並提供回購誘因；同時把 VIP 的回購間隔列入每週追蹤，超過該客戶平常的間隔就預警，不要等到掉進 At Risk。

### 2. 回購與留存

- 新客在首購後第 1 個月的留存率平均 **{{ month1_retention_rate }}**（{{ month1_cohort_count }} 個 cohort，已排除資料起始月）
- 留存高低主要看季節：下個月剛好進入旺季（9–11 月）的 cohort，第 1 個月留存 {{ month1_retention_before_peak_rate }}；其他月份只有 {{ month1_retention_other_rate }}。最好的是 {{ best_month1_cohort_month }}（{{ best_month1_cohort_rate }}），最差的是 {{ worst_month1_cohort_month }}（{{ worst_month1_cohort_rate }}，聖誕節後的淡季）
- 旺季首購的客戶（{{ peak_cohort_first_month }}～{{ peak_cohort_last_month }}，{{ peak_cohort_count }} 個 cohort）第 3 個月只剩 {{ peak_cohort_month3_rate }}，到第 12 個月（隔年旺季）反而回升到 {{ peak_cohort_month12_rate }}
- 觀察期滿 12 個月的 cohort（{{ mature_cohort_count }} 個），新客在整個資料期間回購的比例為 {{ mature_repeat_purchase_rate }}（已排除觀察期不足一年的近期 cohort；計算涵蓋至資料結束日，不限於首購後一年內）

**結論**：多數新客最終都會回購，但回購節奏跟著檔期走：旺季進來的客戶是「一年買一季」的季節型客戶，不是流失；比較 cohort 時必須和同一個月份比，否則會把季節當成留存變差。資料只涵蓋兩個旺季，「隔年旺季回升」只看了 {{ peak_cohort_count }} 個 cohort，是有待更多年份驗證的假說，第 5 題兩年都出現相同的旺季可以互相印證。

**建議行動**：留存 KPI 改成「與去年同月份的 cohort 比較」；對旺季首購的客戶，在隔年 8 月（旺季前一個月）主動推新品目錄與預購，而不是在淡季持續發促銷。

### 3. 商品組合

- 全部 {{ sku_count }} 個有銷售的商品中，A 級 {{ a_sku_count }} 個（{{ a_sku_share }}）貢獻 **{{ a_gross_revenue_share }}** 的 Gross Revenue；B 級 {{ b_sku_count }} 個貢獻 {{ b_gross_revenue_share }}
- C 級長尾有 {{ c_sku_count }} 個（{{ c_sku_share }}），只貢獻 {{ c_gross_revenue_share }}；C 級商品營收的中位數只有 {{ c_median_gross_revenue_amount }}，其中 {{ c_low_order_sku_count }} 個在整個資料期間不超過 5 張訂單
- 依 Gross 分級的盲點：有 {{ a_mostly_cancelled_sku_count }} 個 A 級商品的營收有一半以上後來被取消，它們是被一兩張大單撐進 A 級的

**結論**：兩成的商品撐起八成營收，超過一半的品項是幾乎不動的長尾，占用庫存與目錄版面。

**建議行動**：A 級商品設安全庫存、優先補貨，旺季前備貨；C 級中訂單極少的品項列入下架或清倉評估清單，每季檢討一次，但下架前先做購物籃分析，確認它們不是客戶買 A 級商品時順便帶的搭配品，避免下架後連 A 級的訂單一起流失；ABC 分級另外用 Net Revenue 驗證一次，避免被取消的大單把商品錯放進 A 級。

### 4. 取消與退貨

- Cancelled Revenue 占 Gross Revenue **{{ overall_cancellation_rate }}**；其中光是兩張整張作廢的大單就占全部取消金額的 {{ top2_invoices_cancelled_share }}，扣掉這兩張，取消率只有 {{ without_top2_cancellation_rate }}
- 同日取消只占取消明細的 {{ same_day_line_share }}，金額卻占 **{{ same_day_amount_share }}**（排除 warmup 期間）：多半是下單後立刻整張作廢
- 對得到原訂單的取消，中位數在下單後 {{ matched_median_days }} 天發生，四分之三在 {{ matched_p75_days }} 天內；{{ within_30_days_share }} 在 30 天內（warmup 期間之後仍有 {{ after_warmup_unmatched_share }} 的取消對不到原訂單，不在這些天數裡）
- 營收前六大的市場中，取消率最高的是 {{ top_cancel_country_name }}（{{ top_cancel_country_rate }}）；最大市場 United Kingdom（營收占 {{ uk_gross_revenue_share }}）為 {{ uk_cancellation_rate }}
- 扣掉兩張大單後，營收至少一萬的商品中取消率最高的是 {{ top_cancel_product_name }}（{{ top_cancel_product_rate }}）

**結論**：取消金額主要來自少數大單當天作廢，屬於下單流程的問題；一般退貨則是金額小、筆數多，集中在到貨後一個月內。

**建議行動**：大額訂單在出貨前加一道客戶確認（例如超過一定金額需回覆確認），把當天作廢擋在出貨前；高取消率的商品（例如 {{ top_cancel_product_name }}）回頭檢查商品描述、包裝與品質；退貨追蹤以 30 天為一個檢討週期。

### 5. 檔期與時段

- 旺季從 9 月開始：兩年的 9 月營收月增都至少 {{ september_min_mom_rate }}；以完整的 {{ complete_year_label }} 年來看，9–11 月三個月就占全年營收的 **{{ complete_year_peak_share }}**
- 平均每個營業日營收最高的月份是 {{ top_month_label }}，比全期間的平均營業日高 {{ top_month_uplift_rate }}
- 平均每個營業日營收最高的是 {{ top_weekday_label }}（{{ top_weekday_avg_amount }}）；Sunday 只有 {{ sunday_avg_amount }}（約 {{ top_weekday_label }} 的 {{ sunday_vs_top_weekday_share }}）；Saturday 在 {{ saturday_calendar_count }} 個日曆日中只有 {{ saturday_trading_count }} 天有交易，是不營業而不是業績差
- 10:00–16:00 這六個小時占 **{{ core_hours_share }}** 的營收，高峰是 {{ peak_hour_label }}（{{ peak_hour_share }}）；18:00 以後只占 {{ evening_share }}

**結論**：這是一家以批發客戶為主、白天上班時間下單的企業，全年營收壓在秋季到聖誕節前的旺季。

**建議行動**：旺季備貨與人力在 8 月底前到位；客服與倉儲排班集中在平日 10:00–16:00；促銷與 EDM 安排在平日上午、{{ peak_hour_label }} 的下單高峰之前送達；Sunday 的人力與客服可以比平日精簡。
