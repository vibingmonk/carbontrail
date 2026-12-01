"""Download the public real-world test files used by the `*_real` eval bundles.

These are documents the companies published themselves. They are not stored in this
repository (they belong to their publishers); this script fetches them from the source.
The answer keys (`ground_truth.json`) in each bundle were checked by hand against these files.

Usage:
  .venv/bin/python samples/fetch_real_files.py
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "suppliers"

FILES = [
    # (bundle, file name, source URL, expected size in bytes)
    ("trivium_packaging_real", "trivium-sr-2024.pdf",
     "https://www.triviumpackaging.com/media/wo3nuzmb/trivium-sr-2024_v24_update.pdf", 19685992),
    ("trivium_packaging_real", "trivium-assurance-statement-2024.pdf",
     "https://www.triviumpackaging.com/media/4pcouk0p/independent-assurance-statement-reissued-20-03-2026.pdf", 267061),
    ("anglogold_ashanti_real", "AGA-SR21-workbook.xls",
     "https://www.aga-reports.com/21/download/AGA-SR21-workbook.xls", 905728),
]


def main() -> None:
    failed = 0
    for bundle, name, url, size in FILES:
        dest = ROOT / bundle / "files" / name
        if dest.exists() and dest.stat().st_size == size:
            print(f"ok       {bundle}/{name}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"fetching {bundle}/{name} …", flush=True)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
        except Exception as e:  # noqa: BLE001 - report and continue with the other files
            print(f"  FAILED: {e}")
            failed += 1
            continue
        dest.write_bytes(data)
        if len(data) != size:
            print(f"  note: {len(data)} bytes, expected {size}; the publisher may have updated the file, "
                  "so the answer key may no longer match.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
