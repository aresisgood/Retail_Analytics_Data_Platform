"""拒絕原因碼在 dbt 與 Python 兩邊必須一致（不需要資料庫）。

原因碼的「判斷」只在 dbt（int_transactions_routed），它的 accepted_values 測試列出全部原因碼。
Python 這一側（Run Summary 的欄位、audit 表的 DDL、report 的表格）從 run_summary.REJECT_REASONS
這一個 tuple 衍生。dbt 新增或改名一個原因碼、Python 卻忘了跟著改，Run Summary 就會少一欄，
而且不會報錯；這個測試讓這種漂移在 CI 直接失敗。
"""

from __future__ import annotations

from pathlib import Path

import yaml

from retail_platform import run_summary

INTERMEDIATE_YML = (
    Path(__file__).parents[1] / "dbt" / "models" / "intermediate" / "_intermediate.yml"
)


def dbt_reason_codes() -> list[str]:
    """int_transactions_routed.reason_code 的 accepted_values（依 YAML 裡的順序）。"""
    models = yaml.safe_load(INTERMEDIATE_YML.read_text(encoding="utf-8"))["models"]
    (routed,) = [m for m in models if m["name"] == "int_transactions_routed"]
    (reason_code,) = [c for c in routed["columns"] if c["name"] == "reason_code"]
    (accepted,) = [
        t["accepted_values"] for t in reason_code["data_tests"] if "accepted_values" in t
    ]
    return accepted["arguments"]["values"]


def test_python_reason_codes_match_the_dbt_accepted_values():
    # 順序也要相同：兩邊都依 spec 的判斷順序排列，report 的表格照這個順序列出
    assert list(run_summary.REJECT_REASONS) == dbt_reason_codes()


def test_every_reason_code_has_a_run_summary_column():
    for reason in run_summary.REJECT_REASONS:
        assert f"rejected_{reason.lower()}" in run_summary.METRIC_COLUMNS
