# BigQuery Target 設定與驗證指南（Phase 2 / ADR 0002）

本文件說明如何在 **BigQuery（含 BigQuery Sandbox / Free Tier）** 上執行與本機 PostgreSQL 同一套 dbt 模型，落實 [ADR 0002](adr/0002-postgres-first-bigquery-later.md) 的雲端資料倉儲可攜性設計。

> **本機與 CI 零雲端相依**：`dbt-bigquery` 放在 `pyproject.toml` 的選用群組 `[dependency-groups].bigquery`（不納入 `default-groups`），且 `dbt/profiles.yml` 預設 `target` 維持 `dev`（PostgreSQL）。未設定任何 GCP 憑證時，本機 `docker compose run --rm --build pipeline`、`uv run pytest` 與 GitHub Actions CI 皆不受影響。

---

## 1. 跨資料庫相容性與 Dataset 命名

| 項目 | PostgreSQL（`dev`，預設） | BigQuery（`bigquery`） | 實作位置 |
|---|---|---|---|
| 連線認證 | libpq `PG*` 環境變數 | `oauth`（`gcloud` ADC） | [dbt/profiles.yml](../dbt/profiles.yml) |
| Raw Source Dataset | `raw` | `<BQ_DATASET>_raw`（可用 `BQ_RAW_DATASET` 覆寫） | [dbt/models/staging/_sources.yml](../dbt/models/staging/_sources.yml) |
| 分層 Schema / Dataset | `staging`、`intermediate`、`marts` | `<BQ_DATASET>_staging`、`_intermediate`、`_marts` | [dbt/macros/generate_schema_name.sql](../dbt/macros/generate_schema_name.sql) |
| 安全轉型 | `~` + `pg_input_is_valid()` + `::` | `regexp_contains()` + `safe_cast()` | [dbt/macros/cast_or_null.sql](../dbt/macros/cast_or_null.sql) |
| 布林聚合 | `bool_and()` | `logical_and()` | [dbt/macros/bool_and.sql](../dbt/macros/bool_and.sql) |
| 日期骨架與 ISO 週／星期 | `generate_series`、`to_char`、`extract(week/isodow)` | `unnest(generate_date_array(...))`、`format_date`、`isoweek`、`dayofweek` | [dbt/macros/date_utils.sql](../dbt/macros/date_utils.sql) |
| Intermediate 統計更新 | `post-hook`: `analyze {{ this }}` | no-op（空字串，dbt 自動略過） | [dbt/macros/analyze_relation.sql](../dbt/macros/analyze_relation.sql) |
| Incremental Fact 策略 | `delete+insert` + unique index | `merge`（無 index 設定） | [dbt/macros/incremental_fact_config.sql](../dbt/macros/incremental_fact_config.sql)、[fact_sales.sql](../dbt/models/marts/fact_sales.sql)、[fact_cancellations.sql](../dbt/models/marts/fact_cancellations.sql) |
| Seeds 型別與測試語法 | `text` / `integer` | `string` / `int64`（依 `target.type` 切換）；複合主鍵測試改用 `unique_combination`（標準 `GROUP BY`）、補齊 `FROM` 子句、`assert_rfm_rules_cover_every_score` 改為 `INNER JOIN` + 等號 `LEFT JOIN`（避開 BigQuery 非等號 `LEFT ANTISEMI JOIN` 限制）、移除 ABC unit test 的 Postgres 20 位小數寫死 | [dbt/seeds/_seeds.yml](../dbt/seeds/_seeds.yml)、[test_unique_combination.sql](../dbt/tests/generic/test_unique_combination.sql)、[assert_kpi_overall_adds_up_to_monthly.sql](../dbt/tests/assert_kpi_overall_adds_up_to_monthly.sql)、[assert_rfm_rules_cover_every_score.sql](../dbt/tests/assert_rfm_rules_cover_every_score.sql) |

---

## 2. 安裝與環境設定

### 2.1 安裝 `bigquery` 選用依賴群組

```bash
uv sync --locked --group bigquery
```

若只想單次執行而不常駐於 `.venv`，可使用 `uv run --group bigquery ...`；完畢後執行 `uv sync --locked` 即可恢復預設（僅 PostgreSQL）環境。

### 2.2 登入 GCP Application Default Credentials（OAuth）

安裝 [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) 後執行：

```bash
gcloud auth application-default login
gcloud config set project <你的-GCP-PROJECT-ID>
```

帳號需具備專案的 **BigQuery User**（`roles/bigquery.user`）與 **BigQuery Data Editor**（`roles/bigquery.dataEditor`）權限（若為自己建立的專案 Owner 預設已具備）。

### 2.3 設定環境變數

| 環境變數 | 必填 | 預設值 | 說明 |
|---|---|---|---|
| `GCP_PROJECT` | 是 | （無，未設即報錯） | GCP 專案 ID |
| `BQ_DATASET` | 否 | `retail_analytics` | BigQuery 預設 dataset 與分層前綴（會建立 `<BQ_DATASET>_staging`、`_intermediate`、`_marts`） |
| `BQ_LOCATION` | 否 | `US` | BigQuery 區域（如 `US`、`asia-east1`）；raw dataset 須位於相同區域 |
| `BQ_RAW_DATASET` | 否 | `<BQ_DATASET>_raw` | 覆寫來源表 `retail_transactions` 所在的 raw dataset 名稱 |

PowerShell 範例：

```powershell
$env:GCP_PROJECT = "your-gcp-project-id"
$env:BQ_DATASET = "retail_analytics"
$env:BQ_LOCATION = "US"
```

bash / zsh 範例：

```bash
export GCP_PROJECT="your-gcp-project-id"
export BQ_DATASET="retail_analytics"
export BQ_LOCATION="US"
```

---

## 3. 準備 BigQuery 來源表（`retail_transactions`）

本專案的 Python Loader 目前僅寫入本機 PostgreSQL。要在 BigQuery 執行 `dbt build --target bigquery`，需先在 `<GCP_PROJECT>.<BQ_DATASET>_raw` 建立 `retail_transactions` 並載入每日批次檔（建議先以合成 fixture `tests/fixtures/ci_landing/*.csv` 驗證，再視需要載入完整資料集）。

### 3.1 建立 raw dataset 與資料表

BigQuery 支援 Flexible Column Names，因此可直接保留來源欄位名稱（含 `Customer ID` 的空白），與 PostgreSQL `raw.retail_transactions` 結構完全一致：

```sql
CREATE SCHEMA IF NOT EXISTS `your-gcp-project-id.retail_analytics_raw`
OPTIONS (location = 'US');

CREATE TABLE IF NOT EXISTS `your-gcp-project-id.retail_analytics_raw.retail_transactions` (
  _raw_row_id STRING NOT NULL,
  _source_file STRING NOT NULL,
  _row_number INT64 NOT NULL,
  _loaded_at TIMESTAMP NOT NULL,
  `Invoice` STRING,
  `StockCode` STRING,
  `Description` STRING,
  `Quantity` STRING,
  `InvoiceDate` STRING,
  `Price` STRING,
  `Customer ID` STRING,
  `Country` STRING
);
```

### 3.2 準備含追蹤欄位的 CSV 並以 `bq load` 載入

可用以下一次性指令把 `tests/fixtures/ci_landing/`（或 `data/landing/`）加上 4 個追蹤欄位輸出成單一 CSV，再用 `bq load` 載入（`bq load` 為 load job，**BigQuery Sandbox 免費支援且不走 DML**）：

```bash
uv run python -c "
import csv
from datetime import datetime, timezone
from pathlib import Path

landing = Path('tests/fixtures/ci_landing')
out = Path('bq_raw_upload.csv')
loaded_at = datetime.now(timezone.utc).isoformat()
with out.open('w', newline='', encoding='utf-8') as fout:
    writer = csv.writer(fout, lineterminator='\n')
    writer.writerow([
        '_raw_row_id', '_source_file', '_row_number', '_loaded_at',
        'Invoice', 'StockCode', 'Description', 'Quantity',
        'InvoiceDate', 'Price', 'Customer ID', 'Country',
    ])
    for csv_path in sorted(landing.glob('retail_*.csv')):
        with csv_path.open('r', newline='', encoding='utf-8') as fin:
            reader = csv.reader(fin)
            next(reader)  # skip source header
            for row_num, row in enumerate(reader, start=1):
                writer.writerow([f'{csv_path.name}:{row_num}', csv_path.name, row_num, loaded_at, *row])
"

bq load \
  --source_format=CSV \
  --skip_leading_rows=1 \
  --replace \
  --location="${BQ_LOCATION:-US}" \
  "${GCP_PROJECT}:${BQ_DATASET:-retail_analytics}_raw.retail_transactions" \
  bq_raw_upload.csv
```

> 載入完成後可刪除暫存檔 `bq_raw_upload.csv`（請勿提交至 Git）。

---

## 4. 執行與驗證

### 4.1 連線檢查

```bash
uv run --group bigquery dbt debug \
  --target bigquery \
  --project-dir dbt \
  --profiles-dir dbt
```

### 4.2 執行完整建置（seeds、models、data tests、unit tests）

```bash
uv run --group bigquery dbt build \
  --target bigquery \
  --project-dir dbt \
  --profiles-dir dbt
```

> **重要：BigQuery Sandbox 的 DML 限制**
>
> - **BigQuery Sandbox（未綁定帳單帳號）禁用所有 DML 語句（`MERGE`、`DELETE`、`INSERT`、`UPDATE`）**，執行時會回傳 `billingNotEnabled`。
> - **首次執行**或加上 **`--full-refresh`** 時，`fact_sales` 與 `fact_cancellations` 以 `CREATE OR REPLACE TABLE ... AS SELECT`（DDL/CTAS）建表，且 `pre_hook`（`delete_fact_rows_without_source`）因 `is_incremental()` 為 `false` 而略過，因此在 **BigQuery Sandbox 上可正常通過**。
> - 若要在 BigQuery 上測試**第二次增量更新（incremental `merge` + `DELETE` 孤兒列）**，須將專案綁定帳單帳號升級至 **BigQuery Free Tier**（每月仍享有 10 GiB 免費儲存與 1 TiB 免費查詢額度），或在 Sandbox 中一律加上 `--full-refresh` 重建。

### 4.3 本機離線自動化測試（不需 GCP 帳號）

不連上雲端也可透過 pytest 驗證 `profiles.yml`、依賴隔離、BigQuery dataset 命名與全部 21 個模型／所有 data tests 的 BigQuery SQL 編譯結果：

```bash
# 預設環境（驗證零 GCP 變數與依賴隔離；BigQuery adapter 測試自動 skip）
uv run pytest tests/test_bigquery_target.py

# 安裝 bigquery 群組後執行完整離線編譯驗證
uv run --group bigquery pytest tests/test_bigquery_target.py
```

---

## 5. 驗證紀錄

| 驗證項目 | 狀態 | 日期 | 摘要 |
|---|---|---|---|
| `dbt parse --target bigquery` + `dbt compile --target bigquery`（離線） | 通過 | 2026/12/26 | `uv run --group bigquery pytest tests/test_bigquery_target.py` 6/6 通過；全數 21 模型與所有 data tests 編譯為 BigQuery SQL 且無 Postgres 語法殘留 |
| 本機 PostgreSQL 迴歸與零 GCP 憑證隔離 | 通過 | 2026/12/28 | `uv sync --locked` 移除 44 個 BigQuery 相關套件；完整 `ruff`、`pytest`（2026/12/26 全套 112 passed, 3 skipped；2026/12/28 修正 `assert_rfm_rules_cover_every_score.sql` 後 `test_bigquery_target` + `test_ci_fixtures` 全綠） |
| BigQuery Sandbox 雲端實跑 `dbt build --target bigquery` | 通過 | 2026/12/28 | BigQuery Sandbox（`US`、免綁帳單）載入 `tests/fixtures/ci_landing`（3 檔 23 列），`dbt debug --target bigquery` 通過；`dbt build --target bigquery --full-refresh` 耗時 137.23 秒，**`PASS=254 WARN=0 ERROR=0 SKIP=0`**（2 seeds、1 view、18 tables、2 incremental、211 data tests、20 unit tests 全數通過）；`run_summary_metrics` 與 `mart_kpi_overall` 全欄位數值與本機 PostgreSQL 逐欄完全一致 |
