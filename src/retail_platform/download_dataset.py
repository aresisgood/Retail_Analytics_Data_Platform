"""下載 UCI Online Retail II 資料集到 data/source/。

用法：uv run python -m retail_platform.download_dataset [--source-dir data/source]

- 來源：https://archive.ics.uci.edu/dataset/502/online+retail+ii（CC BY 4.0）
- 已存在 xlsx 時直接跳過（重跑不重複下載）；只有 zip 時直接解壓，不再下載。
- 印出 xlsx 的 SHA-256，之後若 UCI 換檔可以比對得出來。
- 單一指令重現（retail_platform.reproduce）的第一步也是呼叫這裡的 ensure_dataset()。

原本放在 scripts/，Ticket 15 搬進套件：容器裡用 `python -m` 執行，和其他步驟一樣，
不必另外處理「scripts 目錄在哪裡」。
"""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
import zipfile
from pathlib import Path

DATASET_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_DIR = PROJECT_ROOT / "data" / "source"
ZIP_NAME = "online_retail_ii.zip"


class DatasetError(RuntimeError):
    """下載的 zip 裡找不到 xlsx。"""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_xlsx(source_dir: Path) -> Path | None:
    matches = sorted(source_dir.glob("*.xlsx"))
    return matches[0] if matches else None


def ensure_dataset(source_dir: Path = DEFAULT_SOURCE_DIR) -> Path:
    """確保 source_dir 裡有資料集 xlsx，回傳它的路徑。已經有就什麼都不做。"""
    source_dir.mkdir(parents=True, exist_ok=True)

    xlsx = find_xlsx(source_dir)
    if xlsx is not None:
        print(f"Already present, skipping download: {xlsx.name}")
        return xlsx

    zip_path = source_dir / ZIP_NAME
    if not zip_path.exists():
        print(f"Downloading {DATASET_URL}")
        tmp = zip_path.with_suffix(".part")
        urllib.request.urlretrieve(DATASET_URL, tmp)
        tmp.replace(zip_path)  # 下載完整才改名，避免留下半個檔
    with zipfile.ZipFile(zip_path) as zf:
        members = [m for m in zf.namelist() if m.lower().endswith(".xlsx")]
        if not members:
            raise DatasetError(f"No .xlsx found in {zip_path}: {zf.namelist()}")
        zf.extract(members[0], source_dir)
    return source_dir / members[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="下載 UCI Online Retail II 資料集")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    args = parser.parse_args(argv)

    xlsx = ensure_dataset(args.source_dir)
    size_mb = xlsx.stat().st_size / 1024 / 1024
    print(f"{xlsx}  {size_mb:.1f} MB  sha256={sha256(xlsx)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
