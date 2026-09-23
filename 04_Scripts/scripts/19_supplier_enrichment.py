"""
19_supplier_enrichment.py
Enriches MSIL supplier data with BSE codes, location, material category,
tier, substitutability, market cap (via BSE API), and lat/lon coordinates.
"""

import sys
import time
import difflib
import requests
import pandas as pd
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import RAW_DATA_DIR, PROCESSED_DATA_DIR

# ---------------------------------------------------------------------------
# Step 1: Load existing suppliers CSV
# ---------------------------------------------------------------------------
input_path = PROCESSED_DATA_DIR / "msil_suppliers_mentioned.csv"
print(f"Loading suppliers from: {input_path}")
df_existing = pd.read_csv(input_path)
print(f"Columns: {list(df_existing.columns)}")
print(f"Rows: {len(df_existing)}")

# ---------------------------------------------------------------------------
# Step 2: Hardcoded known-suppliers table
# ---------------------------------------------------------------------------
KNOWN_SUPPLIERS_ROWS = [
    ("Maruti Suzuki Powertrain", None, "Haryana", "Gurugram", "powertrain", "Tier1", "LOW"),
    ("Suzuki Motorcycle India", None, "Haryana", "Gurugram", "powertrain", "Related", "LOW"),
    ("Denso India", None, "Haryana", "Gurugram", "electronics_HVAC", "Tier1", "MEDIUM"),
    ("Bosch India", "500530", "Karnataka", "Bengaluru", "fuel_systems_electronics", "Tier1", "MEDIUM"),
    ("Minda Industries", "532539", "Haryana", "Gurugram", "electrical_components", "Tier1", "MEDIUM"),
    ("Motherson Sumi", "517334", "Uttar Pradesh", "Noida", "wiring_harness_mirrors", "Tier1", "LOW"),
    ("Bharat Forge", "500493", "Maharashtra", "Pune", "forgings_crankshaft", "Tier1", "MEDIUM"),
    ("Endurance Technologies", "540153", "Maharashtra", "Aurangabad", "aluminium_castings", "Tier1", "MEDIUM"),
    ("Exide Industries", "500086", "West Bengal", "Kolkata", "batteries_lead_acid", "Tier1", "MEDIUM"),
    ("Amara Raja Batteries", "500008", "Andhra Pradesh", "Tirupati", "batteries_lead_acid", "Tier1", "MEDIUM"),
    ("Sharda Motor Industries", "535602", "Delhi", "New Delhi", "exhaust_systems", "Tier1", "MEDIUM"),
    ("Jay Bharat Maruti", "520066", "Haryana", "Gurugram", "sheet_metal_exhaust", "Tier1", "LOW"),
    ("Krishna Maruti", None, "Haryana", "Gurugram", "seating_sheet_metal", "Tier1", "LOW"),
    ("Manesar Industrial Estate suppliers", None, "Haryana", "Manesar", "mixed", "Tier2_cluster", "MEDIUM"),
    ("Subros", "591165", "Uttar Pradesh", "Noida", "HVAC_AC_compressors", "Tier1", "LOW"),
    ("Lumax Industries", "523217", "Haryana", "Gurugram", "lighting_systems", "Tier1", "MEDIUM"),
    ("Fiem Industries", "532768", "Tamil Nadu", "Chennai", "lighting_mirrors", "Tier1", "MEDIUM"),
    ("Sona BLW Precision", "543300", "Haryana", "Gurugram", "driveshaft_differentials", "Tier1", "LOW"),
    ("Steel Authority of India (SAIL)", "500113", "Delhi", "New Delhi", "steel_flat_products", "Tier2_material", "HIGH"),
    ("Tata Steel", "500470", "Jharkhand", "Jamshedpur", "steel_flat_products", "Tier2_material", "HIGH"),
    ("Hindalco Industries", "500440", "Maharashtra", "Mumbai", "aluminium_sheets_castings", "Tier2_material", "MEDIUM"),
    ("Vedanta", "500295", "Rajasthan", "Udaipur", "zinc_lead_aluminium", "Tier2_material", "MEDIUM"),
    ("MRF Tyres", "500290", "Tamil Nadu", "Chennai", "tyres_rubber", "Tier1", "MEDIUM"),
    ("Apollo Tyres", "500877", "Kerala", "Thrissur", "tyres_rubber", "Tier1", "MEDIUM"),
    ("Ceat Tyres", "500878", "Maharashtra", "Mumbai", "tyres_rubber", "Tier1", "MEDIUM"),
    ("Asahi India Glass (AIS)", "515030", "Haryana", "Gurugram", "glass_windshield", "Tier1", "LOW"),
    ("Pricol", "540726", "Tamil Nadu", "Coimbatore", "instruments_dashboard", "Tier1", "MEDIUM"),
    ("Rane Group", "505800", "Tamil Nadu", "Chennai", "steering_linkages", "Tier1", "MEDIUM"),
    ("Magna Seating India", None, "Maharashtra", "Pune", "seating_systems", "Tier1", "MEDIUM"),
    ("Machino Plastics", "533532", "Haryana", "Gurugram", "plastic_components_bumpers", "Tier1", "MEDIUM"),
]

df_known = pd.DataFrame(
    KNOWN_SUPPLIERS_ROWS,
    columns=["supplier_name", "bse_code", "state", "city", "material_category", "tier", "substitutability"],
)
print(f"\nKnown suppliers table: {len(df_known)} rows")

# ---------------------------------------------------------------------------
# Step 3: Fuzzy-match existing suppliers to known suppliers
# ---------------------------------------------------------------------------
known_names = df_known["supplier_name"].tolist()

# Determine the name column in df_existing
name_col = None
for candidate in ["supplier_name", "name", "supplier", "company_name", "entity_name"]:
    if candidate in df_existing.columns:
        name_col = candidate
        break
if name_col is None:
    # Fall back to first column
    name_col = df_existing.columns[0]
    print(f"Warning: no standard name column found; using '{name_col}' as supplier name column.")
else:
    print(f"\nUsing '{name_col}' as supplier name column.")

enrich_cols = ["bse_code", "state", "city", "material_category", "tier", "substitutability"]

# Add enrichment columns (initialise as NaN)
for col in enrich_cols:
    df_existing[col] = None

matched_count = 0
for idx, row in df_existing.iterrows():
    raw_name = str(row[name_col])
    matches = difflib.get_close_matches(raw_name, known_names, n=1, cutoff=0.7)
    if matches:
        matched_count += 1
        best = matches[0]
        known_row = df_known[df_known["supplier_name"] == best].iloc[0]
        for col in enrich_cols:
            df_existing.at[idx, col] = known_row[col]

print(f"Fuzzy-matched {matched_count} / {len(df_existing)} existing suppliers to known-suppliers table.")

# Append any known suppliers that did NOT match anything in df_existing
matched_known_names = set()
for idx, row in df_existing.iterrows():
    raw_name = str(row[name_col])
    matches = difflib.get_close_matches(raw_name, known_names, n=1, cutoff=0.7)
    if matches:
        matched_known_names.add(matches[0])

unmatched_known = df_known[~df_known["supplier_name"].isin(matched_known_names)].copy()
if not unmatched_known.empty:
    # Rename supplier_name to match the existing name column
    unmatched_known = unmatched_known.rename(columns={"supplier_name": name_col})
    df_existing = pd.concat([df_existing, unmatched_known], ignore_index=True)
    print(f"Appended {len(unmatched_known)} unmatched known suppliers as new rows.")

# ---------------------------------------------------------------------------
# Step 4: BSE API — fetch market cap, sector, industry for listed suppliers
# ---------------------------------------------------------------------------
BSE_API_URL = "https://api.bseindia.com/BseIndiaAPI/api/ComHeader/w?quotetype=EQ&scrip={}"
BSE_HEADERS = {
    "Referer": "https://www.bseindia.com/",
    "User-Agent": "Mozilla/5.0",
}

df_existing["mktcap"] = None
df_existing["bse_sector"] = None
df_existing["bse_industry"] = None

listed_mask = df_existing["bse_code"].notna() & (df_existing["bse_code"] != "")
listed_indices = df_existing[listed_mask].index.tolist()
print(f"\nFetching BSE market data for {len(listed_indices)} listed suppliers...")

for idx in listed_indices:
    code = str(df_existing.at[idx, "bse_code"]).strip()
    url = BSE_API_URL.format(code)
    try:
        resp = requests.get(url, headers=BSE_HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        df_existing.at[idx, "mktcap"] = data.get("mktcap")
        df_existing.at[idx, "bse_sector"] = data.get("sector")
        df_existing.at[idx, "bse_industry"] = data.get("industry")
        print(f"  [{code}] OK — mktcap={data.get('mktcap')}")
    except Exception as exc:
        print(f"  [{code}] Skipped ({type(exc).__name__}: {exc})")
    time.sleep(0.2)

# ---------------------------------------------------------------------------
# Step 5: Add lat/lon from hardcoded city coordinates
# ---------------------------------------------------------------------------
CITY_COORDS = {
    "Gurugram": (28.4595, 77.0266),
    "Manesar": (28.3673, 76.9473),
    "Noida": (28.5355, 77.3910),
    "Pune": (18.5204, 73.8567),
    "Mumbai": (19.0760, 72.8777),
    "Chennai": (13.0827, 80.2707),
    "Bengaluru": (12.9716, 77.5946),
    "Kolkata": (22.5726, 88.3639),
    "Tirupati": (13.6288, 79.4192),
    "New Delhi": (28.6139, 77.2090),
    "Aurangabad": (19.8762, 75.3433),
    "Thrissur": (10.5276, 76.2144),
    "Jamshedpur": (22.8046, 86.2029),
    "Coimbatore": (11.0168, 76.9558),
    "Udaipur": (24.5854, 73.7125),
}

df_existing["lat"] = df_existing["city"].map(
    lambda c: CITY_COORDS.get(str(c), (None, None))[0] if pd.notna(c) else None
)
df_existing["lon"] = df_existing["city"].map(
    lambda c: CITY_COORDS.get(str(c), (None, None))[1] if pd.notna(c) else None
)

# ---------------------------------------------------------------------------
# Output: save enriched CSV
# ---------------------------------------------------------------------------
output_path = PROCESSED_DATA_DIR / "msil_suppliers_enriched.csv"
df_existing.to_csv(output_path, index=False)
print(f"\nSaved enriched suppliers to: {output_path}")

# Summary statistics
total = len(df_existing)
with_location = df_existing["state"].notna().sum()
with_bse = df_existing["bse_code"].notna().sum()
print(f"\n--- Summary ---")
print(f"Total suppliers  : {total}")
print(f"With location    : {with_location}")
print(f"With BSE code    : {with_bse}")
