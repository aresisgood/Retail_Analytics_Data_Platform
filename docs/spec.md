# Retail Analytics Data Platform — Spec

> 本規格取代 `Retail_Analytics_Data_Platform_MVP.md` 的初版規劃。詞彙以 [CONTEXT.md](../CONTEXT.md) 為準，關鍵決策見 [docs/adr/](adr/)。

## Problem Statement

作者是轉職者，有 6 年以上百貨營業幹部到主管的經驗，已完成 Python AI 應用工程師培訓，目標是台灣的資料工程師（DE）與資料分析師（DA）職缺。目前的狀況是履歷會被點開，但沒有面試邀約。

既有作品已經能證明 Python Pipeline 的工程能力（Idempotent、Checkpoint 續跑、pytest、GitHub Actions CI、Docker），但招募方還看不到以下能力：

- **DE 方面**：資料倉儲與維度建模、SQL 轉換（dbt）、排程編排（Airflow）、增量載入，以及上雲的路徑。
- **DA 方面**：從商業問題出發，用 SQL 得出結論和建議，並以 BI Dashboard 呈現給決策者。
- **領域方面**：作者最大的差異化優勢是零售營運經驗，但這段經驗目前沒有任何資料作品可以佐證。

同時，既有作品的主題（財經新聞分群、卡牌遊戲、AI 回覆工具）讓定位顯得分散，招募方難以一眼判斷作者要應徵的職位。

## Solution

建立一個以真實零售交易資料（UCI Online Retail II）為來源的資料平台，用同一個作品同時展示 DE 與 DA 能力，並以營業主管的視角串起整個專案。完整流程如下：

1. 來源模擬器把資料集切成每日批次檔，模擬上游系統每天送檔。
2. Python 驗證檔案 schema，把資料原封不動載入 PostgreSQL 的 raw schema，並記錄 Load Log。重複執行時不會重複寫入。
3. dbt 依序完成 staging、清理、拒絕與標記、star schema、incremental fact，以及 KPI 和分析 marts，所有規則都有 dbt tests 驗證。
4. 處理晚到取消：取消單可能在原訂單好幾天後才出現，需要另外對應與歸屬。
5. 每次執行都產出 Run Summary（資料品質統計）。README 中的數字一律取自實際執行結果，不手寫。
6. 以 5 個營業主管會問的商業問題為主軸，產出 RFM、Cohort、ABC、取消、檔期時段分析，每題都附 Key Finding 和建議行動。
7. Power BI 三頁 Dashboard 只讀取 marts，不重複實作商業邏輯。
8. Airflow 每日 DAG 負責編排，可用 catchup 重播歷史資料。GitHub Actions 在每次 push 時跑 pytest 和完整的 `dbt build`。
9. 第二階段把同一套 dbt 模型部署到 BigQuery。

招募方 clone repo 後，用單一指令就能在 Docker 中重現整個平台與所有數字。

## User Stories

### 招募方（DE 用人主管／面試官）

1. As a DE 用人主管, I want README 第一屏就看到架構圖與技術棧, so that 我能在 30 秒內判斷這個作品是否與職缺相關
2. As a DE 用人主管, I want 看到 raw → staging → clean → marts 的分層與 dbt lineage 圖, so that 我能判斷作者是否理解資料倉儲分層
3. As a DE 用人主管, I want 看到 star schema 的 ER 圖與每張表的粒度說明, so that 我能確認作者會做維度建模
4. As a DE 用人主管, I want 看到同一批檔案重跑兩次結果不變的證據, so that 我能相信作者理解 Idempotent
5. As a DE 用人主管, I want 看到增量載入的設計與 Load Log, so that 我知道作者能處理每天進來的新資料
6. As a DE 用人主管, I want 看到晚到取消如何處理的 ADR, so that 我能在面試中追問設計取捨
7. As a DE 用人主管, I want 看到 rejected_transactions 與原因碼, so that 我知道異常資料可追蹤而非被默默丟棄
8. As a DE 用人主管, I want 看到 dbt data tests 與 unit tests 的覆蓋範圍, so that 我能判斷資料品質是否被系統性驗證
9. As a DE 用人主管, I want 看到 CI 綠燈且 CI 會實際 build 整個資料模型, so that 我知道模型隨時可重建
10. As a DE 用人主管, I want 看到 Airflow DAG 的結構、retry 與 catchup, so that 我知道作者會做排程與編排
11. As a DE 用人主管, I want 看到 Pipeline 可在沒有 Airflow 時以單一指令執行, so that 我知道編排與邏輯是解耦的
12. As a DE 用人主管, I want 看到 ADR 說明為什麼選 ELT、Postgres、Airflow, so that 我能分辨作者是在做決策而非照教學
13. As a DE 用人主管, I want 看到上 BigQuery 的路徑（或已完成的部署）, so that 我知道作者的模型可移植到雲端

### 招募方（DA 用人主管／面試官）

14. As a DA 用人主管, I want README 列出商業問題與 Key Findings, so that 我能直接看到作者的分析思維而不只是圖表
15. As a DA 用人主管, I want 每個 Key Finding 附具體數字與建議行動, so that 我能判斷作者能否把數據轉成決策
16. As a DA 用人主管, I want 看到 KPI 的明確定義（含母體與排除條件）, so that 我知道作者理解指標口徑
17. As a DA 用人主管, I want 看到 RFM 分群與各群的規模和營收占比, so that 我能評估作者的客戶分析能力
18. As a DA 用人主管, I want 看到 Cohort 留存矩陣, so that 我知道作者會做留存分析
19. As a DA 用人主管, I want 看到 ABC／Pareto 商品分級, so that 我知道作者會做商品組合分析
20. As a DA 用人主管, I want 看到取消分析（商品、國家、取消前經過天數）, so that 我知道作者會分析營收流失
21. As a DA 用人主管, I want 看到檔期與時段分析, so that 我知道作者能提出營運排程建議
22. As a DA 用人主管, I want 看到 Dashboard 截圖與操作 GIF, so that 我不用安裝 Power BI 就能評估視覺化能力
23. As a DA 用人主管, I want 看到不完整期間（最後一個月）被正確排除或標示, so that 我知道作者不會做出誤導性的 MoM

### HR／獵頭

24. As an HR, I want repo 名稱與描述清楚寫出「零售」「資料工程」「資料分析」, so that 我能快速對應到職缺關鍵字
25. As an HR, I want README 有一段非技術摘要, so that 我能理解這個專案在做什麼
26. As an HR, I want 履歷上的專案描述與 README 數字一致, so that 我相信履歷內容的真實性

### Reviewer（clone repo 的人）

27. As a reviewer, I want 用一個指令啟動 Postgres 與 Pipeline, so that 我能在自己的電腦重現結果
28. As a reviewer, I want 有下載與準備資料集的指令, so that 我不需要手動處理 xlsx
29. As a reviewer, I want README 說明所需環境（Docker、記憶體）, so that 我知道能否在自己電腦執行
30. As a reviewer, I want 執行完成後看到 Run Summary, so that 我能比對 README 中的數字
31. As a reviewer, I want 不啟動 Airflow 也能跑完整 Pipeline, so that 我可以用較少資源驗證
32. As a reviewer, I want 用一個指令跑所有測試, so that 我能驗證規則的正確性
33. As a reviewer, I want 能開啟 dbt docs 網站, so that 我能瀏覽模型、欄位說明與 lineage

### 作者（Pipeline Operator）

34. As the operator, I want 來源模擬器把資料集切成每日批次檔, so that 我能模擬每天送檔
35. As the operator, I want 載入前驗證欄位名稱與順序, so that 上游格式改變時整檔拒絕而不是寫入錯誤資料
36. As the operator, I want 已載入且未變更的檔案自動跳過, so that 重跑不會重複寫入
37. As the operator, I want 已載入但內容變更的檔案自動重新載入, so that 上游補檔時資料能被修正
38. As the operator, I want 每個檔案的載入結果記錄在 Load Log, so that 我能追蹤失敗與重跑
39. As the operator, I want fact 層只處理新載入與受影響的資料, so that 每日寫入量不會隨歷史資料線性成長；intermediate（重複判斷、取消對應）每次整張重建是已知取捨（約 100 萬列單次 build 11–12 s），資料量成長約十倍時再改為只重算受影響的發票／客戶（作者確認 2026-12-09，ADR 0003）
40. As the operator, I want 指定日期區間做 backfill, so that 我能補跑或重建特定期間
41. As the operator, I want 每次執行產出 Run Summary, so that 我能監控資料品質趨勢
42. As the operator, I want 失敗時 Airflow 自動 retry 並記錄失敗原因, so that 暫時性錯誤不需人工介入
43. As the operator, I want 用一個指令從 raw 完整重建所有模型, so that 規則修改後能重算全部資料
44. As the operator, I want 非商品代碼清單與 RFM 分群規則以 seed 維護, so that 調整規則不需改 SQL

### 營業主管（Dashboard 使用者）

45. As a 營業主管, I want 一頁看到 Net Revenue、訂單數、客戶數、AOV、MoM, so that 我能快速掌握營運狀況
46. As a 營業主管, I want 看到月營收趨勢且不完整月份有標示, so that 我不會誤判業績下滑
47. As a 營業主管, I want 知道前 20% 客戶貢獻多少營收, so that 我能決定 VIP 經營資源
48. As a 營業主管, I want 知道哪些高價值客戶出現流失跡象, so that 我能優先做挽回
49. As a 營業主管, I want 看到各月份新客的後續回購率, so that 我能評估拉新活動的長期效果
50. As a 營業主管, I want 知道哪些商品是 A 級、哪些長尾商品貢獻極少, so that 我能調整商品組合
51. As a 營業主管, I want 知道取消集中在哪些商品與國家, so that 我能找出出貨或商品問題
52. As a 營業主管, I want 知道旺季開始的時間與最忙的星期和時段, so that 我能安排備貨與人力
53. As a 營業主管, I want 看到國家別的營收、客戶數、AOV, so that 我能決定海外市場的經營重點
54. As a 營業主管, I want 清楚看到訪客交易的營收占比, so that 我知道客戶分析的涵蓋範圍

## Implementation Decisions

### 架構與分層

- 架構為 ELT（ADR 0001）。資料流：來源模擬器 → Landing 區 → Python Loader → raw schema → dbt（staging → intermediate → marts）→ Power BI。
- 資料倉儲使用 PostgreSQL，schema 依層分開：`raw`、`staging`、`intermediate`、`marts`、`audit`（ADR 0002）。
- 所有服務以 docker-compose 定義：Postgres（資料倉儲）、Pipeline 執行環境（Python + dbt）、Airflow（webserver/scheduler 與獨立的 metadata DB）。Airflow 使用獨立的 compose profile，不啟動時 Pipeline 仍可完整執行。
  - 設計決定（Ticket 15，作者已確認 2026-12-09）：
    - **單一指令**：`docker compose run --rm --build pipeline`。映像（`Dockerfile`，`python:3.12-slim` + uv 0.12.5，依 `uv.lock` 安裝執行期依賴與 `tools` group，不含 dev）的預設指令是 `python -m retail_platform.reproduce`：下載資料集（已存在就跳過）→ 來源模擬器產生每日批次檔 → Pipeline Run → 印出 Run Summary 與 headline KPI（`report.render_markdown()`）。reproduce 只負責依序呼叫既有模組，不含資料規則。
    - **資料不進映像**：主機的 `data/` 以 bind mount 掛進 `/app/data`，`.dockerignore` 排除 `data/`、`.env`、`.git`。下載一次後重跑直接沿用。
    - **每次都重切批次檔**：來源模擬器輸出具確定性，重切的檔案內容相同，Loader 依內容判斷而 SKIPPED；不另外判斷「landing 是否已完整」，避免中斷後留下半套檔案被當成完整。
    - **pipeline 與 docs 放在 compose profile `pipeline`**：平常 `docker compose up -d` 只啟動 warehouse；指名服務（`run pipeline`、`up docs`）時 Compose 自動啟用 profile。Airflow 另用自己的 profile `airflow`（Ticket 16：改用自己的映像 `retail-platform-airflow`，但 Loader + dbt 一樣依 uv.lock 安裝，見下方 Airflow 一節）。
    - **dbt docs**：`docker compose up --build docs` 先 `dbt docs generate`（catalog 要查資料庫）再 `dbt docs serve --host 0.0.0.0`，主機開 `http://localhost:8080`（`DBT_DOCS_PORT` 可改）。
    - 下載指令從 `scripts/download_dataset.py` 搬進套件（`python -m retail_platform.download_dataset`），容器與本機用同一種方式呼叫。
    - 容器以 root 執行（批次工作、沒有對外服務）；Linux 主機上 `data/` 裡新產生的檔案屬於 root，要刪除時需 sudo（README 已註明；正式環境應改用非 root 使用者）。
- Python 套件管理使用 uv，Python 版本使用 3.12（同時相容 Airflow 與 dbt-postgres）。

### 模組

1. **來源模擬器（Source Simulator）**
   - 介面：輸入資料集 xlsx（兩個工作表），輸出 Landing 區的每日批次檔（UTF-8 CSV），一個 InvoiceDate 日期一個檔案。
   - 一次性工具，不屬於 Pipeline。輸出具確定性：同一份輸入永遠產生相同的檔案內容。
   - 只負責切檔，不做任何清理（髒資料必須保留給 Pipeline 處理）。
   - **工作表重疊規則**：兩個工作表在 2010-12-01 至 2010-12-09 的內容完全重複（見 [source-profile.md](source-profile.md)）。規則是：一個日期只要出現在後面的工作表（`Year 2010-2011`），就只取後面那張表的資料。這屬於「組裝來源」，不算清理；在同一張表內的重複列則照樣保留。
   - 儲存格的值原樣轉成文字：整數寫成 `13085`，不寫成 `13085.0`；空值寫成空字串；日期時間寫成 `YYYY-MM-DD HH:MM:SS`；字串保留前後空白。
   - 檔名為 `retail_YYYY-MM-DD.csv`，檔內列序依照來源工作表的原始順序。可以用 `--start`／`--end` 只輸出部分日期，模擬「資料逐日送達」。
   - 另提供下載資料集的指令；原始資料不進 git。

2. **Loader（Extract + Load）**：Python 中唯一屬於 Pipeline 的模組，對外只有兩個操作。
   - `load(landing_dir, date_range=None)`：掃描 Landing 區，比對 Load Log 後載入新檔或變更檔，回傳本次載入結果（每個檔案的狀態與列數）。
   - `status()`：回傳 Load Log 的內容。
   - 規則：
     - 驗證表頭必須完全等於預期的來源 schema；不符就整檔不載入，Load Log 記為 FAILED（原因碼 SCHEMA_MISMATCH）。
     - 所有欄位以文字型別載入，加上 `_raw_row_id`、`_source_file`、`_row_number`、`_loaded_at`。
     - 每個檔案的載入在同一個資料庫交易中完成，失敗就全部回滾。
     - 其他載入失敗（檔案無法解碼、COPY 出錯等）：該檔整個回滾，Load Log 記為 FAILED（原因碼 LOAD_ERROR，message 保留錯誤訊息），並繼續處理下一個檔案。
     - 檔案變更（checksum 不同）時，先刪除該檔的原始列再重新載入（ADR 0003）。
     - `date_range` 為 `(起日, 迄日)`，頭尾都包含；區間外的檔案不處理，也不出現在回傳結果中。
   - 來源 schema：Invoice、StockCode、Description、Quantity、InvoiceDate、Price、Customer ID、Country。已與實際下載的檔案核對一致（2026-11-04）。
   - 設計決定（2026-11-06）：
     - raw 表為 `raw.retail_transactions`。8 個來源欄位名稱與來源完全相同（包括 `"Customer ID"`），全部為 TEXT，不設長度；空欄位存為空字串，不存為 NULL。改名一律在 staging 進行。
     - 追蹤欄位：`_raw_row_id`（TEXT，主鍵）、`_source_file`、`_row_number`、`_loaded_at`（TIMESTAMPTZ）。
     - Raw Row ID 為 `檔名:列序`，例如 `retail_2010-12-01.csv:1`。列序從 1 開始，表頭不算。不用 hash，因為人看得懂、可以直接追溯，而且跨資料庫相容。
     - Load Log 為 `audit.etl_load_log`，採 append-only：每次載入嘗試新增一列，不更新舊列。欄位有 load_id、source_file、batch_date、checksum（檔案原始 bytes 的 SHA-256）、row_count、status、reason_code、message、started_at、finished_at。「跳過」不寫入 Load Log，只出現在 `load()` 的回傳值中。
     - 判斷是否載入時，只看該檔名最新一筆 LOADED 的 checksum。FAILED 不算載入過。
     - 以 `COPY` 寫入 raw。
     - schema 與資料表由 Loader 以 `IF NOT EXISTS` 自行建立（誰寫入，誰定義），不使用 Postgres 的 init script，因為它只在資料卷第一次建立時執行。
     - 連線使用 libpq 標準環境變數（PG*）。
     - 只處理檔名符合 `retail_YYYY-MM-DD.csv` 的檔案，其他檔案（例如寫到一半的 `.csv.tmp`）一律忽略。

3. **dbt 專案**
   - **staging**：一對一對應 raw 資料表。負責重新命名為 snake_case、去除空白、型別轉換（無法轉換時給 NULL 並保留原值），並把 Customer ID 由浮點字串正規化為整數字串。
     - **StockCode 轉大寫**（作者決定，2026-12-09，Ticket 05）：來源有 173 個代碼含小寫字母（例如 `85123a`），其中 172 個也有大寫版本，是同一個商品。轉大寫後 dim_product 的粒度是「大寫 stock_code」：真實資料中銷售與取消明細的代碼由 4,909 個合併為 4,739 個（3,239 列小寫明細併入大寫商品）。
     - 影響：非商品 seed 必須全寫大寫（`GIFT_0001_*`，移除重複的 `m`），否則小寫禮券會比對不到而變成銷售；由 singular test `assert_non_merchandise_codes_are_uppercase` 把關。重複判斷改以大寫代碼比對，真實資料中沒有「只差大小寫」的重複列，因此各原因碼數量與 Gross Revenue（19,643,861.637）都不變。
   - **intermediate**：判斷每一列的去向，結果只有四種：sales line、cancellation line、rejected、或保留但加上標記。判斷順序依序為：
     1. `MISSING_INVOICE`、`MISSING_STOCK_CODE`、`INVALID_DATE`：缺少發票、缺少商品代碼、或日期無法解析
     2. `DUPLICATE_RECORD`：所有來源欄位完全相同時，保留第一次出現的那列（依檔名、列序），其餘拒絕。比對時忽略前後空白；數字與日期比對原始文字，避免兩個不同的無法解析值都變成 NULL 而被誤判為重複
     3. `NON_MERCHANDISE`：stock_code 在非商品 seed 清單中（與 staging 轉成大寫後的代碼完全相同才算）
     4. 取消判斷：Invoice 以 C 開頭時，數量為負就是取消明細；數量非負或無法解析則拒絕為 `INVALID_QUANTITY`
     5. 非取消的明細中，數量 ≤ 0 或無法解析，拒絕為 `INVALID_QUANTITY`
     6. 單價 ≤ 0 或無法解析，拒絕為 `INVALID_PRICE`。取消明細也適用（Ticket 04 新增，作者已確認），因為沒有合法單價就算不出取消金額；真實資料中沒有這種取消明細
     7. 前面都通過、但缺少 Customer ID 的明細（銷售與取消皆是）照常保留，另外標記 `MISSING_CUSTOMER`（ADR 0006）
   - **marts，核心模型**：
     - `dim_date`：以 date spine 產生，含 year、quarter、month、month_name、month_start（月份第一天，月度 marts 一律用它當月份）、iso_week、day、day_of_week、is_weekend，並標示 `is_complete_month`
       - 範圍為資料第一天到最後一天（所有日期可解析的原始列，含被拒絕列），沒有交易的日子也有一列；date_key 為整數 YYYYMMDD
       - day_of_week 採 ISO（1 = 週一 … 7 = 週日）；`is_complete_month` = 該月第一天與最後一天都在資料範圍內（真實資料只有 2011-12 不完整）
     - `dim_customer`：Type 1，含 customer_id、country（取最新）、first_purchase_date、last_purchase_date，另有一筆 Unknown 成員
       - 客戶來自銷售與取消明細（只出現在取消明細的客戶也有一列，購買日為 NULL）；購買日只看銷售明細
       - Unknown 成員的 customer_key 為 `'-1'`、customer_id 為 NULL，所以 COUNT(DISTINCT customer_id) 不會把它算成客戶
     - `dim_product`：Type 1，stock_code（大寫）搭配最常出現的 description 作為 product_name；次數相同取最新出現的，空白描述不投票。商品來自銷售與取消明細
     - `fact_sales`：粒度為 sales line，含 invoice_no、customer_key、product_key、date_key、transaction_hour、country、quantity、unit_price、sales_amount（= quantity × unit_price）、is_guest
       - 維度鍵（Ticket 05 決定）：customer_key、product_key 為自然鍵的 hash（`dbt.hash`，跨資料庫），fact 與維度共用 `macros/dimension_keys.sql`。不用 row_number 編號，因為重建時編號會變，incremental fact 的舊列會指錯
       - stock_code 與 invoice_date 不留在 fact，改由 dim_product、dim_date 查；invoice_no 與 country（交易國家）留在 fact（退化維度，整合審查起加入 country：空白 → `Unknown` 的規則只在 `macros/transaction_country.sql`，兩張 fact 共用；既有資料庫需執行一次 `--full-refresh`）
     - `fact_cancellations`：粒度為 cancellation line，含 cancelled_amount（正數）、match_status、matched_sales_key、days_to_cancel（ADR 0004）
       - 欄位（Ticket 06）：raw_row_id、invoice_no、customer_key、product_key、date_key（取消發生日）、country、cancelled_quantity（正數）、unit_price、cancelled_amount、is_guest、match_status、matched_sales_key、days_to_cancel；鍵與 fact_sales 共用同一組 macro
       - 取消對應規則只寫在 intermediate 的 `int_cancellations_matched`：比的是時間（不只日期；ADR 0004 已確認）、同時間取載入順序較晚者、同一筆銷售可被多筆取消對到
       - `matched_sales_key` = 原訂單銷售明細的 raw_row_id（fact_sales 的 unique key）；`days_to_cancel` 為日曆天，同日取消為 0
       - 真實資料：17,915 列取消，MATCHED 88.54%（金額 93.09%），Cancelled Revenue 716,462.57；同日與晚到取消的分布見 ADR 0004
   - **marts，品質與稽核**：`rejected_transactions`（raw_row_id、invoice_no、stock_code、reason_code、reason_message、source_file、created_at）、`data_quality_flags`、`run_summary_metrics`（由 Pipeline 複製進 `audit.pipeline_run_summary`，見「Run Summary」）
     - `created_at`（Ticket 07，作者已確認 2026-12-09）：= 原始列載入 raw 的時間（`raw._loaded_at`），不是 dbt 執行的時間。用 `current_timestamp` 的話每次重建都會變，「同一組檔案跑兩次，marts 完全相同」不成立；改用載入時間後重跑不變，檔案修改後重新載入，只有該檔的列會更新。`data_quality_flags.created_at` 相同。若之後需要「規則第一次判定的時間」，再另加欄位
   - **marts，分析**：
     - `mart_kpi_monthly`：Gross、Cancelled、Net Revenue、訂單數、已識別客戶數、AOV、Units Sold、MoM，並標示不完整期間
       - 粒度一個月一列，月份取自 dim_date（沒有交易的月份也有一列，金額為 0）；另有 `guest_gross_revenue` 揭露訪客營收，客戶數欄位叫 `identified_customers`，名稱即標示母體
       - Ticket 10 決定（作者已確認 2026-12-09）：已識別客戶數 = 當期有銷售明細的客戶（只有取消的客戶不算）；MoM 在本月或上月不完整、或上月 Net 為 0 時為 NULL；AOV 四捨五入到 2 位、MoM 到 4 位
       - 真實資料：最後一個完整月份 2011-11 的 Net Revenue 1,427,124.54、MoM +34.42%；2011-12（只到 12/9）不計算 MoM
       - `month_status`（Ticket 14）：'Complete month'／'Incomplete month'，月營收趨勢圖的圖例用它把不完整月份另色標示
     - `mart_kpi_overall`（整合審查新增，作者已確認）：全期間 headline KPI，一列。欄位 first_date、last_date、gross_revenue、cancelled_revenue、net_revenue、orders、aov、units_sold、identified_customers、guest_gross_revenue，名稱與 mart_kpi_monthly 相同
       - 為什麼需要它：全期間的已識別客戶數不能由各月相加（同一位客戶會被算好幾次），必須在全部明細上 COUNT(DISTINCT)
       - KPI 算式只寫在 `macros/kpi.sql`（銷售類、取消類、AOV），mart_kpi_monthly、mart_kpi_overall、mart_country 都用它，只差 group by 什麼；report 指令讀這張表
       - singular test `assert_kpi_overall_adds_up_to_monthly`：恰好一列，且可相加的 KPI（Gross、Cancelled、Net、Orders、Units Sold、訪客營收）= 各月加總
       - `guest_gross_revenue_share`（Ticket 14）：訪客交易營收占比（4 位），Executive Overview 的卡片讀它
     - `mart_customer_rfm`：RFM 分數與分群（Ticket 11）。一位已識別客戶一列：customer_key、customer_id、reference_date、last_purchase_date、recency_days、frequency、net_revenue、r_score、f_score、m_score、rfm_cell、segment
       - `net_revenue_rank`、`net_revenue_decile`（Ticket 14）：Net Revenue 由高到低的名次，以及依名次切成 10 組（1 = 最高的 10%）。前 d 組恰好是名次 ≤ ceil(人數 × d/10) 的客戶，所以 decile ≤ 2 就是 Key Findings 的「前 20% 客戶」（第 1 題的 SQL 也改讀這兩欄），Dashboard 的客戶營收分布讀同一欄
     - `mart_cohort_retention`：cohort_month、months_since_first、customers、retention_rate（Ticket 11）；另有 activity_month、cohort_size、is_complete_month。沒有人回來的月份也有一列（0%）
     - `mart_repeat_purchase`：各首購月份的 new_customers、repeat_customers、repeat_purchase_rate（Ticket 11）。全體回購率 = SUM(repeat_customers) ÷ SUM(new_customers)
     - `mart_product_abc`：商品累積占比與 ABC 等級
       - 粒度（Ticket 12）：一個有銷售的商品一列，含 gross_revenue、units_sold、orders、gross_revenue_rank、gross_revenue_share、cumulative_gross_revenue_share、abc_class、cancelled_revenue、cancellation_rate；只出現在取消的商品不列入（所以 cancelled_revenue 加總略小於 Cancelled Revenue KPI）。取消率放在這張表（整合審查，作者已確認）：分母是商品的 Gross Revenue，粒度與 ABC 相同，可直接看「A 級商品裡誰的取消率高」
       - 邊界規則（Ticket 12，作者已確認 2026-12-09）：累積占比「含自己」，門檻「含等號」（≤ 0.80 為 A、≤ 0.95 為 B）；同額依 stock_code 排序。占比不四捨五入，避免顯示 0.8000 卻分到 B。第一名商品若自己就超過 A 門檻會是 B，這是依累積占比切線的必然結果
       - 真實資料：4,725 個商品；A 1,029 個（21.8%）貢獻 79.99%，B 1,262 個（26.7%）15.01%，C 2,434 個（51.5%）5.01%
       - `net_revenue`、`cancelled_units`、`net_units_sold`（Ticket 14）：扣掉取消後的淨額，Dashboard 的 Top 商品用它排名；ABC 仍依 Gross。理由：真實資料的 PAPER CRAFT , LITTLE BIRDIE 一張 80,995 件的訂單 12 分鐘後整筆取消，用 Gross 是營收第 4、數量第 6 名，實際一件也沒賣出
     - `mart_cancellation_analysis`：依原訂單日期重述，只用於分析
       - 粒度（Ticket 12）：一筆取消明細一列（與 fact_cancellations 一對一），含取消日、原訂單（original_invoice_no、original_order_date）、days_to_cancel、天數分組、商品、國家、金額、is_in_warmup_period
       - original_*、days_to_cancel 只有 MATCHED 有值（singular test 把關）；UNMATCHED 在天數分組中自成一組，任何分布圖都看得到它的占比
       - 作者已確認（2026-12-09）：天數分組為 0（同日）、1、2–7、8–30、31–90、91 天以上（與 ADR 0004 的分布表一致）；國家取自取消明細本身而非 dim_customer（訪客取消也有國家）；資料前 3 個月（dbt 變數）的取消標為 warmup
       - 營運 KPI 一律用 fact_cancellations（依取消發生日），不用這張表
     - `mart_time_patterns`：月、週、星期、時段
       - Ticket 10 決定（作者已確認 2026-12-09）：一張長表，`pattern_type` 為 MONTH_OF_YEAR、ISO_WEEK、DAY_OF_WEEK、HOUR，跨年合併看季節性（逐月趨勢看 mart_kpi_monthly）；只算 Gross Revenue（問的是「客人什麼時候買」）
       - 每個值都有一列，附 `calendar_days`、`trading_days`、`avg_gross_revenue_per_trading_day`：真實資料的星期六有 105 個日曆日、只有 1 個營業日，看得出是「不營業」而不是「業績差」
       - 訂單時間（整合審查，作者已確認）：每張發票歸在「第一列」的日期與小時，營收、件數跟著發票走。來源的時間戳記在明細上，同一張發票可能跨過整點（真實資料的 549245），依明細分組會讓各切法的訂單數加總多於 Orders KPI
       - 「發票歸在第一列的時間」寫在 macro `sales_by_day_hour`（一天一小時一列），與 mart_weekday_hour 共用
     - `mart_weekday_hour`（Ticket 14）：星期 × 小時，7 × 24 = 168 列，Product & Sales 頁的時段熱力圖讀這張表。mart_time_patterns 的星期與小時是各自獨立的切法，看不出交叉的「週四 12 點」。每一格都有一列（沒有交易為 0），訂單規則同上，所以 168 格的訂單數加總 = Orders KPI
     - `mart_country`：國家別營收、客戶數、AOV、取消率（cancellation_rate，整合審查新增）
       - Ticket 10 決定（作者已確認 2026-12-09）：國家取交易明細上的國家（讀 fact 的 country，與 mart_cancellation_analysis 同一個欄位），不用 dim_customer 的最新國家，因為訪客交易沒有客戶國家；各國營收加總 = Gross Revenue
   - **incremental 策略**：`fact_sales` 與 `fact_cancellations` 為 incremental model，unique key 為來源列的 `_raw_row_id`（重複列以第一次出現者為準）。每次執行處理「上次處理後新載入的原始列」；dbt 搭配 full-refresh 參數時從 raw 完整重建。
     - 實作（Ticket 07）：strategy 為 `delete+insert`，raw_row_id 有 unique index；fact 多一欄 `loaded_at`（= `raw._loaded_at`），水位線取 fact 自己的 `max(loaded_at)`，dbt build 中途失敗時下次會自動補處理。
     - 以下範圍（重寫對應結果改變的列、刪除孤兒列、intermediate 每次整張重建）為 Ticket 07 的實作決定，作者已確認（2026-12-09），同步記在 ADR 0003。
     - 每次寫入：(1) `loaded_at` 超過水位線的列（新檔與被修改後重新載入的檔）；(2) fact 裡還沒有的列；(3) 只有 fact_cancellations：取消對應結果（`matched_sales_key`、`days_to_cancel`）與 fact 不同的列。每次刪除：intermediate 已不再歸入該 fact 的列（pre_hook，`macros/delete_fact_rows_without_source.sql`）。
     - (2)(3) 與刪除處理「別的檔案」造成的連鎖變化，否則 incremental 與 full refresh 會不一致：重複列的第一次出現被刪掉或補跑了更早的檔案、原訂單的檔案被修改、補跑的檔案讓原本 UNMATCHED 的取消找到原訂單。晚到取消本身不需特別處理：intermediate 每次拿全部銷售列比對。
     - intermediate、維度、`rejected_transactions`、`data_quality_flags` 維持每次整張重建（table）：重複判斷、取消對應、維度的「最新國家／最常見描述」都要看全部的列；稽核表的 created_at 改為載入時間後，重建也不會改變內容。intermediate 重建後執行 `analyze`（dbt_project.yml），否則 Postgres 沒有統計資訊，fact 與自己 join 時會退化成逐列查詢。
     - **已知限制**：intermediate 每次整張重建，所以每日 `dbt build` 的時間仍會隨歷史資料大致線性成長，incremental 只省下 fact 本身的寫入；整份資料集下單次 build 約 11–12 s，對 Demo 可接受。作者決定接受這個取捨並改寫 User Story 39（2026-12-09）：資料量成長約十倍時，再讓重複判斷與取消對應只看受影響的發票／客戶（incremental intermediate），見 ADR 0003。
     - `on_schema_change='fail'`：fact 欄位改變後必須 `uv run python -m retail_platform.pipeline --full-refresh`（既有的資料庫在本 ticket 合併後第一次執行也要，因為 fact 多了 `loaded_at`）。
     - 驗收：`tests/test_idempotency.py`（跑兩次 marts 完全相同、修改一檔只改變該檔的結果、晚到取消、三種跨檔連鎖變化，且每個情境都比對 incremental 與 full refresh 的全部 marts）。
     - 真實資料實測（604 檔，2026-12-09，與其他工作同時執行，數字僅供參考）：首次執行（含 Loader）94 s。dbt build：沒有變動時 incremental 11–12 s、full refresh 15–16 s；修改一個檔案時 incremental 12.6 s、full refresh 14.0 s。fact_sales 本身 1.2–1.5 s 對 5.5–6.4 s，其餘時間主要是每次重建的 intermediate（約 5 s + 2.8 s）。incremental 與 full refresh 的 7 張 marts 內容 md5 完全相同（含修改一個檔案的情境，該檔中被取消對到的銷售列刪除後，取消正確改對到另一筆）。
   - **seeds**：非商品 stock_code 清單、RFM 分數對應分群的規則。
   - **dbt 變數**：ABC 分級門檻（預設 0.80、0.95），RFM 參考日（預設為資料最大日期的隔天）。
     - Ticket 12 的變數名：`abc_class_a_max_share`（0.80）、`abc_class_b_max_share`（0.95）、`cancellation_warmup_months`（3）
     - Ticket 11 的變數名：`rfm_reference_date`（預設 null = 資料最後一天的隔天；格式 'YYYY-MM-DD'）

### KPI 定義

| KPI | 定義 | 母體 |
|---|---|---|
| Gross Revenue | SUM(fact_sales.sales_amount) | 含訪客交易 |
| Cancelled Revenue | SUM(fact_cancellations.cancelled_amount) | 含訪客交易 |
| Net Revenue | Gross − Cancelled，各自依事件發生日歸屬期間 | 含訪客交易 |
| Orders | COUNT(DISTINCT fact_sales.invoice_no) | 含訪客交易 |
| AOV | Gross Revenue ÷ Orders | 含訪客交易 |
| Units Sold | SUM(fact_sales.quantity) | 含訪客交易 |
| Unique Customers | COUNT(DISTINCT customer_id) | 僅已識別客戶 |
| MoM Growth | (本月 Net − 上月 Net) ÷ 上月 Net | 不完整月份不計算 |
| Cancellation Rate | Cancelled Revenue ÷ Gross Revenue（四捨五入到 4 位，mart_product_abc、mart_country；整合審查新增，作者已確認） | 含訪客交易 |
| Repeat Purchase Rate | 訂單數 ≥ 2 的客戶 ÷ 已識別客戶數 | 僅已識別客戶 |

- RFM：Recency 為參考日減去最後購買日，Frequency 為不同訂單數，Monetary 為客戶的 Net Revenue。三項各以五分位給 1–5 分，再依 seed 規則對應到五個分群。門檻依資料分布決定，不手寫固定數值。
  - Ticket 11 的實作決定（作者已確認 2026-12-09）：
    - 母體：有購買過的已識別客戶。訪客與「只有取消、沒有購買」的客戶不算（後者沒有最後購買日）
    - 參考日（dbt 變數 `rfm_reference_date`）之後的銷售與取消一律不算：設定較早的日期，等於站在那一天重算 RFM
    - 五分位用 `percent_rank() × 5` 無條件捨去 + 1（封頂 5），不用 `ntile(5)`：同樣的值一定同分、每次執行結果相同。代價是值大量重複時某些分數可能沒有人
    - Net Revenue ≤ 0 的客戶 M 一律為 1，且不參與其他客戶的 M 排名
    - 分群規則（seed `rfm_segment_rules`，符合多條時取 priority 最小者）：R、F、M 都 ≥ 4 → VIP；R ≥ 3 且 F ≥ 3 → Loyal；R ≥ 3、F ≤ 2 → Potential；R ≤ 2、F ≥ 3 → At Risk；R ≤ 2、F ≤ 2 → Lost。主要看 R × F 四象限，M 只用來從常客中挑出 VIP。全部 125 種組合都必須有規則涵蓋（singular test 把關）
- Cohort：以首購月份分群，計算第 0 至第 N 個月的留存率。
  - 首購日取 dim_customer.first_purchase_date；某月只要有下單就算留存（一個月買幾次都算一人、不要求連續）；只算已識別客戶
- 回購率（Ticket 11）：依首購月份分組，回購客 = 整個資料期間有兩張以上訂單的已識別客戶。越晚首購的 cohort 觀察期越短，回購率天生偏低
- 真實資料（Ticket 11 實測，參考日 2011-12-10）：RFM 5,852 位客戶，VIP 1,245（21.3%，Net Revenue 占 68.6%）、Loyal 1,331、Potential 931、At Risk 713、Lost 1,632；Net Revenue ≤ 0 的客戶 20 位。完整月份的第 1 個月留存 9.2%–35.0%（35.0% 為資料起始月 2009-12，混有老客）。全體回購率 72.35%（4,234 ÷ 5,852）
- ABC：商品依 Gross Revenue 由高到低排序並計算累積占比，再依 dbt 變數的門檻分級。邊界規則（Ticket 12，作者已確認，與上方 `mart_product_abc` 同一條）：累積占比「含自己」，門檻「含等號」（≤ 0.80 為 A、≤ 0.95 為 B）；同額依 stock_code 排序。

### 商業問題（DA 主軸）

1. **營收集中度與流失風險**：前 20% 已識別客戶貢獻多少營收？VIP／Loyal 客群中有多少人已落入 At Risk？
2. **回購與留存**：各月份新客在之後幾個月的留存率是多少？哪些 cohort 表現特別好或特別差？
3. **商品組合**：A 級商品占多少 SKU、貢獻多少營收？C 級長尾商品的 SKU 數與營收占比是多少？
4. **取消與退貨**：取消率最高的商品與國家是哪些？Cancelled Revenue 占比多少？取消多半在下單後幾天內發生？
5. **檔期與時段**：旺季從哪個月開始？營收集中在哪些星期與時段？

每題都必須在 README 的 Key Findings 寫出：實際數字（取自 marts 查詢結果）、一句結論、一個建議行動。
- 實作（Ticket 13）：`docs/key-findings.md` 由 `uv run python -m retail_platform.findings` 產生。結論與建議行動寫在模板 `docs/key-findings.template.md`（作者撰寫），數字以 `{{ 名稱 }}` 引用 `src/retail_platform/findings.py` 的 SQL 欄位（只讀 marts）；模板出現手寫的百分比、千分位或小數、引用不存在的指標、或有指標沒被引用時，指令直接報錯。比較型數字排除資料起始月的 cohort、不完整的 2011-12 與取消分析的 warmup 期間。

### Run Summary

- 每一次 Pipeline Run「嘗試」寫入恰好一列到 `audit.pipeline_run_summary`（成功或失敗都寫；定義見下方「一列 = 一次嘗試」），欄位包括：
  - 時間戳記與本次處理的檔案數
  - Input Rows、Accepted Sales Lines、Cancellation Lines、Rejected Rows（含各原因碼的數量）、Duplicate Rows、Missing Customer Rows
  - Cancellation MATCHED 比例、訪客交易營收占比
- 另提供一個報表指令，把最新的 Run Summary 與 KPI 匯出成 Markdown，供 README 引用。README 不手寫任何資料統計數字。
- 設計決定（Ticket 08，作者已確認 2026-12-09）：
  - **dbt 算、Python 寫**：統計規則寫在 dbt 模型 `marts.run_summary_metrics`（一列，與 marts 同口徑、有 lineage 與 data test）；Pipeline 在 `dbt build` 之後由 `run_summary.record()` 把那一列複製進 `audit.pipeline_run_summary`。不讓 dbt 直接寫 audit 表，因為稽核紀錄必須 append-only（同 Load Log）：dbt 的表每次 build 重建、`--full-refresh` 連 incremental 表也會清空；dbt build 失敗時 dbt 也沒機會寫入。
  - **失敗也留一列**：dbt build 失敗時寫入 status = FAILED 與 message（錯誤原因），統計欄位為 NULL（marts 可能是上一次的舊資料），然後照常丟出 PipelineError。所以每一次 Pipeline Run 嘗試恰好一列。
  - **一列 = 一次嘗試**（整合審查統一 Ticket 08 與 Ticket 16 的說法，作者已確認）：單一指令每呼叫一次 `pipeline.run()` 是一次嘗試；每日 DAG 的某一天，load 或 dbt build 每失敗一次（含 Airflow 的自動 retry）各是一次 FAILED 嘗試，最後成功的那次是一列 SUCCESS。所以同一天或同一批檔案可能有好幾列：最新的 SUCCESS 是統計的依據，FAILED 的列保留 retry 的經過。唯一的例外是資料庫本身連不上，這時寫不進去，原因只在 log。
  - **檔案數是「這一次」，列數是「跑完後的累計」**：files_loaded／files_failed／files_skipped 描述本次 Loader 做了什麼；列數與比例描述本次執行後整個倉儲的狀態（README 引用的是整份資料集的數字），兩次之間的差就是新增的部分。
  - 欄位：run_id、started_at、finished_at、status、message、files_loaded、files_failed、files_skipped、input_rows、accepted_sales_lines、cancellation_lines、rejected_rows、`rejected_<原因碼>`（7 個 dbt 原因碼各一欄，方便畫趨勢）、missing_customer_rows、cancellation_matched_ratio（列數）、cancellation_matched_amount_ratio（金額）、guest_revenue_share（= marts 的 guest_gross_revenue ÷ gross_revenue；Run Summary 沿用本 spec 的欄位名，marts 統一用 `gross_revenue_*`、`orders` 的命名）。比例存 0–1 的 numeric（6 位小數），分母為 0 時為 NULL。Duplicate Rows 即 `rejected_duplicate_record`（重複列一律拒絕），不另存一欄。
  - **Input Rows = 銷售 + 取消 + 拒絕**：input_rows 取 raw 的列數，其他取 marts 的實際列數，所以等式能抓到「列在進 mart 時掉了或重複了」；由 singular test `assert_run_summary_rows_add_up` 把關（失敗 → 該次 Run 記為 FAILED）。
  - 報表指令：`uv run python -m retail_platform.report [--output docs/run-summary.md]`，匯出最新一筆 SUCCESS 的 Run Summary 與 headline KPI（Gross／Cancelled／Net Revenue、Orders、AOV、Units Sold、Unique Customers、資料期間）。KPI 讀 `marts.mart_kpi_overall`（整合審查新增，全期間一列；與 mart_kpi_monthly、mart_country 共用 `macros/kpi.sql` 的算式），報表本身不算任何 KPI。最新一次 Pipeline Run 若為 FAILED，Markdown 開頭會先寫出失敗的 run_id 與原因，說明下方統計是更早那次成功的結果、marts 可能不是最新（作者已確認）。

### Airflow（ADR 0005）

- 一個每日 DAG，task 依序為：偵測當日批次檔 → Loader → `dbt build` → 寫入 Run Summary。
- 每個 task 都設定 retry；失敗原因寫入 log 與 Run Summary。
- 開啟 catchup，依資料集的日期範圍逐日重播。
- DAG 只負責呼叫 Loader 與 dbt，不包含任何商業邏輯。
- 設計決定（Ticket 16，作者已確認 2026-12-09）：
  - **DAG `retail_daily`**（`airflow/dags/retail_daily.py`）的四個 task 各呼叫 `retail_platform.daily` 的一個進入點：`find_batch_file` → `load_day`（`load(..., date_range=(當日, 當日))`）→ `build_day`（`pipeline.dbt_build()`，與單一指令共用）→ `record_day`（`run_summary.record`）。task 之間以 XCom 傳 DayLoad（JSON：batch_date、started_at、各檔案結果）。單一指令 `pipeline.run()` 行為不變。
  - **日期語意**：`CronDataIntervalTimetable("0 0 * * *", UTC)`，每個 DAG Run 處理資料區間第一天（`data_interval_start`）的批次檔，區間結束時才執行。catchup 範圍預設為資料集的 2009-12-01 ～ 2011-12-09，可用 `RETAIL_DAG_START`／`RETAIL_DAG_END` 縮短。`max_active_runs=1`：同一個倉儲一次只跑一天，避免兩個 dbt build 同時改同一批表。
  - **沒有批次檔的日子 → skipped，不是失敗**：資料集沒有交易的日子（週六、假日）本來就沒有檔案；偵測 task 以結束碼 99 離開，Airflow 標成 skipped，後續 task 一起跳過，不寫 Run Summary。真實環境若上游會「晚到」，應改用有 timeout 的 sensor。
  - **當日檔案被 Loader 記為 FAILED（例如 SCHEMA_MISMATCH）→ load task 失敗**：與 `pipeline.run()` 不同（那裡照常 dbt build、Run Summary 記 files_failed）。每日 DAG 只處理這一個檔案，沒載入就不該 build；task 失敗才會 retry 並在 UI 上變紅。
  - **Run Summary 每次「失敗的嘗試」各一列**：load／dbt build 失敗時，先寫一列 FAILED（message 為失敗原因，例如 `Loader 失敗：retail_2010-12-03.csv FAILED（SCHEMA_MISMATCH）：表頭不符…`）再丟出例外讓 Airflow retry；之後成功的那次再寫一列 SUCCESS。retry 的經過在 Run Summary 與 task log 都看得到。資料庫本身連不上時 Run Summary 寫不進去，原因只在 task log。
  - **retry**：每個 task `retries=2`、`retry_delay=1 分鐘`。
  - **映像**（`airflow/Dockerfile`）：官方 `apache/airflow:slim-3.4.0-python3.12` + 依官方 constraints 補裝 Postgres 驅動；Loader + dbt 以 `uv sync --locked` 裝在另一個環境 `/opt/retail/.venv`，task 用 `@task.external_python` 在那裡執行。理由：Airflow 與 dbt 的依賴互相衝突，分開環境後兩邊都用自己鎖定的版本，Pipeline 的套件版本與 uv.lock（本機、CI、Pipeline 映像）完全相同。
  - **compose profile `airflow`**：airflow-metadata（獨立的 Postgres 16 容器與 volume，與倉儲分開）、airflow-init（`db migrate`）、api-server（UI，只綁 127.0.0.1:8081，本機 Demo 不設登入）、scheduler（LocalExecutor，task 在這裡執行）、dag-processor。新 DAG 預設暫停，要手動 unpause 才開始 catchup。

### Power BI

- 只匯入 marts 資料表。DAX 只做加總與篩選，KPI 邏輯一律在 SQL 中定義。
- 三頁內容：
  - **Executive Overview**：KPI 卡片、月營收趨勢（標示不完整月份）、國家別營收、Top 商品、訪客交易占比
  - **Customer Analysis**：RFM 分群、Cohort 留存熱力圖、回購率、客戶營收分布、客戶地理分布
  - **Product & Sales Analysis**：ABC 分級、Top 商品、數量、時段熱力圖、取消分析
- 交付物：PBIP/PBIR 專案原始碼（`dashboard/retail_analytics.pbip`、`retail_analytics.Report/`、`retail_analytics.SemanticModel/`）、單檔 `.pbix`（含離線匯入資料供 Reviewer 直接開啟）、三頁截圖、一個操作 GIF、匯出的 PDF。
- 實作（Ticket 14）：製作步驟、每張圖的欄位與篩選寫在 `dashboard/README.md`，交付物也放在 `dashboard/`。不寫任何 DAX measure、計算欄或 Power Query 轉換，只用 Sum／計數與視覺效果篩選（含 Top N）；匯入時關閉自動偵測關聯，各分析 mart 彼此獨立。為了做到這點，marts 補了 `month_status`、`guest_gross_revenue_share`、`net_revenue_rank`／`net_revenue_decile`、商品淨額，以及新的 `mart_weekday_hour`（見上方各 mart）。數字核對用 `dashboard/verify.sql`，每段對應一張圖。
- **PBIP + `.pbix` 雙軌策略（作者確認 2026-12-25）**：
  - **PBIP/PBIR 為 Git 版控原始碼（Source of Truth）**：TMDL 與 PBIR JSON 可做 code review、diff 與 `powerbi-report-author validate` 檢查；`.gitignore` 排除 per-user 狀態與資料快取（`localSettings.json`、`cache.abf`、`unappliedChanges.json`）。
  - **`.pbix` 為 Reviewer 離線預覽檔**：由 Power BI Desktop 載入 PBIP 後另存為 `dashboard/retail_analytics.pbix`，內含已匯入的公開資料集 marts，方便未啟動本機倉儲的 Reviewer 直接開啟操作；每次調整 PBIP 後同步更新 `.pbix`、截圖與 PDF。

### CI

- GitHub Actions 在 push 與 PR 時執行：
  1. lint
  2. pytest
  3. 在 Postgres service container 上，以合成的 fixture 批次檔執行完整的 `dbt build`（含 data tests 與 unit tests）

### 文件

- README 依序包含：非技術摘要、架構圖、Dataset 與授權、Tech Stack、資料模型（ER 圖）、ELT 流程、Data Quality 規則、KPI 定義、商業問題與 Key Findings、Dashboard、How to Run、Test、專案結構、ADR 索引。
- CONTEXT.md 維護領域詞彙；ADR 記錄所有重要決策。

## Testing Decisions

### 好測試的原則

- 只測對外行為（給定輸入檔案 → 資料庫中的結果），不測內部函式與 SQL 寫法。重構 SQL 或 Python 時，測試不應該需要修改。
- 測試資料使用手工建立的合成 fixture 批次檔，與來源 schema 相同，每種邊界情況至少一列，例如：
  - 取消、晚到取消、無法對應的取消
  - 重複列、非商品代碼
  - 負數量、零單價、缺少 Customer ID
  - 無法解析的日期、欄位錯誤的檔案
- 不使用真實資料集做自動化測試，以確保測試快速且結果固定。

### 測試 seam（共三個，由高到低）

1. **端到端 Pipeline seam（主要）**
   - 做法：給定一組 fixture 批次檔，執行一次完整的 Pipeline Run（Loader 加 `dbt build`），再對 marts 與 Run Summary 下斷言。
   - 驗證內容：
     - 各原因碼的數量、fact 列數、Net Revenue
     - 取消的 MATCHED／UNMATCHED 結果
     - 不完整月份不計算 MoM
   - 包含兩個 Idempotent 驗收情境：
     - 同一組檔案跑兩次，所有 marts 完全相同
     - 修改一個檔案後重跑，只有該檔案相關的結果改變
   - 以 pytest 驅動，連接真實的 Postgres（本機使用 docker-compose，CI 使用 service container）。
2. **Loader seam**：透過 `load()` 和 `status()` 測試 schema 驗證、跳過、重新載入、交易回滾與 Load Log 狀態，同樣連接真實的 Postgres。
3. **dbt 模型 seam**：
   - 以 dbt unit tests 驗證個別商業規則，包括 sales_amount、拒絕的判斷順序、取消對應、RFM 分群對應、ABC 分級、MoM 與不完整期間
   - 以 dbt data tests 驗證約束：not null、unique、relationships、accepted values、數值範圍

### Prior art

- 作者的 PTCG_Pocket_DataBrowser 專案：162 個 pytest 測試，GitHub Actions 在 Python 3.11 和 3.12 上執行。
- JustMarket 專案：以 Golden Set 驗證資料品質的做法，延伸為本專案的 fixture 批次檔。

## Out of Scope

- Apache Spark、Kafka、串流或即時處理、Kubernetes
- AWS 與 Azure；GCP 只做 BigQuery 部署，而且放在第二階段
- 機器學習模型、預測、LLM、生成式 AI
- SCD Type 2（客戶與商品維度採用 Type 1）
- Power BI Service 發佈與權限管理（除非作者有可用的機構帳號）
- 外部通知整合（Slack、Email）
- 資料集以外的資料來源，以及任何個資處理
- 履歷與 GitHub 個人頁的改寫：另行處理，不屬於本 repo

## Further Notes

- **排程**（每週約 15 小時）：
  - W1：Loader、來源模擬器、pytest
  - W2：dbt 建模與測試
  - W3：分析 marts、Power BI、Key Findings
  - W4：Airflow、CI、README、ADR，以及兩個版本的履歷專案描述 → 開始投遞
  - 第二階段：BigQuery
  - 若進度落後，Airflow 第一個延後；CI 與 README 不可刪減。
  - 若學習速度比預期慢，整體排程可從 4 週延長為 5 週，但不可為了趕進度跳過理解。
- **每週學習項目**（用到某個工具前，先學它的核心概念）：
  - W1：完成 dbt 官方免費課程 dbt Fundamentals（dbt Learn）
  - W2：邊做邊讀官方文件的 incremental models、unit tests、seeds
  - W3：完成 Airflow 官方 tutorial，或 Astronomer Academy 的免費入門課
  - W4：不安排新的學習，專心完成交付物
- **合作方式**：
  - Ticket 01–02 的核心邏輯由作者自己撰寫；自 Ticket 03 起改為 Claude 先完成實作，再逐步說明每一步的重點，作者負責理解、提問與通過面試自我檢核。核心邏輯包括 Loader 的 Idempotent 規則、dbt 的拒絕判斷順序、incremental 設定、取消對應、RFM、ABC 與 Cohort。
  - 樣板類工作可由 Claude 產生，例如 docker-compose、CI 設定、專案骨架，但作者必須能逐段說明其用途。
- **每週面試自我檢核**：每週結束時，Claude 依當週實作內容出 5–8 題面試題，作者不看筆記能回答，該週才算完成。
  - 履歷上只列出作者已能回答相關追問的技術。
- **完成標準**：
  - 單一指令可從空資料庫重建全部資料
  - 兩個 Idempotent 驗收情境通過
  - CI 綠燈
  - Dashboard 三頁完成
  - README 中所有數字都來自 Run Summary 匯出
  - 5 個商業問題各有 Key Finding 與建議行動
  - ADR 0004 已依實際資料改為 Accepted 或完成修正
  - 每週的面試自我檢核都已通過
- **資料授權**：UCI Online Retail II 採用 CC BY 4.0，README 必須註明出處。原始資料與每日批次檔不進 git。
- **已驗證（2026-11-04）**：來源欄位名稱、資料筆數、日期範圍、非商品代碼候選，見 [source-profile.md](source-profile.md)。來源 schema 與預期一致。已決定：StockCode 在 staging 轉大寫（Ticket 05，見 dbt 專案的 staging）；工作表重疊一律取 `Year 2010-2011`（source-profile）；非商品 seed 收錄 source-profile 所列全部候選代碼，禮券也算非商品（ADR 0007）。
- **相關整理**：MOI Area Insight Pipeline 專案暫停並設為 private，其品質閘門與 ADR 的做法已沿用到本專案。
