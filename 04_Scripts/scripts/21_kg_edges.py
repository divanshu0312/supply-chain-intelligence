"""
21_kg_edges.py
===============
PURPOSE : Build Knowledge Graph edge (relationship) tables.
          7 edge types → 05_Knowledge_Graph/kg/edges/

EDGE TYPES
    material_requires_commodity, supplier_supplies_plant, plant_produces_model,
    model_uses_material, geography_exposes_eventtype,
    supplier_in_geography, eventtype_impacts_material
"""

from __future__ import annotations
import sys, itertools
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from config import PROCESSED_DATA_DIR, DATA_ROOT

KG_DIR    = DATA_ROOT / "kg"
EDGES_DIR = KG_DIR / "edges"
NODES_DIR = KG_DIR / "nodes"
SEED_DIR  = DATA_ROOT / "seed"
EDGES_DIR.mkdir(parents=True, exist_ok=True)


def nid(prefix: str, name: str) -> str:
    return f"{prefix}_{name.lower().replace(' ', '_').replace('/', '_').replace(',','').replace('(','').replace(')','')}"


def edge_id(etype: str, frm: str, to: str) -> str:
    return f"{etype}_{frm}__{to}"[:120]


# ── Edge 1: Material REQUIRES Commodity ──────────────────────────────────────

def build_material_requires_commodity() -> pd.DataFrame:
    src = SEED_DIR / "material_commodity_links.csv"
    df  = pd.read_csv(src)
    rows = []
    for i, row in df.iterrows():
        mat  = str(row["material"]).strip()
        comm = str(row["linked_commodity"]).strip()
        dep  = row.get("dependency_strength", 0.7)
        try:
            weight = float(dep)
        except (ValueError, TypeError):
            weight = 0.6
        rows.append({
            "edge_id":        edge_id("mat_req_comm", nid("material", mat), nid("commodity", comm)),
            "from_node_type": "material",
            "from_node":      nid("material", mat),
            "to_node_type":   "commodity",
            "to_node":        nid("commodity", comm),
            "edge_type":      "REQUIRES_PRICE",
            "weight":         weight,
            "confidence":     row.get("confidence", "Medium"),
            "notes":          row.get("notes", ""),
        })
    out = pd.DataFrame(rows)
    out.to_csv(EDGES_DIR / "material_requires_commodity.csv", index=False)
    print(f"  material_requires_commodity.csv: {len(out)} edges")
    return out


# ── Edge 2: Supplier SUPPLIES Plant ──────────────────────────────────────────

SUB_WEIGHT = {"LOW": 0.3, "MEDIUM": 0.6, "HIGH": 1.0}

NATIONAL_CATEGORIES = {
    "tyres_rubber", "batteries_lead_acid", "glass_windshield",
    "steel_flat_products", "aluminium_sheets_castings",
    "zinc_lead_aluminium", "lighting_mirrors",
    # Gas/energy suppliers: CNG/PNG is piped to all plant locations nationally
    "gas_energy_supply", "gas_energy_cng",
    # CNG cylinders: used in CNG-variant vehicles produced at all plants
    "cng_cylinders_vehicles",
}

HARYANA_PLANTS  = ["plant_gurugram", "plant_manesar", "plant_kharkhoda", "plant_rohtak"]
GUJARAT_PLANTS  = ["plant_hansalpur"]
ALL_PLANTS      = HARYANA_PLANTS + GUJARAT_PLANTS

def build_supplier_supplies_plant() -> pd.DataFrame:
    supp_path  = NODES_DIR / "suppliers.csv"
    plant_path = NODES_DIR / "plants.csv"
    if not supp_path.exists() or not plant_path.exists():
        print("  WARN: suppliers.csv or plants.csv missing — skipping edge")
        return pd.DataFrame()

    suppliers = pd.read_csv(supp_path)
    plants    = pd.read_csv(plant_path)
    plant_ids = plants["node_id"].tolist()

    rows = []
    for _, s in suppliers.iterrows():
        state    = str(s.get("state", "")).strip()
        cat      = str(s.get("material_category", "")).strip()
        sub      = str(s.get("substitutability", "MEDIUM")).strip().upper()
        weight   = SUB_WEIGHT.get(sub, 0.6)
        s_nid    = s["node_id"]

        # National/all-plant suppliers
        if cat in NATIONAL_CATEGORIES:
            target_plants = [p for p in plant_ids if p in ALL_PLANTS]
        elif "Haryana" in state:
            target_plants = [p for p in plant_ids if p in HARYANA_PLANTS]
        elif "Gujarat" in state:
            target_plants = [p for p in plant_ids if p in GUJARAT_PLANTS]
        else:
            target_plants = [p for p in plant_ids if p in ALL_PLANTS]

        for p_nid in target_plants:
            rows.append({
                "edge_id":        edge_id("supp_plant", s_nid, p_nid),
                "from_node_type": "supplier",
                "from_node":      s_nid,
                "to_node_type":   "plant",
                "to_node":        p_nid,
                "edge_type":      "SUPPLIES",
                "weight":         weight,
                "confidence":     "MEDIUM",
                "notes":          f"state={state}, cat={cat}",
            })
    out = pd.DataFrame(rows).drop_duplicates(subset=["from_node", "to_node"])
    out.to_csv(EDGES_DIR / "supplier_supplies_plant.csv", index=False)
    print(f"  supplier_supplies_plant.csv: {len(out)} edges")
    return out


# ── Edge 3: Plant PRODUCES VehicleModel ──────────────────────────────────────

PLANT_MODEL_MAP = {
    "Gurugram":  ["Alto", "Eeco", "Super Carry"],
    "Manesar":   ["Swift", "Baleno", "Dzire", "Ignis", "Fronx", "Jimny", "Celerio"],
    "Hansalpur": ["Brezza", "Grand Vitara", "Ertiga", "XL6", "Invicto"],
    # Public reports in May 2026 state Kharkhoda currently produces Brezza and Victoris.
    # Exact line-wise allocation/utilisation should still be validated with internal MSIL data.
    "Kharkhoda": ["Brezza", "Victoris"],
    "Rohtak":    [],  # R&D only
}

def build_plant_produces_model() -> pd.DataFrame:
    rows = []
    for plant, models in PLANT_MODEL_MAP.items():
        p_nid = nid("plant", plant)
        for model in models:
            m_nid = nid("model", model)
            rows.append({
                "edge_id":        edge_id("plant_model", p_nid, m_nid),
                "from_node_type": "plant",
                "from_node":      p_nid,
                "to_node_type":   "vehicle_model",
                "to_node":        m_nid,
                "edge_type":      "PRODUCES",
                "weight":         1.0,
                "confidence":     "HIGH",
                "notes":          "Source: MSIL annual reports and public disclosures",
            })
    out = pd.DataFrame(rows)
    out.to_csv(EDGES_DIR / "plant_produces_model.csv", index=False)
    print(f"  plant_produces_model.csv: {len(out)} edges")
    return out


# ── Edge 4: VehicleModel USES Material ───────────────────────────────────────

STANDARD_MATERIALS = ["Steel and sheet metal", "Rubber components",
                      "Petroleum-based plastics", "Paints and coatings",
                      "Copper wiring/electrical", "Lead", "Aluminium components",
                      # Paint shop process inputs (all vehicles pass through paint shop)
                      "Paint shop gas/energy",        # CNG/gas for oven curing + captive power
                      "Argon/CO2 welding gas",         # Weld shop shielding gas for BIW assembly
                      "Underbody PVC/sealant",         # Paint shop underbody/cavity sealing
                      "Phosphating/pretreatment chemicals"]  # Paint shop pre-treatment bath

MODEL_EXTRA_MATERIALS = {
    "Grand Vitara": ["Lithium", "Cobalt"],
    "Invicto":      ["Lithium", "Cobalt"],
    "Brezza":       ["Aluminium components"],
    "Fronx":        ["Aluminium components"],
}

HYBRID_MODELS  = {"Grand Vitara", "Invicto"}
GASOLINE_MODELS = {"Alto", "S-Presso", "Wagon R", "WagonR", "Swift", "Baleno",
                   "Dzire", "Ertiga", "Brezza", "Grand Vitara", "Jimny", "Fronx",
                   "Invicto", "Eeco", "Super Carry", "Ignis", "XL6", "Celerio"}

MATERIAL_WEIGHTS = {
    "Steel and sheet metal":               0.85,
    "Rubber components":                   0.75,
    "Petroleum-based plastics":            0.65,
    "Paints and coatings":                 0.50,
    "Copper wiring/electrical":            0.70,
    "Lead":                                0.60,
    "Aluminium components":                0.70,
    "Palladium":                           0.80,
    "Lithium":                             0.75,
    "Cobalt":                              0.65,
    # Process energy and utility materials (all models affected equally)
    "Paint shop gas/energy":               0.80,  # HIGH: captive power + paint shop; gas disruption = plant shutdown
    "Argon/CO2 welding gas":               0.70,  # HIGH: weld shop cannot run without shielding gas
    "Underbody PVC/sealant":               0.45,  # MEDIUM: petroleum derivative; buffer ~3-4 weeks
    "Phosphating/pretreatment chemicals":  0.55,  # MEDIUM: paint shop entry blocked without it
}

def build_model_uses_material() -> pd.DataFrame:
    model_path = NODES_DIR / "vehicle_models.csv"
    if not model_path.exists():
        print("  WARN: vehicle_models.csv missing")
        return pd.DataFrame()
    models_df = pd.read_csv(model_path)
    rows = []
    for _, m in models_df.iterrows():
        model = str(m["model_name"])
        m_nid = m["node_id"]
        materials = list(STANDARD_MATERIALS)
        if model in HYBRID_MODELS:
            materials += MODEL_EXTRA_MATERIALS.get(model, ["Lithium", "Cobalt"])
        elif model in MODEL_EXTRA_MATERIALS:
            materials += MODEL_EXTRA_MATERIALS[model]
        if model in GASOLINE_MODELS:
            materials.append("Palladium")
        for mat in set(materials):
            mat_nid = nid("material", mat)
            rows.append({
                "edge_id":        edge_id("model_mat", m_nid, mat_nid),
                "from_node_type": "vehicle_model",
                "from_node":      m_nid,
                "to_node_type":   "material",
                "to_node":        mat_nid,
                "edge_type":      "USES_MATERIAL",
                "weight":         MATERIAL_WEIGHTS.get(mat, 0.6),
                "confidence":     "MEDIUM",
                "notes":          "",
            })
    out = pd.DataFrame(rows).drop_duplicates(subset=["from_node","to_node"])
    out.to_csv(EDGES_DIR / "model_uses_material.csv", index=False)
    print(f"  model_uses_material.csv: {len(out)} edges")
    return out


# ── Edge 5: Geography EXPOSES EventType ──────────────────────────────────────

GEO_EVENT_LINKS = [
    # (geography_name, event_type, exposure_level, weight, rationale)
    ("Haryana",      "infrastructure_failure",       "HIGH",   0.9, "Both MSIL plants in Haryana; grid/water/CNG critical; gas failure halts paint shop ovens"),
    ("Haryana",      "labor_disruption",             "HIGH",   0.9, "Manesar/Gurugram industrial clusters"),
    ("Haryana",      "agricultural_weather_domestic","MEDIUM", 0.5, "Rural demand signal, not direct production"),
    ("Haryana",      "epidemic_health_domestic",     "HIGH",   0.9, "Plant concentration risk"),
    ("Haryana",      "government_policy_domestic",   "HIGH",   0.8, "Plant location, regulatory exposure"),
    ("Haryana",      "commodity_price_shock",        "HIGH",   0.7, "Gas/CNG price shock directly raises plant energy cost; paint shop oven heating is gas-dependent"),
    ("Haryana",      "company_specific_event",       "HIGH",   0.9, "Direct Haryana plant events; supplier fires in Gurugram/Manesar vendor cluster"),
    ("Gujarat",      "natural_disaster",             "HIGH",   0.8, "Cyclone/flood risk for Gujarat plant"),
    ("Gujarat",      "epidemic_health_domestic",     "HIGH",   0.8, "SMG plant concentration"),
    ("Japan",        "natural_disaster",             "HIGH",   0.9, "Earthquake risk; Suzuki HQ; Tier-2 parts"),
    ("Japan",        "currency_macro_shock",         "HIGH",   0.9, "JPY/INR rate directly hits royalties"),
    ("Japan",        "technology_shortage",          "HIGH",   0.8, "Semiconductor + electronics from Japan"),
    ("China",        "technology_shortage",          "HIGH",   0.9, "90%+ of global semiconductor supply chain"),
    ("China",        "sanctions_export_control",     "HIGH",   0.85,"US-China trade tension; EV material exports"),
    ("China",        "logistics_disruption",         "HIGH",   0.8, "Port congestion; shipping chokepoints"),
    ("Middle East",  "armed_conflict",               "HIGH",   0.9, "Oil supply + MSIL export market"),
    ("Middle East",  "commodity_price_shock",        "HIGH",   0.9, "Crude oil spike from Gulf conflict"),
    ("Russia",       "sanctions_export_control",     "HIGH",   0.9, "Russia = ~40% palladium; sanctions risk"),
    ("Russia",       "armed_conflict",               "HIGH",   0.85,"Ukraine war; commodity spike"),
    ("South Africa", "labor_disruption",             "HIGH",   0.8, "Platinum mines; frequent mine strikes"),
    ("South Africa", "natural_disaster",             "MEDIUM", 0.5, "Mine flooding risk"),
    ("DRC Congo",    "armed_conflict",               "HIGH",   0.8, "Cobalt; supply disruption from conflict"),
    ("Indonesia",    "natural_disaster",             "MEDIUM", 0.6, "Nickel; volcanic/earthquake risk"),
    ("Germany",      "regulatory_tax_change",        "MEDIUM", 0.5, "Bosch/ZF; EU emission norms affect parts"),
    # ── Section C: India logistics infrastructure ─────────────────────────────
    # Mundra is India's largest commercial port (Gujarat); Japan-origin transmissions,
    # ECUs, and precision stamping dies import via Mundra; Gujarat cluster (Hindalco,
    # Everest Kanto) ships by road to Haryana plants
    ("Gujarat",      "logistics_disruption",         "HIGH",   0.85, "Mundra port — Japan-origin precision parts (transmissions, ECUs) import gateway; Gujarat supplier (Hindalco, EKC) road freight to Haryana plants"),
    # JNPT/Nhava Sheva is India's secondary import port (Maharashtra); Pune cluster
    # (Bharat Forge, Endurance Technologies) ships to Haryana via NH48
    ("Maharashtra",  "logistics_disruption",         "HIGH",   0.75, "JNPT/Nhava Sheva — secondary auto-parts import port; Pune cluster (Bharat Forge, Endurance) ships to Haryana via NH48/NH-160"),
    ("Maharashtra",  "labor_disruption",             "MEDIUM", 0.60, "Pune auto cluster strikes (Bharat Forge, Endurance); precedent: 2019-2022 auto sector slowdown + component plant stoppages"),
    # SAIL Bokaro and Tata Steel Jamshedpur are in Jharkhand; steel coils travel to
    # Haryana plants via DFC Western Freight Corridor and road (NH-33/NH-19)
    ("Jharkhand",    "logistics_disruption",         "MEDIUM", 0.70, "SAIL Bokaro + Tata Steel Jamshedpur steel coil supply via DFC Western Corridor and NH-33 to Haryana plants; disruption adds 5-7 day delay"),
    ("Jharkhand",    "natural_disaster",             "LOW",    0.40, "Flooding in Jamshedpur/Jharkhand belt delays Tata Steel/SAIL steel coil supply to Haryana"),
    # Tamil Nadu hosts major auto component suppliers: MRF (Chennai), Rane Group (Chennai),
    # Pricol (Coimbatore), Fiem Industries; Chennai Port is used for some exports
    ("Tamil Nadu",   "logistics_disruption",         "MEDIUM", 0.60, "Chennai port + road freight; MRF/Rane/Pricol ship tyres, steering, instruments to Haryana; Tamil Nadu cyclone risk affects port"),
    ("Tamil Nadu",   "labor_disruption",             "MEDIUM", 0.55, "Tamil Nadu auto component cluster (MRF, Rane Group, Pricol); TN auto sector has precedent of plant-level strikes"),
    # National trucker/port/DFC strike affects entire inbound supply chain
    ("India",        "logistics_disruption",         "HIGH",   0.85, "National trucker strike, railway disruption, or simultaneous port closure (Mundra + JNPT) halts all-India inbound supply to Haryana plants; NH48 is MSIL's critical domestic freight artery"),
    # ── Section D: Japan logistics ────────────────────────────────────────────
    # Nagoya/Osaka port closure (earthquake, typhoon, strike) delays Japan-origin
    # transmissions, ECUs, and precision dies; MSIL has 3-4 week sea-transit buffer
    ("Japan",        "logistics_disruption",         "HIGH",   0.80, "Nagoya/Osaka port closure (earthquake, typhoon, strike) delays Japan-origin transmissions, ECUs, precision stamping dies; 3-4 week sea transit + 2-3 week buffer stock window"),
    ("India",        "financial_credit_shock",       "HIGH",   0.9, "NBFC/bank credit; auto loan demand"),
    ("India",        "demand_shock",                 "HIGH",   0.9, "Primary MSIL market"),
    ("India",        "government_policy_domestic",   "HIGH",   0.9, "GST, scrappage, FAME, BS norms"),
    ("India",        "agricultural_weather_domestic","HIGH",   0.8, "Monsoon → rural demand → MSIL volumes"),
    ("India",        "epidemic_health_domestic",     "HIGH",   0.9, "National epidemic affects entire MSIL plant network workforce and all-India demand; COVID 2020 precedent"),
    ("India",        "cyber_data_event",             "HIGH",   0.8, "MSIL IT/OT systems; dealer DMS network across 3500+ dealers; national cyber incidents"),
    ("India",        "social_reputational",          "HIGH",   0.7, "Brand/product recall events affect India-wide MSIL market; ARENA/NEXUS retail network"),
    ("India",        "labor_disruption",             "MEDIUM", 0.6, "National truckers/logistics strikes affect all-India inbound supply chain for MSIL plants"),
    ("India",        "competitor_market_event",      "HIGH",   0.9, "India is MSIL's primary market; competitor launches/recalls directly affect MSIL market share"),
    ("India",        "regulatory_tax_change",        "HIGH",   0.9, "Indian regulatory changes (BS norms, import duties, GST) affect MSIL directly"),
]

def build_geography_exposes_eventtype() -> pd.DataFrame:
    rows = []
    exp_map = {"HIGH": 1.0, "MEDIUM": 0.6, "LOW": 0.3}
    for geo, et, level, weight, rationale in GEO_EVENT_LINKS:
        g_nid = nid("geo", geo)
        e_nid = nid("event", et)
        rows.append({
            "edge_id":        edge_id("geo_event", g_nid, e_nid),
            "from_node_type": "geography",
            "from_node":      g_nid,
            "to_node_type":   "event_type",
            "to_node":        e_nid,
            "edge_type":      "EXPOSED_TO",
            "exposure_level": level,
            "weight":         weight,
            "rationale":      rationale,
        })
    out = pd.DataFrame(rows)
    out.to_csv(EDGES_DIR / "geography_exposes_eventtype.csv", index=False)
    print(f"  geography_exposes_eventtype.csv: {len(out)} edges")
    return out


# ── Edge 6: Supplier IS LOCATED IN Geography ─────────────────────────────────

def build_supplier_in_geography() -> pd.DataFrame:
    supp_path = NODES_DIR / "suppliers.csv"
    if not supp_path.exists():
        print("  WARN: suppliers.csv missing")
        return pd.DataFrame()
    suppliers = pd.read_csv(supp_path)
    rows = []
    for _, s in suppliers.iterrows():
        state = str(s.get("state", "")).strip()
        if not state or state == "nan":
            continue
        g_nid = nid("geo", state)
        rows.append({
            "edge_id":        edge_id("supp_geo", s["node_id"], g_nid),
            "from_node_type": "supplier",
            "from_node":      s["node_id"],
            "to_node_type":   "geography",
            "to_node":        g_nid,
            "edge_type":      "LOCATED_IN",
            "weight":         1.0,
            "confidence":     "HIGH",
            "notes":          "",
        })
    out = pd.DataFrame(rows).drop_duplicates(subset=["from_node","to_node"])
    out.to_csv(EDGES_DIR / "supplier_in_geography.csv", index=False)
    print(f"  supplier_in_geography.csv: {len(out)} edges")
    return out


# ── Edge 7: EventType IMPACTS Material ───────────────────────────────────────

EVENT_MATERIAL_IMPACTS = [
    # (event_type, material, direction, magnitude, lag_weeks, confidence)
    ("commodity_price_shock",      "Crude oil, average",        "price_increase", "HIGH",   1, 0.95),
    ("commodity_price_shock",      "Steel and sheet metal",     "price_increase", "HIGH",   2, 0.90),
    ("commodity_price_shock",      "Aluminium components",      "price_increase", "HIGH",   2, 0.90),
    ("commodity_price_shock",      "Palladium",                 "price_increase", "HIGH",   1, 0.90),
    ("commodity_price_shock",      "Rubber components",         "price_increase", "MEDIUM", 4, 0.80),
    ("commodity_price_shock",      "Nickel-bearing components", "price_increase", "MEDIUM", 2, 0.75),
    ("commodity_price_shock",      "Copper wiring/electrical",  "price_increase", "HIGH",   2, 0.85),
    ("sanctions_export_control",   "Palladium",                 "supply_shock",   "HIGH",   4, 0.85),
    ("sanctions_export_control",   "technology_shortage",       "supply_shock",   "HIGH",   8, 0.90),
    ("technology_shortage",        "Copper wiring/electrical",  "supply_shock",   "HIGH",   4, 0.95),
    ("technology_shortage",        "Aluminium components",      "supply_shock",   "MEDIUM", 4, 0.70),
    ("armed_conflict",             "Crude oil, average",        "price_increase", "HIGH",   1, 0.85),
    ("armed_conflict",             "Steel and sheet metal",     "price_increase", "MEDIUM", 3, 0.75),
    ("armed_conflict",             "Palladium",                 "supply_shock",   "HIGH",   4, 0.80),
    ("natural_disaster",           "Rubber components",         "supply_shock",   "HIGH",   8, 0.80),
    ("natural_disaster",           "Steel and sheet metal",     "supply_shock",   "MEDIUM", 4, 0.60),
    ("labor_disruption",           "Steel and sheet metal",     "supply_shock",   "MEDIUM", 2, 0.70),
    ("labor_disruption",           "Platinum",                  "supply_shock",   "HIGH",   4, 0.80),
    ("currency_macro_shock",       "Aluminium components",      "cost_increase",  "MEDIUM", 1, 0.85),
    ("currency_macro_shock",       "Copper wiring/electrical",  "cost_increase",  "MEDIUM", 1, 0.85),
    ("agricultural_weather_domestic","Rubber components",       "price_increase", "LOW",   12, 0.60),
    ("infrastructure_failure",     "Steel and sheet metal",     "supply_shock",   "HIGH",   0, 0.90),
    ("infrastructure_failure",     "Aluminium components",      "supply_shock",   "HIGH",   0, 0.90),
    # Paint shop oven heating uses CNG/gas; power/gas grid failure halts paint shop immediately
    # (a gas shortage that forces a fuel switch can change the oven temperature profile,
    # which shows up as a paint quality risk: a direct production-quality impact)
    ("infrastructure_failure",     "Paint shop gas/energy",     "supply_shock",   "HIGH",   0, 0.90),
    ("commodity_price_shock",      "Paint shop gas/energy",     "price_increase", "HIGH",   1, 0.85),
    ("logistics_disruption",       "Paint shop gas/energy",     "supply_shock",   "MEDIUM", 2, 0.65),
    ("natural_disaster",           "Paint shop gas/energy",     "supply_shock",   "HIGH",   2, 0.70),
    ("armed_conflict",             "Paint shop gas/energy",     "supply_shock",   "MEDIUM", 2, 0.60),
    ("sanctions_export_control",   "Paint shop gas/energy",     "supply_shock",   "MEDIUM", 4, 0.60),
    ("company_specific_event",     "Paint shop gas/energy",     "supply_shock",   "HIGH",   0, 0.85),
    # Semiconductor shortage hits electronics/PCBs directly (ECU, sensors, ADAS modules)
    ("technology_shortage",        "Tin solder/electronics",    "supply_shock",   "HIGH",   8, 0.90),
    ("technology_shortage",        "Nickel-bearing components", "supply_shock",   "LOW",    4, 0.50),
    ("cyber_data_event",           "Tin solder/electronics",    "supply_shock",   "LOW",    0, 0.35),
    # Currency shock raises cost of all imported materials including electronics
    ("currency_macro_shock",       "Tin solder/electronics",    "cost_increase",  "MEDIUM", 1, 0.75),
    # Argon/CO2 welding gas: weld shop uses shielding gas for 100% automated MIG/MAG robot welding
    # Supply disruption halts weld shop BIW assembly (body-in-white) before paint shop is affected
    ("logistics_disruption",       "Argon/CO2 welding gas",     "supply_shock",   "HIGH",   1, 0.80),
    ("labor_disruption",           "Argon/CO2 welding gas",     "supply_shock",   "MEDIUM", 1, 0.70),
    ("natural_disaster",           "Argon/CO2 welding gas",     "supply_shock",   "MEDIUM", 2, 0.65),
    ("company_specific_event",     "Argon/CO2 welding gas",     "supply_shock",   "HIGH",   0, 0.80),
    ("infrastructure_failure",     "Argon/CO2 welding gas",     "supply_shock",   "MEDIUM", 0, 0.70),
    # Phosphating chemicals: paint shop pre-treatment; supply disruption blocks paint shop entry
    ("commodity_price_shock",      "Phosphating/pretreatment chemicals", "price_increase", "MEDIUM", 2, 0.70),
    ("sanctions_export_control",   "Phosphating/pretreatment chemicals", "supply_shock",   "MEDIUM", 4, 0.65),
    ("logistics_disruption",       "Phosphating/pretreatment chemicals", "supply_shock",   "MEDIUM", 2, 0.65),
    # Underbody PVC/sealant: petroleum derivative; crude shock raises sealant cost
    ("commodity_price_shock",      "Underbody PVC/sealant",     "price_increase", "MEDIUM", 2, 0.75),
    ("armed_conflict",             "Underbody PVC/sealant",     "price_increase", "MEDIUM", 2, 0.65),
    ("epidemic_health_domestic",   "Steel and sheet metal",     "supply_shock",   "HIGH",   1, 0.95),
    ("epidemic_health_domestic",   "Rubber components",         "supply_shock",   "HIGH",   1, 0.90),
    ("epidemic_health_domestic",   "Copper wiring/electrical",  "supply_shock",   "HIGH",   1, 0.90),
    ("government_policy_domestic", "Lithium",                   "demand_increase","MEDIUM", 4, 0.80),
    ("government_policy_domestic", "Cobalt",                    "demand_increase","MEDIUM", 4, 0.75),
    # Regulatory/tax change: import duty on components raises cost of imported materials
    # e.g., 2023-24 Union Budget raised custom duties on imported auto electronics
    # Import duty on aluminium scrap/ingots directly raises MSIL's aluminium component cost
    ("regulatory_tax_change",      "Tin solder/electronics",   "cost_increase",  "MEDIUM", 4, 0.70),
    ("regulatory_tax_change",      "Aluminium components",     "cost_increase",  "MEDIUM", 4, 0.65),
    # BS-VII / CAFE-3 emission norms raise cost of catalytic converters (palladium/platinum)
    ("regulatory_tax_change",      "Palladium",                "cost_increase",  "MEDIUM", 8, 0.60),
    ("financial_credit_shock",     "Steel and sheet metal",     "demand_decrease","HIGH",   8, 0.85),
    ("financial_credit_shock",     "Rubber components",         "demand_decrease","HIGH",   8, 0.80),
    ("demand_shock",               "Steel and sheet metal",     "demand_decrease","HIGH",   4, 0.90),
    ("demand_shock",               "Rubber components",         "demand_decrease","HIGH",   4, 0.85),
    ("demand_shock",               "Aluminium components",      "demand_decrease","HIGH",   4, 0.80),
    # ── Section C: Logistics disruption → core materials ─────────────────────
    # NH48/DFC/road: trucking or rail disruption delays domestic material deliveries
    # Steel: SAIL Bokaro (Jharkhand) → DFC Western → Haryana plants; 1-week lag
    ("logistics_disruption",       "Steel and sheet metal",     "supply_shock",   "HIGH",   1, 0.85),
    # Aluminium: Hindalco Gujarat → road NH48 → Haryana; 1-2 day lag
    ("logistics_disruption",       "Aluminium components",      "supply_shock",   "MEDIUM", 1, 0.75),
    # Rubber: South India (Tamil Nadu/Kerala) → road → Haryana; 2-3 day lag
    ("logistics_disruption",       "Rubber components",         "supply_shock",   "MEDIUM", 2, 0.70),
    # Paints: paint chemical suppliers ship from multiple states; 1-2 day lag
    ("logistics_disruption",       "Paints and coatings",       "supply_shock",   "MEDIUM", 1, 0.65),
    # Mundra/JNPT: Japan-origin electronics delayed by port closure or congestion
    # Precedent: COVID 2020 JNPT congestion delayed Denso/Bosch ECU supply by 3-4 weeks
    ("logistics_disruption",       "Tin solder/electronics",    "supply_shock",   "HIGH",   2, 0.80),
    # Wiring harnesses: Motherson Sumi ships from Noida (UP) → 1-2 day domestic lag
    ("logistics_disruption",       "Copper wiring/electrical",  "supply_shock",   "MEDIUM", 2, 0.70),
    # ── Section D: Japan natural disaster → electronics ───────────────────────
    # Japan earthquake (Tohoku 2011 precedent) disrupts Denso, Panasonic, Hitachi
    # auto electronics factories; MSIL uses Japan-origin ECUs, sensors, ADAS modules
    ("natural_disaster",           "Tin solder/electronics",    "supply_shock",   "HIGH",   4, 0.80),
    # ── Section E: JIT / vendor park fire → immediate supply halt ─────────────
    # Manesar vendor park co-locates: Krishna Maruti (sheet metal), Jay Bharat Maruti
    # (exhaust/sheet metal), Sona BLW (driveshaft), Asahi India Glass, Minda Industries.
    # A vendor park fire or shutdown hits Manesar plant immediately (zero buffer).
    # Source: vendor park layout from public annual reports.
    ("company_specific_event",     "Steel and sheet metal",     "supply_shock",   "HIGH",   0, 0.90),
    ("company_specific_event",     "Rubber components",         "supply_shock",   "HIGH",   0, 0.85),
    ("company_specific_event",     "Aluminium components",      "supply_shock",   "HIGH",   0, 0.85),
    ("company_specific_event",     "Copper wiring/electrical",  "supply_shock",   "HIGH",   0, 0.80),
    # Plastic components: Machino Plastics (Gurugram/Manesar) is co-located
    ("company_specific_event",     "Petroleum-based plastics",  "supply_shock",   "MEDIUM", 0, 0.75),
]

def build_eventtype_impacts_material() -> pd.DataFrame:
    rows = []
    for event, material, direction, magnitude, lag_weeks, confidence in EVENT_MATERIAL_IMPACTS:
        e_nid = nid("event", event)
        m_nid = nid("material", material)
        rows.append({
            "edge_id":        edge_id("event_mat", e_nid, m_nid),
            "from_node_type": "event_type",
            "from_node":      e_nid,
            "to_node_type":   "material",
            "to_node":        m_nid,
            "edge_type":      "IMPACTS",
            "direction":      direction,
            "magnitude":      magnitude,
            "lag_weeks":      lag_weeks,
            "confidence":     confidence,
            "weight":         confidence,
            "notes":          "",
        })
    out = pd.DataFrame(rows)
    out.to_csv(EDGES_DIR / "eventtype_impacts_material.csv", index=False)
    print(f"  eventtype_impacts_material.csv: {len(out)} edges")
    return out


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 60)
    print("Phase 2 — Building Knowledge Graph Edge Tables")
    print("=" * 60)

    print(f"\nOutput directory: {EDGES_DIR}")
    print("\nBuilding edge tables:")
    build_material_requires_commodity()
    build_supplier_supplies_plant()
    build_plant_produces_model()
    build_model_uses_material()
    build_geography_exposes_eventtype()
    build_supplier_in_geography()
    build_eventtype_impacts_material()

    print("\n--- Summary ---")
    total_edges = 0
    for f in sorted(EDGES_DIR.iterdir()):
        if f.suffix == ".csv":
            try:
                df = pd.read_csv(f)
                print(f"  {f.name}: {len(df)} edges")
                total_edges += len(df)
            except Exception:
                print(f"  {f.name}: (empty or unreadable)")
    print(f"  TOTAL: {total_edges} edges across all edge types")


if __name__ == "__main__":
    main()
