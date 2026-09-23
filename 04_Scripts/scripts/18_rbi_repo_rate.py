"""
18_rbi_repo_rate.py
====================
PURPOSE : Download RBI repo rate proxy (monetary policy / credit cost signal).

STRATEGY
  Try FRED series in order:
  1. INDIRLTLT01STM — India long-term interest rate (monthly)
  2. INTDSRINM193N  — India discount rate

OUTPUT
    processed/rbi_repo_rate.csv
        Columns: date, rate_pct, series_id, source
"""

from __future__ import annotations
import sys
import os
from pathlib import Path
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

FRED_SERIES = [
    ("INDIRLTLT01STM", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDIRLTLT01STM"),
    ("INTDSRINM193N",  "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INTDSRINM193N"),
]
OUT_CSV  = PROCESSED_DATA_DIR / "rbi_repo_rate.csv"
HEADERS  = {"User-Agent": "Mozilla/5.0"}


def try_fred(series_id: str, url: str) -> pd.DataFrame | None:
    import subprocess
    print(f"  Trying FRED {series_id}: {url}")
    try:
        raw_path = RAW_DATA_DIR / f"fred_{series_id.lower()}.csv"
        force_refresh = os.environ.get("MSIL_FORCE_REFRESH", "0") == "1"
        if force_refresh or not raw_path.exists():
            result = subprocess.run(
                ["curl", "-s", "--max-time", "20", "-A", "Mozilla/5.0", url],
                capture_output=True, text=True, check=True
            )
            if result.stdout.strip().startswith("<!"):
                print(f"  {series_id}: not available (HTML response)")
                return None
            raw_path.write_text(result.stdout)
        df = pd.read_csv(raw_path, na_values=[".", ""])
        df.columns = ["date", "rate_pct"]
        df = df.dropna(subset=["rate_pct"])
        if len(df) == 0:
            print(f"  {series_id}: empty after NA drop")
            return None
        df["date"] = pd.to_datetime(df["date"])
        df = df[df["date"] >= "2015-01-01"]
        df["date"] = df["date"].dt.strftime("%Y-%m-%d")
        df["series_id"] = series_id
        df["source"] = f"FRED — {url}"
        df = df[["date", "rate_pct", "series_id", "source"]]
        print(f"  {series_id}: {len(df)} rows, "
              f"{df['date'].min()} → {df['date'].max()}, "
              f"latest: {df['rate_pct'].iloc[-1]:.2f}%")
        return df
    except Exception as e:
        print(f"  {series_id} failed: {e}")
        return None


def main() -> None:
    print("=" * 60)
    print("Task F — RBI Repo Rate Proxy (FRED)")
    print("=" * 60)

    df = None
    for series_id, url in FRED_SERIES:
        df = try_fred(series_id, url)
        if df is not None:
            break

    if df is None:
        print("\nAll FRED series failed — creating placeholder.")
        df = pd.DataFrame({
            "date":      ["2026-05-23"],
            "rate_pct":  [None],
            "series_id": ["PLACEHOLDER"],
            "source":    ["FRED INDIRLTLT01STM and INTDSRINM193N both failed"],
        })

    df.to_csv(OUT_CSV, index=False)
    print(f"\nSaved → {OUT_CSV}  ({len(df)} rows)")
    if df["rate_pct"].notna().any():
        print(f"  Series used: {df['series_id'].iloc[0]}")
        print(f"  Date range: {df['date'].min()} → {df['date'].max()}")
        print(f"  Latest rate: {df['rate_pct'].iloc[-1]:.2f}%")


if __name__ == "__main__":
    main()
