"""
06_process_worldbank_pinksheet.py
---------------------------------
STATUS  : TESTED-LOCAL
PURPOSE : Convert the downloaded World Bank Pink Sheet workbook into clean,
          model-ready CSV files for MSIL supply-chain risk analysis.

INPUT   : 05_Knowledge_Graph/raw_data/worldbank_CMO_monthly_prices.xlsx
OUTPUTS : 05_Knowledge_Graph/processed/worldbank_pinksheet_monthly_clean.csv
          05_Knowledge_Graph/processed/worldbank_pinksheet_msil_focus.csv

NOTES   : Uses the local workbook already present in the project. No network
          access is required.
"""

import pandas as pd
import json
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR


INPUT_FILE = RAW_DATA_DIR / "worldbank_CMO_monthly_prices.xlsx"
FULL_OUTPUT = PROCESSED_DATA_DIR / "worldbank_pinksheet_monthly_clean.csv"
FOCUS_OUTPUT = PROCESSED_DATA_DIR / "worldbank_pinksheet_msil_focus.csv"
METADATA_OUTPUT = PROCESSED_DATA_DIR / "worldbank_pinksheet_metadata.json"

MSIL_FOCUS_COMMODITIES = [
    "Crude oil, average",
    "Crude oil, Brent",
    "Crude oil, Dubai",
    "Crude oil, WTI",
    "Natural gas, US",
    "Natural gas, Europe",
    "Liquefied natural gas, Japan",
    "Natural gas index",
    "Coal, Australian",
    "Coal, South African **",
    "Rubber, TSR20 **",
    "Rubber, RSS3",
    "Aluminum",
    "Iron ore, cfr spot",
    "Copper",
    "Lead",
    "Tin",
    "Nickel",
    "Zinc",
]


def parse_month(value: str):
    """Parse World Bank month codes like 2024M12 into pandas timestamps."""
    if not isinstance(value, str) or "M" not in value:
        return pd.NaT
    year, month = value.split("M", 1)
    return pd.to_datetime(f"{year}-{month}-01", errors="coerce")


def load_monthly_prices() -> pd.DataFrame:
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Missing input workbook: {INPUT_FILE}")

    raw = pd.read_excel(INPUT_FILE, sheet_name="Monthly Prices", header=None)
    workbook_note = str(raw.iloc[3, 0]) if raw.shape[0] > 3 else ""
    names = raw.iloc[4].tolist()
    units = raw.iloc[5].tolist()
    data = raw.iloc[6:].copy()
    data.columns = ["period"] + names[1:]

    data["date"] = data["period"].apply(parse_month)
    data = data.dropna(subset=["date"]).drop(columns=["period"])

    # Convert World Bank's ellipsis placeholders to missing numeric values.
    for col in data.columns:
        if col != "date":
            data[col] = pd.to_numeric(data[col].replace({"…": None, "...": None}), errors="coerce")

    unit_lookup = {name: unit for name, unit in zip(names[1:], units[1:])}
    data.attrs["unit_lookup"] = unit_lookup
    data.attrs["workbook_note"] = workbook_note
    return data


def build_long_format(df: pd.DataFrame) -> pd.DataFrame:
    unit_lookup = df.attrs.get("unit_lookup", {})
    long_df = df.melt(id_vars=["date"], var_name="commodity", value_name="price")
    long_df = long_df.dropna(subset=["price"])
    long_df["unit"] = long_df["commodity"].map(unit_lookup)
    long_df["source"] = "World Bank Pink Sheet"
    return long_df.sort_values(["commodity", "date"]).reset_index(drop=True)


def add_risk_features(long_df: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for commodity, group in long_df.groupby("commodity", sort=False):
        group = group.sort_values("date").copy()
        group["mom_change_pct"] = group["price"].pct_change() * 100
        group["yoy_change_pct"] = group["price"].pct_change(12) * 100
        group["rolling_3m_avg"] = group["price"].rolling(3).mean()
        group["rolling_12m_volatility_pct"] = group["mom_change_pct"].rolling(12).std()
        frames.append(group)
    return pd.concat(frames, ignore_index=True)


def main():
    print(f"Reading: {INPUT_FILE}")
    wide = load_monthly_prices()
    long_df = build_long_format(wide)
    long_df = add_risk_features(long_df)

    long_df.to_csv(FULL_OUTPUT, index=False)
    print(f"Saved full clean dataset: {FULL_OUTPUT} ({len(long_df):,} rows)")

    focus = long_df[long_df["commodity"].isin(MSIL_FOCUS_COMMODITIES)].copy()
    focus.to_csv(FOCUS_OUTPUT, index=False)
    print(f"Saved MSIL focus dataset: {FOCUS_OUTPUT} ({len(focus):,} rows)")

    metadata = {
        "source": "World Bank Commodity Price Data (Pink Sheet)",
        "input_file": str(INPUT_FILE),
        "workbook_note": wide.attrs.get("workbook_note", ""),
        "processed_on": pd.Timestamp.today().date().isoformat(),
        "min_date": long_df["date"].min().date().isoformat(),
        "max_date": long_df["date"].max().date().isoformat(),
        "row_count": int(len(long_df)),
        "focus_row_count": int(len(focus)),
        "recency_caveat": "Use latest available workbook/API before any live business decision.",
    }
    METADATA_OUTPUT.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved metadata: {METADATA_OUTPUT}")

    latest = (
        focus.sort_values("date")
        .groupby("commodity", as_index=False)
        .tail(1)
        [["commodity", "date", "price", "unit", "mom_change_pct", "yoy_change_pct"]]
        .sort_values("commodity")
    )
    print("\nLatest MSIL-focus commodity values:")
    print(latest.to_string(index=False))


if __name__ == "__main__":
    main()
