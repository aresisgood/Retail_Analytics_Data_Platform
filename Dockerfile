# Pipeline 執行環境（Python 3.12 + Loader + dbt），Ticket 15。
# Reviewer 的主機只需要 Docker：Python 套件全部依 uv.lock 裝在映像裡，版本與本機、CI 完全相同。
# Airflow（Ticket 16）用自己的映像（airflow/Dockerfile），但 Loader 與 dbt 一樣依 uv.lock 安裝。
#
# 映像裡只有程式碼與套件，沒有資料：資料集 xlsx 與每日批次檔在執行時由 docker-compose
# 把主機的 data/ 掛進 /app/data（.dockerignore 也排除了 data/，避免被 COPY 進來）。

FROM python:3.12-slim-bookworm

# uv 固定和 CI、本機同一版（0.12.5），直接從官方映像複製執行檔，不必 pip install
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv

# UV_COMPILE_BYTECODE：安裝時先編好 .pyc，容器每次啟動不必重新編譯，啟動比較快
# UV_LINK_MODE=copy：build cache 與映像在不同檔案系統，不能用 hardlink，直接複製免得出警告
# UV_PYTHON_DOWNLOADS=never：用映像內建的 Python 3.12，不讓 uv 另外下載一份
# PYTHONUNBUFFERED：print 立刻送出，docker compose 的輸出才看得到即時進度
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先只複製依賴清單、安裝第三方套件，再複製程式碼。
# Docker 依步驟逐層快取：只改程式碼時，前面這層（下載、安裝 dbt 等套件，最花時間）直接沿用。
# --locked：uv.lock 與 pyproject.toml 不一致就失敗，不在 build 時偷偷解析出別的版本
# --no-default-groups --group tools：不裝 dev（pytest、ruff），只加上來源模擬器要的 openpyxl
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --no-default-groups --group tools

# 再裝專案本身（retail_platform 套件）。dbt 專案放在 /app/dbt，
# pipeline.py 用「套件位置往上兩層」找到它，所以目錄結構要和 repo 相同。
COPY README.md ./
COPY src ./src
COPY dbt ./dbt
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group tools

# 把虛擬環境放進 PATH：之後直接下 python、dbt，不需要 uv run。
# DBT_PROJECT_DIR / DBT_PROFILES_DIR：在容器裡直接下 dbt 指令（例如 dbt docs、dbt test）
# 不必每次加 --project-dir / --profiles-dir。
ENV PATH="/app/.venv/bin:$PATH" \
    DBT_PROJECT_DIR=/app/dbt \
    DBT_PROFILES_DIR=/app/dbt

# 預設指令就是單一指令重現；docker-compose 的 docs 服務會換成 dbt docs
CMD ["python", "-m", "retail_platform.reproduce"]
