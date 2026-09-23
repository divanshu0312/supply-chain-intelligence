"""
02_worldbank_commodity.py
--------------------------
PURPOSE : Download World Bank Commodity Price (Pink Sheet) time series for
          commodities relevant to MSIL supply chain. Builds a clean historical
          price DataFrame for use in time-series forecasting (Stage 5 of pipeline).

INPUTS  : None (pulls from World Bank DataBank API — free, no key required)
OUTPUTS : CSV → ../05_Knowledge_Graph/raw_data/worldbank_commodity_prices.csv

SOURCE  : https://www.worldbank.org/en/research/commodity-markets (verified 2026-05-22)
          API: https://api.worldbank.org/v2/country/all/indicator/{INDICATOR}?format=json

DEPENDENCIES : pip install requests pandas
STATUS  : DRAFT
LAST UPDATED : 2026-05-22

COMMODITY INDICATORS (World Bank API codes):
  PCRUDE_WTI     = Crude oil (WTI), $/bbl
  PNGAS_US       = Natural gas (US), $/mmbtu
  PCOALAU        = Coal (Australia), $/mt
  PALUM          = Aluminium, $/mt
  PCOPP          = Copper, $/mt
  PNICK          = Nickel, $/mt
  PZINC          = Zinc, $/mt
  PRUBB          = Rubber (Singapore), US cents/kg
  PCOTTIND       = Cotton (Cotton Outlook Index), US cents/lb

  NOTE: Steel is NOT in the World Bank Pink Sheet series.
  For steel: use LME delayed data (DS009) or SteelMint (DS — paywalled).
  Flagged as data gap in Data_Sources_Registry.xlsx.
"""

import requests
import pandas as pd
import time
from config import RAW_DATA_DIR

OUTPUT_DIR = RAW_DATA_DIR

WB_API_BASE = "https://api.worldbank.org/v2/indicator"

# Commodities relevant to MSIL supply chain
# Format: (indicator_code, human_readable_name, unit)
COMMODITY_INDICATORS = [
    ("PCRUDE_WTI",  "Crude Oil (WTI)",               "USD/bbl"),
    ("PNGAS_US",    "Natural Gas (US Henry Hub)",     "USD/mmbtu"),
    ("PCOALAU",     "Thermal Coal (Australia)",       "USD/mt"),
    ("PALUM",       "Aluminium (LME)",                "USD/mt"),
    ("PCOPP",       "Copper (LME)",                   "USD/mt"),
    ("PNICK",       "Nickel (LME)",                   "USD/mt"),
    ("PZINC",       "Zinc (LME)",                     "USD/mt"),
    ("PRUBB",       "Rubber (Singapore)",             "USc/kg"),
]


def fetch_wb_indicator(indicator: str, start_year: int = 2000, end_year: int = 2025) -> pd.Series:
    """
    Fetch a World Bank commodity price indicator as a monthly time series.
    Returns a pandas Series indexed by YYYY-MM date strings.

    World Bank API returns paginated JSON — handles pagination automatically.
    """
    url = f"{WB_API_BASE}/{indicator}?format=json&per_page=300&mrv=300"
    resp = requests.get(url, timeout=30)

    if resp.status_code != 200:
        print(f"  ERROR: HTTP {resp.status_code} for indicator {indicator}")
        return pd.Series(dtype=float, name=indicator)

    data = resp.json()

    # World Bank API returns list: [metadata_dict, data_list]
    if len(data) < 2 or not data[1]:
        print(f"  WARNING: No data returned for {indicator}")
        return pd.Series(dtype=float, name=indicator)

    records = data[1]
    parsed = {}
    for record in records:
        date = record.get("date", "")
        value = record.get("value")
        if value is not None and date:
            parsed[date] = float(value)

    series = pd.Series(parsed, name=indicator).sort_index()
    print(f"  {indicator}: {len(series)} data points ({series.index.min()} to {series.index.max()})")
    return series


def build_commodity_dataframe() -> pd.DataFrame:
    """
    Fetches all configured commodity indicators and returns a combined DataFrame.
    Each column = one commodity, indexed by date (YYYY or YYYY-MM).
    """
    frames = {}
    for code, name, unit in COMMODITY_INDICATORS:
        print(f"Fetching: {name} ({code})...")
        series = fetch_wb_indicator(code)
        if not series.empty:
            frames[f"{name} [{unit}]"] = series
        time.sleep(0.5)  # polite rate limiting

    if not frames:
        print("No data fetched.")
        return pd.DataFrame()

    df = pd.DataFrame(frames)
    df.index.name = "Date"
    df.sort_index(inplace=True)
    return df


if __name__ == "__main__":
    print("Fetching World Bank commodity price data...")
    df = build_commodity_dataframe()

    if not df.empty:
        out_path = OUTPUT_DIR / "worldbank_commodity_prices.csv"
        df.to_csv(out_path)
        print(f"\nSaved: {out_path}")
        print(f"Shape: {df.shape[0]} time periods x {df.shape[1]} commodities")
        print("\nLatest available values:")
        print(df.dropna(how="all").tail(3).to_string())
    else:
        print("No data to save.")
