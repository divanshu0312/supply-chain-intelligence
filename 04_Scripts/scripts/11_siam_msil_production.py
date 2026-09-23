"""
11_siam_msil_production.py
===========================
PURPOSE : Download monthly MSIL production volume data from BSE regulatory filings
          and save as structured CSV.

BACKGROUND
    SIAM's website (siam.in/statistics.aspx) has monthly production data by manufacturer,
    but the detailed data is behind a paid subscription (₹4,400/month).
    However, under SEBI Listing Obligations, Maruti Suzuki India Limited (BSE: 532500)
    is required to disclose production volumes monthly as a regulatory filing.
    These filings are publicly accessible via the BSE corporate announcements API,
    each filing contains a 1-2 page PDF with a structured production table.

SOURCE
    BSE Corporate Filings API — MSIL (scrip code 532500)
    API: https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w
    PDF: https://www.bseindia.com/xml-data/corpfiling/AttachLive/{attachment_name}

USAGE
    python "04_Scripts/scripts/11_siam_msil_production.py"

OUTPUTS
    raw_data/msil_bse_production_pdfs/  — one PDF per month
    raw_data/siam_monthly_production_raw.xlsx  — consolidated raw table (all months, wide format)
    processed/siam_msil_model_volumes.csv — tidy long format:
        month, year, date, category, sub_segment, models, production_units

DATA COVERAGE
    Sep 2015 → Apr 2026 (105 monthly filings as of May 2026).
    Jan–Aug 2015 not available on BSE (filings may pre-date BSE's digital archive).

PDF FORMAT (consistent across all years)
    Page 2 (Annexure A) has a table:
    | Category: Sub-segment | Models | Production in {Month} | Prior year |
    Row types:
      A: Mini         → Alto, S-Presso (or S-PRESSP in older filings)
      A: Compact      → Baleno, Celerio, Dzire, Ignis, Swift, WagonR, OEM
      A: Passenger Cars (subtotal — skip)
      B: Utility Vehicles → Brezza, Ertiga, Fronx, Grand Vitara, Jimny, XL6, Invicto, Vitara
      C: Vans         → Eeco
      Light Commercial Vehicles → Super Carry
      Grand Total (skip)

LIMITATIONS
    - Model names in older filings differ (e.g., "Maruti 800" before 2014,
      "OMNI" before 2020). Older PDFs use slightly different column layouts.
    - "OEM Models" production (vehicles built for Toyota) is included in the
      totals but not separately labeled with volumes in most filings.
    - 23 months appear to be missing from BSE's archive (Jan–Aug 2015 and
      a few intermittent gaps). These are noted in the output.

CONTRIBUTORS : Friend
"""

from __future__ import annotations
import json, re, time
from pathlib import Path
import pandas as pd
import pdfplumber
import requests

# ── paths ─────────────────────────────────────────────────────────────────────
import sys
sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

PDF_DIR  = RAW_DATA_DIR / "msil_bse_production_pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)
RAW_XLSX = RAW_DATA_DIR / "siam_monthly_production_raw.xlsx"
OUT_CSV  = PROCESSED_DATA_DIR / "siam_msil_model_volumes.csv"

# ── BSE API ───────────────────────────────────────────────────────────────────
BSE_API      = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_PDF_LIVE = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/{attachment}"
BSE_PDF_HIS  = "https://www.bseindia.com/xml-data/corpfiling/AttachHis/{attachment}"
BSE_HDRS     = {"Referer": "https://www.bseindia.com/", "User-Agent": "Mozilla/5.0"}
BSE_PARAMS = {
    "strCat": "-1", "strPrevDate": "20150101", "strScrip": "532500",
    "strSearch": "P", "strToDate": "20260523", "strType": "C", "subcategory": "-1",
}

# Subtotal / grand-total rows to skip when building the long-format CSV
SKIP_ROWS = {"a: passenger cars", "total passenger vehicles", "total passenger vehicle",
             "grand total (passenger vehicles + light commercial vehicles)",
             "grand total", "total", "a: mini + compact sub-segment",
             "passenger cars", "total"}


# ── Step 1: collect all production filing metadata ────────────────────────────

def fetch_filing_index() -> list[dict]:
    """Page through BSE API and return all MSIL monthly production filing stubs."""
    filings = []
    for page in range(1, 40):
        params = {**BSE_PARAMS, "PageNo": str(page)}
        try:
            r = requests.get(BSE_API, params=params, headers=BSE_HDRS, timeout=20)
            rows = r.json().get("Table", [])
        except Exception as e:
            print(f"  Page {page} error: {e}")
            break
        if not rows:
            break
        for row in rows:
            subj = (row.get("NEWSSUB", "") + row.get("HEADLINE", "")).lower()
            if "production volume" in subj or "production in " in subj:
                filings.append({
                    "newsid":     row.get("NEWSID", ""),
                    "subject":    row.get("NEWSSUB", ""),
                    "date":       row.get("DissemDT", "") or "",
                    "attachment": row.get("ATTACHMENTNAME", "") or "",
                })
        time.sleep(0.15)

    filings = [f for f in filings if f["date"] and f["attachment"]]
    filings.sort(key=lambda x: x["date"])
    return filings


# ── Step 2: download PDFs ─────────────────────────────────────────────────────

def download_pdfs(filings: list[dict]) -> list[dict]:
    """Download each filing PDF to PDF_DIR, trying AttachLive then AttachHis."""
    enriched = []
    for f in filings:
        local = PDF_DIR / f["attachment"]
        # Skip only if cached file is a valid PDF (not an HTML error page)
        if local.exists() and local.read_bytes()[:4] == b"%PDF":
            enriched.append({**f, "local_path": str(local)})
            continue
        urls = [
            BSE_PDF_LIVE.format(attachment=f["attachment"]),
            BSE_PDF_HIS.format(attachment=f["attachment"]),
        ]
        downloaded = False
        for url in urls:
            try:
                r = requests.get(url, headers=BSE_HDRS, timeout=30)
                r.raise_for_status()
                if r.content[:4] != b"%PDF":
                    continue  # got HTML error page, try next URL
                local.write_bytes(r.content)
                downloaded = True
                time.sleep(0.3)
                break
            except Exception:
                continue
        if not downloaded:
            print(f"  FAIL download {f['attachment']}")
            continue
        enriched.append({**f, "local_path": str(local)})
    return enriched


# ── Step 3: parse one PDF ─────────────────────────────────────────────────────

def clean_number(val: str | None) -> int | None:
    if val is None:
        return None
    cleaned = re.sub(r"[,\s]", "", str(val)).strip()
    try:
        return int(float(cleaned))
    except (ValueError, TypeError):
        return None


def parse_month_year(subject: str, dissem_date: str) -> tuple[str, int]:
    """Extract month name and year from filing subject or date string."""
    # Subject pattern: "Maruti Suzuki Production Volume: April 2026"
    # or older: "Production in August 2015"
    m = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{4})", subject, re.I
    )
    if m:
        return m.group(1).capitalize(), int(m.group(2))
    # Fall back to dissem_date (filing date is ~2 days after month end)
    import datetime
    dt = datetime.datetime.fromisoformat(dissem_date.split("T")[0])
    # Move back one month
    first_of_month = dt.replace(day=1)
    prev_month = first_of_month - datetime.timedelta(days=1)
    return prev_month.strftime("%B"), prev_month.year


def parse_production_pdf(path: str, subject: str, dissem_date: str) -> list[dict]:
    """Extract production rows from a single BSE filing PDF."""
    month, year = parse_month_year(subject, dissem_date)
    rows_out = []

    try:
        with pdfplumber.open(path) as pdf:
            # Production table is always on last page (page 2 in most filings)
            for page in reversed(pdf.pages):
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 4:
                        continue
                    # Identify the data columns: look for header row with "Production"
                    header_row_idx = None
                    prod_col = None
                    for ri, row in enumerate(table):
                        row_text = " ".join(str(c or "") for c in row).lower()
                        if "production" in row_text and ("category" in row_text or "models" in row_text or "sub-segment" in row_text):
                            header_row_idx = ri
                            # Find the production units column (the year/current column)
                            for ci, cell in enumerate(row):
                                if cell and re.search(r"20\d\d", str(cell)):
                                    prod_col = ci
                                    break
                            break

                    if header_row_idx is None:
                        continue

                    # Find prod_col by looking for the CURRENT year in header rows
                    # (some older PDFs have prior year first, current year second)
                    if prod_col is None:
                        year_cols: dict[int, int] = {}  # col_idx → year_value
                        for ri in range(header_row_idx, min(header_row_idx + 3, len(table))):
                            for ci, cell in enumerate(table[ri]):
                                m_yr = cell and re.search(r"20(\d\d)", str(cell))
                                if m_yr:
                                    year_cols[ci] = int(m_yr.group(0))
                        if year_cols:
                            # Prefer column whose year matches the filing year
                            prod_col = next(
                                (ci for ci, yr in sorted(year_cols.items()) if yr == year),
                                max(year_cols, key=year_cols.__getitem__),  # fallback: latest year
                            )
                    if prod_col is None:
                        prod_col = 2  # default: col index 2 is usually "current year"

                    # Max plausible monthly production for any single MSIL sub-segment (~500k)
                    MAX_UNITS = 500_000

                    for row in table[header_row_idx + 1:]:
                        if not row or all(c is None for c in row):
                            continue
                        cat_raw = str(row[0] or "").strip()
                        model_raw = str(row[1] or "").strip() if len(row) > 1 else ""
                        if not cat_raw:
                            continue
                        # Skip subtotal/grand-total rows by category name
                        cat_key = cat_raw.lower().replace(" ", "").replace("\n", "")
                        if any(cat_key == r.replace(" ", "") for r in SKIP_ROWS):
                            continue
                        # Skip rows with no model name — always subtotals or merge artifacts
                        if not model_raw:
                            continue

                        units = clean_number(row[prod_col] if len(row) > prod_col else None)
                        if units is None or units <= 0 or units > MAX_UNITS:
                            continue

                        # Determine broad category
                        cat_lower = cat_raw.lower()
                        if "mini" in cat_lower:
                            category = "Passenger Cars"
                            sub_segment = "Mini"
                        elif "compact" in cat_lower:
                            category = "Passenger Cars"
                            sub_segment = "Compact"
                        elif "mid-size" in cat_lower or "executive" in cat_lower:
                            category = "Passenger Cars"
                            sub_segment = "Mid-Size / Executive"
                        elif "utility" in cat_lower or "suv" in cat_lower or "muv" in cat_lower:
                            category = "Utility Vehicles"
                            sub_segment = "Utility Vehicles"
                        elif "van" in cat_lower:
                            category = "Vans"
                            sub_segment = "Vans"
                        elif "commercial" in cat_lower or "lcv" in cat_lower:
                            category = "Light Commercial Vehicles"
                            sub_segment = "LCV"
                        else:
                            category = cat_raw
                            sub_segment = cat_raw

                        rows_out.append({
                            "month":            month,
                            "year":             year,
                            "date":             f"{year}-{month[:3]}-01",
                            "category":         category,
                            "sub_segment":      sub_segment,
                            "models":           model_raw,
                            "production_units": units,
                        })

                    if rows_out:
                        return rows_out  # got data from this page — stop

    except Exception as e:
        print(f"  PARSE ERROR {Path(path).name}: {e}")

    return rows_out


# ── Step 4: build outputs ─────────────────────────────────────────────────────

def build_raw_xlsx(all_rows: list[dict]):
    """Write consolidated raw table to XLSX — all months on one sheet."""
    df = pd.DataFrame(all_rows)
    if df.empty:
        print("  No data for XLSX.")
        return
    df["date_parsed"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values(["date_parsed", "category", "sub_segment"]).drop(columns=["date_parsed"])
    with pd.ExcelWriter(str(RAW_XLSX), engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="MSIL Monthly Production", index=False)
    print(f"Saved raw XLSX: {RAW_XLSX}  ({len(df)} rows)")


def build_processed_csv(all_rows: list[dict]):
    """Write tidy long-format CSV."""
    df = pd.DataFrame(all_rows)
    if df.empty:
        print("  No data for CSV.")
        return
    df["date_parsed"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.sort_values(["date_parsed", "category", "sub_segment"]).drop(columns=["date_parsed"])
    df.to_csv(str(OUT_CSV), index=False)
    print(f"Saved CSV: {OUT_CSV}  ({len(df)} rows)")
    # Quick summary
    years = sorted(df["year"].unique())
    print(f"  Years covered: {years[0]} – {years[-1]}")
    months_covered = df.drop_duplicates(["month","year"])[["year","month"]].shape[0]
    print(f"  Month-year combinations: {months_covered}")


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("MSIL Monthly Production — BSE Filing Downloader + Parser")
    print("=" * 60)

    # 1. Collect filing index
    print("\nStep 1: Collecting filing index from BSE API …")
    filings = fetch_filing_index()
    print(f"  Found {len(filings)} production filings "
          f"({filings[0]['date'][:10]} → {filings[-1]['date'][:10]})")

    # 2. Download PDFs
    print(f"\nStep 2: Downloading PDFs to {PDF_DIR} …")
    filings_with_paths = download_pdfs(filings)
    cached  = sum(1 for f in filings if (PDF_DIR / f["attachment"]).exists())
    print(f"  PDFs ready: {cached} (cached + newly downloaded)")

    # 3. Parse all PDFs
    print("\nStep 3: Parsing production tables …")
    all_rows = []
    ok = fail = 0
    for f in filings_with_paths:
        rows = parse_production_pdf(f["local_path"], f["subject"], f["date"])
        if rows:
            all_rows.extend(rows)
            ok += 1
        else:
            print(f"  WARN: no data parsed from {f['subject']}")
            fail += 1
    print(f"  Parsed OK: {ok}  |  Failed: {fail}  |  Total rows: {len(all_rows)}")

    # 4. Write outputs
    print("\nStep 4: Writing outputs …")
    build_raw_xlsx(all_rows)
    build_processed_csv(all_rows)

    print("\nDone.")


if __name__ == "__main__":
    main()
