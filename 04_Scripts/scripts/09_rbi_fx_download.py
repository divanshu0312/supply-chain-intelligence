"""
09_rbi_fx_download.py
=====================
PURPOSE : Download daily USD/INR exchange rate data for MSIL import cost modelling.

SOURCE  : Yahoo Finance public API (ticker: USDINR=X)
          Authoritative source: RBI (www.rbi.org.in/Scripts/ReferenceRateArchive.aspx)
          but requires ASP.NET session — not automatable headless.

USAGE
    python "04_Scripts/scripts/09_rbi_fx_download.py"

OUTPUT
    processed/rbi_fx_usdinr_daily.csv
    Columns: date, open, high, low, close, volume
    Range  : ~10 years back from today (Yahoo Finance limit)

LIMITATIONS
    - Yahoo Finance is not an official RBI source; rates may differ slightly from
      RBI reference rates (typically within ±0.1%).
    - Yahoo does not provide pre-2016 daily data via 10y range parameter.
    - For pre-2016 data, download manually from RBI Reference Rate Archive:
      https://www.rbi.org.in/Scripts/ReferenceRateArchive.aspx
    - USD/INR rates are used to convert MCX INR-denominated commodity prices to
      USD equivalents and to compute import cost sensitivity.

"""

from __future__ import annotations
import pandas as pd
import yfinance as yf
from config import PROCESSED_DATA_DIR

OUTPUT_FILE = PROCESSED_DATA_DIR / "rbi_fx_usdinr_daily.csv"


def fetch_usdinr() -> pd.DataFrame:
    ticker = yf.Ticker("USDINR=X")
    df = ticker.history(period="10y", interval="1d")
    df = df.reset_index()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    df = df.rename(columns={"Date": "date", "Open": "open", "High": "high",
                             "Low": "low", "Close": "close", "Volume": "volume"})
    df = df[["date", "open", "high", "low", "close", "volume"]]
    df = df.dropna(subset=["close"])
    return df


def main():
    print("Downloading USD/INR daily rates from Yahoo Finance...")
    df = fetch_usdinr()

    date_min = df["date"].min().date()
    date_max = df["date"].max().date()
    latest_close = df["close"].iloc[-1]

    print(f"  Rows: {len(df):,}")
    print(f"  Range: {date_min} to {date_max}")
    print(f"  Latest close: {latest_close:.4f} INR/USD")

    df.to_csv(OUTPUT_FILE, index=False)
    print(f"Saved: {OUTPUT_FILE}")

    print()
    print("NOTE: Yahoo Finance 10y range starts ~May 2016.")
    print("For Jan 2015 – May 2016, download manually from:")
    print("  https://www.rbi.org.in/Scripts/ReferenceRateArchive.aspx")
    print("  Currency: USD | From: 01/01/2015 | To: 31/05/2016 | Export to Excel")


if __name__ == "__main__":
    main()
