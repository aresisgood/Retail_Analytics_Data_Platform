"""每日進入點（Ticket 16）：Airflow 每日 DAG 的四個 task 各呼叫這裡的一個函式。

    偵測當日批次檔  find_batch_file(landing, day)
    Loader          load_day(landing, day)        → 只載入這一天的檔案
    dbt build       build_day(day_load)
    Run Summary     record_day(day_load)

為什麼另外寫一層，而不是讓 DAG 直接呼叫 pipeline.run()：
    pipeline.run() 一次做完「載入整個 Landing 區 → dbt build → Run Summary」，在 Airflow 裡
    只會是一個大 task，看不出是哪一步失敗、retry 也只能整包重來。拆成四步之後，
    每一步可以各自 retry，UI 上一眼看到卡在哪裡。
    這裡仍然只是「照順序呼叫既有模組」：載入規則在 loader，轉換規則在 dbt，
    Run Summary 的口徑在 run_summary 與 dbt（ADR 0005：DAG 不含商業邏輯）。

task 之間傳的是 DayLoad（dict）：Airflow 用 XCom 把上一個 task 的回傳值交給下一個 task，
XCom 只能放 JSON 可以表示的內容，所以不用 dataclass，日期時間也轉成字串。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypedDict

from retail_platform import pipeline, run_summary
from retail_platform.loader import FileResult, LoadStatus, find_batch_files, load, status


class DailyRunError(RuntimeError):
    """這一天的批次檔沒有載入成功（訊息就是失敗原因，會寫進 Run Summary 與 task log）。"""


class FileResultDict(TypedDict):
    """FileResult 經 Airflow XCom 傳遞的 JSON 結構（全為 JSON 基本型別）。"""

    source_file: str
    status: str  # LoadStatus 的字串值（"LOADED"、"SKIPPED"、"FAILED"）
    row_count: int | None


class DayLoad(TypedDict):
    """load_day() 的結果，交給後面的 dbt build 與 Run Summary。"""

    batch_date: str  # ISO 日期，例如 "2010-12-01"
    started_at: str  # ISO 時間（UTC），這一天的 Pipeline Run 從 Loader 開始算
    results: list[FileResultDict]


def find_batch_file(landing_dir: Path, day: date) -> Path | None:
    """這一天的每日批次檔；沒有就回傳 None（資料集裡沒有交易的日子，例如週六）。"""
    for path, batch_date in find_batch_files(landing_dir):
        if batch_date == day:
            return path
    return None


def load_day(landing_dir: Path, day: date) -> DayLoad:
    """只載入這一天的批次檔（其他日期的檔案不碰），回傳交給下一步的 DayLoad。

    和 pipeline.run() 不同：Loader 把檔案記為 FAILED（例如 SCHEMA_MISMATCH）時，這裡丟出
    DailyRunError 讓 task 失敗。每日 DAG 一次只處理這一個檔案，檔案沒進來，後面的 dbt build
    就沒有意義；task 變紅才會觸發 retry，Airflow UI 上也一眼看得到是哪一天出問題。
    失敗原因取自 Load Log，先寫進 Run Summary（FAILED）再丟出。
    """
    pipeline.use_dev_connection_defaults()
    started_at = datetime.now(UTC)
    results: list[FileResult] = []
    try:
        results = load(landing_dir, date_range=(day, day))
        if not results:
            raise DailyRunError(f"Landing 區找不到 {day} 的批次檔")
        failed = [result.source_file for result in results if result.status == LoadStatus.FAILED]
        if failed:
            raise DailyRunError(_load_log_reasons(failed))
    except Exception as error:
        _record_failure(_day_load(day, started_at, results), f"Loader 失敗：{error}")
        raise

    return _day_load(day, started_at, results)


def _load_log_reasons(source_files: list[str]) -> str:
    """每個 FAILED 檔案在 Load Log 最新一筆的原因碼與訊息。"""
    latest = {entry.source_file: entry for entry in status() if entry.source_file in source_files}
    return "；".join(
        f"{name} {latest[name].status}（{latest[name].reason_code}）：{latest[name].message}"
        for name in source_files
    )


def build_day(day_load: DayLoad) -> None:
    """執行 dbt build。

    incremental fact 只更新新載入與受影響的列；intermediate、維度與稽核表仍每次整張重建
    （ADR 0003）。
    失敗時先寫一列 FAILED 的 Run Summary（含失敗原因），再把例外往上丟讓 Airflow 標記失敗、
    排定 retry。每一次失敗的嘗試都各留一列，retry 的經過在 Run Summary 裡也看得到。
    """
    pipeline.use_dev_connection_defaults()
    try:
        pipeline.dbt_build()
    except Exception as error:
        _record_failure(day_load, str(error))
        raise


def record_day(day_load: DayLoad) -> None:
    """寫入這一天的 Run Summary（SUCCESS）。"""
    pipeline.use_dev_connection_defaults()
    started_at, results = _parse(day_load)
    run_summary.record(started_at, results)


def _day_load(day: date, started_at: datetime, results: list[FileResult]) -> DayLoad:
    return {
        "batch_date": day.isoformat(),
        "started_at": started_at.isoformat(),
        "results": [
            {
                "source_file": r.source_file,
                "status": r.status.value,
                "row_count": r.row_count,
            }
            for r in results
        ],
    }


def _record_failure(day_load: DayLoad, message: str) -> None:
    """寫入 FAILED 的 Run Summary。寫不進去（例如資料庫連不上）時只印出來，
    不蓋掉原本的錯誤：task 失敗的原因應該是原本那個例外。"""
    started_at, results = _parse(day_load)
    try:
        run_summary.record(started_at, results, failure=message)
    except Exception as error:
        print(f"Run Summary 寫入失敗（{error}），失敗原因只記在這份 log：{message}")


def _parse(day_load: DayLoad) -> tuple[datetime, list[FileResult]]:
    return (
        datetime.fromisoformat(day_load["started_at"]),
        [
            FileResult(
                source_file=result["source_file"],
                status=LoadStatus(result["status"]),
                row_count=result["row_count"],
            )
            for result in day_load["results"]
        ],
    )
