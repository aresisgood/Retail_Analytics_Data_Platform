"""Key Findings 指令（Ticket 13）：數字只來自 marts，模板與 SQL 必須對得上。

- render 的規則（不連資料庫）：填數字與格式、模板裡有手寫數字／不存在的指標／沒用到的指標都報錯
- 用 CI fixture 跑一次完整 Pipeline，再用正式的模板匯出：每個 SQL 都能在真的 marts 上執行，
  模板引用的名稱與 SQL 欄位一一對上（fixture 資料太少，很多數字是 —，這裡不驗證數值）
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from retail_platform import findings
from retail_platform.findings import FindingsError, render
from retail_platform.pipeline import run

CI_LANDING = Path(__file__).parent / "fixtures" / "ci_landing"


def test_render_fills_placeholders_with_formats_chosen_by_the_name():
    metrics = {
        "vip_net_revenue_share": Decimal("0.686012"),
        "at_risk_high_value_count": 327,
        "at_risk_high_value_net_revenue_amount": Decimal("1094179.70"),
        "matched_median_days": 11.0,
        "best_month1_cohort_month": date(2011, 10, 1),
        "rfm_reference_date": date(2011, 12, 10),
        "top_weekday_label": "Thursday",
        "top_cancel_country_rate": None,
    }
    template = (
        "{{ vip_net_revenue_share }} / {{at_risk_high_value_count}} / "
        "{{ at_risk_high_value_net_revenue_amount }} / {{ matched_median_days }} / "
        "{{ best_month1_cohort_month }} / {{ rfm_reference_date }} / "
        "{{ top_weekday_label }} / {{ top_cancel_country_rate }}"
    )

    body = render(template, metrics).splitlines()[-1]

    assert body == "68.60% / 327 / 1,094,180 / 11 / 2011-10 / 2011-12-10 / Thursday / —"


def test_render_drops_author_comments_and_ignores_placeholders_inside_them():
    output = render("<!-- 說明：{{ 名稱 }}、80% -->\nVIP {{ vip_count }}", {"vip_count": 3})

    assert "說明" not in output
    assert output.endswith("VIP 3\n")


@pytest.mark.parametrize("handwritten", ["76.79%", "前 20 % 的客戶", "1,094,180", "3.65"])
def test_render_rejects_numbers_written_by_hand(handwritten):
    with pytest.raises(FindingsError, match="手寫數字"):
        render(f"{handwritten} {{{{ vip_count }}}}", {"vip_count": 3})


def test_render_allows_rule_numbers_that_are_not_statistics():
    # 規則與標籤（R ≤ 2、9–11 月、10:00）不是統計數字，不算手寫
    render("R ≤ 2、9–11 月、10:00–16:00 {{ vip_count }}", {"vip_count": 3})


def test_render_rejects_a_placeholder_without_a_query_column():
    with pytest.raises(FindingsError, match="不存在的指標"):
        render("{{ vip_count }} {{ typo_count }}", {"vip_count": 3})


def test_render_rejects_a_query_column_the_template_never_uses():
    with pytest.raises(FindingsError, match="沒有出現在模板"):
        render("{{ vip_count }}", {"vip_count": 3, "orphan_count": 1})


def test_render_rejects_a_name_without_a_known_format():
    with pytest.raises(FindingsError, match="顯示格式"):
        render("{{ vip_total }}", {"vip_total": 3})


def test_findings_export_runs_every_query_against_real_marts(warehouse, tmp_path):
    run(CI_LANDING)
    output = tmp_path / "key-findings.md"

    findings.main(["--output", str(output)])

    text = output.read_text(encoding="utf-8")
    assert text.startswith("<!-- 由 `uv run python -m retail_platform.findings` 自動產生")
    assert "{{" not in text
    for question in range(1, 6):
        assert f"### {question}. " in text
