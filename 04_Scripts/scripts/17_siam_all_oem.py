"""
17_siam_all_oem.py
====================
PURPOSE : Collect monthly production filing data from BSE for multiple OEMs
          (Maruti Suzuki, Tata Motors, Mahindra & Mahindra, Hyundai India).

APPROACH
    Uses BSE corporate announcement API (same as 11_siam_msil_production.py).
    Parses PDF filings for production totals.
    OEM-specific parsers extract grand total from each filing.

BSE CODES
    MSIL     532500  (Maruti Suzuki India)
    Tata     500570  (Tata Motors)
    M&M      500520  (Mahindra & Mahindra)
    Hyundai  543538  (listed Oct 2024; BSE IPO)

OUTPUT
    processed/siam_all_oem_monthly.csv
        Columns: date, oem_name, bse_code, total_production_units, filing_pdf_url
"""

from __future__ import annotations
import re, time
from pathlib import Path
from datetime import datetime
import sys
import pandas as pd
import pdfplumber
import requests

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

PDF_BASE = RAW_DATA_DIR / "oem_production_pdfs"
PDF_BASE.mkdir(parents=True, exist_ok=True)
OUT_CSV  = PROCESSED_DATA_DIR / "siam_all_oem_monthly.csv"

BSE_API      = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_PDF_LIVE = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/{attachment}"
BSE_PDF_HIS  = "https://www.bseindia.com/xml-data/corpfiling/AttachHis/{attachment}"
BSE_HDRS     = {"Referer": "https://www.bseindia.com/", "User-Agent": "Mozilla/5.0"}

OEMS = [
    {"name": "Maruti Suzuki India",     "bse_code": "532500"},
    {"name": "Tata Motors",             "bse_code": "500570"},
    {"name": "Mahindra & Mahindra",     "bse_code": "500520"},
    {"name": "Hyundai Motor India",     "bse_code": "543538"},
]

SUBJECT_KEYWORDS = [
    "production volume", "production in ", "monthly production",
    "vehicle production", "production data",
]


def fetch_filings(bse_code: str) -> list[dict]:
    filings = []
    today = datetime.today().strftime("%Y%m%d")
    for page in range(1, 40):
        params = {
            "strCat": "-1", "strPrevDate": "20150101", "strScrip": bse_code,
            "strSearch": "P", "strToDate": today, "strType": "C",
            "subcategory": "-1", "PageNo": str(page),
        }
        try:
            r = requests.get(BSE_API, params=params, headers=BSE_HDRS, timeout=20)
            rows = r.json().get("Table", [])
        except Exception as e:
            print(f"    BSE API error page {page}: {e}")
            break
        if not rows:
            break
        for row in rows:
            subj = (row.get("NEWSSUB", "") + row.get("HEADLINE", "")).lower()
            if any(kw in subj for kw in SUBJECT_KEYWORDS):
                filings.append({
                    "subject":    row.get("NEWSSUB", ""),
                    "date":       row.get("DissemDT", "") or "",
                    "attachment": row.get("ATTACHMENTNAME", "") or "",
                })
        time.sleep(0.15)

    return [f for f in filings if f["date"] and f["attachment"]]


def download_pdf(attachment: str, oem_dir: Path) -> Path | None:
    local = oem_dir / attachment
    if local.exists() and local.read_bytes()[:4] == b"%PDF":
        return local
    for url_tmpl in [BSE_PDF_LIVE, BSE_PDF_HIS]:
        url = url_tmpl.format(attachment=attachment)
        try:
            r = requests.get(url, headers=BSE_HDRS, timeout=30)
            r.raise_for_status()
            if r.content[:4] != b"%PDF":
                continue
            local.write_bytes(r.content)
            time.sleep(0.3)
            return local
        except Exception:
            continue
    return None


def parse_month_year(subject: str, date_str: str) -> tuple[str, int]:
    import datetime
    m = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+(\d{4})", subject, re.I
    )
    if m:
        return m.group(1).capitalize(), int(m.group(2))
    try:
        dt = datetime.datetime.fromisoformat(date_str.split("T")[0])
        prev = (dt.replace(day=1) - datetime.timedelta(days=1))
        return prev.strftime("%B"), prev.year
    except Exception:
        return "Unknown", 0


def extract_grand_total_from_pdf(pdf_path: Path) -> int | None:
    """Try to extract Grand Total production units from any OEM filing PDF."""
    total_patterns = [
        # "Grand Total" row patterns
        r'grand\s+total\s+[\d,]+\s+([\d,]+)',          # Grand Total ... units
        r'grand\s+total\s*[:\-]?\s*([\d,]+)',
        r'total\s+production\s*[:\-]?\s*([\d,]+)',
        # Plain large number after "Total" keyword
        r'\btotal\b.*?([\d]{2,3},[\d]{3})',
    ]
    try:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        text_lower = full_text.lower()

        for pat in total_patterns:
            for m in re.finditer(pat, text_lower):
                raw = re.sub(r"[,\s]", "", m.group(1))
                try:
                    val = int(raw)
                    # Sanity: monthly OEM total should be between 1k and 200k
                    if 1_000 < val < 200_000:
                        return val
                except ValueError:
                    continue

        # Fallback: find all large standalone numbers in the text
        nums = re.findall(r'\b(\d{2,3},\d{3})\b', full_text)
        candidates = []
        for n in nums:
            try:
                v = int(n.replace(",", ""))
                if 5_000 < v < 200_000:
                    candidates.append(v)
            except ValueError:
                pass
        # Return the largest candidate (likely the grand total)
        return max(candidates) if candidates else None

    except Exception as e:
        return None


def process_oem(oem: dict) -> list[dict]:
    name = oem["name"]
    code = oem["bse_code"]
    oem_dir = PDF_BASE / code
    oem_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n  OEM: {name} (BSE {code})")
    try:
        filings = fetch_filings(code)
        print(f"    Found {len(filings)} production filings")
        if not filings:
            print(f"    FAILED: {name} — no production filings found on BSE")
            return []
    except Exception as e:
        print(f"    FAILED: {name} — {e}")
        return []

    records = []
    for f in filings:
        pdf_path = download_pdf(f["attachment"], oem_dir)
        if pdf_path is None:
            continue

        total = extract_grand_total_from_pdf(pdf_path)
        month, year = parse_month_year(f["subject"], f["date"])
        if total is None or year == 0:
            continue

        date_str = f"{year}-{pd.to_datetime(f'{month} 1 {year}').month:02d}-01"
        pdf_url  = BSE_PDF_LIVE.format(attachment=f["attachment"])
        records.append({
            "date":                   date_str,
            "oem_name":               name,
            "bse_code":               code,
            "total_production_units": total,
            "filing_pdf_url":         pdf_url,
        })

    print(f"    Parsed {len(records)} months with valid total production figures")
    return records


def main() -> None:
    print("=" * 60)
    print("Task E — Multi-OEM Monthly Production (BSE Filings)")
    print("=" * 60)

    all_records = []
    for oem in OEMS:
        try:
            records = process_oem(oem)
            all_records.extend(records)
        except Exception as e:
            print(f"  FAILED: {oem['name']} — {e}")
            continue

    if not all_records:
        print("ERROR: No records collected for any OEM.")
        df = pd.DataFrame(columns=["date", "oem_name", "bse_code",
                                    "total_production_units", "filing_pdf_url"])
    else:
        df = pd.DataFrame(all_records)
        df = df.sort_values(["oem_name", "date"]).reset_index(drop=True)

    df.to_csv(OUT_CSV, index=False)
    print(f"\nSaved → {OUT_CSV}  ({len(df)} rows)")
    if not df.empty:
        for oem_name, grp in df.groupby("oem_name"):
            print(f"  {oem_name}: {len(grp)} months, "
                  f"{grp['date'].min()} → {grp['date'].max()}")


if __name__ == "__main__":
    main()
