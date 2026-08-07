"""Refresh Nifty index constituent CSVs from NSE downloads.

Usage:
    1. Download latest index CSV files from https://www.niftyindices.com/reports/index-constituents
    2. Place them in data/indices/ (keep the original filenames)
    3. Run: python scripts/refresh_index_constituents.py

The script detects NSE-format files (Company Name,Industry,Symbol,Series,ISIN Code),
converts them to our normalized format (symbol,name,sector), and overwrites the
target CSVs used by the app.
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings

SOURCE_TO_TARGET = {
    "ind_nifty100list": "nifty100.csv",
    "ind_niftymidcap150list": "nifty_midcap150.csv",
    "ind_niftysmallcap250list": "nifty_smallcap250.csv",
    "ind_niftymicrocap250_list": "microcap.csv",
}


def find_source_file(indices_path: Path, prefix: str) -> Path | None:
    """Find source file matching prefix (handles extra suffixes like ' (2)')."""
    candidates = sorted(indices_path.glob(f"{prefix}*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def convert_nse_csv(src: Path, dst: Path) -> int:
    """Convert NSE index CSV to app format. Returns number of stocks."""
    df = pd.read_csv(src)

    expected_cols = {"Company Name", "Industry", "Symbol"}
    if not expected_cols.issubset(set(df.columns)):
        print(f"  SKIP: {src.name} doesn't have expected columns {expected_cols}")
        print(f"  Found: {list(df.columns)}")
        return 0

    df = df[~df["Symbol"].str.startswith("DUMMY", na=False)]

    out = pd.DataFrame({
        "symbol": df["Symbol"].str.strip(),
        "name": df["Company Name"].str.strip(),
        "sector": df["Industry"].str.strip(),
    })

    out.to_csv(dst, index=False)
    return len(out)


def main() -> None:
    indices_path = settings.indices_path
    updated = 0

    for prefix, target_name in SOURCE_TO_TARGET.items():
        src = find_source_file(indices_path, prefix)
        if not src:
            print(f"  NOT FOUND: No file matching '{prefix}*.csv' in {indices_path}")
            continue

        dst = indices_path / target_name
        count = convert_nse_csv(src, dst)
        if count:
            print(f"  {src.name} -> {target_name}: {count} stocks")
            updated += 1

    if updated:
        print(f"\nUpdated {updated} index files.")
        print("You can now delete the raw 'ind_*' source CSVs if no longer needed.")
    else:
        print("\nNo source files found. Download from:")
        print("  https://www.niftyindices.com/reports/index-constituents")
        print(f"  Place ind_*.csv files in: {indices_path}")


if __name__ == "__main__":
    main()
