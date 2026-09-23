"""
20_kg_nodes.py
===============
PURPOSE : Build all Knowledge Graph node tables from processed data.
          7 node types → 05_Knowledge_Graph/kg/nodes/

NODE TYPES
    plants, vehicle_models, materials, commodities,
    suppliers, geographies, event_types
"""

from __future__ import annotations
import sys
from pathlib import Path
import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from config import PROCESSED_DATA_DIR, DATA_ROOT

KG_DIR    = DATA_ROOT / "kg"
NODES_DIR = KG_DIR / "nodes"
SEED_DIR  = DATA_ROOT / "seed"
NODES_DIR.mkdir(parents=True, exist_ok=True)


# ── helpers ───────────────────────────────────────────────────────────────────

def node_id(prefix: str, name: str) -> str:
    return f"{prefix}_{name.lower().replace(' ', '_').replace('/', '_').replace(',','').replace('(','').replace(')','')}"


# ── Node 1: Plants ────────────────────────────────────────────────────────────

PLANT_LOCATIONS = {
    "Gurugram":  (28.4595, 77.0266, "Haryana", True),
    "Manesar":   (28.3673, 76.9473, "Haryana", True),
    "Kharkhoda": (28.9040, 76.9813, "Haryana", True),
    "Hansalpur": (22.8380, 72.3078, "Gujarat", False),
    "Rohtak":    (28.8955, 76.5682, "Haryana", True),
}

def build_plants() -> pd.DataFrame:
    src = PROCESSED_DATA_DIR / "msil_plants.csv"
    if not src.exists():
        print(f"  WARN: {src.name} not found")
        return pd.DataFrame()
    df = pd.read_csv(src)
    rows = []
    for _, row in df.iterrows():
        # Handle actual column names: location_city, facility_name, capacity_units_mn_pa
        city_raw = str(row.get("location_city", row.get("city", row.get("location", "")))).strip()
        name_raw = str(row.get("facility_name", row.get("plant_name", row.get("name", city_raw)))).strip()

        # Match city to location dict
        matched = next((k for k in PLANT_LOCATIONS if k.lower() in city_raw.lower()), None)
        if matched is None:
            matched = city_raw
        lat, lon, state_loc, haryana = PLANT_LOCATIONS.get(matched, (None, None, "Unknown", False))
        state = str(row.get("state", state_loc)).strip() or state_loc

        # Capacity (convert mn units to units)
        cap = None
        for cap_col in ["annual_capacity_units", "capacity_units_mn_pa", "capacity"]:
            raw = str(row.get(cap_col, "")).replace(",", "").strip()
            try:
                val = float(raw)
                if cap_col == "capacity_units_mn_pa":
                    val = int(val * 1_000_000)
                else:
                    val = int(val)
                cap = val
                break
            except (ValueError, TypeError):
                continue

        rows.append({
            "node_id":               node_id("plant", city_raw),
            "node_type":             "plant",
            "plant_name":            name_raw,
            "city":                  city_raw,
            "state":                 state,
            "lat":                   lat,
            "lon":                   lon,
            "annual_capacity_units": cap,
            "haryana_risk_flag":     haryana,
            "data_source":           "msil_plants.csv",
        })
    out = pd.DataFrame(rows)
    out.to_csv(NODES_DIR / "plants.csv", index=False)
    print(f"  plants.csv: {len(out)} nodes")
    return out


# ── Node 2: Vehicle Models ────────────────────────────────────────────────────

MODEL_META = {
    "Alto":        ("Entry Hatchback",   "Petrol",        "high_rubber_high_steel"),
    "S-Presso":    ("Micro SUV",         "Petrol/CNG",    "high_rubber_high_steel"),
    "Wagon R":     ("Hatchback",         "Petrol/CNG",    "standard"),
    "WagonR":      ("Hatchback",         "Petrol/CNG",    "standard"),
    "Swift":       ("Premium Hatchback", "Petrol",        "standard_plus_electronics"),
    "Baleno":      ("Premium Hatchback", "Petrol",        "high_electronics"),
    "Dzire":       ("Compact Sedan",     "Petrol",        "standard_plus_electronics"),
    "Ertiga":      ("MPV",               "Petrol/CNG",    "high_steel_seating"),
    "Brezza":      ("Compact SUV",       "Petrol",        "high_aluminium_electronics"),
    "Victoris":    ("Mid SUV",           "Petrol/Hybrid", "high_electronics_lithium"),
    "Grand Vitara":("Mid SUV",           "Petrol/Hybrid", "high_electronics_lithium"),
    "Jimny":       ("Lifestyle 4x4",     "Petrol",        "high_steel"),
    "Fronx":       ("Crossover",         "Petrol",        "standard_plus_electronics"),
    "Invicto":     ("Premium MPV",       "Petrol/Hybrid", "high_electronics_lithium"),
    "Eeco":        ("Van",               "Petrol/CNG",    "commercial_grade"),
    "Super Carry": ("LCV",               "Petrol/CNG",    "commercial_grade"),
    "Ignis":       ("Compact Hatchback", "Petrol",        "standard_plus_electronics"),
    "XL6":         ("MPV",               "Petrol/CNG",    "high_steel_seating"),
    "Ciaz":        ("Sedan",             "Petrol",        "standard_plus_electronics"),
    "Celerio":     ("Hatchback",         "Petrol/CNG",    "standard"),
}

def build_vehicle_models() -> pd.DataFrame:
    siam_path = PROCESSED_DATA_DIR / "siam_msil_model_volumes.csv"
    rows = []
    seen = set()

    if siam_path.exists():
        df = pd.read_csv(siam_path)
        # Aggregate average monthly production per model-like grouping
        if "models" in df.columns and "production_units" in df.columns:
            grp = df.groupby("models")["production_units"].mean().reset_index()
            for _, row in grp.iterrows():
                model = str(row["models"]).strip()
                if model in seen or not model:
                    continue
                seen.add(model)
                meta = MODEL_META.get(model, ("Unknown", "Unknown", "standard"))
                rows.append({
                    "node_id":                   node_id("model", model),
                    "node_type":                 "vehicle_model",
                    "model_name":                model,
                    "segment":                   meta[0],
                    "fuel_type":                 meta[1],
                    "avg_monthly_units":         round(row["production_units"]),
                    "material_dependency_profile": meta[2],
                    "data_source":               "siam_msil_model_volumes.csv",
                })

    # Add models from MODEL_META that aren't in SIAM data
    for model, meta in MODEL_META.items():
        if model not in seen:
            rows.append({
                "node_id":                   node_id("model", model),
                "node_type":                 "vehicle_model",
                "model_name":                model,
                "segment":                   meta[0],
                "fuel_type":                 meta[1],
                "avg_monthly_units":         None,
                "material_dependency_profile": meta[2],
                "data_source":               "MODEL_META_hardcoded",
            })
            seen.add(model)

    out = pd.DataFrame(rows).drop_duplicates(subset=["model_name"]).reset_index(drop=True)
    out.to_csv(NODES_DIR / "vehicle_models.csv", index=False)
    print(f"  vehicle_models.csv: {len(out)} nodes")
    return out


# ── Node 3: Materials ─────────────────────────────────────────────────────────

def build_materials() -> pd.DataFrame:
    src = SEED_DIR / "material_commodity_links.csv"
    df = pd.read_csv(src)
    df["node_id"]   = df["material"].apply(lambda x: node_id("material", str(x)))
    df["node_type"] = "material"
    cols = ["node_id", "node_type", "material", "material_category",
            "linked_commodity", "dependency_strength", "substitutability", "confidence", "notes"]
    out = df[[c for c in cols if c in df.columns]].copy()
    out.to_csv(NODES_DIR / "materials.csv", index=False)
    print(f"  materials.csv: {len(out)} nodes")
    return out


# ── Node 4: Commodities ───────────────────────────────────────────────────────

MSIL_COMMODITIES = {
    "Aluminum", "Copper", "Crude oil, average", "Natural gas index",
    "Rubber, TSR20", "Rubber, RSS3", "Lead", "Iron ore, cfr spot",
    "Nickel", "Zinc", "Tin", "Platinum",
}

def build_commodities() -> pd.DataFrame:
    pink = PROCESSED_DATA_DIR / "worldbank_pinksheet_monthly_clean.csv"
    pgm  = PROCESSED_DATA_DIR / "pgm_prices_monthly.csv"
    rows = []

    if pink.exists():
        df = pd.read_csv(pink)
        for comm, grp in df.groupby("commodity"):
            if not any(msil_c.lower() in comm.lower() or comm.lower() in msil_c.lower()
                       for msil_c in MSIL_COMMODITIES):
                continue
            grp = grp.dropna(subset=["price"]).sort_values("date")
            if grp.empty:
                continue
            latest = grp.iloc[-1]
            mom  = grp["mom_change_pct"].iloc[-1] if "mom_change_pct" in grp else None
            yoy  = grp["yoy_change_pct"].iloc[-1] if "yoy_change_pct" in grp else None
            vol  = grp["rolling_12m_volatility_pct"].iloc[-1] if "rolling_12m_volatility_pct" in grp else None
            rows.append({
                "node_id":         node_id("commodity", comm),
                "node_type":       "commodity",
                "commodity_name":  comm,
                "price_unit":      str(latest.get("unit", "")),
                "price_source":    "WorldBank_PinkSheet",
                "latest_price":    latest["price"],
                "latest_date":     latest["date"],
                "mom_change_pct":  mom,
                "yoy_change_pct":  yoy,
                "volatility_30d":  vol,
            })

    # Add Palladium from PGM file
    if pgm.exists():
        pgm_df = pd.read_csv(pgm)
        pallad = pgm_df[pgm_df["commodity"] == "Palladium"].sort_values("date")
        if not pallad.empty:
            lat = pallad.iloc[-1]
            rows.append({
                "node_id":        node_id("commodity", "Palladium"),
                "node_type":      "commodity",
                "commodity_name": "Palladium",
                "price_unit":     "USD/troy oz",
                "price_source":   "Yahoo_Finance_PA_F",
                "latest_price":   lat["price_usd"],
                "latest_date":    lat["date"],
                "mom_change_pct": None,
                "yoy_change_pct": None,
                "volatility_30d": None,
            })

    out = pd.DataFrame(rows).drop_duplicates(subset=["commodity_name"]).reset_index(drop=True)
    out.to_csv(NODES_DIR / "commodities.csv", index=False)
    print(f"  commodities.csv: {len(out)} nodes")
    return out


# ── Node 5: Suppliers ─────────────────────────────────────────────────────────

def build_suppliers() -> pd.DataFrame:
    enriched = PROCESSED_DATA_DIR / "msil_suppliers_enriched.csv"
    fallback = PROCESSED_DATA_DIR / "msil_suppliers_mentioned.csv"

    src = enriched if enriched.exists() else fallback
    df = pd.read_csv(src)

    rows = []
    for _, row in df.iterrows():
        # Handle both supplier_name (new) and entity_name (original CSV column)
        name = str(row.get("supplier_name", row.get("entity_name", row.get("name", "")))).strip()
        rows.append({
            "node_id":          node_id("supplier", name),
            "node_type":        "supplier",
            "supplier_name":    name,
            "tier":             row.get("tier", None),
            "state":            row.get("state", None),
            "city":             row.get("city", None),
            "lat":              row.get("lat", None),
            "lon":              row.get("lon", None),
            "material_category": row.get("material_category", None),
            "bse_code":         row.get("bse_code", None),
            "substitutability": row.get("substitutability", None),
            "confidence":       "MEDIUM",
        })
    out = pd.DataFrame(rows).drop_duplicates(subset=["supplier_name"]).reset_index(drop=True)
    out.to_csv(NODES_DIR / "suppliers.csv", index=False)
    print(f"  suppliers.csv: {len(out)} nodes")
    return out


# ── Node 6: Geographies ───────────────────────────────────────────────────────

KEY_GEOGRAPHIES = [
    ("India",        "India",        "country", 20.6,   78.9,  "HIGH"),   # country-level node for national events
    ("Haryana",      "India",        "state",   28.4,   76.5,  "HIGH"),
    ("Gujarat",      "India",        "state",   22.3,   72.0,  "HIGH"),
    ("Maharashtra",  "India",        "state",   19.2,   73.0,  "MEDIUM"),
    ("Tamil Nadu",   "India",        "state",   11.1,   78.7,  "MEDIUM"),
    ("Karnataka",    "India",        "state",   15.3,   75.7,  "MEDIUM"),
    ("Uttar Pradesh","India",        "state",   27.1,   80.8,  "MEDIUM"),
    ("Andhra Pradesh","India",       "state",   15.9,   79.7,  "LOW"),
    ("West Bengal",  "India",        "state",   22.6,   88.4,  "LOW"),
    ("Jharkhand",    "India",        "state",   23.6,   85.3,  "LOW"),
    ("Rajasthan",    "India",        "state",   27.0,   74.2,  "LOW"),
    ("Japan",        "Japan",        "country", 36.2,  138.2,  "HIGH"),
    ("South Korea",  "South Korea",  "country", 35.9,  127.7,  "MEDIUM"),
    ("China",        "China",        "country", 35.0,  105.0,  "HIGH"),
    ("Germany",      "Germany",      "country", 51.2,   10.4,  "MEDIUM"),
    ("Middle East",  "Region",       "region",  24.0,   54.0,  "HIGH"),
    ("Russia",       "Russia",       "country", 61.5,  105.3,  "MEDIUM"),
    ("South Africa", "South Africa", "country",-28.5,   24.7,  "MEDIUM"),
    ("DRC Congo",    "Congo",        "country",  -4.0,  21.8,  "LOW"),
    ("Chile",        "Chile",        "country", -35.7, -71.5,  "LOW"),
    ("Indonesia",    "Indonesia",    "country",  -0.8, 113.9,  "MEDIUM"),
    ("Mexico",       "Mexico",       "country",  23.6, -102.6, "MEDIUM"),
    ("Saudi Arabia", "Saudi Arabia", "country",  23.9,  45.1,  "MEDIUM"),
]

def build_geographies() -> pd.DataFrame:
    rows = []
    for name, country, level, lat, lon, exposure in KEY_GEOGRAPHIES:
        rows.append({
            "node_id":            node_id("geo", name),
            "node_type":          "geography",
            "name":               name,
            "country":            country,
            "geo_level":          level,
            "lat":                lat,
            "lon":                lon,
            "msil_exposure_level": exposure,
        })
    out = pd.DataFrame(rows)
    out.to_csv(NODES_DIR / "geographies.csv", index=False)
    print(f"  geographies.csv: {len(out)} nodes")
    return out


# ── Node 7: Event Types ───────────────────────────────────────────────────────

EVENT_STAGE_MAP = {
    "armed_conflict":              ("geopolitical",  "Upstream+Logistics",   14,  "HIGH"),
    "sanctions_export_control":    ("geopolitical",  "Upstream",             30,  "HIGH"),
    "commodity_price_shock":       ("market",        "Upstream",              7,  "HIGH"),
    "logistics_disruption":        ("operations",    "Logistics",            14,  "MEDIUM"),
    "natural_disaster":            ("operations",    "Upstream+Logistics",   30,  "HIGH"),
    "regulatory_tax_change":       ("policy",        "All",                  90,  "MEDIUM"),
    "labor_disruption":            ("operations",    "Manufacturing",         7,  "MEDIUM"),
    "technology_shortage":         ("supply",        "Upstream",             60,  "HIGH"),
    "currency_macro_shock":        ("market",        "All",                  14,  "MEDIUM"),
    "demand_shock":                ("market",        "Downstream-Customer",  30,  "HIGH"),
    "financial_credit_shock":      ("financial",     "Downstream-Customer",  60,  "HIGH"),
    "company_specific_event":      ("operations",    "All",                   3,  "HIGH"),
    "competitor_market_event":     ("market",        "Downstream-Market",    30,  "LOW"),
    "infrastructure_failure":      ("operations",    "Manufacturing",         1,  "HIGH"),
    "agricultural_weather_domestic":("market",       "Downstream-Customer",  90,  "LOW"),
    "government_policy_domestic":  ("policy",        "All",                  60,  "MEDIUM"),
    "cyber_data_event":            ("operations",    "Manufacturing+Retail",  3,  "HIGH"),
    "social_reputational":         ("market",        "Downstream-Customer",  30,  "LOW"),
    "epidemic_health_domestic":    ("operations",    "Manufacturing",         7,  "HIGH"),
}

def build_event_types() -> pd.DataFrame:
    src = SEED_DIR / "event_taxonomy.csv"
    df = pd.read_csv(src)
    rows = []
    for _, row in df.iterrows():
        et = str(row["event_type"]).strip()
        meta = EVENT_STAGE_MAP.get(et, ("unknown", "Unknown", 30, "MEDIUM"))
        rows.append({
            "node_id":              node_id("event", et),
            "node_type":            "event_type",
            "event_type":           et,
            "parent_category":      row.get("parent_category", meta[0]),
            "description":          row.get("description", ""),
            "example_query":        row.get("example_query", ""),
            "supply_chain_stage":   meta[1],
            "typical_duration_days": meta[2],
            "typical_severity":     meta[3],
        })
    out = pd.DataFrame(rows)
    out.to_csv(NODES_DIR / "event_types.csv", index=False)
    print(f"  event_types.csv: {len(out)} nodes")
    return out


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 60)
    print("Phase 2 — Building Knowledge Graph Node Tables")
    print("=" * 60)

    print(f"\nOutput directory: {NODES_DIR}")

    print("\nBuilding node tables:")
    build_plants()
    build_vehicle_models()
    build_materials()
    build_commodities()
    build_suppliers()
    build_geographies()
    build_event_types()

    print("\n--- Summary ---")
    total_nodes = 0
    for f in sorted(NODES_DIR.iterdir()):
        if f.suffix == ".csv":
            df = pd.read_csv(f)
            print(f"  {f.name}: {len(df)} nodes")
            total_nodes += len(df)
    print(f"  TOTAL: {total_nodes} nodes across all types")


if __name__ == "__main__":
    main()
