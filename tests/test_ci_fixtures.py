"""CI 用的合成 fixture 批次檔（tests/fixtures/ci_landing）本身的守門測試。

CI 的第三步會拿這組檔案跑一次完整的 Pipeline Run（Loader + dbt build），讓 dbt 的
data tests 在「真的有各種髒資料」的情況下執行。如果 fixture 只剩乾淨的銷售列，
data tests 永遠會過，CI 綠燈就失去意義。這個測試確保：

1. 每個檔案都能被 Loader 正常載入（格式沒有寫壞）；
2. 每一種拒絕原因碼與 MISSING_CUSTOMER 標記都至少出現一次；
3. 有一般銷售列進入 fact_sales；
4. 取消明細的 MATCHED 與 UNMATCHED 都至少出現一次（同日取消、晚到取消、找不到原訂單）。

之後新增原因碼時，記得在 fixture 補一列並把它加進下面的 EXPECTED_REASON_CODES。
"""

from __future__ import annotations

from pathlib import Path

from retail_platform.pipeline import run

CI_LANDING = Path(__file__).parent / "fixtures" / "ci_landing"

EXPECTED_REASON_CODES = {
    "MISSING_INVOICE",
    "MISSING_STOCK_CODE",
    "INVALID_DATE",
    "DUPLICATE_RECORD",
    "NON_MERCHANDISE",
    "INVALID_QUANTITY",
    "INVALID_PRICE",
}


def test_ci_fixture_files_load_and_cover_every_reason_code(warehouse):
    results = run(CI_LANDING)

    assert len(results) >= 2, "CI fixture 至少要有兩天的批次檔，才能涵蓋跨日情境"
    assert {r.status for r in results} == {"LOADED"}

    rejected = {
        code
        for (code,) in warehouse.execute(
            "SELECT DISTINCT reason_code FROM marts.rejected_transactions"
        ).fetchall()
    }
    assert rejected == EXPECTED_REASON_CODES

    flags = {
        code
        for (code,) in warehouse.execute(
            "SELECT DISTINCT reason_code FROM marts.data_quality_flags"
        ).fetchall()
    }
    assert flags == {"MISSING_CUSTOMER"}

    (sales,) = warehouse.execute("SELECT count(*) FROM marts.fact_sales").fetchone()
    assert sales > 0

    # 兩種對應結果都要有：沒有 MATCHED 的話，matched_sales_key → fact_sales 的
    # relationships 測試在 CI 裡永遠是空跑
    statuses = {
        status
        for (status,) in warehouse.execute(
            "SELECT DISTINCT match_status FROM marts.fact_cancellations"
        ).fetchall()
    }
    assert statuses == {"MATCHED", "UNMATCHED"}
