# Retail Analytics Data Platform

> 🚧 建置中（W1：Extract + Load）。規格見 [docs/spec.md](docs/spec.md)，詞彙見 [CONTEXT.md](CONTEXT.md)，決策見 [docs/adr/](docs/adr/)。

## 開發環境（暫定）

```bash
cp .env.example .env
uv sync
docker compose up -d warehouse
uv run python scripts/download_dataset.py
```

## Dataset

UCI Online Retail II — Chen, D. (2012). https://doi.org/10.24432/C5CG6D ，授權 CC BY 4.0。原始資料不進 git。
