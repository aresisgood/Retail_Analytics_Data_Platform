# Airflow 映像（Ticket 16）：官方映像 + 這個專案的 Pipeline，兩套 Python 環境分開放。
#
# 為什麼不直接把 dbt 裝進 Airflow 的環境（或把 Airflow 裝進 Pipeline 映像）：
#   Airflow 與 dbt 各自鎖定一大串共同依賴（jinja2、protobuf、sqlalchemy……）的版本，
#   硬裝在同一個環境裡，不是裝不起來，就是其中一方被迫換版本。
#   這裡的做法是 Airflow 官方建議的「另一個 Python 環境」：
#     - /home/airflow/.local：Airflow 自己（官方映像原本就裝好的）
#     - /opt/retail/.venv：Loader + dbt，依 uv.lock 安裝，版本與本機、CI、Pipeline 映像完全相同
#   DAG 的 task 用 @task.external_python 在 /opt/retail/.venv 裡執行 retail_platform.daily 的函式，
#   所以 Airflow 排程出來的結果，和單一指令（Pipeline 映像）用的是同一套程式與套件版本。
#
# 為什麼不重用 Pipeline 映像：Airflow 也要一套自己的 Python 環境，裝進 Pipeline 映像一樣是
#   兩套環境，卻得自己處理 Airflow 的安裝、使用者與 entrypoint。直接延伸官方映像比較單純，
#   Airflow 升版時也只要改 FROM 這一行。

# 版本固定：Airflow 3.4.0、Python 3.12（與專案相同）。
# slim 版只有核心與少數 provider，比完整版小很多；缺的 Postgres 驅動在下面補裝。
FROM apache/airflow:slim-3.4.0-python3.12

# metadata DB 是 Postgres：slim 版沒有 Postgres 驅動。依 Airflow 官方的 constraints 檔安裝，
# 拿到的是 Airflow 3.4.0 測試過的版本組合，不會因為某個套件出新版就裝出不同的環境。
ARG AIRFLOW_VERSION=3.4.0
RUN pip install --no-cache-dir "apache-airflow[postgres]==${AIRFLOW_VERSION}" \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-3.12.txt"

# uv 與 Pipeline 映像同一版（0.12.5）
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /bin/uv

# 專案放在 /opt/retail，目錄結構與 repo 相同（pipeline.py 用「套件位置往上兩層」找 dbt/）。
# 擁有者是 airflow 使用者：dbt 執行時要在 dbt/ 底下寫 target/ 與 logs/。
USER root
RUN install -d -o airflow -g 0 /opt/retail
USER airflow
WORKDIR /opt/retail

# 和 Pipeline 映像相同的 uv 設定與兩段式安裝（先依賴、再專案），改程式碼時不必重裝 dbt。
# --no-default-groups：只裝執行期依賴（Loader + dbt），不裝 dev、也不裝來源模擬器用的 tools
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY --chown=airflow:0 pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/home/airflow/.cache/uv,uid=50000,gid=0 \
    uv sync --locked --no-install-project --no-default-groups

COPY --chown=airflow:0 README.md ./
COPY --chown=airflow:0 src ./src
COPY --chown=airflow:0 dbt ./dbt
RUN --mount=type=cache,target=/home/airflow/.cache/uv,uid=50000,gid=0 \
    uv sync --locked --no-default-groups

# DAG 直接放進映像（和程式碼一起版本化）；改 DAG 後 docker compose 加 --build 重建即可
COPY --chown=airflow:0 airflow/dags /opt/airflow/dags

WORKDIR /opt/airflow
