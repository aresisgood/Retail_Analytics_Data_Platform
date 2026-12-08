# Retail Analytics Data Platform

> 🚧 建置中（W1：Extract + Load）。規格見 [docs/spec.md](docs/spec.md)，詞彙見 [CONTEXT.md](CONTEXT.md)，決策見 [docs/adr/](docs/adr/)。

## 開發環境（暫定）

```bash
cp .env.example .env
uv sync
docker compose up -d warehouse
uv run python scripts/download_dataset.py
uv run python -m retail_platform.source_simulator   # 切成每日批次檔，放到 data/landing/
uv run python -m retail_platform.pipeline           # Pipeline Run：Loader → dbt build
uv run pytest                                       # 需要 warehouse 正在執行
```

## Dataset

UCI Online Retail II — Chen, D. (2012). https://doi.org/10.24432/C5CG6D ，授權 CC BY 4.0。原始資料不進 git。
