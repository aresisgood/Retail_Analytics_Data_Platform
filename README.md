# Retail Analytics Data Platform

> 🚧 建置中。規格見 [docs/spec.md](docs/spec.md)，詞彙見 [CONTEXT.md](CONTEXT.md)，決策見 [docs/adr/](docs/adr/)。

**資料數字一律看 [docs/run-summary.md](docs/run-summary.md)**：批次檔數、資料期間、Input Rows、
各去向與原因碼的列數、取消對應比例、headline KPI 都在那裡，由 `uv run python -m retail_platform.report`
從真實資料的 Pipeline Run 自動產生。README 不手寫任何資料統計數字（docs/spec.md「Run Summary」）；
下方出現的時間、記憶體、磁碟大小是執行環境的實測，不是資料統計。

**五個商業問題的 Key Findings 看 [docs/key-findings.md](docs/key-findings.md)**：結論與建議行動寫在模板
`docs/key-findings.template.md`，數字由 `uv run python -m retail_platform.findings` 從 marts 查詢後填入。

**Power BI Dashboard 的製作步驟看 [dashboard/README.md](dashboard/README.md)**：三頁只讀 marts，不寫 DAX，
每張圖的數字可用 `dashboard/verify.sql` 對照 SQL 結果。

## How to Run

主機只需要 Docker，不需要安裝 Python、uv 或 dbt：Pipeline 的執行環境（Python 3.12 + Loader + dbt）
依 `uv.lock` 打包在映像裡（[Dockerfile](Dockerfile)），資料倉儲是另一個 Postgres 16 容器。

### 環境需求

| 項目 | 需求 |
|---|---|
| Docker | Docker Desktop 或 Docker Engine，含 Compose v2.13 以上（`docker compose`，需要 `run --build`） |
| 記憶體 | 分配給 Docker 至少 4 GB（實測峰值：Pipeline 容器約 0.6 GB、Postgres 約 0.85 GB）；啟動 Airflow 時改為至少 6 GB（見下方） |
| 磁碟 | 至少 3 GB 可用空間（Pipeline 映像約 1.0 GB、postgres:16 約 0.65 GB、`data/` 約 0.18 GB、資料庫約 0.75 GB） |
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
5. 在終端機印出 Run Summary 與 headline KPI（與 `docs/run-summary.md` 同一份格式）

實測執行時間（2026-12-09，Windows 11 + Docker Desktop，分配 12 CPU、16 GB）：

| 情境 | 時間 |
|---|---|
| 第一次（空資料庫、含下載資料集，不含建映像） | 約 2 分鐘（124 秒） |
| `docker compose down -v` 後從空資料庫重跑（資料集已在 `data/`） | 約 2 分鐘（117 秒） |
| 對同一個資料庫再跑一次（每個檔案都 SKIPPED） | 約 1 分鐘（72 秒） |

資料集與每日批次檔留在主機的 `data/`（掛進容器，不進 git、也不進映像）。
容器以 root 執行（本機批次工作、沒有對外服務，為了設定簡單）：在 Linux 主機上，`data/` 裡新產生的檔案屬於 root，刪除時需要 `sudo`；Windows／macOS 的 Docker Desktop 不受影響。正式環境應改用非 root 使用者。
同一個資料庫重跑是安全的（Idempotent）：沒變的檔案會被 Loader 跳過，數字不變。
想再驗證一次「從空資料庫重建」：

```bash
docker compose down -v                    # 刪掉 Postgres 容器與資料庫 volume（data/ 保留）
docker compose run --rm --build pipeline  # 印出的 Run Summary 數字應與上一次完全相同
```

### dbt docs（模型、欄位說明、lineage）

```bash
docker compose up --build docs   # 先跑過上面的 pipeline，再開 http://localhost:8080
```

左側選模型、右下角 **View Lineage Graph** 看 raw → staging → intermediate → marts 的 lineage。按 Ctrl+C 結束。

### Airflow 每日 DAG（選用）

上面的單一指令不需要 Airflow。Airflow 用來展示「每天送一次檔」的排程：DAG `retail_daily`
每天依序 **偵測當日批次檔 → Loader（只載入那一天）→ `dbt build` → 寫入 Run Summary**，
每個 task 失敗會自動重試 2 次，並用 catchup 逐日重播資料集（[ADR 0005](docs/adr/0005-airflow-orchestration.md)）。

```bash
docker compose run --rm --build pipeline          # 先產生 data/landing/ 的每日批次檔（跑過就不用）
docker compose --profile airflow up -d --build    # 啟動 Airflow（第一次建映像約 6 分鐘）
docker compose exec airflow-scheduler airflow dags unpause retail_daily   # 開始 catchup
```

UI：<http://localhost:8081>（只對本機開放、不需登入；port 被占用時在 `.env` 改 `AIRFLOW_PORT`）。
在 **Dags → retail_daily** 看每一天的 DAG Run；沒有批次檔的日子（資料集裡沒有交易，例如週六）
會顯示為 skipped。點任一個 task 的 **Logs** 可以看到 Loader 與 dbt 的完整輸出與失敗原因；
每一天（包含失敗的每一次嘗試）也都會在 `audit.pipeline_run_summary` 留下一列 Run Summary。

- **Demo 建議縮短日期範圍**：預設 catchup 整份資料集（資料期間見 [docs/run-summary.md](docs/run-summary.md)，每天一個 DAG Run）。
  在 `.env` 設 `RETAIL_DAG_START=2010-12-01`、`RETAIL_DAG_END=2010-12-07` 再啟動，只重播一週。
- **和單一指令共用同一個倉儲**：DAG 寫入的是同一個 `retail_dw`。已經用單一指令載入過的檔案會被
  Loader 判斷為 SKIPPED，數字不變；想看 Airflow 從頭重播，先 `docker compose down -v` 清空倉儲。
- Airflow 自己的 metadata DB 是另一個 Postgres 容器（`airflow-metadata`），和資料倉儲分開。

資源需求（2026-12-09 實測，同上環境）：

| 項目 | 實測 |
|---|---|
| 記憶體 | Airflow 各服務峰值合計約 1.6 GB：scheduler 1.1 GB（task 與 dbt 在這裡執行）、api-server 0.27 GB、dag-processor 0.17 GB、metadata DB 0.06 GB。連同倉儲，建議分配給 Docker 至少 6 GB |
| 磁碟 | Airflow 映像約 2.3 GB（官方 slim 映像 1.1 GB + Postgres 驅動 + Loader／dbt 環境），metadata DB volume 約 50 MB |
| 時間 | 建映像約 6 分鐘（視網路）；啟動約 26 秒；重播 2010-12-01 ～ 12-07 這一週（週六沒有批次檔，顯示 skipped）約 100 秒，有檔案的一天約 15 秒（dbt build 約 10 秒），skipped 的一天約 4 秒 |

整份資料集（每天一個 DAG Run）重播沒有實測：每天至少 15 秒、倉儲越大 dbt build 越久，估計要數小時，
所以 Demo 請用上面的短區間；要得到全部數字，用單一指令（約 2 分鐘）。

**人為製造失敗**（看 retry 與失敗原因）：把某天批次檔的表頭改壞（例如第一欄 `Invoice` 改成 `InvoiceNo`），
在 UI 對那一天按 **Clear**。`load` task 會失敗、每隔 1 分鐘自動重試 2 次，log 與 Run Summary 都寫著
`Loader 失敗：retail_2010-12-03.csv FAILED（SCHEMA_MISMATCH）：表頭不符…`；把檔案改回來再 Clear 一次就會成功。

### 用完清除

```bash
docker compose --profile pipeline down -v --rmi local   # 容器、資料庫 volume 與 Pipeline 映像
docker compose --profile airflow down -v --rmi local    # 有啟動 Airflow 時：連同 metadata DB 與 Airflow 映像
```

`data/` 裡的資料集不會被刪，要重新下載就手動刪掉 `data/`。

## 開發環境（本機 uv）

```bash
cp .env.example .env
uv sync
docker compose up -d warehouse
uv run python -m retail_platform.download_dataset
uv run python -m retail_platform.source_simulator   # 切成每日批次檔，放到 data/landing/
uv run python -m retail_platform.pipeline           # Pipeline Run：Loader → dbt build
uv run python -m retail_platform.reproduce          # 或：上面三步一次做完並印出 Run Summary
uv run pytest                                       # 需要 warehouse 正在執行
uv run python -m retail_platform.report             # 重新產生 docs/run-summary.md
uv run python -m retail_platform.findings           # 重新產生 docs/key-findings.md
```

fact 的欄位改變後（例如整合審查替 fact_sales、fact_cancellations 加上 `country`），既有的資料庫要先跑一次
`uv run python -m retail_platform.pipeline --full-refresh`；incremental 的理由與流程見
[ADR 0003](docs/adr/0003-daily-batch-incremental-load.md)。`docker compose down -v` 後從空資料庫開始則不需要。

## Dataset

UCI Online Retail II — Chen, D. (2012). https://doi.org/10.24432/C5CG6D ，授權 CC BY 4.0。原始資料不進 git。
