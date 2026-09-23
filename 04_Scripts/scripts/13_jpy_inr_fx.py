"""
13_jpy_inr_fx.py
=================
PURPOSE : Compute JPY/INR cross rate from FRED DEXJPUS (JPY/USD) and
          DEXINUS (INR/USD) daily series.  Suzuki royalties are invoiced in
          JPY, so jpy_inr is the key currency exposure for MSIL.

OUTPUTS
    raw_data/jpy_usd_daily_fred.csv    — raw FRED download
    processed/jpy_inr_2015_2026.csv    — merged cross-rate (2015-01-01 onwards)
        Columns: date, inr_per_usd, jpy_per_usd, jpy_inr
"""

from __future__ import annotations
import sys
import os
from pathlib import Path
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

FRED_JPY_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXJPUS"
JPY_RAW      = RAW_DATA_DIR / "jpy_usd_daily_fred.csv"
INR_RAW      = RAW_DATA_DIR / "rbi_inr_usd_daily_fred.csv"
OUT_CSV      = PROCESSED_DATA_DIR / "jpy_inr_2015_2026.csv"

HEADERS = {"User-Agent": "Mozilla/5.0"}


def download_fred(url: str, dest: Path) -> None:
    print(f"  Downloading {url} …")
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    dest.write_bytes(r.content)
    print(f"  Saved → {dest.name}  ({dest.stat().st_size:,} bytes)")


def main() -> None:
    print("=" * 60)
    print("Task A — JPY/INR FX cross-rate (FRED DEXJPUS × DEXINUS)")
    print("=" * 60)

    # 1. Download JPY/USD
    force_refresh = os.environ.get("MSIL_FORCE_REFRESH", "0") == "1"
    if force_refresh or not JPY_RAW.exists():
        download_fred(FRED_JPY_URL, JPY_RAW)
    else:
        print(f"  Cache hit: {JPY_RAW.name} already exists")

    # 2. Load both FRED series
    inr = pd.read_csv(INR_RAW, na_values=[".", ""])
    jpy = pd.read_csv(JPY_RAW, na_values=[".", ""])

    inr.columns = ["date", "inr_per_usd"]
    jpy.columns = ["date", "jpy_per_usd"]

    inr["date"] = pd.to_datetime(inr["date"])
    jpy["date"] = pd.to_datetime(jpy["date"])

    # 3. Merge & filter
    df = inr.merge(jpy, on="date", how="inner")
    df = df[df["date"] >= "2015-01-01"]
    df = df.dropna(subset=["inr_per_usd", "jpy_per_usd"])

    # 4. Compute cross-rate: 1 JPY = (INR/USD) / (JPY/USD) INR
    df["jpy_inr"] = (df["inr_per_usd"] / df["jpy_per_usd"]).round(6)
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    df = df[["date", "inr_per_usd", "jpy_per_usd", "jpy_inr"]]
    df.to_csv(OUT_CSV, index=False)

    print(f"\nSaved → {OUT_CSV}  ({len(df):,} rows)")
    print(f"  Date range  : {df['date'].min()} → {df['date'].max()}")
    print(f"  jpy_inr range: {df['jpy_inr'].min():.4f} – {df['jpy_inr'].max():.4f}")
    print("\nFirst 3 rows:")
    print(df.head(3).to_string(index=False))


if __name__ == "__main__":
    main()
