"""
MSIL financial constants derived from FY 2024-25 Annual Report and BSE filings.
All values are public disclosures. Used for converting production volume impact to INR.
"""

# FY 2024-25 actuals (public, from Annual Report)
MSIL_ANNUAL_REVENUE_INR_CR = 145000      # ~₹1.45 lakh crore total revenue
MSIL_ANNUAL_UNITS_SOLD = 2170000         # ~21.7 lakh vehicles FY25
MSIL_AVG_REVENUE_PER_VEHICLE_INR = MSIL_ANNUAL_REVENUE_INR_CR * 1e7 / MSIL_ANNUAL_UNITS_SOLD
# ≈ ₹6.68 lakh per vehicle average

MSIL_EBITDA_MARGIN = 0.133               # 13.3% EBITDA margin FY25
MSIL_MATERIAL_COST_RATIO = 0.725         # Materials = 72.5% of net revenue
MSIL_MONTHLY_PRODUCTION_UNITS = 180000   # ~1.8 lakh/month average FY25

# Plant capacities (approximate, from public investor presentations and public
# production-start disclosures). Kharkhoda was updated on 2026-07-02 after
# public reports said its second 250k unit started commercial production on
# 2026-05-18, taking the site to about 500k units/year. Exact utilisation,
# line-wise model allocation, and supplier master linkage remain internal-data
# gaps.
PLANT_CAPACITY = {
    'Gurugram':   200000,   # annual units
    'Manesar':    550000,
    'Hansalpur':  750000,   # Suzuki Motor Gujarat
    'Kharkhoda':  500000,   # Phase 1+2 greenfield (Haryana); target 1,000,000 at full build-out
    'Rohtak':     0,        # R&D/testing centre only — no production capacity
}
TOTAL_ANNUAL_CAPACITY = sum(PLANT_CAPACITY.values())  # 2.0M current public-model capacity

# Material cost share of total material cost (approximate, from industry benchmarks)
MATERIAL_COST_SHARE = {
    'steel':             0.18,
    'aluminium':         0.08,
    'rubber':            0.06,
    'petroleum_plastics':0.08,
    'copper':            0.04,
    'semiconductor':     0.07,
    'palladium':         0.03,
    'platinum':          0.01,
    'lead':              0.02,
    'zinc':              0.02,
    'nickel':            0.02,
    'lithium':           0.01,
    'cobalt':            0.01,
    'glass':             0.03,
    'paint_chemicals':   0.04,
    'other':             0.30,
}

# Inventory buffer by material category (weeks of stock MSIL typically holds)
# Source: Working capital analysis from Annual Report + ACMA industry norms
INVENTORY_BUFFER_WEEKS = {
    'steel':             3,
    'aluminium':         3,
    'rubber':            4,
    'petroleum_plastics':2,
    'copper':            3,
    'semiconductor':     1,    # JIT — most vulnerable
    'palladium':         2,
    'platinum':          2,
    'lead':              4,
    'zinc':              3,
    'nickel':            3,
    'lithium':           6,
    'cobalt':            6,
    'glass':             2,
    'paint_chemicals':   2,
    'default':           3,
}
