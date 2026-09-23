"""
15_freight_index.py
====================
PURPOSE : Download freight cost index for imported component shipping cost signal.

STRATEGY (try in order)
  1. FRED BDIYINDEX (Baltic Dry Index — weekly)
  2. World Bank Pink Sheet freight rows (if any)
  3. Create placeholder if nothing available

OUTPUT
    processed/freight_cost_index.csv
        Columns: date, index_name, value, source_url
"""

from __future__ import annotations
import sys
from pathlib import Path
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

FRED_BDI_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=BDIYINDEX"
BDI_RAW      = RAW_DATA_DIR / "fred_bdi_weekly.csv"
PINK_SHEET   = PROCESSED_DATA_DIR / "worldbank_pinksheet_monthly_clean.csv"
OUT_CSV      = PROCESSED_DATA_DIR / "freight_cost_index.csv"

HEADERS = {"User-Agent": "Mozilla/5.0"}


def try_fred_bdi() -> pd.DataFrame | None:
    """Download Baltic Dry Index from FRED via curl."""
    import subprocess
    print(f"  Trying FRED BDIYINDEX: {FRED_BDI_URL}")
    try:
        result = subprocess.run(
            ["curl", "-s", "--max-time", "20", "-A", "Mozilla/5.0", FRED_BDI_URL],
            capture_output=True, text=True, check=True
        )
        content = result.stdout
        # FRED returns HTML 404 page for invalid series
        if content.strip().startswith("<!"):
            print("  FRED BDI: series BDIYINDEX not available (returned HTML)")
            return None
        BDI_RAW.write_text(content)
        df = pd.read_csv(BDI_RAW, na_values=[".", ""])
        df.columns = ["date", "value"]
        df = df.dropna(subset=["value"])
        if len(df) == 0:
            print("  FRED BDI: empty after NA drop")
            return None
        df["date"]       = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        df["index_name"] = "Baltic Dry Index"
        df["source_url"] = FRED_BDI_URL
        df = df[["date", "index_name", "value", "source_url"]]
        print(f"  FRED BDI: {len(df)} rows, {df['date'].min()} → {df['date'].max()}")
        return df
    except Exception as e:
        print(f"  FRED BDI failed: {e}")
        return None


def try_pink_sheet_freight() -> pd.DataFrame | None:
    """Check Pink Sheet for any freight-related commodity."""
    try:
        pink = pd.read_csv(PINK_SHEET)
        mask = pink["commodity"].str.contains(
            r"FREIGHT|SHIP|TRANSPORT|DRY|BALTIC", case=False, na=False
        )
        rows = pink[mask].copy()
        if len(rows) == 0:
            print("  Pink Sheet: no freight data found")
            return None
        print(f"  Pink Sheet: found {len(rows)} freight rows")
        price_col = [c for c in rows.columns if "price" in c.lower()][0]
        rows = rows[["date", "commodity", price_col]].copy()
        rows.columns = ["date", "index_name", "value"]
        rows["source_url"] = "WorldBank CMO Pink Sheet"
        rows = rows[["date", "index_name", "value", "source_url"]]
        rows = rows.dropna(subset=["value"])
        return rows if len(rows) > 0 else None
    except Exception as e:
        print(f"  Pink Sheet check failed: {e}")
        return None


def create_placeholder() -> pd.DataFrame:
    """Placeholder when no freight data is available."""
    print("  Creating placeholder file.")
    return pd.DataFrame({
        "date":       ["2026-05-23"],
        "index_name": ["PLACEHOLDER — No freight data available"],
        "value":      [None],
        "source_url": [
            "Tried: (1) FRED BDIYINDEX https://fred.stlouisfed.org/graph/fredgraph.csv?id=BDIYINDEX "
            "(2) World Bank Pink Sheet freight rows. Both returned no data."
        ],
    })


def main() -> None:
    print("=" * 60)
    print("Task C — Freight Cost Index")
    print("=" * 60)

    df = try_fred_bdi()

    if df is None:
        print("\nFRED BDI unavailable, checking Pink Sheet …")
        df = try_pink_sheet_freight()

    if df is None:
        print("\nNo freight source available — creating placeholder.")
        df = create_placeholder()

    df.to_csv(OUT_CSV, index=False)
    print(f"\nSaved → {OUT_CSV}  ({len(df)} rows)")
    if df["value"].notna().any():
        print(f"  Source: {df['index_name'].iloc[0]}")
        print(f"  Date range: {df['date'].min()} → {df['date'].max()}")
        print(f"  Value range: {df['value'].min():.1f} – {df['value'].max():.1f}")


if __name__ == "__main__":
    main()
