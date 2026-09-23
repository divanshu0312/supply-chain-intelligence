"""
10_ppac_fuel_prices.py
======================
PURPOSE : Parse the PPAC daily retail fuel price PDF and save as structured CSV.
          PPAC publishes one PDF ("Daily Price MS/HSD Metro") that contains the full
          historical series from 16-Jun-2017 to today, updated daily.

INPUTS  : Downloads the latest daily PDF from PPAC automatically.
          Fallback: /tmp/ppac_daily_sample.pdf if download fails.

OUTPUTS : processed/ppac_retail_fuel_prices.csv
          Columns: date, petrol_delhi, petrol_mumbai, petrol_chennai, petrol_kolkata,
                   diesel_delhi, diesel_mumbai, diesel_chennai, diesel_kolkata

SOURCE  : PPAC (Petroleum Planning & Analysis Cell), Govt of India
          Page: https://ppac.gov.in/retail-selling-price-rsp-of-petrol-diesel-and-domestic-lpg/
                rsp-of-petrol-and-diesel-in-metro-cities-since-16-6-2017
          PDF pattern: ppac.gov.in/uploads/page-images/*_PP_9_a_DailyPriceMSHSD_Metro_{DD.MM.YYYY}.pdf

LIMITATIONS
    - Historical data starts 16-Jun-2017 (PPAC did not publish daily series before dynamic pricing).
    - PDF contains two side-by-side tables (petrol + diesel); pdfplumber reads column values
      with digit-spacing artefacts in older rows (e.g., "9 8.64" → "98.64"). The fix_price()
      function removes embedded spaces within numeric strings.
    - Re-run this script to refresh the dataset as PPAC updates the PDF daily.

"""

from __future__ import annotations
import re, datetime
import pandas as pd
import pdfplumber
import urllib.request
from pathlib import Path
from config import PROCESSED_DATA_DIR, RAW_DATA_DIR

RAW_DIR    = RAW_DATA_DIR / "ppac"
RAW_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_CSV = PROCESSED_DATA_DIR / "ppac_retail_fuel_prices.csv"

PPAC_PAGE_URL = (
    "https://ppac.gov.in/retail-selling-price-rsp-of-petrol-diesel-and-domestic-lpg/"
    "rsp-of-petrol-and-diesel-in-metro-cities-since-16-6-2017"
)


def find_pdf_url() -> str | None:
    """Scrape the PPAC page for the current daily price PDF URL."""
    try:
        import urllib.request as req
        r = req.urlopen(PPAC_PAGE_URL, timeout=20)
        html = r.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"  Could not fetch PPAC page: {e}")
        return None
    # Match upload URL pattern for daily metro prices
    pattern = r"https://ppac\.gov\.in/uploads/page-images/[^\s\"'>]+DailyPriceMSHSD_Metro[^\s\"'>]*\.pdf"
    matches = re.findall(pattern, html)
    return matches[0] if matches else None


def download_pdf() -> Path:
    today_str = datetime.date.today().strftime("%d.%m.%Y")
    local_path = RAW_DIR / f"ppac_daily_metro_{today_str}.pdf"
    if local_path.exists():
        print(f"  Using cached PDF: {local_path.name}")
        return local_path

    pdf_url = find_pdf_url()
    if not pdf_url:
        # Use most recently downloaded PDF in raw data dir
        existing = sorted(RAW_DIR.glob("ppac_daily_metro_*.pdf"))
        if existing:
            fallback = existing[-1]
            print(f"  Using cached PDF (SSL fallback): {fallback.name}")
            return fallback
        raise RuntimeError("Could not find PPAC PDF URL and no cached file exists. "
                           "Download manually from PPAC and save to raw_data/ppac/.")

    print(f"  Downloading: {pdf_url}")
    urllib.request.urlretrieve(pdf_url, local_path)
    print(f"  Saved to: {local_path}")
    return local_path


def fix_price(val: str | None) -> float | None:
    """Fix digit-spacing artefacts from pdfplumber (e.g., '9 8.64' → '98.64')."""
    if val is None:
        return None
    cleaned = re.sub(r"(\d)\s+(\d)", r"\1\2", str(val)).strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_date(val: str | None) -> datetime.date | None:
    if not val:
        return None
    val = val.strip()
    for fmt in ["%d-%b-%y", "%d-%m-%Y", "%d/%m/%Y"]:
        try:
            return datetime.datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def extract_prices(pdf_path: Path) -> pd.DataFrame:
    records = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages):
            tables = page.extract_tables()
            if not tables:
                continue
            for table in tables:
                for row in table:
                    if not row or len(row) < 12:
                        continue
                    # Column layout: [_, date_petrol, delhi_p, mum_p, che_p, kol_p, _, date_diesel, delhi_d, mum_d, che_d, kol_d, _]
                    date_p  = parse_date(row[1])
                    date_d  = parse_date(row[7])
                    if date_p is None and date_d is None:
                        continue
                    date = date_p or date_d
                    record = {
                        "date":            date,
                        "petrol_delhi":    fix_price(row[2]),
                        "petrol_mumbai":   fix_price(row[3]),
                        "petrol_chennai":  fix_price(row[4]),
                        "petrol_kolkata":  fix_price(row[5]),
                        "diesel_delhi":    fix_price(row[8]),
                        "diesel_mumbai":   fix_price(row[9]),
                        "diesel_chennai":  fix_price(row[10]),
                        "diesel_kolkata":  fix_price(row[11]),
                    }
                    # Skip header rows (where prices are all None)
                    if all(v is None for k, v in record.items() if k != "date"):
                        continue
                    records.append(record)

    df = pd.DataFrame(records)
    df = df.dropna(subset=["date"])
    df = df.drop_duplicates(subset=["date"])
    df = df.sort_values("date").reset_index(drop=True)
    return df


def main():
    print("PPAC Retail Fuel Prices — Downloader and Parser")
    print()

    pdf_path = download_pdf()
    print(f"Parsing {pdf_path.name} ...")

    df = extract_prices(pdf_path)

    if df.empty:
        print("ERROR: No data extracted from PDF.")
        return

    print(f"  Rows extracted: {len(df):,}")
    print(f"  Date range: {df['date'].min()} to {df['date'].max()}")
    print(f"  Latest petrol (Delhi): ₹{df['petrol_delhi'].iloc[-1]:.2f}/L")
    print(f"  Latest diesel (Delhi): ₹{df['diesel_delhi'].iloc[-1]:.2f}/L")

    df.to_csv(OUTPUT_CSV, index=False)
    print(f"Saved: {OUTPUT_CSV}")

    print()
    print("Sample (last 5 rows):")
    print(df.tail(5).to_string(index=False))


if __name__ == "__main__":
    main()
