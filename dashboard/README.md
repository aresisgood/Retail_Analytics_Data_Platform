# Power BI Dashboard 製作指南

給營業主管看的三頁 Dashboard：**Executive Overview**、**Customer Analysis**、**Product & Sales Analysis**。
內容依 `docs/spec.md` 的「Power BI」與營業主管的 User Stories（45–54）。

## 原則：Power BI 只做加總與篩選

- 只匯入 `marts` schema 的分析表，不匯入 raw、staging、intermediate。
- **不寫任何 DAX measure、計算欄或 Power Query 轉換。** 每張圖只把欄位拖進去，彙總方式用
  Sum、Count，加上視覺效果層級的篩選（含 Top N）。
- 比例、排名、MoM、十分位、淨額、「是否完整月份」都已在 SQL（dbt）算好。Dashboard 和
  `docs/key-findings.md` 讀的是同一組欄位，所以兩邊的數字一定一致。
- 比例欄位（`*_share`、`*_rate`、`mom_growth`）**不能相加**。每張圖都要讓一個格子只對到一列；
  卡片則要先篩到只剩一列，否則 Sum 會把比例加總，得到沒有意義的數字。

需要新的指標時，請先在 dbt 的 mart 加欄位並寫測試，再回來拖進 Power BI，不要在 Power BI 裡補算。

## 交付物放哪裡

本專案採 **PBIP/PBIR（Git 版控原始碼）＋ `.pbix`（Reviewer 離線預覽檔）雙軌交付**：

| 交付物 | 路徑 | 用途 |
|---|---|---|
| PBIP/PBIR 原始碼 | `dashboard/retail_analytics.pbip`、`retail_analytics.Report/`、`retail_analytics.SemanticModel/` | Git 版控來源（TMDL 與 PBIR JSON 可 diff、review 與 `powerbi-report-author validate`）；`.gitignore` 排除 `cache.abf` 等本機快取 |
| Power BI 單檔 | `dashboard/retail_analytics.pbix` | 由 Power BI Desktop 開啟 PBIP 後另存，內含已匯入的公開資料集 marts，供未啟動倉儲的 Reviewer 離線開啟操作 |
| 三頁截圖 | `dashboard/screenshots/01-executive-overview.png`、`02-customer-analysis.png`、`03-product-sales.png` | README 直接預覽用 |
| 操作 GIF | `dashboard/screenshots/demo.gif` | 示範三頁導覽、篩選器互動與熱力圖工具提示 |
| 匯出的 PDF | `dashboard/retail_analytics.pdf` | 靜態報告匯出檔 |

`.pbix` 只存匯入後的 marts 資料（來自公開資料集），不存資料庫密碼：密碼存在你電腦的
Power BI 設定裡，不會進 git。

---

## 步驟 0：準備

1. 安裝 **Power BI Desktop**（Microsoft Store 免費版即可）。
2. 確認倉儲正在執行，而且 marts 是最新的：

   ```powershell
   docker compose up -d warehouse
   ```

   ```powershell
   uv run python -m retail_platform.pipeline
   ```

3. 開啟 Power BI Desktop，**先改兩個選項再連資料庫**：
   「檔案 → 選項及設定 → 選項 → 目前的檔案 → 資料載入」
   - 取消勾選「載入資料後自動偵測新關聯性」：每張分析 mart 都是獨立算好的結果，不需要彼此關聯。
     自動建立的關聯會讓一張圖去篩另一張表，數字就會跟 SQL 對不上。
   - 取消勾選「自動日期/時間」：月份欄位直接用 `month_start`，不要 Power BI 自動加年、季、月階層。

## 步驟 1：連線並匯入 marts

1. 「常用 → 取得資料 → 更多 → 資料庫 → PostgreSQL 資料庫」。
2. 伺服器填 `localhost:5433`，資料庫填 `retail_dw`，資料連線模式選 **匯入**。
3. 認證選「資料庫」分頁，帳號、密碼用 `docker-compose.yml` 裡倉儲的開發帳號
   （`POSTGRES_USER`、`POSTGRES_PASSWORD`）。
   如果出現「伺服器不支援加密連線」，按確定改用未加密連線（本機 Docker 沒有設定 SSL）。
4. 在導覽器勾選下面 10 張表，按 **載入**（不要按「轉換資料」）：

   | 表 | 用在哪一頁 |
   |---|---|
   | `marts.mart_kpi_overall` | 1：KPI 卡片、訪客占比 |
   | `marts.mart_kpi_monthly` | 1：MoM、月營收趨勢 |
   | `marts.mart_country` | 1：國家別營收；2：客戶地理分布；3：國家取消率 |
   | `marts.mart_product_abc` | 1：Top 商品；3：ABC、銷售數量 |
   | `marts.mart_customer_rfm` | 2：RFM 分群、客戶營收分布 |
   | `marts.mart_cohort_retention` | 2：Cohort 熱力圖 |
   | `marts.mart_repeat_purchase` | 2：回購率 |
   | `marts.mart_time_patterns` | 3：季節性 |
   | `marts.mart_weekday_hour` | 3：星期 × 小時熱力圖 |
   | `marts.mart_cancellation_analysis` | 3：取消商品、取消距下單天數 |

5. 存檔為 `dashboard/retail_analytics.pbip`（以 Power BI Project 格式作版控開發），定稿後再於步驟 8 另存一份 `dashboard/retail_analytics.pbix` 供 Reviewer 離線檢視。

## 步驟 2：欄位設定（不寫 DAX，只改格式與排序）

在右側「資料」窗格點欄位，再用上方「資料行工具」設定。

**格式**
- 金額（`*_revenue`、`aov`、`cancelled_amount`、`avg_gross_revenue_per_trading_day`）：
  格式選「貨幣」→ `£ English (United Kingdom)`，小數 0 位（AOV 留 2 位）。資料集是英國電商，幣別為英鎊。
- 比例（`guest_gross_revenue_share`、`mom_growth`、`retention_rate`、`repeat_purchase_rate`、
  `gross_revenue_share`、`cancellation_rate`）：格式選「百分比」，小數 1 位。
- `month_start`、`cohort_month`：自訂格式 `yyyy-mm`。

**當成類別、不要加總**：下面這些是編號不是數量，「摘要」改成 **不要摘要**：
`year`、`month`、`day_of_week`、`transaction_hour`、`period_value`、`months_since_first`、
`net_revenue_decile`、`gross_revenue_rank`、`net_revenue_rank`、`days_to_cancel_bucket_order`。

**依資料行排序**（文字標籤要照數字順序，不然會變成字母順序）：
- `mart_weekday_hour.day_name` → 依 `day_of_week` 排序
- `mart_weekday_hour.hour_label` → 依 `transaction_hour` 排序
- `mart_time_patterns.period_label` → 依 `period_value` 排序
- `mart_cancellation_analysis.days_to_cancel_bucket` → 依 `days_to_cancel_bucket_order` 排序

## 步驟 3：第 1 頁 Executive Overview

回答：「營運狀況如何？」（US 45、46、53、54）

| 圖 | 視覺效果 | 欄位 | 篩選 |
|---|---|---|---|
| KPI 卡片 ×5 | 卡片 | `mart_kpi_overall` 的 `net_revenue`、`orders`、`identified_customers`、`aov`、`guest_gross_revenue_share`（各一張，彙總 Sum） | 不用（這張表只有一列） |
| MoM 卡片 | 卡片 | `mart_kpi_monthly.mom_growth`（Sum） | `month_status` = Complete month；`month_start` 用 **前 N 個**：上 1 個，依 `month_start` 的「最新」 |
| 月營收趨勢 | 群組直條圖 | X：`month_start`；Y：`net_revenue`；圖例：`month_status` | 不用 |
| 國家別營收 | 群組橫條圖 | Y：`country`；X：`gross_revenue`；工具提示：`gross_revenue_share`、`aov` | `gross_revenue_rank` ≤ 10 |
| Top 10 商品 | 群組橫條圖 | Y：`product_name`；X：`net_revenue` | `product_name` 用前 N 個：上 10 個，依 `net_revenue` |

要點：
- **不完整月份要看得出來**：在月營收趨勢的「格式 → 資料行 → 色彩」把 Incomplete month 設成對比色
  （例如橘色），標題寫「月 Net Revenue（不完整月份另色標示）」。MoM 卡片的標題寫明是「最後一個完整月份」。
- 卡片標題用業務語言：`identified_customers` 寫「已識別客戶數」；訪客占比卡片寫
  「訪客交易營收占比（客戶分析不含這部分）」，讓主管知道第 2 頁只涵蓋其餘的營收。
- 在頁首放一個文字方塊寫資料期間，或放一張卡片顯示 `first_date`（最早）與 `last_date`（最新）。
- Top 商品用 **Net Revenue**（扣掉取消）：用 Gross 的話，整張作廢的大單會排進前幾名，
  但實際一件也沒賣出（理由見 `dbt/models/marts/mart_product_abc.sql` 開頭）。

## 步驟 4：第 2 頁 Customer Analysis

回答：「誰是重要客戶？誰快流失？新客會不會回來？」（US 47、48、49）

| 圖 | 視覺效果 | 欄位 | 篩選 |
|---|---|---|---|
| RFM 分群 | 折線與群組直條圖 | X：`segment`；欄 Y：`net_revenue`（Sum）；線 Y（次座標軸）：`customer_id`（計數），避免客戶數與金額同軸相差數千倍而壓扁 | 不用 |
| 客戶營收分布 | 群組直條圖 | X：`net_revenue_decile`；Y：`net_revenue`（Sum）→ 右鍵「將值顯示為 → 總計的百分比」 | 不用 |
| Cohort 留存熱力圖 | 矩陣 | 列：`cohort_month`；欄：`months_since_first`；值：`retention_rate`（Sum） | `is_complete_month` = True；`months_since_first` ≥ 1；`cohort_month` 晚於 2009-12 |
| 各首購月份回購率 | 折線圖 | X：`cohort_month`；Y：`repeat_purchase_rate`（Sum） | `cohort_month` 晚於 2009-12 |
| 客戶地理分布 | 群組橫條圖 | Y：`mart_country.country`；X：`identified_customers`（Sum） | `country` 用前 N 個：上 10 個，依 `identified_customers` |
| 分群篩選器 | 交叉分析篩選器 | `mart_customer_rfm.segment` | — |

要點：
- **熱力圖**：矩陣的「格式 → 儲存格元素 → 背景色彩」打開，用漸層（低 = 淺色、高 = 深色）。
  `months_since_first` = 0 一定是 100%，排除後色階才看得出差異。
- **為什麼排除 2009-12 cohort**：資料從 2009-12 開始，那個月的「新客」其實混著更早就在買的老客，
  留存率會被高估（與 Key Findings 的排除規則相同）。在圖下方用文字方塊註明。
- **回購率要加註**：越晚的首購月份，觀察期越短，回購率自然較低。最後幾個月偏低不代表新客變差。
- **客戶營收分布**：第 1 組是營收最高的 10% 客戶，前兩組合起來就是 Key Findings 的「前 20% 客戶」。
  打開資料標籤，主管一眼就能看到集中度。
- **分群篩選器**只會影響同一張表（`mart_customer_rfm`）的圖，也就是 RFM 分群與客戶營收分布。
  例如點 At Risk，可以看這群人落在哪些營收組別。
- 地圖視覺效果需要在選項裡開啟，而且資料會送到 Bing 解析地名；用橫條圖就夠了。

## 步驟 5：第 3 頁 Product & Sales Analysis

回答：「該主推哪些商品？什麼時候最忙？取消集中在哪？」（US 50、51、52）

| 圖 | 視覺效果 | 欄位 | 篩選 |
|---|---|---|---|
| ABC 分級 | 群組直條圖 | X：`abc_class`；Y：`stock_code`（計數）與 `gross_revenue`（Sum），兩者都「將值顯示為 → 總計的百分比」 | 不用 |
| 淨銷售數量 Top 10 | 群組橫條圖 | Y：`product_name`；X：`net_units_sold` | `product_name` 用前 N 個：上 10 個，依 `net_units_sold` |
| 星期 × 小時熱力圖 | 矩陣 | 列：`day_name`；欄：`hour_label`；值：`orders`（Sum） | `transaction_hour` 介於 6 與 20 之間 |
| 季節性 | 折線圖 | X：`period_label`；Y：`avg_gross_revenue_per_trading_day` | `pattern_type` = MONTH_OF_YEAR |
| 前六大市場取消率 | 群組橫條圖 | Y：`mart_country.country`；X：`cancellation_rate` | `gross_revenue_rank` ≤ 6 |
| 取消金額 Top 10 商品 | 群組橫條圖 | Y：`mart_cancellation_analysis.product_name`；X：`cancelled_amount`（Sum） | `invoice_no` 排除兩張整單作廢的大單（見下方）；`product_name` 前 N 個：上 10 個，依 `cancelled_amount` |
| 取消距下單天數 | 群組直條圖 | X：`days_to_cancel_bucket`；Y：`cancelled_amount`（Sum）→ 總計的百分比 | `is_in_warmup_period` = False |
| ABC 篩選器 | 交叉分析篩選器 | `mart_product_abc.abc_class` | — |

要點：
- **ABC 圖**把「商品數占比」與「營收占比」並排：A 級商品數少、營收占比高，C 級正好相反，
  這就是商業問題 3 的 Pareto 結論。
- **熱力圖**：矩陣背景色彩用漸層。小時只顯示有訂單的時段（`verify.sql` 的 3-3 可查到實際範圍）。
  星期六那一列幾乎是空的：店在星期六基本上不營業，不是業績差。
- **季節性用「平均每營業日營收」**，不用總額：各月份的營業天數不同，例如 12 月只有部分天數有資料。
- **取消商品要排除兩張整單作廢的大單**：這兩張單會把排名完全蓋過。
  執行 `verify.sql` 的 3-6，`excluded_invoices` 欄位會列出是哪兩張，在篩選窗格的 `invoice_no` 用
  「基本篩選 → 全選後取消勾選這兩張」。
- 取消距下單天數包含「無法對應（UNMATCHED）」：原訂單不在資料期間內，排在最後。
- 商品別的「取消率」排名（營收至少 10,000 的商品）寫在 Key Findings 第 4 題。那個比例要先排除大單再除，
  不在 mart 裡，所以 Dashboard 只放取消金額。

## 步驟 6：版面與導覽

- 三頁用同一個主題（「檢視 → 佈景主題」），頁面大小用預設 16:9。
- 每頁左上角放標題，右上角放頁面導覽：「插入 → 按鈕 → 瀏覽器 → 頁面導覽器」會自動產生三頁的按鈕。
- 每張圖的標題寫「結論」，不只寫欄位名稱，例如「前 20% 客戶貢獻大部分營收」比「net_revenue by decile」好。
  標題不要手寫數字：數字由圖上的資料標籤呈現，資料更新後才不會跟標題矛盾。

## 步驟 7：核對數字

每張圖都要和 SQL 查詢結果一致（Ticket 14 驗收條件）：

```powershell
Get-Content dashboard/verify.sql | docker exec -i retail_warehouse psql -U retail -d retail_dw
```

`verify.sql` 每段的編號對應上面的圖（例如 2-4 = 客戶營收分布）。逐一比對卡片數字、Top 10 的順序與數值、
熱力圖最大的幾格。對不上時，先檢查：彙總方式是不是 Sum／計數、是否有自動建立的關聯、篩選條件有沒有漏。

## 步驟 8：匯出交付物

1. **離線 `.pbix`**：在 Power BI Desktop 開啟最新版的 `dashboard/retail_analytics.pbip`，按「檔案 → 另存新檔 → Power BI 報表檔（`*.pbix`）」，存成 `dashboard/retail_analytics.pbix`（內含已匯入的公開資料集 marts，讓未啟動倉儲的 Reviewer 可直接離線檢視）。
2. **截圖**：每頁切到全螢幕檢視並收合篩選窗格（或以 Desktop Bridge 擷取），存成 `dashboard/screenshots/` 下的三個 PNG。
3. **操作 GIF**（約 20–30 秒）：用免費的 ScreenToGif 錄影，示範：
   切換三頁 → 在第 2 頁點分群篩選器（例如 At Risk）→ 滑過熱力圖看工具提示 → 在第 3 頁點 ABC 篩選器。
   存成 `dashboard/screenshots/demo.gif`，檔案盡量小於 10 MB（GitHub README 才載得快）。
4. **PDF**：「檔案 → 匯出 → 匯出成 PDF」，存成 `dashboard/retail_analytics.pdf`。

完成後，README 的 Dashboard 段落（Ticket 17）直接引用這些檔案。

## 資料更新後

重新執行 Pipeline 後，在 Power BI Desktop 開啟 `dashboard/retail_analytics.pbip` 按「常用 → 重新整理」並存檔，再同步另存 `dashboard/retail_analytics.pbix`、重新截圖與匯出 PDF。
