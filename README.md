# Retail Analytics Data Platform

[![CI](https://github.com/aresisgood/Retail_Analytics_Data_Platform/actions/workflows/ci.yml/badge.svg)](https://github.com/aresisgood/Retail_Analytics_Data_Platform/actions/workflows/ci.yml)

這是一個以真實英國電商交易資料建置的端到端**零售資料工程（Data Engineering）與資料分析（Data Analysis）平台**。平台模擬上游系統每天送出交易批次檔，自動完成格式驗證、異常資料隔離、資料倉儲維度建模、資料品質監控與每日排程編排，並以**營業主管**的實務視角回答五個核心商業問題（VIP 集中度與流失風險、新客回購與季節留存、ABC 商品組合、取消與退貨流失、旺季與尖峰時段排班），最終交付三頁互動式 Power BI Dashboard。

> **唯一數字來源原則**：本 README **不手寫任何資料統計數字**。實際的資料期間、批次檔數、Input Rows、各原因碼列數、取消對應比例與 Headline KPIs 一律由程式從真實倉儲自動匯出至 **[docs/run-summary.md](docs/run-summary.md)**；五大商業問題的量化結果與建議行動則自動產出至 **[docs/key-findings.md](docs/key-findings.md)**。本文件內出現的執行秒數、記憶體與磁碟容量皆為執行環境實測，非資料統計。

- **實際執行統計與 Headline KPIs**：[docs/run-summary.md](docs/run-summary.md)
- **五大商業問題與 Key Findings**：[docs/key-findings.md](docs/key-findings.md)
- **Power BI 製作指南與 SQL 驗收**：[dashboard/README.md](dashboard/README.md) · [dashboard/verify.sql](dashboard/verify.sql)
- **專案規格、領域詞彙與架構決策**：[docs/spec.md](docs/spec.md) · [CONTEXT.md](CONTEXT.md) · [docs/adr/](docs/adr/)

---

## 系統架構與技術棧（Architecture & Tech Stack）

平台採用 **ELT 架構**（[ADR 0001](docs/adr/0001-elt-with-dbt.md)）：Python 只負責驗證表頭與原樣載入，所有清理、路由、Star Schema 建模與商業邏輯集中於 dbt SQL；編排層（Airflow）與核心 Pipeline 解耦，不啟動 Airflow 也能以單一 Docker 指令從空資料庫重現全部結果。

```mermaid
flowchart LR
    subgraph Source["來源模擬（一次性工具）"]
        UCI["UCI Online Retail II (.xlsx)"] --> SIM["來源模擬器 Source Simulator"]
        SIM --> LAND["Landing 區 (每日批次檔 CSV)"]
    end

    subgraph Orchestration["編排層（選用，與核心解耦）"]
        AF["Airflow 3.4 每日 DAG (retail_daily: retry + catchup)"]
    end

    subgraph Warehouse["PostgreSQL 16 資料倉儲 (Docker)"]
        LD["Python Loader (Schema 驗證 / SHA-256 / COPY)"]
        RAW["raw.retail_transactions"]
        LLOG["audit.etl_load_log"]
        STG["staging (view)"]
        INT["intermediate (table: 路由 + 取消對應)"]
        MART["marts (Star Schema + 品質表 + 10 張分析 Marts)"]
        RSUM["audit.pipeline_run_summary"]
    end

    subgraph Delivery["分析與交付層"]
        PBI["Power BI Dashboard (三頁，直讀 Marts、零 DAX)"]
        DOCS["dbt docs (Lineage 與欄位文件)"]
        RPT["自動報表 (run-summary.md / key-findings.md)"]
    end

    BQ["Phase 2: BigQuery Target (ADR 0002)"]

    LAND --> LD
    AF -.->|"逐日呼叫 retail_platform.daily"| LD
    LD --> RAW
    LD --> LLOG
    RAW --> STG --> INT --> MART
    MART --> RSUM
    MART --> PBI
    MART --> RPT
    MART --> DOCS
    MART -.->|"同一套 dbt 模型上雲"| BQ
```

### Tech Stack

| 層級 | 技術與工具 | 用途與設計重點 |
|---|---|---|
| 語言與套件管理 | Python 3.12、`uv` | 以 `uv.lock` 鎖定本機、Docker、CI 與 Airflow 外部環境的相同依賴版本 |
| Extract & Load | `psycopg`（`COPY`）、SHA-256 | 表頭 Schema 驗證、交易級原子重載、append-only 載入紀錄（Load Log） |
| 資料倉儲（MVP → Phase 2） | PostgreSQL 16（Docker）→ BigQuery | MVP 零雲端門檻一鍵重現；第二階段以同一套 dbt 模型部署 BigQuery（[ADR 0002](docs/adr/0002-postgres-first-bigquery-later.md)） |
| 轉換、建模與品質驗證 | dbt Core（`dbt-postgres`；選用 `dbt-bigquery`） | Staging、Intermediate、Incremental Fact、Seeds、Macros、Data Tests、Unit Tests、dbt docs；跨資料庫 macro 支援 BigQuery target |
| 排程與編排（選用） | Apache Airflow 3.4（`LocalExecutor`） | 獨立 `airflow-metadata` DB、`@task.external_python` 依賴隔離、自動 retry 與 catchup（[ADR 0005](docs/adr/0005-airflow-orchestration.md)） |
| 商業智慧（BI） | Power BI Desktop（PBIP/PBIR + `.pbix`） | 三頁主管儀表板，直讀 marts、零 DAX 商業邏輯；PBIP 版控搭配 `.pbix` 離線交付 |
| 容器化與 CI | Docker Compose、GitHub Actions、`ruff`、`pytest` | 分層 Compose profile（`pipeline`、`airflow`）；每次 push/PR 跑 lint、pytest 與合成 fixture 完整 `dbt build` |

---

## Dataset 與授權

- **來源資料集（Source Dataset）**：UCI Machine Learning Repository — *Online Retail II*（英國線上禮品零售商真實交易明細）
- **出處引用**：Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. <https://doi.org/10.24432/C5CG6D>
- **資料集授權條款**：**CC BY 4.0**（Creative Commons Attribution 4.0 International）
- **本專案程式碼授權**：**MIT License**（詳見 [LICENSE](LICENSE)）
- **資料管理與組裝原則**：
  - 原始 `.xlsx` 與切出的每日批次檔皆列於 `.gitignore`，不提交進 Git；透過 `uv run python -m retail_platform.download_dataset`（或單一 Docker 指令）自動下載、解壓並印出 SHA-256。
  - 來源活頁簿包含兩個工作表（`Year 2009-2010` 與 `Year 2010-2011`），兩表重疊的日期由來源模擬器統一採後面工作表組裝；單一工作表內的重複列則原封不動保留交由 Pipeline 處理（來源實測紀錄見 [docs/source-profile.md](docs/source-profile.md)）。
  - 實際資料期間、批次檔數與列數見 [docs/run-summary.md](docs/run-summary.md)。

---

## 資料模型（Star Schema & Marts）

倉儲核心採用 **Star Schema**，將正常交易與取消明細分置兩張獨立事實表，共用日期、客戶、商品三個維度；維度代理鍵以跨資料庫 `dbt.hash` 由自然鍵產生（`dbt/macros/dimension_keys.sql`），確保 incremental 重跑與重建時鍵值穩定不跳號。

```mermaid
erDiagram
    dim_date ||--o{ fact_sales : "date_key"
    dim_customer ||--o{ fact_sales : "customer_key"
    dim_product ||--o{ fact_sales : "product_key"
    dim_date ||--o{ fact_cancellations : "date_key (取消發生日)"
    dim_customer ||--o{ fact_cancellations : "customer_key"
    dim_product ||--o{ fact_cancellations : "product_key"
    fact_sales |o--o{ fact_cancellations : "matched_sales_key (best-effort)"

    dim_date {
        int date_key PK
        date full_date
        int year
        int quarter
        int month
        text month_name
        date month_start
        int iso_week
        int day
        int day_of_week
        boolean is_weekend
        boolean is_complete_month
    }

    dim_customer {
        text customer_key PK
        text customer_id
        text country
        date first_purchase_date
        date last_purchase_date
    }

    dim_product {
        text product_key PK
        text stock_code
        text product_name
    }

    fact_sales {
        text raw_row_id PK
        text invoice_no
        text customer_key FK
        text product_key FK
        int date_key FK
        int transaction_hour
        text country
        int quantity
        numeric unit_price
        numeric sales_amount
        boolean is_guest
        timestamptz loaded_at
    }

    fact_cancellations {
        text raw_row_id PK
        text invoice_no
        text customer_key FK
        text product_key FK
        int date_key FK
        text country
        int cancelled_quantity
        numeric unit_price
        numeric cancelled_amount
        boolean is_guest
        text match_status
        text matched_sales_key FK
        int days_to_cancel
        timestamptz loaded_at
    }
```

### 核心 Star Schema 粒度與設計說明

| 資料表 | 物化方式 | 粒度（Grain） | 關鍵設計說明 |
|---|---|---|---|
| `marts.fact_sales` | `incremental` (`delete+insert`) | 一列交易明細（Sales Line） | `raw_row_id` 為 unique key；含退化維度 `invoice_no` 與交易 `country`（空白轉 `'Unknown'`）；訪客交易保留並指向 `dim_customer` 的 Unknown 成員（[ADR 0006](docs/adr/0006-guest-transactions-kept.md)） |
| `marts.fact_cancellations` | `incremental` (`delete+insert`) | 一列取消明細（Cancellation Line） | 依「取消發生日」歸屬期間，不改寫歷史 KPI（[ADR 0004](docs/adr/0004-cancellations-as-separate-fact.md)）；`cancelled_quantity` 與 `cancelled_amount` 以正數儲存；附 `match_status`、`matched_sales_key`、`days_to_cancel` |
| `marts.dim_date` | `table` | 一天一列（Date Spine） | 涵蓋資料首日至末日（無交易日亦有列）；`day_of_week` 採 ISO（1 = 週一 … 7 = 週日）；`is_complete_month` 標示整月是否落於資料期間內 |
| `marts.dim_customer` | `table`（Type 1） | 一位已識別客戶一列 ＋ Unknown 成員 | `country` 取最新明細；`first_purchase_date`／`last_purchase_date` 僅看銷售明細；Unknown 成員 `customer_key = '-1'`、`customer_id = NULL`，避免被 `COUNT(DISTINCT customer_id)` 計入 |
| `marts.dim_product` | `table`（Type 1） | 一個大寫 `stock_code` 一列 | `product_name` 取最常出現的非空白描述（平手取最新）；涵蓋銷售與取消明細出現之實體商品 |

### 品質稽核與分析 Marts 總覽

| 分類 | 資料表（Schema） | 粒度與用途 |
|---|---|---|
| 品質與稽核 | `marts.rejected_transactions` | 一筆拒絕列（Rejected Row）一列，含 `reason_code`、`reason_message`、`source_file` 與載入時間 `created_at` |
| 品質與稽核 | `marts.data_quality_flags` | 一筆資料品質標記（Data Quality Flag）一列，記錄保留但缺 `Customer ID` 的訪客交易 |
| 品質與稽核 | `marts.run_summary_metrics` | 單列匯總目前倉儲品質指標，供 Pipeline 寫入 append-only 稽核表 `audit.pipeline_run_summary` |
| 載入與執行紀錄 | `audit.etl_load_log`、`audit.pipeline_run_summary` | Python 維護的 append-only 稽核表，分別追蹤每個每日批次檔載入狀態與每次 Pipeline Run 嘗試（含失敗 retry） |
| 營運 KPI 與區域 | `marts.mart_kpi_overall`、`marts.mart_kpi_monthly`、`marts.mart_country` | 全期間單列 Headline KPIs、月度 KPI 與 MoM（附 `month_status`）、國家別營收／AOV／取消率（共用 `macros/kpi.sql`） |
| 客戶分析（僅已識別客戶） | `marts.mart_customer_rfm`、`marts.mart_cohort_retention`、`marts.mart_repeat_purchase` | RFM 分數／分群／營收十分位（`net_revenue_decile`）、首購月 × 第 k 個月留存矩陣、各首購月份回購率 |
| 商品、取消與時段 | `marts.mart_product_abc`、`marts.mart_cancellation_analysis`、`marts.mart_time_patterns`、`marts.mart_weekday_hour` | 商品 ABC 分級與淨額／取消率、依原訂單日重述之取消分析（含 warmup 標記）、四種時間切法營業日均營收、星期 × 小時（7 × 24 = 168 格）熱力圖 |

---

## ELT 流程與增量／冪等設計

### 分層資料流與 dbt Lineage

```mermaid
flowchart LR
    RAW["raw.retail_transactions"] --> STG["staging: stg_retail_transactions (view)"]
    SEED1["seed: non_merchandise_stock_codes"] --> INT1
    STG --> INT1["intermediate: int_transactions_routed (table)"]
    INT1 --> INT2["intermediate: int_cancellations_matched (table)"]

    INT1 --> FS["marts: fact_sales (incremental)"]
    INT2 --> FC["marts: fact_cancellations (incremental)"]
    INT1 --> DIMS["marts: dim_date / dim_customer / dim_product"]
    INT1 --> DQ["marts: rejected_transactions / data_quality_flags"]

    SEED2["seed: rfm_segment_rules"] --> CUST
    FS --> KPI["mart_kpi_overall / mart_kpi_monthly / mart_country"]
    FC --> KPI
    DIMS --> KPI
    FS --> CUST["mart_customer_rfm / mart_cohort_retention / mart_repeat_purchase"]
    FC --> CUST
    DIMS --> CUST
    FS --> PROD["mart_product_abc / mart_cancellation_analysis / mart_time_patterns / mart_weekday_hour"]
    FC --> PROD
    DIMS --> PROD
    RAW --> RSM["marts: run_summary_metrics"]
    FS --> RSM
    FC --> RSM
    DQ --> RSM
```

### 各階段運作機制

1. **來源模擬器（Source Simulator，一次性工具）**：將 `.xlsx` 依 `InvoiceDate` 切成確定性每日批次檔 `retail_YYYY-MM-DD.csv` 放至 Landing 區（`data/landing/`），不做任何資料清理；寫檔時先寫入 `.csv.tmp` 再原子改名，避免 Loader 讀到半檔。
2. **Python Loader（Extract & Load，[ADR 0001](docs/adr/0001-elt-with-dbt.md)）**：
   - 僅處理符合 `retail_YYYY-MM-DD.csv` 的檔案，計算檔案原始位元組 SHA-256 並比對 `audit.etl_load_log` 最新一筆 `LOADED` 紀錄：
     - **新檔** → 驗證表頭後以 PostgreSQL `COPY` 寫入 `raw.retail_transactions`。
     - **未變更檔（checksum 相同）** → 跳過（`SKIPPED`），不重寫 raw、不新增 Load Log。
     - **已變更檔（checksum 不同）** → 在單一資料庫交易內先刪除該檔舊原始列再重新載入（[ADR 0003](docs/adr/0003-daily-batch-incremental-load.md)）。
   - 所有來源欄位原封不動以 `TEXT` 存入，附加穩定主鍵 `_raw_row_id`（`檔名:列序`，人眼可追溯且跨庫一致）、`_source_file`、`_row_number`、`_loaded_at`。
   - 表頭不符整檔拒收記為 `FAILED (SCHEMA_MISMATCH)`；中途解碼或 `COPY` 失敗整檔回滾記為 `FAILED (LOAD_ERROR)`，且不影響後續檔案。
3. **dbt 轉換與 Incremental Fact（[ADR 0003](docs/adr/0003-daily-batch-incremental-load.md)、[ADR 0004](docs/adr/0004-cancellations-as-separate-fact.md)）**：
   - **Staging**（`view`）：一對一重新命名為 `snake_case`、去除空白、安全轉型（無法轉型給 `NULL` 並保留 `*_raw` 原值）、`Customer ID` 去除 `.0`、`StockCode` 統一轉大寫。
   - **Intermediate**（`table`，重建後執行 `ANALYZE`）：
     - `int_transactions_routed`：依優先順序判定每列為 `SALE`、`CANCELLATION` 或 `REJECTED`，並標示訪客交易。
     - `int_cancellations_matched`：執行 best-effort 取消對應（同客戶、同商品、銷售時間不晚於取消時間、銷售數量 ≥ 取消數量絕對值，取最近一筆；同時間取載入較晚者），計算 `days_to_cancel`（日曆天，同日為 0）。
   - **Incremental Fact 設計與取捨**：
     - `fact_sales` 與 `fact_cancellations` 採用 `delete+insert` 策略、`unique_key = raw_row_id`、`on_schema_change = 'fail'`，以 fact 自身的 `max(loaded_at)` 作為水位線。
     - 同步處理跨檔連鎖變動：透過 `pre_hook`（`macros/delete_fact_rows_without_source.sql`）移除不再歸屬該 fact 的孤兒列，並補寫「fact 內尚未存在」或「取消對應結果已改變」的列，確保 **incremental 與 `--full-refresh` 結果逐列一致**（由 `tests/test_idempotency.py` 驗證）。
     - **已知取捨**：`intermediate` 每次整張重建，以換取跨檔去重與取消對應的規則簡潔與強一致性；資料量放大十倍時再演進為 incremental intermediate（詳見 [ADR 0003](docs/adr/0003-daily-batch-incremental-load.md)）。
4. **Airflow 每日排程編排（選用，[ADR 0005](docs/adr/0005-airflow-orchestration.md)）**：
   - `airflow/dags/retail_daily.py` 依序執行 `detect_batch_file` → `load` → `dbt_build` → `record_run_summary`，採用 `CronDataIntervalTimetable`、`catchup=True`、`max_active_runs=1`，每個 task 失敗自動重試 2 次（間隔 1 分鐘）；無交易日（例如週六）以結束碼 `99` 標為 `skipped`。
   - DAG 不含商業邏輯，僅呼叫 `retail_platform.daily` 進入點，並以 `@task.external_python` 隔離 Airflow 與 dbt 依賴環境。

---

## Data Quality 規則與 Run Summary

異常資料不默默丟棄，而是依明確優先順序隔離至可追溯的品質表，確保每一列原始資料都有唯一去向。

### 拒絕原因碼（Reason Codes）與判定順序

| 層級 | 優先序 | 原因碼（Reason Code） | 判定條件與處理方式 | 記錄位置 |
|---|---:|---|---|---|
| Loader（整檔） | — | `SCHEMA_MISMATCH` | 批次檔為空，或表頭欄位名稱、順序、數量與預期來源 Schema 不符 → 整檔不載入 | `audit.etl_load_log` |
| Loader（整檔） | — | `LOAD_ERROR` | 檔案無法解碼或 `COPY` 寫入錯誤 → 整檔交易回滾，繼續處理下一檔 | `audit.etl_load_log` |
| dbt（逐列） | 1 | `MISSING_INVOICE` | 缺少發票號碼 | `marts.rejected_transactions` |
| dbt（逐列） | 2 | `MISSING_STOCK_CODE` | 缺少商品代碼 | `marts.rejected_transactions` |
| dbt（逐列） | 3 | `INVALID_DATE` | `InvoiceDate` 無法解析為合法日期時間 | `marts.rejected_transactions` |
| dbt（逐列） | 4 | `DUPLICATE_RECORD` | 所有來源欄位完全相同（忽略前後空白；數字與日期比對原始文字），保留第一次出現者（依檔名、列序），其餘拒絕 | `marts.rejected_transactions` |
| dbt（逐列） | 5 | `NON_MERCHANDISE` | 大寫 `stock_code` 命中 `dbt/seeds/non_merchandise_stock_codes.csv`（運費、手續費、折扣、壞帳調整、測試品、禮券；禮券理由見 [ADR 0007](docs/adr/0007-gift-vouchers-not-revenue.md)） | `marts.rejected_transactions` |
| dbt（逐列） | 6 | `INVALID_QUANTITY` | 取消發票（`C` 開頭）數量非負或無法解析；非取消發票數量 ≤ 0 或無法解析 | `marts.rejected_transactions` |
| dbt（逐列） | 7 | `INVALID_PRICE` | 單價 ≤ 0 或無法解析（銷售與取消明細皆適用） | `marts.rejected_transactions` |

### 資料品質標記（Data Quality Flag）

| 標記代碼 | 條件 | 處理方式 | 記錄位置 |
|---|---|---|---|
| `MISSING_CUSTOMER` | 通過所有驗證但缺少 `Customer ID` 之訪客交易（銷售與取消皆是） | 保留計入營收與商品分析，排除於所有客戶層級分析（[ADR 0006](docs/adr/0006-guest-transactions-kept.md)） | `marts.data_quality_flags` |

### 守恆檢核與 Run Summary

- **列數守恆**：`Input Rows = Accepted Sales Lines + Cancellation Lines + Rejected Rows`，由 dbt singular tests（`assert_every_raw_row_has_one_destination`、`assert_run_summary_rows_add_up`）於每次 `dbt build` 強制把關；失敗時該次 Pipeline Run 記為 `FAILED`。
- **完整統計與揭露**：每一次 Pipeline Run 嘗試（成功或失敗、含 Airflow retry）皆在 `audit.pipeline_run_summary` 留下一列。最新真實資料的完整去向分布、各原因碼列數、Cancellation MATCHED 比例、訪客交易營收占比與 Headline KPIs，請見 **[docs/run-summary.md](docs/run-summary.md)**。

---

## KPI 定義與分析方法

核心營收與轉換算式集中於 `dbt/macros/kpi.sql`，由 `mart_kpi_overall`、`mart_kpi_monthly` 與 `mart_country` 共用，避免跨報表口徑漂移。

### 核心 KPI 口徑

| KPI | 定義 | 母體與排除條件 |
|---|---|---|
| **Gross Revenue（銷售總額）** | `SUM(fact_sales.sales_amount)` | 含訪客交易；依銷售發生日歸屬期間 |
| **Cancelled Revenue（取消金額）** | `SUM(fact_cancellations.cancelled_amount)`（正數） | 含訪客交易；依取消發生日歸屬期間（[ADR 0004](docs/adr/0004-cancellations-as-separate-fact.md)） |
| **Net Revenue（淨營收）** | `Gross Revenue − Cancelled Revenue` | 含訪客交易；各自依事件發生日歸屬，晚到取消不改寫歷史月份 |
| **Orders（訂單數）** | `COUNT(DISTINCT fact_sales.invoice_no)` | 含訪客交易 |
| **AOV（客單價）** | `Gross Revenue ÷ Orders`（四捨五入至小數 2 位） | 含訪客交易 |
| **Units Sold** | `SUM(fact_sales.quantity)` | 含訪客交易 |
| **Unique Customers（`identified_customers`）** | `COUNT(DISTINCT customer_id)` | **僅已識別客戶**（不含訪客與僅有取消紀錄者，[ADR 0006](docs/adr/0006-guest-transactions-kept.md)）；全期間須跨全明細重新去重，不可將各月相加 |
| **MoM Growth（MoM 成長）** | `(本月 Net − 上月 Net) ÷ 上月 Net`（小數 4 位） | **本月或上月為不完整期間，或上月 Net = 0 時回傳 `NULL`** |
| **Cancellation Rate（取消率）** | `Cancelled Revenue ÷ Gross Revenue`（小數 4 位） | 含訪客交易（`mart_product_abc`、`mart_country`） |
| **Repeat Purchase Rate（回購率）** | `訂單數 ≥ 2 的已識別客戶 ÷ 已識別客戶數` | **僅已識別客戶**（依首購月分組；全體回購率須採分子加總 ÷ 分母加總） |

### 進階分析規則與不完整期間處理

- **RFM 分群（`mart_customer_rfm`）**：母體為有購買紀錄之已識別客戶；以 dbt 變數 `rfm_reference_date`（預設資料末日隔天）排除參考日之後事件。R／F／M 採 `percent_rank()` 對應 1–5 分（同值同分、結果穩定；`Net Revenue ≤ 0` 者 M 固定為 1 且不參與排名），再依 `dbt/seeds/rfm_segment_rules.csv`（由 singular test 驗證涵蓋全部 125 種分數組合）對應至 `VIP`、`Loyal`、`Potential`、`At Risk`、`Lost`。
- **Cohort 留存（`mart_cohort_retention`）**：依首購月份分組計算首購後第 `0..N` 個月留存率，無回購月份補 `0%`；分析比較時排除資料起始月（混有資料起始日前之既有老客）與不完整活動月。
- **ABC / Pareto 分級（`mart_product_abc`）**：依商品 Gross Revenue 由高至低計算累積占比（含自己、門檻含等號），門檻由 dbt 變數控制（預設 `≤ 80%` 為 A、`≤ 95%` 為 B、其餘為 C）；同時提供 `net_revenue` 與 `net_units_sold` 供商品排行排除整單作廢大單干擾。
- **不完整期間與 Warmup 處理**：`dim_date.is_complete_month` 自動判定整月是否完整涵蓋，月度趨勢並提供 `month_status`（`Complete month`／`Incomplete month`）於 Dashboard 另色標示；`mart_cancellation_analysis` 則將資料前 3 個月（dbt 變數 `cancellation_warmup_months`）標示為 `is_in_warmup_period`，避免原訂單早於資料起始日導致的 `UNMATCHED` 干擾解讀。

---

## 商業問題與 Key Findings

以營業主管視角提出五個商業問題，每題皆從 marts 查詢實際數據並轉化為結論與建議行動。**所有量化數據均由 `uv run python -m retail_platform.findings` 自動填入 [docs/key-findings.md](docs/key-findings.md)**（模板 `docs/key-findings.template.md` 內建防手寫檢核，出現任何手寫統計數字即報錯）。下表摘要各題結論與行動，完整實測數字請點閱對應章節：

| # | 商業問題（Business Question） | 核心結論（完整數據見 Key Findings） | 建議行動 |
|---|---|---|---|
| 1 | **營收集中度與流失風險**<br>前兩成已識別客戶貢獻多少營收？高價值常客有多少落入 At Risk？ | 營收高度集中於少數批發型客戶，流失一位大客戶的衝擊遠大於一群小客戶；且已有一批高價值（M ≥ 4）常客長期未回購。[查看量化數據](docs/key-findings.md#1-營收集中度與流失風險) | 由業務對高價值 At Risk 客戶逐一聯繫挽回（避免群發 EDM），並將 VIP 回購間隔納入每週預警監控，提早於掉入 At Risk 前介入。 |
| 2 | **回購與留存**<br>各月份新客後續留存表現如何？哪些 cohort 表現最好或最差？ | 多數新客最終會回購，但節奏明顯隨檔期起伏：旺季首購客多屬「一年買一季」的季節型客戶而非真正流失（跨年回升假說待更多年份驗證，但與第 5 題一致）。[查看量化數據](docs/key-findings.md#2-回購與留存) | 留存 KPI 改採「與去年同月份 cohort 比較」；針對旺季首購客於隔年旺季前一個月（8 月）主動推播新品目錄與預購，避免淡季無效促銷。 |
| 3 | **商品組合（ABC / Pareto）**<br>A 級主力商品與 C 級長尾的 SKU 占比與營收貢獻為何？ | 少數主力商品撐起絕大部分營收，逾半品項為極低動銷長尾，占用庫存與目錄版面；僅依 Gross 分級亦可能將「大單旋即取消」的商品錯列 A 級。[查看量化數據](docs/key-findings.md#3-商品組合) | A 級商品設定安全庫存並於旺季前優先備貨；C 級極低訂單品項每季檢討清倉／下架，但下架前須先做購物籃分析排除 A 級搭配品；ABC 分級搭配 Net Revenue 複核。 |
| 4 | **取消與退貨**<br>取消集中在哪些商品與市場？取消率與下單至取消天數分布為何？ | 取消金額高度集中在少數大單於下單當日整張作廢（下單流程問題）；一般退貨則筆數多、金額小，多發生於到貨後一個月內。[查看量化數據](docs/key-findings.md#4-取消與退貨) | 大額訂單出貨前增設客戶二次確認以攔截當日作廢；針對高取消率主力商品檢視描述、包裝與品管；建立 30 天退貨檢討週期。 |
| 5 | **檔期與時段**<br>旺季何時啟動？營收集中在哪些星期與營業時段？ | 呈現以批發客戶為主、平日白天上班時段下單的營運型態，全年營收壓在秋季至聖誕節前旺季；週六近乎不營業而非業績差。[查看量化數據](docs/key-findings.md#5-檔期與時段) | 旺季備貨與人力於 8 月底前到位；客服與倉儲排班集中於平日核心日間時段（10:00–16:00），促銷與 EDM 安排於平日上午高峰前發送；週日人力可相對精簡。 |

---

## Power BI Dashboard

三頁主管儀表板嚴格遵守**「只讀 `marts` 分析表、不寫任何 DAX measure／計算欄／Power Query 轉換」**原則，確保所有圖表與 `docs/key-findings.md` 讀取同一組 SQL 欄位，並以 [dashboard/verify.sql](dashboard/verify.sql) 逐圖核對數字。

### 交付物與檔案索引

| 交付物 | 路徑 | 說明 |
|---|---|---|
| PBIP / PBIR 原始碼（Git Source of Truth） | [dashboard/retail_analytics.pbip](dashboard/retail_analytics.pbip) | 搭配 `retail_analytics.Report/` 與 `retail_analytics.SemanticModel/`，以 TMDL 與 PBIR JSON 版控、diff 與驗證 |
| 離線預覽檔（`.pbix`） | [dashboard/retail_analytics.pbix](dashboard/retail_analytics.pbix) | 內含公開資料集 marts 匯入結果（無資料庫密碼），未啟動倉儲的 Reviewer 可直接以 Power BI Desktop 離線操作 |
| 靜態匯出報告（`.pdf`） | [dashboard/retail_analytics.pdf](dashboard/retail_analytics.pdf) | 三頁完整版面靜態匯出檔（篩選窗格收合） |
| 製作指南與欄位對照 | [dashboard/README.md](dashboard/README.md) | 從零匯入 10 張 marts、格式與排序設定、每張圖欄位與篩選條件的完整步驟 |
| SQL 數字驗收腳本 | [dashboard/verify.sql](dashboard/verify.sql) | 每張圖對應一段 SQL，對照驗證 Dashboard 與倉儲數字一致 |
| 操作展示 GIF | [dashboard/screenshots/demo.gif](dashboard/screenshots/demo.gif) | 示範三頁導覽切換、第 1 頁國家長條工具提示（含營收占比與 AOV）、第 2 頁 RFM 分群篩選（`At Risk`）與第 3 頁 ABC 分級切換 |

### 互動操作展示（Demo）

![Dashboard Interactive Demo](dashboard/screenshots/demo.gif)

### 1. Executive Overview（營運總覽）

回答「營運狀況如何？」：Headline KPIs（Net Revenue、Orders、已識別客戶數、AOV、訪客交易營收占比、最新完整月份 MoM）、月 Net Revenue 趨勢（不完整月份異色標示）、前十大市場營收（含營收占比與 AOV 工具提示）與 Top 10 淨營收商品。

![Executive Overview](dashboard/screenshots/01-executive-overview.png)

### 2. Customer Analysis（客戶分析）

回答「誰是重要客戶？誰快流失？新客會不會回來？」：RFM 分群營收與人數雙軸圖、Net Revenue 十分位營收集中度、Cohort 留存熱力圖（排除起始月與第 0 個月）、各首購月份回購率趨勢、前十大市場已識別客戶分布與 RFM 分群篩選器。

![Customer Analysis](dashboard/screenshots/02-customer-analysis.png)

### 3. Product & Sales Analysis（商品與銷售分析）

回答「該主推哪些商品？什麼時候最忙？取消集中在哪？」：ABC / Pareto 商品數與營收占比對照、淨銷售數量 Top 10、星期 × 小時訂單熱力圖、月份營業日均營收季節性、前六大市場取消率、排除兩張整單作廢大單後的取消金額 Top 10、取消距下單天數分布與 ABC 篩選器。

![Product & Sales Analysis](dashboard/screenshots/03-product-sales.png)

---

## How to Run

主機只需要 Docker，不需要安裝 Python、uv 或 dbt：Pipeline 的執行環境（Python 3.12 + Loader + dbt）依 `uv.lock` 打包在映像裡（[Dockerfile](Dockerfile)），資料倉儲是另一個 Postgres 16 容器。

### 環境需求

| 項目 | 需求 |
|---|---|
| Docker | Docker Desktop 或 Docker Engine，含 Compose v2.13 以上（`docker compose`，需要 `run --build`） |
| 記憶體 | 分配給 Docker 至少 4 GB（實測峰值：Pipeline 容器約 0.6 GB、Postgres 約 0.85 GB）；啟動 Airflow 時改為至少 6 GB（見下方） |
| 磁碟 | 至少 3 GB 可用空間（Pipeline 映像約 1.0 GB、`postgres:16` 約 0.65 GB、`data/` 約 0.18 GB、資料庫約 0.75 GB） |
| 網路 | 第一次執行要從 UCI 下載資料集（zip 約 45 MB）；之後沿用 `data/` 裡的檔案 |
| Port | 5433（Postgres）、8080（dbt docs）、8081（Airflow，選用）；被占用時在 `.env` 改 `POSTGRES_PORT`、`DBT_DOCS_PORT`、`AIRFLOW_PORT` |

### 單一指令：從空資料庫重現所有數字

```bash
docker compose run --rm --build pipeline
```

這個指令會：

1. 建立 Pipeline 映像（第一次含下載基底映像約 5 分鐘，之後沿用快取）並啟動 Postgres，等它健康檢查通過
2. 下載 UCI Online Retail II 到 `data/source/`（已經有就跳過）
3. 用來源模擬器切成每日批次檔（一天一檔，檔案數見 [docs/run-summary.md](docs/run-summary.md)），放到 `data/landing/`
4. Pipeline Run：Loader 載入 raw → `dbt build`（seeds、models、data tests、unit tests）→ 寫入 Run Summary
5. 在終端機印出 Run Summary 與 Headline KPIs（與 [docs/run-summary.md](docs/run-summary.md) 同一份格式）

實測執行時間（2026-12-09，Windows 11 + Docker Desktop，分配 12 CPU、16 GB）：

| 情境 | 時間 |
|---|---|
| 第一次（空資料庫、含下載資料集，不含建映像） | 約 2 分鐘（124 秒） |
| `docker compose down -v` 後從空資料庫重跑（資料集已在 `data/`） | 約 2 分鐘（117 秒） |
| 對同一個資料庫再跑一次（每個檔案都 SKIPPED） | 約 1 分鐘（72 秒） |

資料集與每日批次檔留在主機的 `data/`（掛進容器，不進 git、也不進映像）。容器以 root 執行（本機批次工作、沒有對外服務）：在 Linux 主機上，`data/` 裡新產生的檔案屬於 root，刪除時需要 `sudo`；Windows／macOS 的 Docker Desktop 不受影響（正式環境應改用非 root 使用者）。

同一個資料庫重跑是安全的（Idempotent）：沒變的檔案會被 Loader 跳過，數字不變。想再驗證一次「從空資料庫重建」：

```bash
docker compose down -v                    # 刪掉 Postgres 容器與資料庫 volume（data/ 保留）
docker compose run --rm --build pipeline  # 印出的 Run Summary 數字應與上一次完全相同
```

### dbt docs（模型、欄位說明、Lineage）

```bash
docker compose up --build docs   # 先跑過上面的 pipeline，再開 http://localhost:8080
```

左側選模型、右下角 **View Lineage Graph** 可瀏覽 `raw → staging → intermediate → marts` 的完整 lineage 與欄位說明。按 `Ctrl+C` 結束。

### Airflow 每日 DAG（選用）

上面的單一指令不需要 Airflow。Airflow 用來展示「每天送一次檔」的排程：DAG `retail_daily` 每天依序 **偵測當日批次檔 → Loader（只載入那一天）→ `dbt build` → 寫入 Run Summary**，每個 task 失敗會自動重試 2 次，並用 catchup 逐日重播資料集（[ADR 0005](docs/adr/0005-airflow-orchestration.md)）。

```bash
docker compose run --rm --build pipeline                                   # 先產生 data/landing/ 的每日批次檔（跑過就不用）
docker compose --profile airflow up -d --build                             # 啟動 Airflow（第一次建映像約 6 分鐘）
docker compose exec airflow-scheduler airflow dags unpause retail_daily    # 開始 catchup
```

UI：<http://localhost:8081>（只對本機開放、不需登入；port 被占用時在 `.env` 改 `AIRFLOW_PORT`）。在 **Dags → retail_daily** 看每一天的 DAG Run；沒有批次檔的日子（資料集裡沒有交易，例如週六）會顯示為 `skipped`。點任一個 task 的 **Logs** 可以看到 Loader 與 dbt 的完整輸出與失敗原因；每一天（包含失敗的每一次嘗試）也都會在 `audit.pipeline_run_summary` 留下一列 Run Summary。

- **Demo 建議縮短日期範圍**：預設 catchup 整份資料集（資料期間見 [docs/run-summary.md](docs/run-summary.md)，每天一個 DAG Run）。在 `.env` 設 `RETAIL_DAG_START=2010-12-01`、`RETAIL_DAG_END=2010-12-07` 再啟動，只重播一週。
- **和單一指令共用同一個倉儲**：DAG 寫入的是同一個 `retail_dw`。已經用單一指令載入過的檔案會被 Loader 判斷為 `SKIPPED`，數字不變；想看 Airflow 從頭重播，先 `docker compose down -v` 清空倉儲。
- Airflow 自己的 metadata DB 是另一個 Postgres 容器（`airflow-metadata`），和資料倉儲分開。

資源需求（2026-12-09 實測，同上環境）：

| 項目 | 實測 |
|---|---|
| 記憶體 | Airflow 各服務峰值合計約 1.6 GB：scheduler 1.1 GB（task 與 dbt 在這裡執行）、api-server 0.27 GB、dag-processor 0.17 GB、metadata DB 0.06 GB。連同倉儲，建議分配給 Docker 至少 6 GB |
| 磁碟 | Airflow 映像約 2.3 GB（官方 slim 映像 1.1 GB + Postgres 驅動 + Loader／dbt 環境），metadata DB volume 約 50 MB |
| 時間 | 建映像約 6 分鐘（視網路）；啟動約 26 秒；重播 `2010-12-01` ～ `12-07` 這一週（週六沒有批次檔，顯示 skipped）約 100 秒，有檔案的一天約 15 秒（dbt build 約 10 秒），skipped 的一天約 4 秒 |

整份資料集（每天一個 DAG Run）重播未另行實測：每天至少 15 秒、倉儲越大 `dbt build` 越久，估計需要數小時，Demo 請使用上述短區間；要取得全部數字請使用單一指令（約 2 分鐘）。

**人為製造失敗（驗證 retry 與失敗原因）**：把某天批次檔的表頭改壞（例如第一欄 `Invoice` 改成 `InvoiceNo`），在 UI 對那一天按 **Clear**。`load` task 會失敗並每隔 1 分鐘自動重試 2 次，log 與 Run Summary 皆記錄 `Loader 失敗：retail_2010-12-03.csv FAILED（SCHEMA_MISMATCH）：表頭不符…`；把檔案改回來再 Clear 一次即成功。

### 用完清除

```bash
docker compose --profile pipeline down -v --rmi local   # 容器、資料庫 volume 與 Pipeline 映像
docker compose --profile airflow down -v --rmi local    # 有啟動 Airflow 時：連同 metadata DB 與 Airflow 映像
```

`data/` 裡的資料集不會被刪，要重新下載可手動刪除 `data/`。

### 開發環境（本機 uv）

```bash
cp .env.example .env
uv sync
docker compose up -d warehouse
uv run python -m retail_platform.download_dataset
uv run python -m retail_platform.source_simulator   # 切成每日批次檔，放到 data/landing/
uv run python -m retail_platform.pipeline           # Pipeline Run：Loader → dbt build
uv run python -m retail_platform.pipeline --start 2010-12-01 --end 2010-12-07  # 指定日期區間 backfill
uv run python -m retail_platform.reproduce          # 或：上面三步一次做完並印出 Run Summary
uv run pytest                                       # 需要 warehouse 正在執行
uv run python -m retail_platform.report             # 重新產生 docs/run-summary.md
uv run python -m retail_platform.findings           # 重新產生 docs/key-findings.md
```

fact 的欄位改變後，既有的資料庫須先跑一次 `uv run python -m retail_platform.pipeline --full-refresh`（`on_schema_change='fail'` 會擋下結構不符的增量更新，詳見 [ADR 0003](docs/adr/0003-daily-batch-incremental-load.md)）；`docker compose down -v` 後從空資料庫開始則不需要。

### BigQuery Target（Phase 2，選用）

同一套 dbt 模型支援以 `--target bigquery` 部署至 BigQuery（預設仍為本機 PostgreSQL `dev`，不需任何 GCP 憑證即可跑本機 Docker 與 CI）。完整安裝、raw 建表、BigQuery Sandbox DML 限制說明與驗證步驟見 **[docs/bigquery.md](docs/bigquery.md)**：

```bash
uv sync --locked --group bigquery
gcloud auth application-default login
# 設定 GCP_PROJECT（選填 BQ_DATASET、BQ_LOCATION、BQ_RAW_DATASET）後：
uv run --group bigquery dbt build --target bigquery --project-dir dbt --profiles-dir dbt
```

---

## Test（測試策略與 CI）

所有自動化測試皆以**手工建構的合成 fixture 批次檔**驗證對外行為（給定輸入檔案 → 資料庫中的 marts／Load Log／Run Summary 狀態），不依賴真實資料集，確保測試快速且結果固定。

### 測試覆蓋範圍（三個測試 Seam）

| 測試 Seam | 工具與規模 | 主要覆蓋情境 |
|---|---|---|
| **1. 端到端 Pipeline Seam** | `pytest` + 真實 Postgres（含在 115 個 pytest 內） | `test_pipeline.py`（全原因碼路由、異常追溯、訪客與星狀模型 join、取消歸屬與對應）；**`test_idempotency.py`**（同一組檔案跑兩次 marts 完全相同、修改單檔只改該檔結果、晚到取消、跨檔連鎖變動、全數比對 incremental = full-refresh）；`test_kpi_marts.py`、`test_customer_marts.py`、`test_product_marts.py`、`test_run_summary.py`、`test_daily.py`、`test_reproduce.py`、`test_findings.py`、`test_ci_fixtures.py`、`test_reason_codes.py`、`test_numeric_range_tests.py`（14 項數值範圍紅綠燈驗證）、`test_bigquery_target.py`（BigQuery 設定隔離與跨庫 SQL 離線編譯）、`test_test_environment.py` |
| **2. Loader 與來源模擬器 Seam** | `pytest` + 真實 Postgres（含在 115 個 pytest 內） | `test_loader.py`（原樣文字載入、穩定 Raw Row ID、未變更檔 SKIPPED、變更檔原子重載、`SCHEMA_MISMATCH`、`LOAD_ERROR` 回滾、append-only Load Log、`date_range` 篩選）；`test_source_simulator.py`（切檔、工作表重疊規則、確定性輸出） |
| **3. dbt 模型 Seam** | **20 個 dbt Unit Tests ＋ 211 個 dbt Data Tests**（7 個 Singular SQL Tests ＋ 204 個 Schema／Generic 約束；連同 2 Seeds、21 模型合計 `dbt build` `PASS=254`） | **Unit Tests**：staging 轉型與大寫正規化、拒絕優先順序、取消對應、維度更新規則、incremental 篩選、RFM 五分位與 `rfm_reference_date`、Cohort、回購率、MoM 不完整月份排除、ABC 邊界與變數門檻、取消天數分組與 warmup、Run Summary 零分母處理。<br>**Data Tests**：`unique`、`not_null`、`relationships`、`accepted_values`、自訂 generic tests（`numeric_range` 數值範圍、`unique_combination` 複合主鍵）與 7 個跨表不變式（每列唯一去向、Run Summary 列數守恆、全期間 KPI 等於月度加總、非商品 seed 全大寫、RFM 覆蓋 125 種組合、Cohort 第 0 個月必為 100%、取消原訂單欄位僅出現於 MATCHED） |

### CI 流程（[.github/workflows/ci.yml](.github/workflows/ci.yml)）

每次 `push` 與 `pull_request` 都在全新 `ubuntu-24.04` 環境依 `uv.lock` 執行：

1. **`lint` job**：`uv run ruff check .` 與 `uv run ruff format --check .`
2. **`test` job**（啟動 PostgreSQL 16 service container）：
   - `uv run pytest`（共 115 個測試，使用獨立測試資料庫 `retail_test`；預設 Postgres 環境 112 passed, 3 skipped，跳過需選用 `bigquery` 依賴群組的 3 個跨庫編譯測試）
   - `uv run python -m retail_platform.pipeline --landing tests/fixtures/ci_landing`（對涵蓋全部原因碼與取消情境的合成批次檔執行完整 Loader + `dbt build`，驗證 `PASS=254`）

### 本機執行測試指令

```bash
docker compose up -d warehouse
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run python -m retail_platform.pipeline --landing tests/fixtures/ci_landing
uv run --group bigquery pytest tests/test_bigquery_target.py   # 選用：驗證 BigQuery 離線 SQL 編譯
```

---

## 專案結構與 ADR 索引

### 專案結構

```text
.
├── .github/workflows/ci.yml         # GitHub Actions CI（ruff + pytest + fixture dbt build）
├── airflow/
│   ├── Dockerfile                   # Airflow 3.4 映像（獨立 /opt/retail/.venv 跑 Loader + dbt）
│   └── dags/retail_daily.py         # 每日 DAG：偵測 → Loader → dbt build → Run Summary
├── dashboard/
│   ├── README.md                    # Power BI 三頁製作指南
│   ├── verify.sql                   # Dashboard 逐圖 SQL 數字驗收腳本
│   ├── retail_analytics.pbip        # PBIP/PBIR 版控專案（含 .Report/ 與 .SemanticModel/）
│   ├── retail_analytics.pbix        # Reviewer 離線預覽檔
│   ├── retail_analytics.pdf         # 靜態報告匯出檔
│   └── screenshots/                 # 三頁官方截圖（01–03）與互動展示 demo.gif
├── dbt/
│   ├── dbt_project.yml              # 分層 schema、materialization 與 dbt 變數
│   ├── profiles.yml                 # dev（PostgreSQL，預設，讀 PG*）與 bigquery（OAuth，讀 GCP_PROJECT / BQ_*）
│   ├── macros/                      # 跨資料庫維度鍵、安全轉型、日期工具、布林聚合、統計更新、KPI 算式、RFM 五分位、孤兒列刪除等 macros
│   ├── seeds/                       # non_merchandise_stock_codes.csv、rfm_segment_rules.csv
│   ├── models/
│   │   ├── staging/                 # stg_retail_transactions（view）
│   │   ├── intermediate/            # int_transactions_routed、int_cancellations_matched（table）
│   │   └── marts/                   # 5 張 Star Schema + 3 張品質稽核 + 10 張分析 marts（共 21 模型）
│   └── tests/                       # 7 個跨表不變式 singular SQL tests 與 2 個自訂 generic tests（numeric_range、unique_combination）
├── docs/
│   ├── adr/                         # 架構決策紀錄（ADR 0001–0007）
│   ├── bigquery.md                  # Phase 2 BigQuery Target 設定、來源表準備與驗證指南
│   ├── spec.md                      # 完整規格書與 User Stories（1–54）
│   ├── source-profile.md            # 來源資料集實測紀錄（設計參考用）
│   ├── run-summary.md               # 自動產出的 Run Summary 與 Headline KPIs
│   ├── key-findings.template.md     # Key Findings 作者撰寫模板（禁止手寫統計數字）
│   └── key-findings.md              # 自動產出的五大商業問題量化結論
├── src/retail_platform/             # Python 套件：download_dataset、source_schema、source_simulator、loader、pipeline、daily、run_summary、report、findings、reproduce
├── tests/                           # 115 個 pytest（Loader、來源模擬器、端到端 Pipeline、Idempotency、數值範圍檢核、每日進入點、BigQuery 跨庫編譯）
├── CONTEXT.md                       # 領域詞彙表（Ubiquitous Language）
├── Dockerfile                       # Pipeline 執行環境映像
├── docker-compose.yml               # warehouse、pipeline、docs、airflow 服務編排
└── pyproject.toml                   # Python 3.12、依賴與 ruff/pytest 設定
```

### ADR 索引（Architecture Decision Records）

所有核心架構取捨皆記錄於 [docs/adr/](docs/adr/)，並隨實作與真實資料驗證同步更新：

| ADR | 狀態 | 決策摘要 |
|---|---|---|
| [ADR 0001](docs/adr/0001-elt-with-dbt.md) | Accepted | 採用 ELT：Python 只做 Extract/Load，清理、建模與測試全部交給 dbt |
| [ADR 0002](docs/adr/0002-postgres-first-bigquery-later.md) | Accepted | MVP 使用本機 Docker PostgreSQL，第二階段以同一套 dbt 模型部署到 BigQuery |
| [ADR 0003](docs/adr/0003-daily-batch-incremental-load.md) | Accepted | 以每日批次檔模擬增量來源，載入與轉換皆 Idempotent（含 incremental fact 與 intermediate 重建取捨） |
| [ADR 0004](docs/adr/0004-cancellations-as-separate-fact.md) | Accepted | 取消明細為獨立事實表，依取消發生日歸屬期間，附真實資料驗證結果 |
| [ADR 0005](docs/adr/0005-airflow-orchestration.md) | Accepted | 以 Airflow 作為排程與編排工具，與核心 Pipeline 解耦且支援 catchup 重播 |
| [ADR 0006](docs/adr/0006-guest-transactions-kept.md) | Accepted | 訪客交易保留於營收與商品分析，但排除於所有客戶層級分析 |
| [ADR 0007](docs/adr/0007-gift-vouchers-not-revenue.md) | Accepted | 禮券（Gift Voucher）屬預收款、不算商品營收，列為非商品拒絕 |

### Phase 2 狀態（BigQuery Target）

已完成跨資料庫 macro 封裝（`cast_or_null`、`bool_and`、`date_utils`、`analyze_relation`、`incremental_fact_config`、`generate_schema_name`）、選用 `bigquery` 依賴群組與 `dbt/profiles.yml` 的 `bigquery` target，並已於 **BigQuery Sandbox（免綁帳單）實跑通過完整 `dbt build --target bigquery`**（全部 seeds、21 個模型、211 個 data tests 與 20 個 unit tests 全綠）；完整設定步驟、Sandbox DML 注意事項與驗證紀錄請見 [docs/bigquery.md](docs/bigquery.md)（[ADR 0002](docs/adr/0002-postgres-first-bigquery-later.md)）。
