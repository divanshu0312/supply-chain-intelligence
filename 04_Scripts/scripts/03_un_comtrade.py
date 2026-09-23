"""
03_un_comtrade.py
------------------
PURPOSE : Fetch India's import trade flows from UN Comtrade Plus API for
          key HS commodity codes relevant to MSIL supply chain.
          Reveals: which countries supply India's steel, aluminium, semiconductors,
          and auto parts — essential for geographic concentration risk mapping.

INPUTS  : UN Comtrade Plus API key (free registration at comtradeplus.un.org)
          Set as environment variable: COMTRADE_API_KEY

OUTPUTS : CSV → ../05_Knowledge_Graph/raw_data/comtrade_india_imports_HSCODE.csv

SOURCE  : https://comtradeplus.un.org/ (URL verified 2026-05-22)
          API docs: https://comtradeplus.un.org/TradeFlow
          Python library: pip install comtradeapicall

DEPENDENCIES : pip install comtradeapicall pandas requests
STATUS  : DRAFT — REQUIRES API KEY (free registration)
LAST UPDATED : 2026-05-22

KEY HS CODES FOR MSIL SUPPLY CHAIN:
  HS 72   = Iron and steel
  HS 7601 = Aluminium (unwrought)
  HS 7605 = Aluminium wire
  HS 2709 = Crude petroleum oils
  HS 2711 = Petroleum gases (LPG, CNG, natural gas)
  HS 8541 = Semiconductor devices (diodes, transistors, integrated circuits)
  HS 8542 = Electronic integrated circuits
  HS 8708 = Auto parts and accessories
  HS 4002 = Synthetic rubber
  HS 3208 = Paints and varnishes (petroleum-based)

RATE LIMITS (free tier):
  500 API calls per day
  100,000 records per call
  Sufficient for our use case.
"""

import os
import pandas as pd
import requests
import time
from config import RAW_DATA_DIR

OUTPUT_DIR = RAW_DATA_DIR

# REQUIRES AUTH: Set this environment variable before running
# export COMTRADE_API_KEY="https://comtradeapi.un.org/public/v1/getComtradeReleases"
API_KEY = os.environ.get("COMTRADE_API_KEY", "")

if not API_KEY:
    print("WARNING: COMTRADE_API_KEY environment variable not set.")
    print("Register free at: https://comtradeplus.un.org/")
    print("Script will attempt without key (limited access).")

COMTRADE_API = "https://comtradeapi.un.org/data/v1/get/C/A/HS"

# HS codes to query — one API call per code
HS_CODES_OF_INTEREST = {
    "7208": "Flat-rolled steel (hot-rolled)",
    "7209": "Flat-rolled steel (cold-rolled)",
    "7601": "Aluminium unwrought",
    "8541": "Semiconductor devices",
    "8542": "Electronic integrated circuits",
    "2711": "Petroleum gases (LPG, CNG, natural gas)",
    "4002": "Synthetic rubber",
    "8708": "Auto parts and accessories",
}

INDIA_COUNTRY_CODE = "356"   # UN M49 code for India


def fetch_india_imports(hs_code: str, year: int = 2023) -> pd.DataFrame:
    """
    Fetch India's import data for a given HS code and year.

    Returns DataFrame with columns:
      period, reporterCode, partnerCode, partnerDesc,
      cmdCode, cmdDesc, flowCode, fobvalue, netWgt
    """
    params = {
        "reporterCode": INDIA_COUNTRY_CODE,
        "period": str(year),
        "flowCode": "M",          # M = Import
        "cmdCode": hs_code,
        "partnerCode": "0",       # 0 = World (all partners)
        "partner2Code": "0",
        "customsCode": "C00",
        "motCode": "0",
        "maxRecords": 500,
        "format": "JSON",
        "breakdownMode": "classic",
        "includeDesc": "True",
    }
    if API_KEY:
        params["subscription-key"] = API_KEY

    resp = requests.get(COMTRADE_API, params=params, timeout=30)

    if resp.status_code == 401:
        print(f"  AUTH ERROR: Invalid or missing API key for HS {hs_code}")
        return pd.DataFrame()
    if resp.status_code != 200:
        print(f"  HTTP {resp.status_code} for HS {hs_code}")
        return pd.DataFrame()

    data = resp.json()
    records = data.get("data", [])

    if not records:
        print(f"  No records for HS {hs_code} in {year}")
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df["hs_code"] = hs_code
    df["hs_description"] = HS_CODES_OF_INTEREST.get(hs_code, "")
    return df


def compute_concentration_risk(df: pd.DataFrame, value_col: str = "primaryValue") -> pd.DataFrame:
    """
    Compute Herfindahl-Hirschman Index (HHI) for import concentration risk.
    HHI = sum of (market_share_i)^2 across all partner countries
    HHI > 0.25 = high concentration risk (few suppliers dominate).
    HHI < 0.10 = low concentration risk (diversified supply).
    """
    if df.empty or value_col not in df.columns:
        return pd.DataFrame()

    total = df[value_col].sum()
    if total == 0:
        return pd.DataFrame()

    df = df.copy()
    df["share"] = df[value_col] / total
    hhi = (df["share"] ** 2).sum()

    summary = df.groupby("partnerDesc")[value_col].sum().sort_values(ascending=False)
    summary_df = summary.reset_index()
    summary_df.columns = ["Country", "Import_Value_USD"]
    summary_df["Share_Pct"] = (summary_df["Import_Value_USD"] / total * 100).round(2)
    summary_df["HHI"] = round(hhi, 4)
    return summary_df


if __name__ == "__main__":
    all_results = []

    for hs_code, description in HS_CODES_OF_INTEREST.items():
        print(f"\nFetching: HS {hs_code} — {description}")
        df = fetch_india_imports(hs_code, year=2022)  # 2022 = latest confirmed annual data

        if not df.empty:
            print(f"  Records returned: {len(df)}")
            risk_df = compute_concentration_risk(df)
            if not risk_df.empty:
                risk_df["hs_code"] = hs_code
                risk_df["hs_description"] = description
                all_results.append(risk_df)
                print(f"  Top 3 suppliers:")
                print(risk_df[["Country", "Share_Pct", "HHI"]].head(3).to_string(index=False))

            out_path = OUTPUT_DIR / f"comtrade_india_imports_HS{hs_code}_2022.csv"
            df.to_csv(out_path, index=False)

        time.sleep(1)   # respect rate limits

    if all_results:
        combined = pd.concat(all_results, ignore_index=True)
        combined_path = OUTPUT_DIR / "comtrade_concentration_risk_summary.csv"
        combined.to_csv(combined_path, index=False)
        print(f"\nConcentration risk summary saved: {combined_path}")
