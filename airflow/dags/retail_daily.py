"""每日 DAG（Ticket 16、ADR 0005）：偵測當日批次檔 → Loader → dbt build → Run Summary。

DAG 只負責「什麼時候跑、照什麼順序、失敗了怎麼重試」，不含任何資料規則：
每個 task 只呼叫 retail_platform.daily 的一個函式（Loader、dbt、Run Summary 的既有進入點）。
所以沒有 Airflow 時，同一套邏輯仍可用單一指令執行（python -m retail_platform.pipeline）。

排程與日期：
    - 每天一個 DAG Run，處理「資料區間（data interval）的第一天」那一天的批次檔。
      例如 2010-12-01 00:00 ～ 2010-12-02 00:00 這個區間，在區間結束時（12-02 00:00）才執行，
      處理 retail_2010-12-01.csv：一天的資料要等那一天過完才會到齊。
      CronDataIntervalTimetable 就是這種「區間結束才跑」的排法（Airflow 2 的預設行為；
      Airflow 3 的 "@daily" 預設改成「排定時間就跑」，所以這裡明確指定）。
    - catchup=True：start_date 到 end_date 之間每一天都補一個 DAG Run，用來逐日重播整份資料集。
      日期範圍預設是資料集的範圍，可用環境變數 RETAIL_DAG_START / RETAIL_DAG_END 縮短（Demo 用）。
    - max_active_runs=1：一次只跑一天。所有 DAG Run 寫同一個倉儲，兩個 dbt build 同時改
      同一批資料表會互相衝突；照日期順序一天一天跑，也和真實「每天送一次檔」的情境相同。

為什麼用 @task.external_python：
    Airflow 與 dbt 的依賴版本互相衝突，Loader + dbt 裝在映像裡另一個 Python 環境
    （/opt/retail/.venv，依 uv.lock 安裝，見 airflow/Dockerfile）。external_python 把函式本體
    交給那個環境的 Python 執行，函式的輸出（包含 dbt 的 log）會出現在 Airflow 的 task log。
    限制：函式內容會被單獨拿出來執行，看不到這個檔案的全域變數，所以 import 都寫在函式裡，
    需要的值（日期、目錄、結束碼）用參數傳進去。
    每個 task log 開頭會有一行 error 等級的 `No module named 'pendulum'`：那是 Airflow 先檢查
    外部環境有沒有裝 pendulum（決定日期怎麼傳），專案環境本來就沒有裝，可以忽略。
"""

from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable

# 專案的 Python 環境（airflow/Dockerfile 建立）與 Landing 區（docker-compose 掛進來的 data/）
RETAIL_PYTHON = "/opt/retail/.venv/bin/python"
LANDING_DIR = "/opt/retail/data/landing"

# 這個 DAG Run 要處理的日期：資料區間的第一天（Jinja 模板，執行時才代入，例如 "2010-12-01"）
BATCH_DATE = "{{ data_interval_start | ds }}"

# 偵測 task 找不到當日批次檔時用這個結束碼離開，Airflow 把它標成 skipped（不是失敗）
NO_BATCH_FILE_EXIT_CODE = 99

# 資料集的日期範圍（docs/source-profile.md）：第一筆 2009-12-01、最後一筆 2011-12-09
DATASET_START = os.environ.get("RETAIL_DAG_START", "2009-12-01")
DATASET_END = os.environ.get("RETAIL_DAG_END", "2011-12-09")


@dag(
    dag_id="retail_daily",
    description="每日批次檔 → Loader → dbt build → Run Summary",
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone="UTC"),
    start_date=pendulum.parse(DATASET_START, tz="UTC"),
    end_date=pendulum.parse(DATASET_END, tz="UTC"),
    catchup=True,
    max_active_runs=1,
    default_args={
        # 每個 task 失敗後自動重試 2 次、間隔 1 分鐘：連線中斷、資料庫重啟這類暫時性錯誤
        # 不需要人工介入。重試仍失敗，task 才標成 failed，後面的 task 不會執行。
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
    },
    tags=["retail"],
)
def retail_daily():
    @task.external_python(
        python=RETAIL_PYTHON,
        expect_airflow=False,
        skip_on_exit_code=NO_BATCH_FILE_EXIT_CODE,
    )
    def detect_batch_file(batch_date: str, landing: str, no_batch_file_exit_code: int) -> str:
        """當日批次檔存在就往下走；不存在（沒有交易的日子，例如週六）就跳過這一天。

        結束碼由參數傳進來（函式裡看不到全域變數），所以和 skip_on_exit_code 一定是同一個值。
        """
        import sys
        from datetime import date
        from pathlib import Path

        from retail_platform import daily

        path = daily.find_batch_file(Path(landing), date.fromisoformat(batch_date))
        if path is None:
            print(f"{batch_date} 沒有批次檔：資料集裡這天沒有交易，跳過這一天")
            sys.exit(no_batch_file_exit_code)
        print(f"找到批次檔 {path.name}")
        return path.name

    @task.external_python(python=RETAIL_PYTHON, expect_airflow=False)
    def load(batch_date: str, landing: str) -> dict:
        """Loader：只載入當日的批次檔。失敗原因寫進 Run Summary 與這個 task 的 log。"""
        from datetime import date
        from pathlib import Path

        from retail_platform import daily

        return daily.load_day(Path(landing), date.fromisoformat(batch_date))

    @task.external_python(python=RETAIL_PYTHON, expect_airflow=False)
    def dbt_build(day_load: dict) -> None:
        """dbt build（seeds、models、data tests、unit tests）。"""
        from retail_platform import daily

        daily.build_day(day_load)

    @task.external_python(python=RETAIL_PYTHON, expect_airflow=False)
    def record_run_summary(day_load: dict) -> None:
        """寫入這一天的 Run Summary（audit.pipeline_run_summary）。"""
        from retail_platform import daily

        daily.record_day(day_load)

    detected = detect_batch_file(BATCH_DATE, LANDING_DIR, NO_BATCH_FILE_EXIT_CODE)
    day_load = load(BATCH_DATE, LANDING_DIR)
    built = dbt_build(day_load)
    summary = record_run_summary(day_load)

    # load 的回傳值會自動成為 dbt_build、record_run_summary 的上游；
    # 偵測與 dbt build 沒有資料往下傳，順序另外指定
    detected >> day_load
    built >> summary


retail_daily()
