"""
12_fada_retail_data.py
======================
PURPOSE : Scrape FADA monthly press release PDFs, extract Maruti Suzuki PV retail units
          and total industry PV retail units, and save as structured CSV.

SOURCE  : FADA (Federation of Automobile Dealers Associations)
          Press release listing: https://fada.in/press-release-list.php
          PDFs: https://fada.in/images/press-release/{filename}

USAGE
    python "04_Scripts/scripts/12_fada_retail_data.py"

OUTPUTS
    raw_data/fada_retail_raw_pdfs/  — one PDF per monthly press release
    processed/fada_msil_retail_monthly.csv — tidy format:
        month, year, date, msil_retail_units, total_industry_units, msil_market_share_pct

DATA COVERAGE
    Dec 2021 → Apr 2026 (FADA archive does not go back to Jan 2020 as originally requested).
    The press release listing only has 6 pages of PDFs starting from Dec 2021.

PDF FORMAT
    Narrative text (not structured tables). Key patterns:
      - Total PV industry: "PV: X,XX,XXX units" or "Passenger Vehicle (PV): X,XX,XXX"
      - MSIL figure: "Maruti Suzuki: X,XX,XXX" or "Maruti Suzuki India Ltd.: X,XX,XXX"
    Multiple regex patterns are tried for robustness across formatting variants.

LIMITATIONS
    - FADA archive starts Dec 2021 (earlier data not available on website).
    - Some PDFs may have inconsistent formatting; those months are flagged as None.
    - FADA website may throttle requests; 1 second delay between downloads.

"""

from __future__ import annotations
import re, time, datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
import pdfplumber
import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

PDF_DIR  = RAW_DATA_DIR / "fada_retail_raw_pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)
OUT_CSV  = PROCESSED_DATA_DIR / "fada_msil_retail_monthly.csv"

FADA_BASE     = "https://fada.in"
LISTING_URL   = "https://fada.in/press-release-list.php"
HEADERS       = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://fada.in/",
}

MONTH_NAMES = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


# ── Step 1: collect PDF URLs from listing pages ───────────────────────────────

def collect_pdf_urls() -> list[dict]:
    """Scrape all pages of FADA press release listing for retail data PDFs."""
    results = []
    seen = set()

    for page in range(1, 15):
        url = f"{LISTING_URL}?page={page}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            r.raise_for_status()
        except Exception as e:
            print(f"  Page {page} fetch error: {e}")
            break

        html = r.text

        # Extract all PDF hrefs that look like retail press releases
        # Pattern: /images/press-release/{hash}FADA*Retail Data*.pdf (case-insensitive)
        hrefs = re.findall(
            r'href=["\']([^"\']+\.pdf)["\']',
            html, re.I
        )

        page_has_retail = False
        for href in hrefs:
            # Filter to only monthly retail data PDFs
            if not re.search(r'retail\s*data|vehicle\s*retail', href, re.I):
                continue
            full_url = urljoin(FADA_BASE, href)
            if full_url in seen:
                continue
            seen.add(full_url)
            # Extract filename for display
            fname = Path(href).name
            results.append({"url": full_url, "filename": fname})
            page_has_retail = True

        if not page_has_retail and page > 1:
            # No new retail PDFs on this page — likely end of archive
            break

        time.sleep(0.5)

    return results


# ── Step 2: download PDFs ─────────────────────────────────────────────────────

def download_pdfs(pdf_list: list[dict]) -> list[dict]:
    """Download each PDF, skipping cached ones. Returns list with local_path added."""
    enriched = []
    for item in pdf_list:
        local = PDF_DIR / item["filename"]
        if local.exists() and local.stat().st_size > 1000 and local.read_bytes()[:4] == b"%PDF":
            enriched.append({**item, "local_path": local})
            continue
        try:
            r = requests.get(item["url"], headers=HEADERS, timeout=60)
            r.raise_for_status()
            if r.content[:4] != b"%PDF":
                print(f"  Not a PDF: {item['filename']}")
                continue
            local.write_bytes(r.content)
            enriched.append({**item, "local_path": local})
            time.sleep(1.0)
        except Exception as e:
            print(f"  FAIL download {item['filename']}: {e}")
    return enriched


# ── Step 3: parse month/year from filename ────────────────────────────────────

def parse_month_year_from_filename(filename: str) -> tuple[str, int] | None:
    """Extract month name and year from FADA PDF filename.

    Handles formats:
      'April 2026', "January’23" (Unicode curly apostrophe), 'May22', 'October22'
    Returns None for non-monthly reports: standalone '42 Days', 'H1 FY'.
    """
    months = (r'(January|February|March|April|May|June|July|'
              r'August|September|October|November|December)')

    # 4-digit year: "April 2026", "October 2021", etc.
    # \W{0,3} handles space, Unicode apostrophe, or nothing between month and year
    m = re.search(months + r'\W{0,3}(\d{4})\b', filename, re.I)
    if m:
        return m.group(1).capitalize(), int(m.group(2))

    # 2-digit year: "May22", "January'23" (any apostrophe variant), "October22"
    m = re.search(months + r'\W{0,3}(\d{2})\b', filename, re.I)
    if m:
        return m.group(1).capitalize(), 2000 + int(m.group(2))

    return None


# ── Step 4: parse one PDF ─────────────────────────────────────────────────────

def clean_units(val: str) -> int | None:
    """Remove commas/spaces and convert to int."""
    if not val:
        return None
    cleaned = re.sub(r"[,\s]", "", val).strip()
    try:
        return int(cleaned)
    except ValueError:
        return None


def extract_text_from_pdf(path: Path) -> str:
    """Extract all text from PDF, joining pages with newlines."""
    lines = []
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                lines.append(text)
    except Exception as e:
        print(f"  PDF read error {path.name}: {e}")
    return "\n".join(lines)


def extract_pv_total(text: str) -> int | None:
    """Extract total industry PV retail units from FADA structured table.

    The monthly summary table has one of two formats:
      Newer (2024+): PV {cur} {prior_month} {prior_year} {MoM%} {YoY%}   — 3 nums + 2 pcts
      Older (2022-23): PV {cur} {prior_year} {YoY%}                       — 2 nums + 1 pct

    Cumulative YTD tables also use the 2-num+1-pct format but with million-scale numbers.
    Prioritise the 3-num format (which always has MoM); fall back to 2-num only when the
    value is in monthly range (100k – 700k).
    """
    # Try 3-number format first (newer PDFs with MoM comparison):
    #   PV {cur} {prior_month} {prior_year} {MoM%} {YoY%}
    for m in re.finditer(
        r'^\s*PV\s+([\d,]+)\s+[\d,]+\s+[\d,]+\s+[-+]?\d+\.\d+%',
        text, re.MULTILINE
    ):
        val = clean_units(m.group(1))
        if val and 50_000 < val < 700_000:
            return val

    # 2-number format — two variants:
    #   Older: PV {cur} {prior_year} {YoY%}
    #   COVID-era: PV {cur} {prior_month} {MoM%} {prior_year} {YoY%}
    for m in re.finditer(
        r'^\s*PV\s+([\d,]+)\s+[\d,]+\s+[-+]?\d+\.\d+%',
        text, re.MULTILINE
    ):
        val = clean_units(m.group(1))
        if val and 50_000 < val < 700_000:
            return val

    # "Passenger Vehicle" label (some 2022-2023 reports use full name)
    for m in re.finditer(
        r'^\s*Passenger\s+Vehicle\s+([\d,]+)\s+[\d,]+\s+[-+]?\d+\.\d+%',
        text, re.MULTILINE | re.I
    ):
        val = clean_units(m.group(1))
        if val and 50_000 < val < 700_000:
            return val

    # Narrative fallback: "PV: 3,07,346 units"
    for pat in [
        r'\bPV\s*[:\-–]\s*([\d,]+)\s*(?:units|Nos|nos)',
        r'Passenger\s+Vehicle\s*(?:\(PV\))?\s*[:\-–]\s*([\d,]+)',
    ]:
        m = re.search(pat, text, re.I)
        if m:
            val = clean_units(m.group(1))
            if val and 50_000 < val < 700_000:
                return val

    return None


def extract_msil_units(text: str) -> int | None:
    """Extract Maruti Suzuki monthly PV retail units from FADA OEM breakdown table.

    The table section starts with a header like:
      "PV OEM Nov'25 Nov'24"   or   "Passenger Vehicle OEM OCT'21 OCT'20"
    and then lists OEMs. We split by these headers, skip FY/CY annual sections,
    and extract MARUTI SUZUKI INDIA LTD from the monthly section.
    """
    # Split text on each PV OEM / Passenger Vehicle OEM header
    header_pattern = r'(?:PV OEM|Passenger\s+Vehicle\s+OEM)'
    sections = re.split(header_pattern, text, flags=re.I)

    for section in sections[1:]:
        header_part = section[:120]

        # Skip FY/CY annual sections (e.g. "FY'26 FY'25", "CY'24 CY'23")
        if re.search(r"\bFY'?\d{2}\b|\bCY'?\d{2}\b", header_part, re.I):
            continue

        # Extract MSIL units from this monthly section
        # (FY/CY check is sufficient — annual MSIL totals exceed the 400k sanity limit)
        m = re.search(
            r'MARUTI\s+SUZUKI\s+INDIA\s+LTD\s+([\d,]+)\s+\d+\.\d+%',
            section[:1000], re.I
        )
        if m:
            val = clean_units(m.group(1))
            if val and 30_000 < val < 400_000:
                return val

    # Narrative fallback: "Maruti Suzuki: 1,45,678 units"
    for pat in [
        r'Maruti\s+Suzuki(?:\s+India(?:\s+Ltd\.?)?)?\s*[:\-–]\s*([\d,]+)',
        r'\bMSIL\b\s*[:\-–]\s*([\d,]+)',
    ]:
        m = re.search(pat, text, re.I)
        if m:
            val = clean_units(m.group(1))
            if val and 30_000 < val < 400_000:
                return val

    return None


def parse_pdf(item: dict) -> dict | None:
    """Parse a single FADA PDF and return a record dict."""
    my = parse_month_year_from_filename(item["filename"])
    if my is None:
        print(f"  WARN: Cannot parse month/year from {item['filename']}")
        return None
    month_name, year = my

    text = extract_text_from_pdf(item["local_path"])
    if not text.strip():
        print(f"  WARN: No text extracted from {item['filename']}")
        return None

    pv_total = extract_pv_total(text)
    msil_units = extract_msil_units(text)

    if pv_total is None:
        print(f"  WARN [{month_name} {year}]: Could not extract total PV units")
    if msil_units is None:
        print(f"  WARN [{month_name} {year}]: Could not extract MSIL units")

    month_num = MONTH_NAMES.get(month_name.lower())
    date_str = f"{year}-{month_num:02d}-01" if month_num else None

    share = None
    if msil_units and pv_total and pv_total > 0:
        share = round(msil_units / pv_total * 100, 2)

    return {
        "month":                 month_name,
        "year":                  year,
        "date":                  date_str,
        "msil_retail_units":     msil_units,
        "total_industry_units":  pv_total,
        "msil_market_share_pct": share,
    }


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("FADA Monthly Retail Data — Downloader + Parser")
    print("=" * 60)

    # 1. Collect PDF URLs
    print("\nStep 1: Collecting PDF URLs from FADA press release listing …")
    pdf_list = collect_pdf_urls()
    print(f"  Found {len(pdf_list)} retail press release PDFs")

    if not pdf_list:
        print("  ERROR: No PDFs found. Check FADA website URL and HTML structure.")
        return

    # 2. Download PDFs
    print(f"\nStep 2: Downloading PDFs to {PDF_DIR} …")
    items = download_pdfs(pdf_list)
    print(f"  PDFs ready: {len(items)}")

    # 3. Parse PDFs
    print("\nStep 3: Parsing PDFs …")
    records = []
    ok = fail = 0
    for item in items:
        rec = parse_pdf(item)
        if rec:
            records.append(rec)
            ok += 1
        else:
            fail += 1

    print(f"  Parsed OK: {ok}  |  Failed/skipped: {fail}")

    if not records:
        print("  ERROR: No records extracted. Aborting.")
        return

    # 4. Build and save CSV
    print("\nStep 4: Writing output …")
    df = pd.DataFrame(records)
    df["date_parsed"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values("date_parsed").drop(columns=["date_parsed"])
    df.to_csv(str(OUT_CSV), index=False)

    print(f"Saved: {OUT_CSV}  ({len(df)} rows)")
    dates = df["date"].dropna()
    if not dates.empty:
        print(f"  Coverage: {dates.min()} → {dates.max()}")

    missing_msil = df["msil_retail_units"].isna().sum()
    missing_pv   = df["total_industry_units"].isna().sum()
    if missing_msil or missing_pv:
        print(f"  NOTE: {missing_msil} rows missing MSIL units, {missing_pv} rows missing PV total")

    print("\nSample (last 5 rows):")
    print(df.tail(5).to_string(index=False))
    print("\nDone.")


if __name__ == "__main__":
    main()
