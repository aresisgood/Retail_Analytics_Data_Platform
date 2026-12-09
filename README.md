# Retail Analytics Data Platform

> 🚧 建置中。規格見 [docs/spec.md](docs/spec.md)，詞彙見 [CONTEXT.md](CONTEXT.md)，決策見 [docs/adr/](docs/adr/)。

## How to Run

主機只需要 Docker，不需要安裝 Python、uv 或 dbt：Pipeline 的執行環境（Python 3.12 + Loader + dbt）
依 `uv.lock` 打包在映像裡（[Dockerfile](Dockerfile)），資料倉儲是另一個 Postgres 16 容器。

### 環境需求

| 項目 | 需求 |
|---|---|
| Docker | Docker Desktop 或 Docker Engine，含 Compose v2.13 以上（`docker compose`，需要 `run --build`） |
| 記憶體 | 分配給 Docker 至少 4 GB（實測峰值：Pipeline 容器約 0.6 GB、Postgres 約 0.85 GB） |
| 磁碟 | 至少 3 GB 可用空間（Pipeline 映像約 1.0 GB、postgres:16 約 0.65 GB、`data/` 約 0.18 GB、資料庫約 0.75 GB） |
| 網路 | 第一次執行要從 UCI 下載資料集（zip 約 45 MB）；之後沿用 `data/` 裡的檔案 |
| Port | 5433（Postgres）、8080（dbt docs）；被占用時在 `.env` 改 `POSTGRES_PORT`、`DBT_DOCS_PORT` |

### 單一指令：從空資料庫重現所有數字

```bash
docker compose run --rm --build pipeline
```

這個指令會：

1. 建立 Pipeline 映像（第一次含下載基底映像約 5 分鐘，之後沿用快取）並啟動 Postgres，等它健康檢查通過
2. 下載 UCI Online Retail II 到 `data/source/`（已經有就跳過）
3. 用來源模擬器切成 604 個每日批次檔，放到 `data/landing/`
4. Pipeline Run：Loader 載入 raw → `dbt build`（seeds、models、data tests、unit tests）→ 寫入 Run Summary
5. 在終端機印出 Run Summary 與 headline KPI（與 `docs/run-summary.md` 同一份格式）

實測執行時間（2026-12-09，Windows 11 + Docker Desktop，分配 12 CPU、16 GB）：

| 情境 | 時間 |
|---|---|
| 第一次（空資料庫、含下載資料集，不含建映像） | 約 2 分鐘（124 秒） |
| `docker compose down -v` 後從空資料庫重跑（資料集已在 `data/`） | 約 2 分鐘（117 秒） |
| 對同一個資料庫再跑一次（604 個檔案全部 SKIPPED） | 約 1 分鐘（72 秒） |

資料集與每日批次檔留在主機的 `data/`（掛進容器，不進 git、也不進映像）。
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

### 用完清除

```bash
docker compose --profile pipeline down -v --rmi local   # 容器、資料庫 volume 與 Pipeline 映像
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
```

## Dataset

UCI Online Retail II — Chen, D. (2012). https://doi.org/10.24432/C5CG6D ，授權 CC BY 4.0。原始資料不進 git。
