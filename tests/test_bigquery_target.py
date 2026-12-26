"""BigQuery target（ADR 0002 / Issue #7）的設定與跨資料庫編譯測試。

測試 Seam：
1. Profile 與依賴隔離 Seam：profiles.yml 與 dbt_project.yml 維持純 ASCII、保留 dev 為預設目標、
   定義 bigquery（oauth + 環境變數）、且在零 GCP 環境變數時預設 dev target 可正常解析；
   bigquery 依賴群組不納入 default-groups（避免膨脹本機 Docker 與 Postgres CI）。
2. 跨資料庫編譯 Seam（需要 bigquery 依賴群組）：以 dbt-bigquery 解析並編譯整個 dbt 專案，
   驗證 BigQuery dataset 命名（<BQ_DATASET>_staging/_intermediate/_marts/_raw）、
   seeds 跨資料庫型別、跨資料庫 macro（cast_or_null、bool_and、date_utils、analyze_relation、
   incremental_fact_config）、複合主鍵測試轉型與 GoogleSQL FROM 規則，且全部編譯出的 SQL
   不含 Postgres 專屬語法殘留。
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml
from dbt.cli.main import dbtRunner

from retail_platform.pipeline import DBT_DIR, DEV_CONNECTION_DEFAULTS, PROJECT_ROOT

GCP_ENV_VARS = (
    "GCP_PROJECT",
    "BQ_DATASET",
    "BQ_LOCATION",
    "BQ_RAW_DATASET",
    "GOOGLE_APPLICATION_CREDENTIALS",
)
POSTGRES_ONLY_SQL_PATTERN = re.compile(
    r"pg_input_is_valid|\bto_char\s*\(|\bbool_and\s*\(|\bisodow\b"
    r"|::\s*(integer|numeric|timestamp|text|date)\b",
    re.IGNORECASE,
)


def _set_bigquery_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    project: str = "demo-retail-project",
    dataset: str = "retail_sandbox",
    location: str = "US",
    raw_dataset: str | None = None,
) -> None:
    monkeypatch.setenv("GCP_PROJECT", project)
    monkeypatch.setenv("BQ_DATASET", dataset)
    monkeypatch.setenv("BQ_LOCATION", location)
    if raw_dataset is None:
        monkeypatch.delenv("BQ_RAW_DATASET", raising=False)
    else:
        monkeypatch.setenv("BQ_RAW_DATASET", raw_dataset)


def _invoke_dbt(args: list[str], target_path: Path):
    return dbtRunner().invoke(
        [
            *args,
            "--project-dir",
            str(DBT_DIR),
            "--profiles-dir",
            str(DBT_DIR),
            "--target-path",
            str(target_path),
        ]
    )


def _parse_manifest(target_path: Path, *, target: str | None = None) -> dict:
    args = ["parse"]
    if target is not None:
        args.extend(["--target", target])
    result = _invoke_dbt(args, target_path)
    assert result.success, f"dbt parse（target={target or 'default'}）失敗：{result.exception}"
    return json.loads((target_path / "manifest.json").read_text(encoding="utf-8"))


def _compile_inline(sql: str, target_path: Path, *, target: str) -> str:
    result = _invoke_dbt(
        ["compile", "--target", target, "--no-populate-cache", "--inline", sql],
        target_path,
    )
    assert result.success, f"dbt compile --inline 失敗：{result.exception}"
    return result.result.results[0].node.compiled_code.strip()


def test_pyproject_keeps_bigquery_group_optional():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    groups = pyproject["dependency-groups"]
    default_groups = pyproject["tool"]["uv"]["default-groups"]

    assert "bigquery" in groups
    assert any(dep.startswith("dbt-bigquery") for dep in groups["bigquery"])
    assert "bigquery" not in default_groups


def test_profiles_yml_is_ascii_and_defines_dev_and_bigquery():
    # Windows 上 dbt 以系統字碼頁（cp950）讀 YAML，兩個核心設定檔都必須維持純 ASCII
    (DBT_DIR / "dbt_project.yml").read_bytes().decode("ascii")

    profiles_path = DBT_DIR / "profiles.yml"
    raw_bytes = profiles_path.read_bytes()
    raw_bytes.decode("ascii")

    profiles = yaml.safe_load(raw_bytes.decode("ascii"))
    profile = profiles["retail_platform"]

    assert profile["target"] == "dev"
    assert profile["outputs"]["dev"]["type"] == "postgres"

    bq = profile["outputs"]["bigquery"]
    assert bq["type"] == "bigquery"
    assert bq["method"] == "oauth"
    assert "GCP_PROJECT" in bq["project"]
    assert "BQ_DATASET" in bq["dataset"]
    assert "BQ_LOCATION" in bq["location"]


def test_default_dev_target_parses_without_gcp_env_vars(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    for var in GCP_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    for key, value in DEV_CONNECTION_DEFAULTS.items():
        monkeypatch.setenv(key, value)

    manifest = _parse_manifest(tmp_path / "target")
    assert manifest["sources"]["source.retail_platform.raw.retail_transactions"]["schema"] == "raw"
    assert manifest["nodes"]["model.retail_platform.stg_retail_transactions"]["schema"] == "staging"
    assert (
        manifest["nodes"]["model.retail_platform.int_transactions_routed"]["schema"]
        == "intermediate"
    )
    assert manifest["nodes"]["model.retail_platform.fact_sales"]["schema"] == "marts"
    assert (
        manifest["nodes"]["model.retail_platform.fact_sales"]["config"]["incremental_strategy"]
        == "delete+insert"
    )
    assert manifest["nodes"]["model.retail_platform.fact_sales"]["config"]["indexes"] == [
        {"columns": ["raw_row_id"], "unique": True}
    ]
    int_hooks = manifest["nodes"]["model.retail_platform.int_transactions_routed"]["config"][
        "post-hook"
    ]
    assert any("analyze_relation()" in hook["sql"] for hook in int_hooks)


def test_bigquery_target_parses_prefixed_datasets_and_configs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    pytest.importorskip("dbt.adapters.bigquery")
    _set_bigquery_env(monkeypatch)

    manifest = _parse_manifest(tmp_path / "target", target="bigquery")
    sources = manifest["sources"]
    nodes = manifest["nodes"]

    raw_source = sources["source.retail_platform.raw.retail_transactions"]
    assert raw_source["database"] == "demo-retail-project"
    assert raw_source["schema"] == "retail_sandbox_raw"

    assert nodes["model.retail_platform.stg_retail_transactions"]["schema"] == (
        "retail_sandbox_staging"
    )
    assert nodes["seed.retail_platform.non_merchandise_stock_codes"]["schema"] == (
        "retail_sandbox_staging"
    )
    assert nodes["model.retail_platform.int_transactions_routed"]["schema"] == (
        "retail_sandbox_intermediate"
    )
    assert nodes["model.retail_platform.fact_sales"]["schema"] == "retail_sandbox_marts"

    # Seeds 在 BigQuery 下須展開為 BigQuery 型別（string / INT64），不得殘留 Postgres 的 text
    non_merch_types = nodes["seed.retail_platform.non_merchandise_stock_codes"]["config"][
        "column_types"
    ]
    assert set(non_merch_types.values()) == {"string"}

    rfm_types = nodes["seed.retail_platform.rfm_segment_rules"]["config"]["column_types"]
    assert rfm_types["segment"] == "string"
    assert rfm_types["priority"].upper() == "INT64"

    for int_model in ("int_transactions_routed", "int_cancellations_matched"):
        hooks = nodes[f"model.retail_platform.{int_model}"]["config"]["post-hook"]
        assert any("analyze_relation()" in hook["sql"] for hook in hooks)

    for fact_model in ("fact_sales", "fact_cancellations"):
        config = nodes[f"model.retail_platform.{fact_model}"]["config"]
        assert config["incremental_strategy"] == "merge"
        assert config["indexes"] == []


def test_bigquery_raw_dataset_can_be_overridden_by_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    pytest.importorskip("dbt.adapters.bigquery")
    _set_bigquery_env(monkeypatch, raw_dataset="custom_landing_raw")

    manifest = _parse_manifest(tmp_path / "target", target="bigquery")
    raw_source = manifest["sources"]["source.retail_platform.raw.retail_transactions"]
    assert raw_source["schema"] == "custom_landing_raw"


def test_bigquery_compiled_sql_uses_bigquery_dialects_without_postgres_syntax(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    bq_credentials = pytest.importorskip("dbt.adapters.bigquery.credentials")
    google_credentials = pytest.importorskip("google.auth.credentials")
    _set_bigquery_env(monkeypatch)
    # 離線編譯測試：以 Google 官方 AnonymousCredentials 取代雲端 ADC 查詢，不發送網路請求
    monkeypatch.setattr(
        bq_credentials,
        "_create_bigquery_defaults",
        lambda *_args, **_kwargs: (
            google_credentials.AnonymousCredentials(),
            "demo-retail-project",
        ),
    )

    target_path = tmp_path / "target"
    result = _invoke_dbt(
        ["compile", "--target", "bigquery", "--no-populate-cache", "--full-refresh"],
        target_path,
    )
    assert result.success, f"BigQuery target compile 失敗：{result.exception}"

    # 驗證 analyze_relation() 在 BigQuery target 下展開為空字串（no-op，不送 ANALYZE 指令）
    assert (
        _compile_inline("{{ analyze_relation() }}", tmp_path / "hook_target", target="bigquery")
        == ""
    )

    compiled_project_root = target_path / "compiled" / "retail_platform"
    compiled_root = compiled_project_root / "models"
    compiled_models = [
        path
        for path in sorted(compiled_root.rglob("*.sql"))
        if not path.parent.name.endswith(".yml")
    ]
    assert len(compiled_models) == 21

    # 連同所有 schema / singular data tests 一起掃描，確保整套專案都沒有 Postgres 專屬語法殘留
    for sql_file in sorted(compiled_project_root.rglob("*.sql")):
        sql = sql_file.read_text(encoding="utf-8")
        # 只檢查實際 SQL，排除註解中的跨資料庫說明文字（例如 macros/bool_and.sql、delete+insert）
        sql_without_comments = "\n".join(
            line for line in sql.splitlines() if not line.lstrip().startswith("--")
        )
        match = POSTGRES_ONLY_SQL_PATTERN.search(sql_without_comments)
        assert match is None, f"{sql_file.name} 編譯後的 BigQuery SQL 殘留 Postgres 語法：{match}"

    stg_sql = (compiled_root / "staging" / "stg_retail_transactions.sql").read_text(
        encoding="utf-8"
    )
    assert "`demo-retail-project`.`retail_sandbox_raw`.`retail_transactions`" in stg_sql
    assert "regexp_contains(" in stg_sql.lower()
    assert "safe_cast(" in stg_sql.lower()

    dim_date_sql = (compiled_root / "marts" / "dim_date.sql").read_text(encoding="utf-8")
    assert "generate_date_array(" in dim_date_sql.lower()
    assert "format_date(" in dim_date_sql.lower()
    assert "isoweek" in dim_date_sql.lower()
    assert "dayofweek" in dim_date_sql.lower()

    for model_name in ("mart_kpi_monthly.sql", "mart_cohort_retention.sql"):
        sql = (compiled_root / "marts" / model_name).read_text(encoding="utf-8")
        assert "logical_and(" in sql.lower()

    # 驗證複合主鍵測試使用標準 GROUP BY（unique_combination），避免 BigQuery || 串接 INT64 失敗
    kpi_test_dir = compiled_root / "marts" / "_marts_kpi.yml"
    composite_unique_tests = list(kpi_test_dir.glob("unique_combination_*.sql"))
    assert len(composite_unique_tests) == 2
    for test_sql_file in composite_unique_tests:
        test_sql = test_sql_file.read_text(encoding="utf-8").lower()
        assert "group by" in test_sql
        assert "||" not in test_sql
        assert "{{" not in test_sql

    # 驗證 singular test 含 FROM 子句（BigQuery GoogleSQL 禁止無 FROM 的 WHERE）
    overall_test_sql = (
        compiled_project_root / "tests" / "assert_kpi_overall_adds_up_to_monthly.sql"
    ).read_text(encoding="utf-8")
    assert "from (select 1 as _dummy)" in overall_test_sql.lower()
