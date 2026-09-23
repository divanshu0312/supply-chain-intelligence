"""
04_mcx_merge.py
===============
PURPOSE : Merge all per-year MCX .xls files into one clean CSV per commodity.
          Run after 05_mcx_selenium_download.py has finished.

USAGE
    python "04_Scripts/scripts/04_mcx_merge.py"

INPUT
    05_Knowledge_Graph/raw_data/mcx/*.xls  (or .xlsx / .csv)
    Filename pattern: mcx_{commodity}_{year}.xls
    e.g. mcx_crudeoil_2015.xls, mcx_naturalgas_2022.xls

OUTPUT
    05_Knowledge_Graph/raw_data/mcx/clean/mcx_{commodity}_2015_2026.csv
    One file per commodity — sorted by date, duplicates dropped.

COLUMN NORMALISATION
    MCX Monthwise exports have columns like "Traded Contract(Lots)", "Total Value (Lacs)".
    COL_MAP below maps all known MCX column name variants to standard names.
    Since Monthwise reports have no date column, a synthetic date is built from
    Month + Year columns (always set to the 1st of the month).

DATA TYPE NOTE
    Output columns are monthly aggregates (volume, turnover), NOT prices.
    There is no Open/High/Low/Close/Settlement in Monthwise exports.
    KEEP_COLS includes price columns for forward-compatibility if MCX export
    format changes to include them.

KNOWN CAVEATS
    - crudeoil 2020–2022 used the full CRUDEOIL contract (not CRUDEOILM mini).
      Volume/turnover figures for those years are on a different contract size
      and should not be directly compared with other years.
    - crudeoil 2023 has only 10 rows (2 months missing from MCX's system).

DEPENDENCIES : pip install pandas
"""

import os, re, glob
import pandas as pd
from pathlib import Path
from collections import defaultdict

BASE_DIR = Path(__file__).resolve().parents[2]
MCX_RAW  = BASE_DIR / "05_Knowledge_Graph" / "raw_data" / "mcx"
MCX_OUT  = MCX_RAW / "clean"
MCX_OUT.mkdir(parents=True, exist_ok=True)

# Known MCX column name variants -> normalised names
COL_MAP = {
    "date": "date", "trade date": "date", "expiry date": "expiry_date",
    "month": "month", "year": "year",
    "open": "open", "open price": "open",
    "high": "high", "high price": "high",
    "low": "low",  "low price": "low",
    "close": "close", "close price": "close", "ltp": "close",
    "prev. close": "prev_close", "previous close": "prev_close",
    "settlement price": "settlement",
    "volume": "volume_lots", "volume (lots)": "volume_lots",
    "no. of lots": "volume_lots", "lots": "volume_lots",
    "value (lacs)": "value_lacs", "turnover (lacs)": "value_lacs",
    "open interest": "open_interest", "open interest (lots)": "open_interest",
    "instrument": "instrument", "instrument type": "instrument",
    "symbol": "symbol", "contract": "symbol", "expiry": "expiry_date",
    "commodity": "symbol",
    "traded contract(lots)": "volume_lots",
    "total value (lacs)": "value_lacs",
    "avg daily turnover (lacs)": "avg_daily_turnover_lacs",
}
KEEP_COLS = ["date","month","year","open","high","low","close","settlement",
             "volume_lots","value_lacs","avg_daily_turnover_lacs",
             "open_interest","symbol","expiry_date"]

MONTH_LOOKUP = {
    "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04",
    "MAY": "05", "JUN": "06", "JUL": "07", "AUG": "08",
    "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12",
}

def normalise_df(df):
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.rename(columns={k: v for k, v in COL_MAP.items() if k in df.columns})
    present = [c for c in KEEP_COLS if c in df.columns]
    df = df[present].copy()
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")
        df = df.dropna(subset=["date"])
    elif {"month", "year"}.issubset(df.columns):
        month = df["month"].astype(str).str[:3].str.upper().map(MONTH_LOOKUP)
        year = pd.to_numeric(df["year"], errors="coerce").astype("Int64").astype(str)
        df["date"] = pd.to_datetime(year + "-" + month + "-01", errors="coerce")
        df = df.dropna(subset=["date"])
    elif "year" in df.columns:
        year = pd.to_numeric(df["year"], errors="coerce").astype("Int64").astype(str)
        df["date"] = pd.to_datetime(year + "-01-01", errors="coerce")
        df = df.dropna(subset=["date"])
    for col in ["open","high","low","close","settlement","volume_lots","value_lacs","avg_daily_turnover_lacs","open_interest"]:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col].astype(str).str.replace(",","").str.strip(), errors="coerce")
    df = df[[c for c in KEEP_COLS if c in df.columns] + (["date"] if "date" in df.columns and "date" not in KEEP_COLS else [])]
    return df

def infer_commodity(filename):
    name = Path(filename).stem.lower()
    m = re.match(r"mcx[_\-]?(.+?)[_\-]?\d{4}$", name)
    if m:
        return m.group(1).strip("_-")
    return name

def merge_commodity(files, commodity):
    frames = []
    for f in sorted(files):
        try:
            suffix = Path(f).suffix.lower()
            if suffix in [".xls", ".xlsx"]:
                tables = pd.read_html(f)
                if not tables:
                    print(f"    WARN: {Path(f).name} -> no HTML tables found.")
                    continue
                df = max(tables, key=len)
            else:
                for skip in [0,1,2,3]:
                    try:
                        df = pd.read_csv(f, skiprows=skip, encoding="utf-8-sig")
                        if len(df.columns) >= 4:
                            break
                    except Exception:
                        continue
            df = normalise_df(df)
            if len(df) > 0:
                frames.append(df)
                print(f"    Loaded {Path(f).name}: {len(df)} rows")
            else:
                print(f"    WARN: {Path(f).name} -> 0 rows after parse. Check format.")
        except Exception as e:
            print(f"    ERROR {Path(f).name}: {e}")
    if not frames:
        return pd.DataFrame()
    merged = pd.concat(frames, ignore_index=True)
    if "date" in merged.columns:
        merged = merged.sort_values("date").reset_index(drop=True)
        dup_cols = ["date"] + [c for c in ["close","settlement"] if c in merged.columns]
        merged = merged.drop_duplicates(subset=dup_cols, keep="last")
    return merged

def main():
    input_files = []
    for pattern in ["*.csv", "*.xls", "*.xlsx"]:
        input_files.extend(glob.glob(str(MCX_RAW / pattern)))
    if not input_files:
        print(f"\nNo CSV files found in:\n  {MCX_RAW}")
        print("\nDrop MCX Detail Report downloads there (named mcx_crudeoil_2015.xls etc.) and re-run.")
        return
    groups = defaultdict(list)
    for f in input_files:
        groups[infer_commodity(f)].append(f)
    print(f"Found {len(input_files)} files across {len(groups)} commodities:")
    for comm, files in groups.items():
        print(f"  {comm}: {len(files)} file(s)")
    summary = []
    for commodity, files in sorted(groups.items()):
        print(f"\nMerging '{commodity}'...")
        df = merge_commodity(files, commodity)
        if df.empty:
            print(f"  No data merged for {commodity}"); continue
        out = MCX_OUT / f"mcx_{commodity}_2015_2026.csv"
        df.to_csv(out, index=False)
        dr = ""
        if "date" in df.columns and len(df):
            dr = f"{df['date'].min().date()} to {df['date'].max().date()}"
        print(f"  Saved: {out.name}  |  {len(df)} rows  |  {dr}")
        summary.append({"commodity": commodity, "rows": len(df), "range": dr})
    print("\n" + "="*55)
    print("MERGE SUMMARY")
    print("="*55)
    for s in summary:
        print(f"  {s['commodity']:20s}  {s['rows']:>6} rows   {s['range']}")
    print(f"\nClean files in: {MCX_OUT}")

if __name__ == "__main__":
    main()
