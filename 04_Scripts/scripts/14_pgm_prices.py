"""
14_pgm_prices.py
=================
PURPOSE : Collect monthly Palladium and Platinum prices for BS-VI
          catalytic converter cost modelling.

STRATEGY
    Platinum  — World Bank Pink Sheet (series PPLAT, monthly USD/troy oz)
    Palladium — Yahoo Finance PA=F (Palladium futures, monthly OHLC)

OUTPUT
    processed/pgm_prices_monthly.csv
        Columns: date, commodity, price_usd, unit, source
"""

from __future__ import annotations
import sys, json, datetime, subprocess
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

PINK_SHEET = PROCESSED_DATA_DIR / "worldbank_pinksheet_monthly_clean.csv"
OUT_CSV    = PROCESSED_DATA_DIR / "pgm_prices_monthly.csv"

YF_PA_URL  = "https://query1.finance.yahoo.com/v8/finance/chart/PA=F?interval=1mo&range=15y"
YF_PL_URL  = "https://query1.finance.yahoo.com/v8/finance/chart/PL=F?interval=1mo&range=15y"
YF_HEADERS = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'


def curl_json(url: str) -> dict | None:
    """Fetch JSON via curl (avoids Python SSL issues with Yahoo Finance)."""
    try:
        result = subprocess.run(
            ["curl", "-s", "--max-time", "20", "-A", YF_HEADERS, url],
            capture_output=True, text=True, check=True
        )
        return json.loads(result.stdout)
    except Exception as e:
        print(f"  curl/JSON failed: {e}")
        return None


def parse_yf_chart(data: dict, name: str) -> pd.DataFrame | None:
    """Parse Yahoo Finance chart API response to monthly dataframe."""
    try:
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        closes     = result["indicators"]["quote"][0]["close"]
        rows = []
        for ts, price in zip(timestamps, closes):
            if price is None:
                continue
            dt = datetime.datetime.utcfromtimestamp(ts)
            rows.append({
                "date":      dt.strftime("%Y-%m-01"),
                "commodity": name,
                "price_usd": round(price, 2),
                "unit":      "USD/troy oz",
                "source":    f"Yahoo Finance ({name} futures)",
            })
        df = pd.DataFrame(rows)
        df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        return df
    except Exception as e:
        print(f"  Parse error for {name}: {e}")
        return None


def load_platinum_from_pinksheet() -> pd.DataFrame | None:
    """Extract Platinum rows from World Bank Pink Sheet."""
    try:
        pink = pd.read_csv(PINK_SHEET)
        mask = pink["commodity"].str.contains(r"PLAT|PPLAT", case=False, na=False)
        rows = pink[mask].copy()
        if len(rows) == 0:
            return None

        price_col = next((c for c in rows.columns if "price" in c.lower()), None)
        if price_col is None:
            return None

        df = rows[["date", "commodity", price_col]].copy()
        df.columns = ["date", "commodity", "price_usd"]
        df["commodity"] = "Platinum"
        df["unit"]      = "USD/troy oz"
        df["source"]    = "WorldBank CMO Pink Sheet"
        df = df.dropna(subset=["price_usd"])
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        return df[["date", "commodity", "price_usd", "unit", "source"]]
    except Exception as e:
        print(f"  Pink Sheet Platinum error: {e}")
        return None


def main() -> None:
    print("=" * 60)
    print("Task B — PGM Prices (Palladium + Platinum)")
    print("=" * 60)
    records = []

    # ── Platinum: Pink Sheet ──────────────────────────────────────────────────
    print("\nStep 1: Platinum from World Bank Pink Sheet …")
    plat_df = load_platinum_from_pinksheet()
    if plat_df is not None:
        records.append(plat_df)
        print(f"  Platinum: {len(plat_df)} rows, "
              f"{plat_df['date'].min()} → {plat_df['date'].max()}")
    else:
        print("  Pink Sheet Platinum not found — skipping")

    # ── Palladium: Yahoo Finance PA=F ─────────────────────────────────────────
    print("\nStep 2: Palladium from Yahoo Finance (PA=F futures) …")
    data = curl_json(YF_PA_URL)
    if data:
        pallad_df = parse_yf_chart(data, "Palladium")
        if pallad_df is not None:
            records.append(pallad_df)
            print(f"  Palladium: {len(pallad_df)} rows, "
                  f"{pallad_df['date'].min()} → {pallad_df['date'].max()}")

    # ── Combine & save ────────────────────────────────────────────────────────
    if not records:
        print("ERROR: No PGM data fetched.")
        return

    df = pd.concat(records, ignore_index=True)
    df = df.sort_values(["commodity", "date"]).reset_index(drop=True)
    df.to_csv(OUT_CSV, index=False)

    print(f"\nSaved → {OUT_CSV}  ({len(df)} rows)")
    for comm, grp in df.groupby("commodity"):
        print(f"  {comm}: {len(grp)} rows, "
              f"{grp['date'].min()} → {grp['date'].max()}, "
              f"source={grp['source'].iloc[0]}")
    print("\nSample (last 4 rows):")
    print(df.tail(4).to_string(index=False))


if __name__ == "__main__":
    main()
