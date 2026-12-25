"""單一指令重現（Ticket 15）：從空資料庫一路做到印出 Run Summary。

用法（Reviewer 只需要 Docker，見 README 的 How to Run）：
    docker compose run --rm --build pipeline
本機有 uv 時也可以直接跑：
    uv run python -m retail_platform.reproduce [--data-dir data]

四個步驟，全部都是既有模組，這裡只負責「照順序呼叫」，不包含任何資料規則：
    1. 下載資料集（download_dataset）：data/source/ 已經有 xlsx 就跳過
    2. 切成每日批次檔（source_simulator）：寫到 data/landing/
    3. Pipeline Run（pipeline）：Loader 載入 → dbt build → 寫入 Run Summary
    4. 印出 Run Summary 與 headline KPI（report，與 README 引用的 Markdown 同一份）

為什麼重跑也安全（Idempotent）：
    - 來源模擬器的輸出具確定性，重切一次檔案內容完全相同；
    - Loader 依檔案內容判斷，沒變的檔案直接 SKIPPED；dbt 的 incremental fact 只更新新載入與
      受影響的列，其餘 intermediate、維度與稽核表雖每次整張重建，但規則具確定性且稽核表時間
      取自載入時間（ADR 0003）。
    所以對已經有資料的資料庫再跑一次，數字不變；想「從空資料庫」驗證，就先把資料庫清空
    （docker compose down -v），見 README。
"""

from __future__ import annotations

import argparse
import time
from collections import Counter
from pathlib import Path

from retail_platform import pipeline, report, source_simulator
from retail_platform.download_dataset import ensure_dataset

DEFAULT_DATA_DIR = pipeline.PROJECT_ROOT / "data"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="從空資料庫重現整個平台：下載資料集 → 每日批次檔 → Pipeline Run → Run Summary"
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="資料目錄（底下的 source/ 放資料集、landing/ 放每日批次檔）",
    )
    args = parser.parse_args(argv)
    source_dir = args.data_dir / "source"
    landing_dir = args.data_dir / "landing"
    started = time.monotonic()

    _step(1, "下載資料集")
    xlsx = ensure_dataset(source_dir)

    _step(2, "產生每日批次檔")
    written = source_simulator.simulate(xlsx, landing_dir)
    print(f"Wrote {len(written)} daily batch files to {landing_dir}")

    _step(3, "Pipeline Run（Loader → dbt build → Run Summary）")
    results = pipeline.run(landing_dir)
    counts = Counter(result.status for result in results)
    print("Loader 檔案數：" + "、".join(f"{s} {n}" for s, n in sorted(counts.items())))

    _step(4, "Run Summary")
    print(report.render_markdown())
    print(f"完成，總耗時 {time.monotonic() - started:.0f} 秒")


def _step(number: int, title: str) -> None:
    print(f"\n=== [{number}/4] {title} ===", flush=True)


if __name__ == "__main__":
    main()
