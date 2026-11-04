"""下載 UCI Online Retail II 資料集到 data/source/。

用法：uv run python scripts/download_dataset.py

- 來源：https://archive.ics.uci.edu/dataset/502/online+retail+ii（CC BY 4.0）
- 已存在 xlsx 時直接跳過（重跑不重複下載）。
- 印出 xlsx 的 SHA-256，之後若 UCI 換檔可以比對得出來。
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
import zipfile
from pathlib import Path

DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "source"
ZIP_PATH = SOURCE_DIR / "online_retail_ii.zip"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_xlsx() -> Path | None:
    matches = sorted(SOURCE_DIR.glob("*.xlsx"))
    return matches[0] if matches else None


def main() -> int:
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)

    xlsx = find_xlsx()
    if xlsx is None:
        if not ZIP_PATH.exists():
            print(f"Downloading {DATASET_URL}")
            tmp = ZIP_PATH.with_suffix(".part")
            urllib.request.urlretrieve(DATASET_URL, tmp)
            tmp.replace(ZIP_PATH)  # 下載完整才改名，避免留下半個檔
        with zipfile.ZipFile(ZIP_PATH) as zf:
            members = [m for m in zf.namelist() if m.lower().endswith(".xlsx")]
            if not members:
                print(f"No .xlsx found in {ZIP_PATH}: {zf.namelist()}", file=sys.stderr)
                return 1
            zf.extract(members[0], SOURCE_DIR)
        xlsx = SOURCE_DIR / members[0]
    else:
        print(f"Already present, skipping download: {xlsx.name}")

    size_mb = xlsx.stat().st_size / 1024 / 1024
    print(f"{xlsx.relative_to(ROOT)}  {size_mb:.1f} MB  sha256={sha256(xlsx)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
