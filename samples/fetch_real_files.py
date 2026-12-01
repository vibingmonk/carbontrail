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
    ("agc_real", "AGC_esgdata_public.xlsx",
     "https://www.agc.com/sustainability/pdf/AGC_esgdata_public.xlsx", 251465),
    ("ricoh_real", "ricoh_environmental_data.xlsx",
     "https://www.ricoh.com/-/media/Ricoh/Sites/com/sustainability/data/xlsx/environmental_data.xlsx", 236374),
    ("kokuyo_real", "kokuyo_2026_esg_data.xlsm",
     "https://www.kokuyo.com/sites/default/files/shared_contents/sustainability/assets/xlsx/2026_esg_data.xlsm", 266236),
    ("fortescue_real", "fortescue_fy25_esg_databook.xlsx",
     "https://content.fortescue.com/fortescue17114-fortescueeb60-productionbbdb-8be5/media/project/fortescueportal/"
     "shared/documents/reporting/100-ds-gn-0003-fy25-esg-databook-rev5.xlsx", 1514069),
    ("vetropack_real", "Vetropack_Sustainability_2024.pdf",
     "https://report.vetropack.com/2024/app/uploads/Vetropack_Sustainability_2024.pdf", 5770872),
    ("tecnoglass_real", "Tecnoglass_Sustainability_Report_2024.pdf",
     "https://www.tecnoglass.com/wp-content/uploads/2025/09/Sustainability-Report-2024-english_compressed.pdf", 9588093),
    ("ardagh_metal_packaging_real", "AMP_Sustainability_Report_2024.pdf",
     "https://ardaghmetalpackaging.com/uploads/media-centre/AMP_Sustainability_Report_2024.pdf", 8777345),
    ("michelin_real", "Michelin_ESG_roadshow_2025.pdf",
     "https://dgaddcosprod.blob.core.windows.net/cxf-corporate/attachments/"
     "ezxyrgmnt7sp0xs6t8dxhrz9-sg-bernstein-esg-roadshow-investor-presentation.pdf", 5026355),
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
