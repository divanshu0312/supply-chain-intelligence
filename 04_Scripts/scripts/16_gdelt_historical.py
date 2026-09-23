"""
16_gdelt_historical.py
=======================
PURPOSE : Download GDELT 2.0 event files for Jan 2020 – May 22, 2026.
          Filters to supply-chain-relevant countries and India events.
          Designed for monthly batching with resume capability.

SOURCE  : GDELT 2.0 master file list
          http://data.gdeltproject.org/gdeltv2/masterfilelist.txt
          Each line = URL to a 15-minute zipped CSV (GKG or event file)

OUTPUT
    raw_data/gdelt_events_2020_2026.csv   — filtered event rows
    raw_data/gdelt_progress.json          — month-level resume state

USAGE
    python "04_Scripts/scripts/16_gdelt_historical.py"          # full run (slow)
    python "04_Scripts/scripts/16_gdelt_historical.py" 2020 2021 # run 2020–2021 only
"""

from __future__ import annotations
import csv, gzip, io, json, sys, time, zipfile
from pathlib import Path
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR

OUT_CSV      = RAW_DATA_DIR / "gdelt_events_2020_2026.csv"
PROGRESS_JSON = RAW_DATA_DIR / "gdelt_progress.json"
MASTER_URL   = "http://data.gdeltproject.org/gdeltv2/masterfilelist.txt"
HEADERS      = {"User-Agent": "Mozilla/5.0"}

# Countries to keep
KEEP_COUNTRIES = {"IND", "JPN", "CHN", "USA", "RUS", "IRN", "ARE", "SAU", "KOR", "DEU"}

# GDELT 2.0 event file column indices (0-based; 61 columns total in v2)
# Column map: http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf
COL_MAP = {
    0:  "GLOBALEVENTID",
    1:  "SQLDATE",
    5:  "Actor1Name",
    7:  "Actor1CountryCode",
    15: "Actor2Name",
    17: "Actor2CountryCode",
    26: "EventCode",
    27: "EventBaseCode",
    30: "GoldsteinScale",
    31: "NumArticles",
    34: "AvgTone",
    39: "ActionGeo_CountryCode",
    40: "ActionGeo_FullName",
    57: "SOURCEURL",
}
KEEP_COLS = list(COL_MAP.values())


def load_progress() -> dict:
    if PROGRESS_JSON.exists():
        return json.loads(PROGRESS_JSON.read_text())
    return {}


def save_progress(state: dict) -> None:
    PROGRESS_JSON.write_text(json.dumps(state, indent=2))


def fetch_master_list() -> list[str]:
    """Download master file list and return all event CSV.zip URLs."""
    print("  Fetching GDELT master file list …")
    r = requests.get(MASTER_URL, headers=HEADERS, timeout=120)
    r.raise_for_status()
    lines = r.text.strip().split("\n")
    # Each line: "size hash url"
    urls = []
    for line in lines:
        parts = line.strip().split()
        if len(parts) >= 3:
            url = parts[2]
            # Event export files end with .export.CSV.zip (not .gkg.csv.zip or .mentions.csv.zip)
            if url.endswith(".export.CSV.zip"):
                urls.append(url)
    print(f"  Found {len(urls):,} event file URLs in master list")
    return urls


def filter_urls_by_date(urls: list[str], start_yyyymmdd: str, end_yyyymmdd: str) -> dict[str, list[str]]:
    """Group URLs by YYYY-MM that fall within [start, end] range.
    URL format: .../gdeltv2/20200101000000.export.CSV.zip
    """
    by_month: dict[str, list[str]] = {}
    for url in urls:
        fname = Path(url).name
        ts = fname[:8]  # YYYYMMDD
        if start_yyyymmdd <= ts <= end_yyyymmdd:
            ym = fname[:6]  # YYYYMM
            by_month.setdefault(ym, []).append(url)
    return by_month


def process_zip_url(url: str) -> pd.DataFrame | None:
    """Download one GDELT zip, extract, filter rows, return DataFrame."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=60)
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            csvname = z.namelist()[0]
            with z.open(csvname) as f:
                rows = []
                reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"),
                                    delimiter="\t")
                for row in reader:
                    if len(row) <= max(COL_MAP.keys()):
                        continue
                    ac1 = row[7]
                    ac2 = row[17]
                    geo = row[39]
                    if not (ac1 in KEEP_COUNTRIES or ac2 in KEEP_COUNTRIES or geo == "IN"):
                        continue
                    rows.append({v: row[k] for k, v in COL_MAP.items()})
                if not rows:
                    return None
                return pd.DataFrame(rows)
    except Exception:
        return None


def process_month(ym: str, urls: list[str], progress: dict) -> int:
    """Download and filter all 15-min files for one month. Returns rows added."""
    total_rows = 0
    first_write = not OUT_CSV.exists()

    for i, url in enumerate(urls):
        df = process_zip_url(url)
        if df is not None and len(df) > 0:
            df.to_csv(OUT_CSV, mode="a", index=False, header=first_write)
            first_write = False
            total_rows += len(df)
        time.sleep(0.5)

    return total_rows


def main() -> None:
    print("=" * 60)
    print("Task D — GDELT Historical Events 2020–2026")
    print("=" * 60)

    # Parse optional year range from CLI args
    year_range = None
    if len(sys.argv) == 3:
        year_range = (int(sys.argv[1]), int(sys.argv[2]))
        print(f"  Year range: {year_range[0]}–{year_range[1]}")

    progress = load_progress()

    # 1. Fetch master list
    print("\nStep 1: Fetching GDELT master file list …")
    urls = fetch_master_list()

    # 2. Filter to 2020-01-01 → 2026-05-22
    print("\nStep 2: Filtering URLs by date range 2020-01-01 → 2026-05-22 …")
    by_month = filter_urls_by_date(urls, "20200101", "20260522")
    months   = sorted(by_month.keys())
    print(f"  {len(months)} months found, {sum(len(v) for v in by_month.values()):,} files total")

    # Apply year filter if CLI args given
    if year_range:
        start_ym = f"{year_range[0]}01"
        end_ym   = f"{year_range[1]}12"
        months   = [m for m in months if start_ym <= m <= end_ym]
        print(f"  After year filter: {len(months)} months")

    # 3. Process month by month
    print("\nStep 3: Processing month by month …")
    grand_total = 0
    for ym in months:
        if progress.get(ym) == "done":
            rows_in_month = progress.get(f"{ym}_rows", 0)
            print(f"  SKIP (already done): {ym[:4]}-{ym[4:]} — {rows_in_month} rows")
            grand_total += rows_in_month
            continue

        files = by_month[ym]
        print(f"  Processing {ym[:4]}-{ym[4:]} ({len(files)} files) …", end="", flush=True)
        added = process_month(ym, files, progress)
        grand_total += added
        progress[ym] = "done"
        progress[f"{ym}_rows"] = added
        save_progress(progress)
        print(f" +{added} rows  (total so far: {grand_total:,})")

    # 4. Summary
    print(f"\n{'='*60}")
    print(f"Total rows written: {grand_total:,}")
    if OUT_CSV.exists():
        df = pd.read_csv(OUT_CSV, nrows=0)
        print(f"Output columns: {df.columns.tolist()}")
        # Count total rows without loading full file
        with open(OUT_CSV) as f:
            nrows = sum(1 for _ in f) - 1
        print(f"Total rows in file: {nrows:,}")
    print(f"\nResume state saved to: {PROGRESS_JSON}")
    print("To continue later, run again — already-processed months will be skipped.")


if __name__ == "__main__":
    main()
