"""
05_mcx_selenium_download.py
===========================
PURPOSE : Auto-download MCX India historical commodity data, one year at a time
          (MCX server enforces a 365-day max per request).

WHAT IT DOWNLOADS
  Monthwise Detail Report → Export to Excel from:
  https://www.mcxindia.com/market-data/historical-data
  Data type : monthly aggregate (Traded Lots, Total Value ₹ Lacs, Avg Daily Turnover)
  NOT daily OHLC prices — for prices use Datewise mode (future work).

SETUP (one-time)
    pip install selenium webdriver-manager

USAGE
    python "04_Scripts/scripts/05_mcx_selenium_download.py"
    Chrome will open visibly — MCX blocks headless user-agents.

OUTPUT
    05_Knowledge_Graph/raw_data/mcx/mcx_{commodity}_{year}.xls
    Files are HTML tables exported with an .xls extension (MCX's format).
    Safe to re-run: existing files are skipped automatically.

AFTER DOWNLOAD
    python "04_Scripts/scripts/04_mcx_merge.py"

PAGE INTERACTION FLOW (as of May 2026 — MCX may change layout again)
    1. Select radio: Monthwise
    2. Select instrument: FUTCOM
    3. Select segment: ENERGY or BASE METALS
    4. Select commodity head: CRUDEOIL, NATURALGAS, etc.
    5. Select contract: CRUDEOILM, NATURALGAS, ALUMINIUM, etc.
    6. Set From/To month + year (uses ddlFromMonthYear, NOT ddlFromYear)
    7. Click "Detail Report" → page loads data table
    8. Click "Export to Excel" link (appears after data loads)
    9. Wait for .xls file to appear in download dir, rename it

KNOWN ISSUES / HISTORY
  - MCX redesigned their page in 2025/2026; original selectors (#ddlCategory etc.)
    were replaced. All IDs re-confirmed by live page inspection May 2026.
  - CRUDEOILM returns "Data not available" for 2020–2022. Full CRUDEOIL contract
    is used as fallback for those years — volumes are NOT comparable across contracts.
  - JAN 2025 → MAY 2026 is >365 days; split into 2025 + 2026 batches.

"""

import time
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

SCRIPT_DIR   = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[1]
DOWNLOAD_DIR = PROJECT_ROOT / "05_Knowledge_Graph" / "raw_data" / "mcx"
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# (file_slug, segment, commodity_head, contract)
# Segment / CommodityHead / Contract must match visible text in MCX dropdowns exactly.
COMMODITIES = [
    ("crudeoil",   "ENERGY",      "CRUDEOIL",   "CRUDEOILM"),
    ("naturalgas", "ENERGY",      "NATURALGAS",  "NATURALGAS"),
    ("aluminium",  "BASE METALS", "ALUMINIUM",   "ALUMINIUM"),
    ("copper",     "BASE METALS", "COPPER",      "COPPER"),
    ("zinc",       "BASE METALS", "ZINC",        "ZINC"),
]

YEAR_RANGES = [
    ("JAN", "2015", "DEC", "2015"),
    ("JAN", "2016", "DEC", "2016"),
    ("JAN", "2017", "DEC", "2017"),
    ("JAN", "2018", "DEC", "2018"),
    ("JAN", "2019", "DEC", "2019"),
    ("JAN", "2020", "DEC", "2020"),
    ("JAN", "2021", "DEC", "2021"),
    ("JAN", "2022", "DEC", "2022"),
    ("JAN", "2023", "DEC", "2023"),
    ("JAN", "2024", "DEC", "2024"),
    ("JAN", "2025", "DEC", "2025"),
    ("JAN", "2026", "MAY", "2026"),
]

MCX_URL = "https://www.mcxindia.com/market-data/historical-data"

# Element IDs confirmed via live page inspection (May 2026)
SEL = {
    "radio_monthwise_id": "Monthwise",
    "dd_instrument":      "ddlInstrumentName",
    "dd_segment":         "cph_InnerContainerRight_C004_ddlSegment",
    "dd_commodity":       "ddlCommodityHead",
    "dd_contract":        "ddlCommodityContract",
    "dd_from_month":      "cph_InnerContainerRight_C004_ddlFromMonth",
    "dd_from_year":       "cph_InnerContainerRight_C004_ddlFromMonthYear",
    "dd_to_month":        "cph_InnerContainerRight_C004_ddlToMonth",
    "dd_to_year":         "cph_InnerContainerRight_C004_ddlToMonthYear",
    "btn_detail":         "btnDetail",
    "btn_export":         "cph_InnerContainerRight_C004_lnkExportToExcelHistoricalDetails",
    "err_msg":            ".error-message, .errormsg, span[style*='color:Red']",
}

DOWNLOAD_TIMEOUT_SEC = 60
POLL_INTERVAL_SEC    = 1.0
PAGE_LOAD_WAIT_SEC   = 4
DROPDOWN_WAIT_SEC    = 2
BETWEEN_DL_WAIT_SEC  = 4


def setup_driver(download_dir: Path):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from webdriver_manager.chrome import ChromeDriverManager
    from selenium.webdriver.chrome.service import Service

    opts = Options()
    opts.add_experimental_option("prefs", {
        "download.default_directory": str(download_dir),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
    })
    opts.add_argument("--log-level=3")
    opts.add_argument("--disable-notifications")
    opts.add_argument("--disable-popup-blocking")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=opts)
    driver.implicitly_wait(10)
    return driver


def wait_for_download(download_dir: Path, before_files: set,
                      timeout: int = DOWNLOAD_TIMEOUT_SEC) -> Path | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(POLL_INTERVAL_SEC)
        current = set(download_dir.glob("*"))
        new_files = current - before_files
        completed = [f for f in new_files
                     if f.suffix not in (".crdownload", ".tmp", ".part")
                     and not f.name.startswith(".")]
        if completed:
            return sorted(completed, key=lambda f: f.stat().st_mtime)[-1]
    return None


def select_by_id(driver, el_id: str, option_text: str, wait: float = 1.0):
    """Select a <select> by element ID and visible text (partial match ok)."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select, WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC

    el = WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.ID, el_id))
    )
    sel = Select(el)
    options_text = [o.text.strip() for o in sel.options]
    if option_text in options_text:
        sel.select_by_visible_text(option_text)
    else:
        match = next((t for t in options_text if option_text in t), None)
        if match:
            sel.select_by_visible_text(match)
            log.debug(f"  Partial match '{option_text}' → '{match}'")
        else:
            raise ValueError(
                f"'{option_text}' not found in #{el_id}. Available: {options_text}"
            )
    time.sleep(wait)


def download_one(driver, slug: str, segment: str, commodity: str,
                 contract: str, from_m: str, from_y: str,
                 to_m: str, to_y: str) -> Path | None:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC

    before = set(DOWNLOAD_DIR.glob("*"))

    driver.get(MCX_URL)
    time.sleep(PAGE_LOAD_WAIT_SEC)

    try:
        # 1. Monthwise radio (id="Monthwise")
        radio = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, SEL["radio_monthwise_id"]))
        )
        if not radio.is_selected():
            radio.click()
        time.sleep(0.5)

        # 2. Instrument → FUTCOM
        select_by_id(driver, SEL["dd_instrument"], "FUTCOM", wait=DROPDOWN_WAIT_SEC)

        # 3. Segment (ENERGY / BASE METALS)
        select_by_id(driver, SEL["dd_segment"], segment, wait=DROPDOWN_WAIT_SEC)

        # 4. Commodity head
        select_by_id(driver, SEL["dd_commodity"], commodity, wait=DROPDOWN_WAIT_SEC)

        # 5. Contract
        select_by_id(driver, SEL["dd_contract"], contract, wait=DROPDOWN_WAIT_SEC)

        # 6. From date
        select_by_id(driver, SEL["dd_from_month"], from_m, wait=0.5)
        select_by_id(driver, SEL["dd_from_year"],  from_y, wait=0.5)

        # 7. To date
        select_by_id(driver, SEL["dd_to_month"], to_m, wait=0.5)
        select_by_id(driver, SEL["dd_to_year"],  to_y, wait=0.5)

        # 8. Check for inline error
        errs = driver.find_elements(By.CSS_SELECTOR, SEL["err_msg"])
        for e in errs:
            if e.is_displayed() and e.text.strip():
                log.warning(f"  MCX error: {e.text.strip()}")
                return None

        # 9. Click Detail Report — loads data table on page
        btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, SEL["btn_detail"]))
        )
        btn.click()
        log.info("  Clicked Detail Report — waiting for data table ...")

        # 10. Wait for Export link to become clickable (signals data loaded)
        export_btn = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable((By.ID, SEL["btn_export"]))
        )
        log.info("  Data loaded — clicking Export to Excel ...")
        export_btn.click()

        # 11. Wait for the downloaded file to appear
        new_file = wait_for_download(DOWNLOAD_DIR, before)
        return new_file

    except Exception as exc:
        log.error(f"  Exception: {exc}")
        return None


def main():
    log.info("=" * 60)
    log.info("MCX Historical Data — Selenium Downloader")
    log.info(f"Output dir: {DOWNLOAD_DIR}")
    log.info("=" * 60)

    try:
        from selenium import webdriver
    except ImportError:
        print("[ERROR] Run:  pip install selenium webdriver-manager")
        return

    driver = setup_driver(DOWNLOAD_DIR)
    log.info("Chrome opened.")

    results = {"ok": [], "fail": [], "skip": []}

    try:
        for slug, segment, commodity, contract in COMMODITIES:
            log.info(f"\n{'─'*55}")
            log.info(f"Commodity: {commodity}  segment: {segment}")
            log.info(f"{'─'*55}")

            for from_m, from_y, to_m, to_y in YEAR_RANGES:
                stem = f"mcx_{slug}_{from_y}"
                existing = next(
                    (DOWNLOAD_DIR / f"{stem}{ext}" for ext in [".xls", ".xlsx", ".csv"]
                     if (DOWNLOAD_DIR / f"{stem}{ext}").exists()),
                    None,
                )
                if existing:
                    log.info(f"  SKIP (exists): {existing.name}")
                    results["skip"].append(existing.name)
                    continue

                log.info(f"  {from_m} {from_y} → {to_m} {to_y} ...")

                downloaded = download_one(
                    driver, slug, segment, commodity, contract,
                    from_m, from_y, to_m, to_y
                )

                if downloaded and downloaded.exists():
                    dest = DOWNLOAD_DIR / f"{stem}{downloaded.suffix}"
                    downloaded.rename(dest)
                    size_kb = dest.stat().st_size // 1024
                    log.info(f"  OK: {dest.name} ({size_kb} KB)")
                    results["ok"].append(dest.name)
                else:
                    log.warning(f"  FAIL: {stem}")
                    results["fail"].append(stem)

                time.sleep(BETWEEN_DL_WAIT_SEC)

    finally:
        driver.quit()
        log.info("Chrome closed.")

    print("\n" + "=" * 55)
    print("DOWNLOAD SUMMARY")
    print("=" * 55)
    print(f"  Success : {len(results['ok'])}")
    print(f"  Skipped : {len(results['skip'])}  (already existed)")
    print(f"  Failed  : {len(results['fail'])}")

    if results["fail"]:
        print("\nFailed downloads:")
        for f in results["fail"]:
            print(f"  - {f}")

    if results["ok"] or results["skip"]:
        print(f"\nFiles in: {DOWNLOAD_DIR}")
        print("\nNext step:")
        print('  python "04_Scripts/scripts/04_mcx_merge.py"')


if __name__ == "__main__":
    main()
