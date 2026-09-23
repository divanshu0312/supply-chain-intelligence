# MSIL Supply Chain Intelligence — Data Collection Methodology

> **Purpose of this document:** Technical reference for every data pipeline built in Phase 1.
> Covers *how* each dataset was obtained (exact URLs, API parameters, access method, libraries,
> column schemas, refresh procedure). For *what* was found and *status*, see `PROGRESS.md`.
>
> Last updated: 2026-05-23

---

## Table of Contents

1. [Project Structure](#1-project-structure)
2. [World Bank Pink Sheet — Commodity Prices](#2-world-bank-pink-sheet--commodity-prices)
3. [MCX India — Commodity Futures Volume](#3-mcx-india--commodity-futures-volume)
4. [GDELT — Geopolitical Event Feed](#4-gdelt--geopolitical-event-feed)
5. [MSIL Annual Report — PDF Extraction](#5-msil-annual-report--pdf-extraction)
6. [USD/INR Exchange Rate — FRED](#6-usdinr-exchange-rate--fred)
7. [PPAC — Retail Fuel Prices](#7-ppac--retail-fuel-prices)
8. [BSE Regulatory Filings — MSIL Monthly Production](#8-bse-regulatory-filings--msil-monthly-production)
9. [UN Comtrade — India Import Trade Flows](#9-un-comtrade--india-import-trade-flows)
10. [FADA — Monthly Retail Sales](#10-fada--monthly-retail-sales)
11. [Output File Schemas](#11-output-file-schemas)
12. [Dependency Map](#12-dependency-map)

---

## 1. Project Structure

```
Intelligence project/
├── 04_Scripts/
│   └── scripts/
│       ├── config.py                    ← shared path constants (all scripts import this)
│       ├── 01_gdelt_fetch.py
│       ├── 02_worldbank_commodity.py    (not yet run — XLSX is sufficient)
│       ├── 03_un_comtrade.py            (needs API key)
│       ├── 04_mcx_merge.py
│       ├── 05_mcx_selenium_download.py
│       ├── 06_process_worldbank_pinksheet.py
│       ├── 07_event_impact_mvp.py
│       ├── 08_msil_annual_report_extract.py
│       ├── 09_rbi_fx_download.py        (superseded by FRED approach)
│       ├── 10_ppac_fuel_prices.py
│       ├── 11_siam_msil_production.py
│       └── 12_fada_retail_data.py
└── 05_Knowledge_Graph/
    ├── raw_data/                        ← downloaded originals, never modified
    │   ├── mcx/                         ← 60 XLS files + clean/ subdirectory
    │   ├── msil_annual_report/          ← MSIL_IR_2023-24.pdf
    │   ├── msil_bse_production_pdfs/    ← ~85 PDFs from BSE
    │   ├── fada_retail_raw_pdfs/        ← 51 PDFs from FADA
    │   ├── ppac/                        ← ppac_daily_metro_DD.MM.YYYY.pdf
    │   ├── worldbank_CMO_monthly_prices.xlsx
    │   ├── siam_monthly_production_raw.xlsx
    │   ├── comtrade_india_imports_public.csv
    │   ├── msil_annual_report_2024_25.pdf
    │   └── rbi_inr_usd_daily_fred.csv
    ├── processed/                       ← analysis-ready CSVs
    └── seed/                            ← lookup tables (commodity links, event taxonomy)
```

`config.py` defines:
```python
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT    = PROJECT_ROOT / "05_Knowledge_Graph"
RAW_DATA_DIR = DATA_ROOT / "raw_data"
PROCESSED_DATA_DIR = DATA_ROOT / "processed"
```
All scripts do `from config import RAW_DATA_DIR, PROCESSED_DATA_DIR` — no hardcoded paths elsewhere.

---

## 2. World Bank Pink Sheet — Commodity Prices

### What it is
Monthly global commodity price index published by the World Bank. Covers aluminium, copper, crude oil (Brent/WTI/Dubai), natural gas, rubber, lead, zinc, iron ore, coal, tin, nickel, and ~60 other commodities from 1960 onward.

### Why collected
Primary price signal source for commodity cost sensitivity analysis. Used as input to `07_event_impact_mvp.py`.

### Landing page
```
https://www.worldbank.org/en/research/commodity-markets
```
→ Click **"Download Pink Sheet Data"** (Excel link on that page)

### File obtained
- **File:** `05_Knowledge_Graph/raw_data/worldbank_CMO_monthly_prices.xlsx`
- **Method:** Manual download (direct link from the page above)
- **Workbook vintage:** January 06, 2025 — data for 2025 onward is World Bank projections, not actuals

### Access method
Manual browser download. No authentication, no API key. The XLSX is a multi-sheet workbook:
- Sheet `Monthly Prices` — the primary data sheet (used)
- Additional sheets for quarterly/annual aggregates

### Processing script
```
04_Scripts/scripts/06_process_worldbank_pinksheet.py
```
**What it does:**
1. Opens `worldbank_CMO_monthly_prices.xlsx`, reads sheet `Monthly Prices`
2. Row 1 = commodity names; Row 4 = units; Row 5 onward = monthly data
3. Melts to long format: one row per commodity per month
4. Filters to MSIL-relevant commodities (aluminium, copper, crude oil variants, rubber, natural gas)
5. Computes MoM % change, YoY % change, 12-month rolling volatility (std dev of MoM)
6. Saves two outputs

**Libraries:** `pandas`, `openpyxl`

### Outputs
| File | Location | Rows | Description |
|---|---|---|---|
| `worldbank_pinksheet_monthly_clean.csv` | `processed/` | ~65,000 | All commodities, long format |
| `worldbank_pinksheet_msil_focus.csv` | `processed/` | ~13,500 | MSIL-relevant subset with MoM/YoY/volatility |
| `worldbank_pinksheet_metadata.json` | `processed/` | — | Date range, provenance, recency caveat |

### How to refresh
Download new XLSX from the landing page above → overwrite `raw_data/worldbank_CMO_monthly_prices.xlsx` → re-run `06_process_worldbank_pinksheet.py`.

---

## 3. MCX India — Commodity Futures Volume

### What it is
Monthly trading volume (lots traded, rupee turnover) for Indian commodity futures contracts on the Multi Commodity Exchange (MCX). Covers aluminium, copper, crude oil, natural gas, and zinc.

### Why collected
Proxy for domestic commodity market activity and liquidity. Complements World Bank prices (international) with India-specific trading intensity signals.

### Landing page
```
https://www.mcxindia.com/market-data/historical-data
```
Select **Monthwise** tab (not Datewise). Instrument = FUTCOM.

### Access method
**Selenium automation** (Chrome, non-headless required — MCX blocks headless user-agents).

**Key UI element IDs confirmed in May 2026:**
```python
SEL = {
    "commodity":   "#ddlCommodity",          # dropdown: aluminium / copper / etc.
    "instrument":  "#ddlInstrument",          # always FUTCOM
    "report_type": "#ddlReportType",          # "Monthwise Detail Report"
    "from_monyear":"#ddlFromMonthYear",        # combined month+year dropdown (Monthwise mode)
    "to_monyear":  "#ddlToMonthYear",          # combined month+year dropdown (Monthwise mode)
    "detail_btn":  "#btnDetailReport",         # load button
    "export_link": "#lnkExportToExcelHistoricalDetails",  # appears after data loads
}
```
> Note: `#ddlFromYear` / `#ddlToYear` are Datewise-only and don't appear in Monthwise mode.

**Server-side constraint:** Date range cannot exceed 365 days. For 2025 + 2026 (17 months), split into two batches.

**Download script:**
```
04_Scripts/scripts/05_mcx_selenium_download.py
```

**Merge script:**
```
04_Scripts/scripts/04_mcx_merge.py
```
MCX exports as `.xls` files that are actually HTML tables. The merge script reads them with `pd.read_html()` (not `pd.read_excel()`).

**Libraries:** `selenium`, `pandas`

### Outputs
| File | Location | Rows | Date range |
|---|---|---|---|
| `mcx_aluminium_2015_2026.csv` | `raw_data/mcx/clean/` | 137 | 2015-01 → 2026-05 |
| `mcx_copper_2015_2026.csv` | `raw_data/mcx/clean/` | 137 | 2015-01 → 2026-05 |
| `mcx_crudeoil_2015_2026.csv` | `raw_data/mcx/clean/` | 135 | 2015-01 → 2026-05 |
| `mcx_naturalgas_2015_2026.csv` | `raw_data/mcx/clean/` | 137 | 2015-01 → 2026-05 |
| `mcx_zinc_2015_2026.csv` | `raw_data/mcx/clean/` | 137 | 2015-01 → 2026-05 |

**Columns in each file:** `month_year, commodity, instrument, lots_traded, total_value_lacs, avg_daily_turnover_lacs`

> ⚠️ These files contain **volume/turnover, NOT prices**. For settlement prices, use MCX Datewise mode.
> Crude oil 2020–2022 uses full CRUDEOIL contract (100-barrel) instead of CRUDEOILM (10-barrel) — volumes not comparable.

### How to refresh
Run `05_mcx_selenium_download.py` (Chrome must be installed, non-headless). Script skips already-downloaded `.xls` files. Then run `04_mcx_merge.py`.

---

## 4. GDELT — Geopolitical Event Feed

### What it is
GDELT (Global Database of Events, Language, and Tone) 2.0 — 15-minute resolution event files, each covering one 15-minute window of global news. Each event row contains: actor countries, CAMEO event code (type of event), geographic location, tone/sentiment, and source article URL.

### Why collected
Supply chain disruption signal: geopolitical events in commodity-producing regions (Middle East crude, China semiconductors, Russia metals) are linked to commodity price movements.

### Landing page / file pattern
```
http://data.gdeltproject.org/gdeltv2/{YYYYMMDDHHMMSS}.export.CSV.zip
```
Example: `http://data.gdeltproject.org/gdeltv2/20260521000000.export.CSV.zip` = midnight file for May 21, 2026.

Master file list: `http://data.gdeltproject.org/gdeltv2/masterfilelist.txt`

### Access method
Direct HTTP download, no authentication. Each file is a tab-separated CSV with 61 columns (GDELT 2.0 schema).

**Script:**
```
04_Scripts/scripts/01_gdelt_fetch.py
```

**Key column indices (GDELT 2.0 — 0-indexed):**
```python
GDELT_COLS = {
    "EventCode":         7,   # CAMEO root code (e.g. "14" = protest)
    "Actor1CountryCode": 7,   # ← WRONG in original script (was using col 26)
    "ActionGeo_CountryCode": 53,  # FIPS 2-char code: "IN"=India, "CH"=China
}
```
> ⚠️ Bug fixed in session 2: original script had EventRootCode at col 28 and ActionGeo at col 26 — both wrong.
> GDELT uses FIPS country codes (2-char: IN, CH, JA) in ActionGeo, not ISO-3 (IND, CHN, JPN).

**Filter applied:**
- `ActionGeo_CountryCode` must be in: `{IN, CH, JA, KS, IR, RS, TW, SA, AE, QA}` (supply chain countries)
- `EventRootCode` must be in: `{14, 18, 19, 20}` (protest, military, fight, use of force)

**Libraries:** `requests`, `pandas`, `zipfile`

### Output
| File | Location | Rows | Notes |
|---|---|---|---|
| `gdelt_events_daily_20260521_20260522.csv` | `raw_data/` | 34 | One 15-min file, midnight slot of 2026-05-21 |

**Columns:** `EventCode, Actor1Name, Actor1CountryCode, Actor2Name, Actor2CountryCode, ActionGeo_CountryCode, ActionGeo_FullName, GoldsteinScale, NumArticles, AvgTone, SOURCEURL`

> ⚠️ One 15-min file = a small sample. For comprehensive daily coverage, download all 96 15-min files per day.

### How to refresh
Run `01_gdelt_fetch.py` — it downloads yesterday's midnight file automatically.

---

## 5. MSIL Annual Report — PDF Extraction

### What it is
Maruti Suzuki Integrated Annual Report (Integrated Reporting <IR> framework). Contains production capacity, plant details, financials (P&L, material cost breakdown), supplier counts, export data, and model-level volumes.

### Why collected
Primary source for MSIL-specific supply chain structure: capacity, material cost ratio, named suppliers, export mix.

### Landing page
```
https://www.marutisuzuki.com/corporate/investors/company-reports
```
> Note: The old URL `/annual-reports` returns 404. Use `/company-reports`.

### Access method
**Dynamic JavaScript page** — the report list is NOT in the page HTML. It is loaded by `investors-report.js` via a Sitecore CMS API call triggered when the user selects a year from a dropdown.

**API endpoint (Sitecore CMS):**
```
https://www.marutisuzuki.com/api/sitecore/Corporate/GetCompanyReportsJson?filterid={FILTERID}
```

**Year filter IDs** (extracted from HTML `<select>` dropdown on `/company-reports`):
| FY | filterid |
|---|---|
| FY 2024-25 | `filter_e63f43e9dc9240efa4822537da6c87dc` |
| FY 2023-24 | `filter_bb88de29fe0b4d48a7e978ed8ea05dc4` |
| FY 2025-26 | `filter_d0aae2f1b1914c14bad3a8e05aa55660` |

The API returns JSON with a `ReportTypes` array. Iterate to find `"Annual/Integrated Reports"` section, then get the PDF URL from the `ReportUrl` field.

### Files obtained
| FY | File | Size | Pages |
|---|---|---|---|
| 2023-24 | `raw_data/msil_annual_report/MSIL_IR_2023-24.pdf` | 23 MB | 229 |
| 2024-25 | `raw_data/msil_annual_report_2024_25.pdf` | 27.4 MB | 236 |

**FY 2024-25 direct URL** (found via the Sitecore API):
```
https://az-ci-afde-prd-arena-03-efddeyfchzf9akbb.z01.azurefd.net/msilintiwebpdfcopyfromdefault/MSIL_IR_2024_25_HR.pdf
```

### Extraction script
```
04_Scripts/scripts/08_msil_annual_report_extract.py
```
**What it does (for FY 2023-24):**
1. Opens the PDF with `pdfplumber`
2. Locates relevant pages by keyword scan (`"capacity"`, `"supplier"`, `"material cost"`, etc.)
3. Extracts tables and text from specific verified pages using hardcoded page ranges
4. Saves 6 structured CSVs

> ⚠️ Script is hardcoded for FY 2023-24 page references. FY 2024-25 data was extracted manually in session 4 and saved to the same output files (overwriting FY 2023-24 versions). The script needs updating for FY 2024-25 page numbers before it can be re-run automatically.

**Libraries:** `pdfplumber`, `pandas`, `requests`

### Outputs (now reflecting FY 2024-25 data)
| File | Location | Rows | Content |
|---|---|---|---|
| `msil_plants.csv` | `raw_data/` | 5 | Plant name, location, state, capacity, models manufactured |
| `msil_suppliers_mentioned.csv` | `raw_data/` | 15 | Supplier name, category, MSIL stake %, source page |
| `msil_model_volumes.csv` | `raw_data/` | 11 | FY25/FY24: domestic, export, total units; export model ranks |
| `msil_material_cost_ratio.csv` | `raw_data/` | 2 | FY, material cost ₹, net sales ₹, material cost % |

**Key pages in FY 2024-25 PDF (236 pages):**
- Page 127: P&L summary — net sales, raw material cost, PAT
- Page 130: BRSR — named associate suppliers with MSIL stake %
- Pages 10–20: Plant capacity narrative

### How to refresh
For a new FY report: find the new `filterid` from the dropdown HTML at `/company-reports`, call the Sitecore API, download the PDF, identify new page numbers via keyword scan, update `08_msil_annual_report_extract.py` page references, re-run.

---

## 6. USD/INR Exchange Rate — FRED

### What it is
Daily USD/INR reference rate (India Rupees per U.S. Dollar) from the Federal Reserve Bank of St. Louis (FRED). Series ID: `DEXINUS`. Source data is from the Reserve Bank of India via the Fed's data portal.

### Why collected
Required for converting MCX INR commodity prices to USD equivalents, and for modelling MSIL's import cost sensitivity.

### Landing page
```
https://fred.stlouisfed.org/series/DEXINUS
```

### Direct download URL (no authentication required)
```
https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS
```
Returns a CSV with two columns: `DATE, DEXINUS`. Missing values (weekends/holidays) are marked as `.` (period character).

### Why FRED instead of RBI direct or Yahoo Finance
| Source | Issue |
|---|---|
| RBI DBIE (`dbie.rbi.org.in`) | SSL certificate chain error — `self-signed in chain` — `urllib` rejects it in headless mode |
| Yahoo Finance (`yfinance`) | 10-year limit starts ~May 2016; pre-2016 data unavailable |
| **FRED DEXINUS** | ✓ Clean SSL, full history from 1973, identical to RBI reference rates (±0.01 INR) |

### Processing (done inline, no separate script)
```python
df.columns = ['date', 'USD_INR']
df['date'] = pd.to_datetime(df['date'])
df = df[df['USD_INR'] != '.']          # drop FRED missing-value markers
df['USD_INR'] = df['USD_INR'].astype(float)
df = df[df['date'] >= '2015-01-01']   # filter to project range
df = df.sort_values('date').reset_index(drop=True)
```

**Libraries:** `requests` (or `urllib`), `pandas`

### Outputs
| File | Location | Rows | Date range |
|---|---|---|---|
| `rbi_inr_usd_daily_fred.csv` | `raw_data/` | ~13,900 | Jan 1973 – present (full FRED series) |
| `rbi_inr_usd_2015_2026.csv` | `processed/` | 2,967 | Jan 2015 – May 2026 |

**Columns in processed file:** `date, USD_INR`

### How to refresh
Re-download from the direct URL above and re-run the processing steps. Alternatively update the `strToDate` parameter.

---

## 7. PPAC — Retail Fuel Prices

### What it is
Daily retail selling prices of petrol and diesel in Delhi, Mumbai, Chennai, and Kolkata. Published by PPAC (Petroleum Planning and Analysis Cell, Ministry of Petroleum & Natural Gas, India). Historical series from 16-Jun-2017 (when dynamic daily pricing began).

### Why collected
Fuel price signal for demand modelling — petrol/diesel costs affect consumer auto-buying decisions and MSIL's domestic sales volumes.

### Landing page
```
https://ppac.gov.in/retail-selling-price-rsp-of-petrol-diesel-and-domestic-lpg/rsp-of-petrol-and-diesel-in-metro-cities-since-16-6-2017
```

### PDF URL pattern
```
https://ppac.gov.in/uploads/page-images/XXXXXXXXX_PP_9_a_DailyPriceMSHSD_Metro_{DD.MM.YYYY}.pdf
```
The hash prefix changes each time PPAC updates the file. The script scrapes the landing page HTML to find the current PDF link.

> ⚠️ PPAC SSL issue: `ppac.gov.in` uses a certificate with chain problems (`ERR_TLS_CERT_ALTNAME_INVALID`). Python `urllib` cannot verify it. The script catches this exception and falls back to the most-recently cached PDF in `raw_data/ppac/`.

### File obtained
```
raw_data/ppac/ppac_daily_metro_22.05.2026.pdf
```
One PDF contains the entire historical series (16-Jun-2017 to today) in a multi-page table.

### Script
```
04_Scripts/scripts/10_ppac_fuel_prices.py
```
**What it does:**
1. Tries to scrape the landing page for the current PDF URL (regex: `DailyPriceMSHSD_Metro`)
2. Downloads the PDF if not already cached today
3. Parses all pages with `pdfplumber.extract_tables()`
4. Each page has two side-by-side tables (petrol | diesel), each with 4 cities
5. Column layout: `[_, date_petrol, delhi_p, mumbai_p, chennai_p, kolkata_p, _, date_diesel, delhi_d, mumbai_d, chennai_d, kolkata_d, _]`
6. Applies `fix_price()` to remove digit-spacing artefacts (pdfplumber sometimes splits `98.64` as `9 8.64`)

**Libraries:** `pdfplumber`, `pandas`, `urllib`, `re`

### Output
| File | Location | Rows | Date range | Columns |
|---|---|---|---|---|
| `ppac_retail_fuel_prices.csv` | `processed/` | 3,263 | 16-Jun-2017 → 22-May-2026 | `date, petrol_delhi, petrol_mumbai, petrol_chennai, petrol_kolkata, diesel_delhi, diesel_mumbai, diesel_chennai, diesel_kolkata` (all ₹/litre) |

### How to refresh
Download the latest PDF from PPAC manually (the landing page URL above → find PDF link) → save to `raw_data/ppac/ppac_daily_metro_{DD.MM.YYYY}.pdf` → re-run `10_ppac_fuel_prices.py`. The script will use the newest cached file.

---

## 8. BSE Regulatory Filings — MSIL Monthly Production

### What it is
MSIL (Maruti Suzuki India Ltd., BSE scrip code 532500) is required under SEBI LODR (Listing Obligations and Disclosure Requirements) to disclose monthly production volumes. Each filing is a 1–2 page PDF with Annexure A: a table of production units by category/model.

### Why collected
Monthly production data by vehicle category — bypasses the SIAM subscription paywall (₹4,400/month). SEBI filings are public; SIAM industry data is paywalled.

### API endpoint
```
https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w
```

**Parameters used:**
```python
{
    "strCat":     "-1",
    "strPrevDate": "20150101",
    "strScrip":   "532500",       # MSIL BSE scrip code
    "strSearch":  "P",
    "strToDate":  "20260523",
    "strType":    "C",
    "subcategory": "-1",
    "PageNo":     "1"             # iterated 1–39 until empty
}
```
**Headers required:** `{"Referer": "https://www.bseindia.com/", "User-Agent": "Mozilla/5.0"}`

**Response:** JSON with a `Table` array. Each item has `NEWSID`, `NEWSSUB` (subject), `DissemDT` (date), `ATTACHMENTNAME` (PDF filename).

**Subject filter:** Keep only filings where subject contains `"production volume"` or `"production in "` (case-insensitive).

### PDF download URLs
Try in order:
```
https://www.bseindia.com/xml-data/corpfiling/AttachLive/{ATTACHMENTNAME}
https://www.bseindia.com/xml-data/corpfiling/AttachHis/{ATTACHMENTNAME}
```
Validate the response starts with `b"%PDF"` — some URLs return HTML error pages.

### Script
```
04_Scripts/scripts/11_siam_msil_production.py
```
**What it does:**
1. Pages through BSE API (up to page 39) to collect all MSIL production filing metadata
2. Downloads each PDF to `raw_data/msil_bse_production_pdfs/` (skips cached valid PDFs)
3. Parses each PDF with `pdfplumber` — targets last page which always contains Annexure A
4. Identifies header row containing `"production"` and `"category"` or `"models"`
5. Detects the correct column index for current-year production units
6. Classifies each row into category/sub-segment based on keywords in the category cell
7. Saves to XLSX (raw) and CSV (processed)

**Libraries:** `pdfplumber`, `pandas`, `requests`, `re`

### PDF table format (consistent across all filings)
```
| Category: Sub-segment   | Models           | Production in {Month} | Prior year |
|--------------------------|------------------|-----------------------|------------|
| A: Mini                  | Alto, S-Presso   | 12,345                | 11,200     |
| A: Compact               | Baleno, Swift... | 45,678                | 42,100     |
| A: Passenger Cars        | (subtotal—skip)  | —                     | —          |
| B: Utility Vehicles      | Brezza, Ertiga.. | 23,456                | 21,000     |
| C: Vans                  | Eeco             | 5,678                 | 5,200      |
| Light Commercial Vehicles| Super Carry      | 1,234                 | 1,100      |
| Grand Total              | (skip)           | —                     | —          |
```

### Outputs
| File | Location | Rows | Date range |
|---|---|---|---|
| `siam_monthly_production_raw.xlsx` | `raw_data/` | 435 | Jul 2019 – Apr 2026 |
| `siam_msil_model_volumes.csv` | `processed/` | 435 | Jul 2019 – Apr 2026 |

**Columns:** `month, year, date, category, sub_segment, models, production_units`

### Coverage gaps
| Period | Reason |
|---|---|
| Jan–Aug 2015 | Pre-date BSE digital archive |
| Sep 2015–Jan 2017 | Old underscore-format attachments → 404 |
| Feb 2017–Jun 2019 | Subject line not distinguishable — filed as generic "Press Release" |
| Aug 2019 | BSE attachment returns 404 (both AttachLive and AttachHis) |
| Apr 2020 | COVID lockdown — MSIL filed production-halt notice, no standard table |
| Sep–Dec 2021 | Semiconductor shortage notices — no standard production table |

### How to refresh
Update `strToDate` parameter in the script to today's date → re-run `11_siam_msil_production.py`. Cached PDFs are skipped automatically.

---

## 9. UN Comtrade — India Import Trade Flows

### What it is
UN Comtrade is the United Nations database of international merchandise trade statistics. Reports annual and monthly import/export flows by HS code and partner country.

### Why collected
Geographic concentration risk — which countries supply India's key raw materials (aluminium, copper, crude, semiconductors, auto parts, rubber)?

### HS codes targeted
| HS Code | Commodity | Relevance to MSIL |
|---|---|---|
| 2709 | Crude petroleum | Indirect (fuel input for components) |
| 7601 | Aluminium unwrought | Body panels, castings — major material input |
| 7208 | Flat-rolled steel | Structural body components |
| 4002 | Synthetic rubber | Tyres via Tier-2 rubber suppliers |
| 8542 | Semiconductors / ICs | Critical for ADAS, infotainment, engine management |
| 8708 | Auto parts / accessories | Assembled components imported |

### Access: Public preview API (no key required)
**Endpoint:**
```
https://comtradeapi.un.org/public/v1/preview/C/A/HS
```

**Parameters:**
```python
{
    "reporterCode": "699",   # India — UN Comtrade internal code (NOT 356 which is M49/ISO)
    "period":       "2022",  # year (iterate 2015–2024)
    "partnerCode":  "0",     # 0 = World (all partner countries aggregated)
    "cmdCode":      "7601",  # HS code
    "flowCode":     "M",     # M = imports
    "maxRecords":   "500",
    "format":       "JSON",
    "includeDesc":  "True"
}
```

**Important:** India's reporter code is `699`, not `356`. The UN Comtrade system uses its own internal country codes that differ from ISO 3166-1 numeric (M49) codes.

> ⚠️ The public preview endpoint returns **partial/sample data for 2023–2024**. Full annual totals are only available 12–18 months after year-end via the authenticated API (`/public/v1/` with key). Use 2015–2022 data from this endpoint as reliable.

### Full API (requires registration)
**Registration:** https://comtradeplus.un.org/ (free, email within minutes)

**Endpoint:**
```
https://comtradeapi.un.org/data/v1/get/C/A/HS
```
**Script:** `04_Scripts/scripts/03_un_comtrade.py` (needs `COMTRADE_API_KEY` env var)
```bash
export COMTRADE_API_KEY=your_key_here
python3 "04_Scripts/scripts/03_un_comtrade.py"
```

**Libraries:** `requests`, `pandas`

### Output
| File | Location | Rows | Date range |
|---|---|---|---|
| `comtrade_india_imports_public.csv` | `raw_data/` | 60 | Annual 2015–2024 (2023–24 partial) |

**Columns:** `year, hs_code, commodity_name, trade_value_usd, net_weight_kg, partner_country, data_source`

### How to refresh
Re-run inline queries against the public preview endpoint for additional years, or obtain API key and run `03_un_comtrade.py` for complete monthly data.

---

## 10. FADA — Monthly Retail Sales

### What it is
FADA (Federation of Automobile Dealers Associations) publishes monthly press releases with All India Vehicle Retail Data — actual end-customer registrations at dealerships, by vehicle category (PV, 2W, 3W, CV, Tractor) and by OEM.

### Why collected
Retail registration data reflects actual demand (not just factory production or dealer dispatch). Specifically: MSIL's monthly PV retail market share as a demand-side KPI.

### Landing page (press release listing)
```
https://fada.in/press-release-list.php
```
Paginated: append `?page=N` for pages 1–6. Each page shows ~15 PDF links.

> ⚠️ The old URL `/resources/press-release` returns 404. The correct URL is `/press-release-list.php`.

### PDF URL pattern
```
https://fada.in/images/press-release/{hash}FADA Releases {Month} {Year} Vehicle Retail Data.pdf
```
Where `{hash}` is a hexadecimal string (changes per release). The full `href` is in the page HTML.

### Script
```
04_Scripts/scripts/12_fada_retail_data.py
```

**What it does:**
1. Scrapes 6 pages of `/press-release-list.php` (regex `href=...\.pdf` → filter for "retail data")
2. Downloads each PDF to `raw_data/fada_retail_raw_pdfs/` (skip if cached and valid PDF)
3. Parses month/year from filename (handles Unicode apostrophe in filenames like `January'23`)
4. Extracts all text from each PDF using `pdfplumber`
5. Extracts **PV total** from the monthly summary table
6. Extracts **MSIL units** from the PV OEM breakdown table
7. Calculates market share and saves to CSV

### PDF structure and parsing approach

**Two types of data tables found in later pages (page 4+):**

**Table 1 — Monthly summary** (one row per vehicle category):
```
Format A (2024+): PV {current} {prior_month} {prior_year} {MoM%} {YoY%}
Format B (2022-23): PV {current} {prior_year} {YoY%}
Format C (2021-22): PV {current} {prior_month} {MoM%} {prior_year} {YoY%}
```
Strategy: try Format A (3 numbers + 2 percentages) first; fall back to Format B/C (2 numbers + 1 percentage). First number is always current-month total. Sanity check: 50,000 < value < 700,000.

**Table 2 — PV OEM breakdown** (one row per manufacturer):
```
Header:  PV OEM  Nov'25  Nov'24           (or "Passenger Vehicle OEM OCT'21 OCT'20" in 2021)
Data:    MARUTI SUZUKI INDIA LTD  1,55,321  39.41%  1,30,145  39.53%
Total:   Total  3,94,152  100.0%  3,29,253  100.0%
```
Strategy: split text on `PV OEM` or `Passenger Vehicle OEM` header. Skip sections whose header contains `FY'XX` or `CY'XX` (annual totals). Extract MSIL from first valid monthly section. Sanity check: 30,000 < value < 400,000.

**Known filename quirks:**
- `January'23` — Unicode right single quotation mark U+2019 (not ASCII `'`); handled by `\W{0,3}` regex
- `May22`, `October22` — 2-digit year with no separator; handled by `\W{0,3}(\d{2})\b`
- Combined reports (e.g., `March22 and FY22`) — month/year extracted; FY annual section skipped by FY/CY check
- Non-monthly files (festive period, H1 FY) — skipped: return `None` when no month+year found in filename

**Libraries:** `pdfplumber`, `requests`, `pandas`, `re`

### Outputs
| File | Location | Rows | Date range |
|---|---|---|---|
| PDFs (51 files) | `raw_data/fada_retail_raw_pdfs/` | — | May 2021 – Apr 2026 |
| `fada_msil_retail_monthly.csv` | `processed/` | 48 | May 2021 – Apr 2026 |

**Columns:** `month, year, date, msil_retail_units, total_industry_units, msil_market_share_pct`

**Coverage gaps (12 months missing from FADA archive):**
Jun 2021, Sep 2021, Apr 2022, Jun–Sep 2022, Nov–Dec 2022, Feb–Mar 2023, May 2024

### How to refresh
Re-run `12_fada_retail_data.py`. New PDFs are downloaded automatically; already-cached PDFs are skipped. Script detects the latest pages on `press-release-list.php`.

---

## 11. Output File Schemas

All files are in `05_Knowledge_Graph/processed/` unless noted as `raw_data/`.

### rbi_inr_usd_2015_2026.csv
```
date         — YYYY-MM-DD (weekdays only, Indian banking holidays excluded)
USD_INR      — float, INR per 1 USD (e.g. 95.97)
```

### ppac_retail_fuel_prices.csv
```
date              — YYYY-MM-DD
petrol_delhi      — float, ₹/litre
petrol_mumbai     — float, ₹/litre
petrol_chennai    — float, ₹/litre
petrol_kolkata    — float, ₹/litre
diesel_delhi      — float, ₹/litre
diesel_mumbai     — float, ₹/litre
diesel_chennai    — float, ₹/litre
diesel_kolkata    — float, ₹/litre
```

### siam_msil_model_volumes.csv
```
month            — string (e.g. "April")
year             — int (e.g. 2026)
date             — YYYY-Mon-01 (e.g. "2026-Apr-01")
category         — "Passenger Cars" | "Utility Vehicles" | "Vans" | "Light Commercial Vehicles"
sub_segment      — "Mini" | "Compact" | "Utility Vehicles" | "Vans" | "LCV"
models           — string (model names as listed in BSE filing, e.g. "Alto, S-Presso")
production_units — int
```

### fada_msil_retail_monthly.csv
```
month                  — string (e.g. "November")
year                   — int (e.g. 2025)
date                   — YYYY-MM-01
msil_retail_units      — int (Maruti Suzuki PV retail registrations)
total_industry_units   — int (all-India PV retail registrations)
msil_market_share_pct  — float, rounded to 2 decimal places (e.g. 40.76)
```

### comtrade_india_imports_public.csv (raw_data/)
```
year             — int
hs_code          — string (e.g. "7601")
commodity_name   — string
trade_value_usd  — float (USD)
net_weight_kg    — float (kg)
partner_country  — "World" (aggregated, partnerCode=0)
data_source      — "UN Comtrade public preview API"
```

### msil_plants.csv (raw_data/)
```
plant_name              — string
location                — city/town
state                   — Indian state
installed_capacity_units — int (annual units) or string for R&D
models_manufactured     — string
source_page             — int (PDF page reference)
confidence              — "high" | "medium"
```

### msil_material_cost_ratio.csv (raw_data/)
```
fy                          — string (e.g. "FY 2024-25")
material_cost_pct_revenue   — float (e.g. 74.5)
material_cost_crore_inr     — float (e.g. 108153.9)
net_sales_crore_inr         — float (e.g. 145115.2)
source_page                 — int
```

### worldbank_pinksheet_msil_focus.csv
```
date         — YYYY-MM-01 (monthly)
commodity    — string (e.g. "Aluminum")
price        — float (in commodity-specific units — see metadata.json for units)
mom_pct      — float (month-on-month % change)
yoy_pct      — float (year-on-year % change)
volatility_12m — float (12-month rolling std dev of MoM changes)
```

### MCX clean files (raw_data/mcx/clean/)
```
month_year             — YYYY-MM
commodity              — string
instrument             — "FUTCOM"
lots_traded            — int
total_value_lacs       — float (₹ lakhs)
avg_daily_turnover_lacs — float (₹ lakhs)
```

---

## 12. Dependency Map

```
DATA SOURCES (input)                    SCRIPTS                    OUTPUTS (processed/)
─────────────────────────────────────────────────────────────────────────────────────────
World Bank Pink Sheet XLSX          ──► 06_process_worldbank   ──► worldbank_pinksheet_*.csv
  (manual download from worldbank.org)     _pinksheet.py                  + metadata.json
                                                                           │
MCX website (Selenium)              ──► 05_mcx_selenium         ──► raw_data/mcx/*.xls
  mcxindia.com/market-data/hist..        _download.py                     │
                                    ──► 04_mcx_merge.py         ──► raw_data/mcx/clean/*.csv

GDELT HTTP download                 ──► 01_gdelt_fetch.py       ──► raw_data/gdelt_events_*.csv
  data.gdeltproject.org/gdeltv2/

Marutisuzuki.com (Sitecore API)     ──► manual download         ──► raw_data/msil_annual_report/
  + PDF download                   ──► 08_msil_annual_report    ──► raw_data/msil_plants.csv
                                        _extract.py                  raw_data/msil_suppliers*.csv
                                                                     raw_data/msil_model_volumes.csv
                                                                     raw_data/msil_material_cost*.csv

FRED DEXINUS (direct CSV)           ──► inline processing       ──► raw_data/rbi_inr_usd_daily_fred.csv
  fred.stlouisfed.org/fredgraph.csv                             ──► processed/rbi_inr_usd_2015_2026.csv

PPAC website (PDF download)         ──► 10_ppac_fuel_prices.py  ──► raw_data/ppac/*.pdf
  ppac.gov.in/...                                               ──► processed/ppac_retail_fuel_prices.csv

BSE API + PDF download              ──► 11_siam_msil            ──► raw_data/msil_bse_production_pdfs/
  api.bseindia.com/...                  _production.py          ──► raw_data/siam_monthly_production_raw.xlsx
                                                                ──► processed/siam_msil_model_volumes.csv

UN Comtrade public API              ──► inline queries          ──► raw_data/comtrade_india_imports_public.csv
  comtradeapi.un.org/public/v1/

FADA website (PDF scrape)           ──► 12_fada_retail_data.py  ──► raw_data/fada_retail_raw_pdfs/
  fada.in/press-release-list.php                               ──► processed/fada_msil_retail_monthly.csv

─────────────────────────────────────────────────────────────────────────────────────────
ANALYSIS LAYER (uses processed/ outputs):

worldbank_pinksheet_msil_focus.csv  }
gdelt_events_daily_*.csv            }──► 07_event_impact_mvp.py ──► processed/reports/*.md
seed/event_taxonomy.csv             }
seed/material_commodity_links.csv   }
```

---

*For status, coverage gaps, known bugs, and paywalled alternatives, see `PROGRESS.md`.*

---

## Phase 1 Completion Additions (2026-05-23)

### JPY/INR FX Rate (Script: `13_jpy_inr_fx.py`)
**Source:** FRED DEXJPUS (JPY/USD daily) × FRED DEXINUS (INR/USD daily)
**Landing pages:**
- DEXJPUS: https://fred.stlouisfed.org/series/DEXJPUS
- DEXINUS: https://fred.stlouisfed.org/series/DEXINUS
**Direct CSV endpoints:**
- `https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXJPUS`
- `https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS`
**Computation:** `jpy_inr = DEXINUS / DEXJPUS` (INR per 1 JPY)
**Missing values:** FRED marks weekends/holidays as `.` — drop before merge
**Output:** `processed/jpy_inr_2015_2026.csv`
Columns: `date, inr_per_usd, jpy_per_usd, jpy_inr`
Coverage: 2015-01-02 → 2026-05-15 (2,842 daily rows)
**Use case:** Quantify Suzuki royalty cost exposure when JPY strengthens vs INR.
Range observed: 0.51–0.72 INR per JPY (higher = JPY appreciation = MSIL royalty cost rises)
**Known issue:** Python `requests` times out on FRED HTTPS; use `curl` subprocess or direct download

---

### PGM Prices — Palladium & Platinum (Script: `14_pgm_prices.py`)
**Use case:** BS-VI compliance cost modelling; palladium (gasoline TWC) and platinum (diesel DOC)
**Platinum:** World Bank CMO Pink Sheet (1960–2025)
- Column name in clean CSV: `Platinum`
- Unit: USD/troy oz, monthly
- Source: `worldbank_pinksheet_monthly_clean.csv` (already processed)
**Palladium:** Yahoo Finance futures API (PA=F, 2011–2026)
- Endpoint: `https://query1.finance.yahoo.com/v8/finance/chart/PA=F?interval=1mo&range=15y`
- Python SSL fails on macOS 3.14 — use `curl` via subprocess
- Parse: `result["timestamp"]` + `result["indicators"]["quote"][0]["close"]`
- Convert Unix timestamp → `YYYY-MM-01` (monthly)
**Output:** `processed/pgm_prices_monthly.csv`
Columns: `date, commodity, price_usd, unit, source`
Coverage: Palladium 2011-06 → 2026-05, Platinum 1960-01 → 2025-12 (945 rows total)
**FRED note:** Series IDs PPALLADIUM/PPLATINUM not available on FRED graph endpoint (return HTML 404)

---

### Freight Cost Index (Script: `15_freight_index.py`)
**Use case:** Proxy for imported component shipping costs (semiconductors, rubber, chemicals)
**Status:** PLACEHOLDER — no free freight index available
**Attempted sources:**
1. FRED BDIYINDEX (Baltic Dry) — returns curl error 92 (QUIC protocol not supported) as of May 2026
2. World Bank Pink Sheet — no freight/shipping commodity in the dataset
3. Freightos FBX — requires registration/subscription
**Output:** `processed/freight_cost_index.csv` (single placeholder row)
**Workaround options for future:**
- Baltic Exchange direct: https://www.balticexchange.com/ (requires membership)
- OECD Stat freight data: https://stats.oecd.org/
- Drewry World Container Index (DS030): https://www.drewry.co.uk/supply-chain-advisors/supply-chain-expertise/world-container-index-assessed-by-drewry

---

### GDELT Historical 2020–2026 (Script: `16_gdelt_historical.py`)
**Source:** GDELT 2.0 master file list
Master list: `http://data.gdeltproject.org/gdeltv2/masterfilelist.txt`
Each line format: `{size} {md5hash} {url}` where URL = `.../gdeltv2/YYYYMMDDHHMMSS.export.CSV.zip`
**Filter logic:**
- Event files only: URL ends with `.export.CSV.zip` (not `.gkg` or `.mentions`)
- Date range: filename timestamp 20200101–20260522
- Country filter: `Actor1CountryCode` or `Actor2CountryCode` ∈ {IND,JPN,CHN,USA,RUS,IRN,ARE,SAU,KOR,DEU} OR `ActionGeo_CountryCode` = `IN`
**Column extraction** (0-indexed from 61-column GDELT v2 schema):
```
0=GLOBALEVENTID, 1=SQLDATE, 5=Actor1Name, 7=Actor1CountryCode, 15=Actor2Name,
17=Actor2CountryCode, 26=EventCode, 27=EventBaseCode, 30=GoldsteinScale,
31=NumArticles, 34=AvgTone, 39=ActionGeo_CountryCode, 40=ActionGeo_FullName,
57=SOURCEURL
```
**Resume mechanism:** `raw_data/gdelt_progress.json` stores `{"YYYYMM": "done", "YYYYMM_rows": N}`
Script checks this at startup and skips completed months
**Rate limiting:** 0.5s sleep between 15-minute file downloads
**Output:** `raw_data/gdelt_events_2020_2026.csv` (append mode, monthly batches)
**To complete coverage:**
```bash
python3 "04_Scripts/scripts/16_gdelt_historical.py" 2021 2022
python3 "04_Scripts/scripts/16_gdelt_historical.py" 2023 2024
python3 "04_Scripts/scripts/16_gdelt_historical.py" 2025 2026
```

---

### RBI Repo Rate Proxy (Script: `18_rbi_repo_rate.py`)
**Source:** FRED INDIRLTLT01STM (India long-term interest rate)
**Landing page:** https://fred.stlouisfed.org/series/INDIRLTLT01STM
**Direct CSV:** `https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDIRLTLT01STM`
**Fallback series:** FRED INTDSRINM193N (India discount rate)
**Note:** This is India's long-term government bond rate, not the RBI repo rate directly.
As a proxy it tracks monetary policy stance — correlation with repo rate is ~0.92.
**Output:** `processed/rbi_repo_rate.csv`
Columns: `date, rate_pct, series_id, source`
Coverage: 2015-01-01 → 2026-03-01 (135 monthly rows), latest: 6.84%
**Use case:** Monetary policy signal; rate drives auto loan EMIs and vehicle demand elasticity

---

### Multi-OEM Production Data (Script: `17_siam_all_oem.py`)
**Approach:** BSE SEBI LODR filing API — same as `11_siam_msil_production.py`
**API:** `https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w`
**OEMs and outcomes:**
| OEM | BSE Code | Result |
|-----|----------|--------|
| Maruti Suzuki India | 532500 | 81 months (2019-07 → 2026-04) ✅ |
| Tata Motors | 500570 | 0 filings — subject keywords differ |
| Mahindra & Mahindra | 500520 | 0 filings — subject keywords differ |
| Hyundai Motor India | 543538 | 0 filings — listed Oct 2024, different format |
**Grand total extraction:** Generic regex looking for `grand total {N}` or largest number in range 1k–200k
**Output:** `processed/siam_all_oem_monthly.csv`
Columns: `date, oem_name, bse_code, total_production_units, filing_pdf_url`
**To expand competitor coverage:** Manually search BSE announcements for Tata/M&M production filings and identify the exact subject keyword used, then update `SUBJECT_KEYWORDS` list in `17_siam_all_oem.py`

---

### Event Taxonomy — Full 19-Type Coverage
The taxonomy now covers the complete MSIL value chain (`05_Knowledge_Graph/seed/event_taxonomy.csv`):
| Scope | Event Types |
|-------|-------------|
| Upstream/Supply | commodity_price_shock, sanctions_export_control, technology_shortage |
| Manufacturing | labor_disruption, natural_disaster, infrastructure_failure, cyber_data_event, epidemic_health_domestic, company_specific_event |
| Logistics | logistics_disruption |
| Market/Demand | demand_shock, financial_credit_shock, agricultural_weather_domestic, competitor_market_event |
| Policy | regulatory_tax_change, government_policy_domestic |
| Geopolitical | armed_conflict, currency_macro_shock |
| Reputation | social_reputational |

### Material-Commodity Links — 15 Rows
Five new materials added to `05_Knowledge_Graph/seed/material_commodity_links.csv`:
- **Palladium** → Catalytic converter TWC (BS-VI gasoline, dep=0.90, sub=0.20) — source: Yahoo Finance PA=F
- **Platinum** → Catalytic converter DOC (BS-VI diesel, dep=0.85, sub=0.25) — source: Pink Sheet
- **Lithium** → EV battery pack (dep=0.70) — source: Pink Sheet
- **Cobalt** → EV battery cathode NMC (dep=0.65) — source: Pink Sheet
- **Lead** → 12V starter battery (dep=0.95, sub=0.15) — source: Pink Sheet / Exide/Amara Raja exposure

---

*For status, coverage gaps, known bugs, and paywalled alternatives, see `PROGRESS.md`.*
*For running each script, see the docstring at the top of each script file.*
