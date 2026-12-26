"""dbt 數值範圍 generic data test（numeric_range）的紅綠燈驗證。

依 docs/spec.md（Testing Decisions → dbt 模型 seam）：
- 合法資料（CI fixture 與邊界值）必須通過全部 14 個 numeric_range 測試；
- 任何超出範圍的列（含嚴格大於的 0、閉區間的外側值、負天數）必須讓對應測試失敗。
"""

from __future__ import annotations

from dbt.artifacts.schemas.results import TestStatus
from dbt.cli.main import dbtRunner
from helpers import CI_LANDING

from retail_platform.pipeline import DBT_DIR, run

# Issue #4 指定的全部 14 個 (model, column) 數值範圍測試
LOWER_ONLY_RANGE_TESTS: set[tuple[str, str]] = {
    ("fact_sales", "sales_amount"),
    ("fact_sales", "quantity"),
    ("fact_sales", "unit_price"),
    ("fact_cancellations", "cancelled_amount"),
    ("fact_cancellations", "cancelled_quantity"),
    ("fact_cancellations", "unit_price"),
    ("fact_cancellations", "days_to_cancel"),
    ("mart_country", "cancellation_rate"),
}
BOUNDED_RATIO_TESTS: set[tuple[str, str]] = {
    ("mart_cohort_retention", "retention_rate"),
    ("mart_repeat_purchase", "repeat_purchase_rate"),
    ("mart_country", "gross_revenue_share"),
    ("mart_kpi_overall", "guest_gross_revenue_share"),
    ("mart_product_abc", "gross_revenue_share"),
    ("mart_product_abc", "cumulative_gross_revenue_share"),
}
EXPECTED_RANGE_TESTS: set[tuple[str, str]] = LOWER_ONLY_RANGE_TESTS | BOUNDED_RATIO_TESTS


def _run_numeric_range_tests() -> dict[tuple[str, str], TestStatus]:
    """只執行 numeric_range generic data tests，回傳 {(model_name, column_name): status}。"""
    invocation = dbtRunner().invoke(
        [
            "test",
            "--project-dir",
            str(DBT_DIR),
            "--profiles-dir",
            str(DBT_DIR),
            "--select",
            "test_name:numeric_range",
        ]
    )
    assert invocation.exception is None, f"dbt test 發生執行例外：{invocation.exception}"
    results: dict[tuple[str, str], TestStatus] = {}
    for item in invocation.result.results:
        model_name = item.node.attached_node.split(".")[-1]
        column_name = item.node.column_name
        results[(model_name, column_name)] = item.status
    return results


def test_numeric_range_tests_pass_on_ci_fixtures_and_valid_boundaries(warehouse):
    run(CI_LANDING)

    # 1. CI fixture 必須跑滿 14 個 numeric_range 測試並全數通過
    statuses = _run_numeric_range_tests()
    assert set(statuses) == EXPECTED_RANGE_TESTS
    assert all(status == TestStatus.Pass for status in statuses.values()), statuses

    # 2. 邊界值與允許的特殊情況（含等號、NULL、以及國家取消率 > 1 如真實資料的 Nigeria）
    warehouse.execute(
        "UPDATE marts.fact_cancellations SET days_to_cancel = 0 WHERE match_status = 'MATCHED'"
    )
    warehouse.execute(
        "UPDATE marts.fact_cancellations SET days_to_cancel = NULL WHERE match_status = 'UNMATCHED'"
    )
    warehouse.execute("UPDATE marts.mart_cohort_retention SET retention_rate = 0")
    warehouse.execute("UPDATE marts.mart_repeat_purchase SET repeat_purchase_rate = 0")
    # 國家取消金額可能大於銷售總額（真實資料 Nigeria = 1.3063），cancellation_rate 不設上限 1
    warehouse.execute(
        "UPDATE marts.mart_country SET gross_revenue_share = 0, cancellation_rate = 1.3063"
        " WHERE country = 'France'"
    )
    warehouse.execute(
        "UPDATE marts.mart_country SET gross_revenue_share = 1, cancellation_rate = 0"
        " WHERE country = 'Germany'"
    )
    warehouse.execute(
        "UPDATE marts.mart_country SET gross_revenue_share = NULL, cancellation_rate = NULL"
        " WHERE country = 'EIRE'"
    )
    warehouse.execute("UPDATE marts.mart_kpi_overall SET guest_gross_revenue_share = 0")
    warehouse.execute(
        "UPDATE marts.mart_product_abc"
        " SET gross_revenue_share = 1, cumulative_gross_revenue_share = 1"
    )

    boundary_low = _run_numeric_range_tests()
    assert set(boundary_low) == EXPECTED_RANGE_TESTS
    assert all(status == TestStatus.Pass for status in boundary_low.values()), boundary_low

    # 另一端合法邊界（1 與 NULL）
    warehouse.execute("UPDATE marts.mart_cohort_retention SET retention_rate = 1")
    warehouse.execute("UPDATE marts.mart_repeat_purchase SET repeat_purchase_rate = 1")
    warehouse.execute("UPDATE marts.mart_kpi_overall SET guest_gross_revenue_share = 1")
    boundary_high = _run_numeric_range_tests()
    assert all(status == TestStatus.Pass for status in boundary_high.values()), boundary_high

    warehouse.execute("UPDATE marts.mart_kpi_overall SET guest_gross_revenue_share = NULL")
    nullable_share = _run_numeric_range_tests()
    assert nullable_share[("mart_kpi_overall", "guest_gross_revenue_share")] == TestStatus.Pass


def test_numeric_range_tests_fail_on_out_of_range_rows(warehouse):
    run(CI_LANDING)

    # 1. 下界違規（含嚴格 > 0 被塞入 0，以及 >= 0 被塞入負數）
    warehouse.execute(
        "UPDATE marts.fact_sales SET sales_amount = 0, quantity = 0, unit_price = 0"
        " WHERE raw_row_id = (SELECT min(raw_row_id) FROM marts.fact_sales)"
    )
    warehouse.execute(
        "UPDATE marts.fact_cancellations"
        " SET cancelled_amount = 0, cancelled_quantity = 0, unit_price = 0, days_to_cancel = -1"
        " WHERE match_status = 'MATCHED'"
    )
    warehouse.execute("UPDATE marts.mart_cohort_retention SET retention_rate = -0.0001")
    warehouse.execute("UPDATE marts.mart_repeat_purchase SET repeat_purchase_rate = -0.0001")
    warehouse.execute(
        "UPDATE marts.mart_country SET gross_revenue_share = -0.0001, cancellation_rate = -0.0001"
        " WHERE country = 'France'"
    )
    warehouse.execute("UPDATE marts.mart_kpi_overall SET guest_gross_revenue_share = -0.0001")
    warehouse.execute(
        "UPDATE marts.mart_product_abc"
        " SET gross_revenue_share = 0, cumulative_gross_revenue_share = 0"
        " WHERE gross_revenue_rank = 1"
    )

    lower_violations = _run_numeric_range_tests()
    assert set(lower_violations) == EXPECTED_RANGE_TESTS
    assert all(status == TestStatus.Fail for status in lower_violations.values()), lower_violations

    # 2. 上界違規（所有具上界 1 的比例欄位塞入 > 1）以及 days_to_cancel 的 where 過濾條件
    warehouse.execute("UPDATE marts.mart_cohort_retention SET retention_rate = 1.0001")
    warehouse.execute("UPDATE marts.mart_repeat_purchase SET repeat_purchase_rate = 1.0001")
    warehouse.execute(
        "UPDATE marts.mart_country SET gross_revenue_share = 1.0001 WHERE country = 'France'"
    )
    warehouse.execute("UPDATE marts.mart_kpi_overall SET guest_gross_revenue_share = 1.0001")
    warehouse.execute(
        "UPDATE marts.mart_product_abc"
        " SET gross_revenue_share = 1.0001, cumulative_gross_revenue_share = 1.0001"
        " WHERE gross_revenue_rank = 1"
    )
    # MATCHED 恢復合法、UNMATCHED 設為負數：days_to_cancel 規則只套用在 match_status = 'MATCHED'
    warehouse.execute(
        "UPDATE marts.fact_cancellations SET days_to_cancel = 0 WHERE match_status = 'MATCHED'"
    )
    warehouse.execute(
        "UPDATE marts.fact_cancellations SET days_to_cancel = -5 WHERE match_status = 'UNMATCHED'"
    )

    upper_violations = _run_numeric_range_tests()
    for key in BOUNDED_RATIO_TESTS:
        assert upper_violations[key] == TestStatus.Fail, f"{key} 應因超過上界 1 而失敗"
    assert upper_violations[("fact_cancellations", "days_to_cancel")] == TestStatus.Pass
