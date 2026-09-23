"""
Plain English Reasoning Engine
Maps scoring engine output → human-readable explanation for every connection.
Used by the dynamic visualization and the PDF report.

Audience: MSIL plant heads, finance, leadership — NOT data scientists.
Rule: If a 12-year-old cannot understand it, rewrite it.
"""

import json
import os
import sys
import csv
from datetime import datetime

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# ── Plain English labels (replace all technical terms in UI) ──────────────
RISK_PLAIN = {
    "CRITICAL": "🔴 Severe Risk — Immediate action needed",
    "HIGH":     "🟠 High Risk — Action needed this week",
    "MEDIUM":   "🟡 Moderate Risk — Monitor closely",
    "LOW":      "🟢 Low Risk — Watch but no action yet",
}

CHANNEL_PLAIN = {
    "supply":  "This event disrupts the materials and parts flowing INTO MSIL's factories",
    "demand":  "This event affects the number of customers buying MSIL vehicles",
    "demand_opportunity": "This event is expected to INCREASE demand for MSIL vehicles",
    "no_material_impact": "No credible MSIL supply, demand, plant, supplier, or commodity linkage was detected",
    "competitor_gain":    "A competitor's difficulty is an opportunity — buyers shift to MSIL",
    "supply_and_demand":  "This event hits both: fewer materials coming in AND fewer customers buying",
    "both":    "This event hits both: fewer materials coming in AND fewer customers buying",
}

def plain_impact(p50_cr, p90_cr, p50_units, p90_units):
    return {
        "likely_loss_inr":   f"₹{int(round(p50_cr)):,} Crore",
        "likely_loss_units": f"{int(round(p50_units)):,} vehicles",
        "worst_case_inr":    f"₹{int(round(p90_cr)):,} Crore",
        "worst_case_units":  f"{int(round(p90_units)):,} vehicles",
        "plain_summary": (
            f"Base Case: MSIL loses about {int(round(p50_units)):,} vehicles worth of production, "
            f"costing roughly ₹{int(round(p50_cr)):,} Crore in revenue. "
            f"Adverse Scenario (1-in-10 chance): {int(round(p90_units)):,} vehicles lost, "
            f"₹{int(round(p90_cr)):,} Crore revenue impact."
        ),
    }

# ── Event-type to plain description ──────────────────────────────────────
EVENT_PLAIN = {
    "armed_conflict":              "A war or military conflict",
    "sanctions_export_control":    "Trade sanctions or export restrictions",
    "commodity_price_shock":       "A sudden change in raw material prices",
    "logistics_disruption":        "Shipping or transport routes being blocked or delayed",
    "natural_disaster":            "A natural disaster (earthquake, flood, cyclone, etc.)",
    "regulatory_tax_change":       "A new law, tax, or regulation",
    "labor_disruption":            "A workers' strike or labour dispute",
    "technology_shortage":         "A shortage of electronics or semiconductor chips",
    "currency_macro_shock":        "A sharp change in currency exchange rates",
    "demand_shock":                "A sudden drop in customer demand for vehicles",
    "financial_credit_shock":      "Banks or finance companies tightening car loans",
    "company_specific_event":      "An incident at a specific factory or supplier",
    "competitor_market_event":     "A competitor gaining or losing market share",
    "infrastructure_failure":      "Power cuts, water shortage, or road/rail disruption",
    "agricultural_weather_domestic":"A drought, bad monsoon, or crop failure",
    "government_policy_domestic":  "A government policy change (GST, EV subsidy, emission norms)",
    "cyber_data_event":            "A cyber attack on factory or supplier IT systems",
    "social_reputational":         "A public controversy or brand reputation crisis",
    "epidemic_health_domestic":    "A health crisis forcing factory shutdowns (like COVID-19)",
}

MATERIAL_PLAIN = {
    "crude_oil":   ("Crude Oil", "Used to make paints, plastics, rubber seals, and synthetic rubber across MSIL's supplier factories."),
    "natural_gas": ("Natural Gas", "Powers the ovens and furnaces in MSIL's painting and forging supplier units."),
    "aluminium":   ("Aluminium", "Used in engine parts, body panels, and wheels. Lighter aluminium helps MSIL improve fuel efficiency."),
    "copper":      ("Copper", "Used in all electrical wiring inside every MSIL vehicle."),
    "steel":       ("Steel", "The main structural material — chassis, body frame, and dozens of pressed parts in every car."),
    "rubber":      ("Rubber", "Used in tyres, seals, gaskets, and hoses. Largely derived from crude oil (synthetic rubber)."),
    "pvc_sealant": ("Underbody PVC Sealant", "Petrochemical-based underbody coating used for corrosion protection, sealing, and NVH control."),
    "zinc":        ("Zinc", "Used to coat steel parts to prevent rusting."),
    "palladium":   ("Palladium", "A rare metal used in catalytic converters that reduce vehicle exhaust emissions."),
    "platinum":    ("Platinum", "Also used in catalytic converters — very expensive and sourced mainly from South Africa."),
    "lithium":     ("Lithium", "Used in EV batteries. Important for MSIL's future electric vehicle line-up."),
    "cobalt":      ("Cobalt", "Another EV battery material — mainly mined in Democratic Republic of Congo."),
    "nickel":      ("Nickel", "Used in stainless steel and some EV battery chemistries. Supply is exposed to global mining and refining concentration."),
}

# ── Material name normalisation ───────────────────────────────────────────
# The scoring engine returns KG node IDs like 'material_rubber_components'.
# These need to map to the short keys used in MATERIAL_PLAIN.
_MATERIAL_NORM_MAP = {
    'crude': 'crude_oil', 'petroleum': 'crude_oil', 'crudeoil': 'crude_oil',
    'rubber': 'rubber',
    'pvc': 'pvc_sealant', 'sealant': 'pvc_sealant', 'underbody': 'pvc_sealant',
    'natgas': 'natural_gas', 'natural_gas': 'natural_gas', 'naturalgas': 'natural_gas', 'paint_shop_gas': 'natural_gas',
    'steel': 'steel', 'sheet_metal': 'steel',
    'alumin': 'aluminium',
    'copper': 'copper',
    'zinc': 'zinc',
    'palladium': 'palladium',
    'platinum': 'platinum',
    'lithium': 'lithium',
    'cobalt': 'cobalt',
    'nickel': 'nickel',
    # Electronics / semiconductors
    'tin_solder': 'semiconductor', 'solder': 'semiconductor',
    'semiconductor': 'semiconductor', 'electronics': 'semiconductor',
    # Industrial / welding gases (distinct from natural_gas)
    'argon': 'industrial_gas', 'welding_gas': 'industrial_gas',
    'co2_weld': 'industrial_gas', 'welding': 'industrial_gas',
}

def _canonical(mat_name: str) -> str:
    """Map a KG node ID like 'material_rubber_components' → 'rubber'."""
    n = mat_name.lower().replace('-', '_')
    for keyword, canonical in _MATERIAL_NORM_MAP.items():
        if keyword in n:
            return canonical
    return mat_name

def _display_name(mat_name: str) -> str:
    """Clean display label: 'material_steel_and_sheet_metal' → 'Steel'."""
    canon = _canonical(mat_name)
    if canon in MATERIAL_PLAIN:
        return MATERIAL_PLAIN[canon][0]
    clean = mat_name
    if clean.startswith('material_'):
        clean = clean[9:]
    return clean.replace('_', ' ').replace('-', ' ').title()

def _description(mat_name: str) -> str:
    """Return the plain English description of a material."""
    canon = _canonical(mat_name)
    if canon in MATERIAL_PLAIN:
        return MATERIAL_PLAIN[canon][1]
    return ""


PLANT_PLAIN = {
    "Manesar":    {
        "name": "Manesar Factory (Haryana)",
        "models": "Baleno, Brezza, Grand Vitara, Ertiga",
        "capacity": "900,000 vehicles per year",
        "note": "MSIL's largest factory. Any disruption here has the biggest impact on production.",
    },
    "Gurugram":   {
        "name": "Gurugram Factory (Haryana)",
        "models": "Swift, Dzire, Ignis, S-Presso",
        "capacity": "700,000 vehicles per year",
        "note": "Shares many suppliers with Manesar — both can be hit simultaneously.",
    },
    "SMG Gujarat": {
        "name": "Suzuki Motor Gujarat (Gujarat)",
        "models": "Jimny, Fronx (main export models)",
        "capacity": "750,000 vehicles per year",
        "note": "MSIL's primary export hub. Disruption affects international markets too.",
    },
    "Kharkhoda": {
        "name": "Kharkhoda Factory (Haryana)",
        "models": "Brezza, Victoris publicly reported; exact line-wise allocation to confirm internally",
        "capacity": "About 500,000 vehicles per year currently public-modelled; target 1,000,000 at full build-out",
        "note": "MSIL's newest Haryana greenfield plant. Public data supports capacity and current model inclusion, but utilisation and supplier master linkage remain internal-data gaps.",
    },
}

# ── Reasoning for event → material connections ────────────────────────────
def get_event_material_reason(event_type, geography, material, risk_direction="up"):
    """
    Returns a plain English explanation for WHY this event affects this material.
    """
    geo = geography or "the affected region"

    reasons = {
        ("armed_conflict", "crude_oil"): (
            f"Armed conflict in {geo} threatens oil shipping routes (like the Strait of Hormuz). "
            f"This raises crude oil prices globally — MSIL's paint and plastics suppliers will see their costs go up."
        ),
        ("armed_conflict", "natural_gas"): (
            f"Conflict in {geo} disrupts LNG (liquid natural gas) shipping. "
            f"MSIL's forging and painting suppliers need natural gas for their furnaces."
        ),
        ("armed_conflict", "rubber"): (
            f"Rubber is made partly from crude oil. Since oil prices rise with conflict in {geo}, "
            f"synthetic rubber costs for MSIL's seal and tyre suppliers go up too."
        ),
        ("sanctions_export_control", "palladium"): (
            f"Sanctions on {geo} can block palladium exports — a rare metal Russia supplies heavily. "
            f"MSIL's catalytic converter suppliers would face immediate shortages."
        ),
        ("logistics_disruption", "crude_oil"): (
            f"Blocked shipping routes in {geo} mean oil tankers cannot pass. "
            f"Oil prices spike, pushing up costs for all petroleum-based materials MSIL uses."
        ),
        ("natural_disaster", "steel"): (
            f"A natural disaster in {geo} can damage steel mills or block transport routes, "
            f"delaying deliveries to MSIL's body panel and chassis suppliers."
        ),
        ("financial_credit_shock", "crude_oil"): (
            f"A financial crisis usually reduces industrial demand and may lower crude prices. "
            f"However, currency weakness from the crisis can offset gains for MSIL."
        ),
        ("government_policy_domestic", "crude_oil"): (
            f"A government policy change affecting fuel prices or petroleum taxes directly changes "
            f"MSIL's input material costs through paints, plastics, and rubber suppliers."
        ),
    }

    # Look for exact match
    key = (event_type, material)
    if key in reasons:
        return reasons[key]

    # Generic fallbacks by event category
    if event_type in ("armed_conflict", "sanctions_export_control", "logistics_disruption"):
        return (
            f"Conflict or trade restrictions in {geo} typically disrupt global shipping. "
            f"This raises freight costs and can delay or block {MATERIAL_PLAIN.get(material, (material,''))[0]} "
            f"deliveries to MSIL's suppliers."
        )
    if event_type in ("natural_disaster", "infrastructure_failure"):
        return (
            f"The disaster in {geo} may damage production facilities or block transport routes "
            f"for {MATERIAL_PLAIN.get(material, (material,''))[0]}, causing supply delays."
        )
    if event_type in ("demand_shock", "financial_credit_shock", "agricultural_weather_domestic"):
        return (
            f"This event reduces vehicle demand in India, which eventually reduces orders for "
            f"{MATERIAL_PLAIN.get(material, (material,''))[0]} — a demand-side signal, not a supply shortage."
        )
    return (
        f"This event creates uncertainty in the supply of "
        f"{MATERIAL_PLAIN.get(material, (material,''))[0]}, which MSIL's suppliers depend on."
    )


def get_material_supplier_reason(material, supplier_category):
    """
    Why does this material affect this supplier category?
    """
    mat_name = MATERIAL_PLAIN.get(material, (material, ""))[0]
    if supplier_category == "Petroleum Suppliers":
        if material == "natural_gas":
            return (
                "Natural gas affects process energy and furnace/paint-shop operations. "
                "The public KG does not identify a named MSIL gas utility or supply-contract counterparty, "
                "so this path is shown as a transparent data gap requiring plant utility-contract validation."
            )
        return (
            f"Public supplier matches for this node use {mat_name} or petroleum-linked derivatives "
            "in plastics, rubber, seating, underbody sealant, or exhaust components. "
            "Exact part-level dependency must be validated against MSIL's internal BOM."
        )
    if supplier_category == "Energy Suppliers":
        return (
            f"Forging and casting factories in the Manesar industrial cluster use natural gas "
            f"for their furnaces. If gas prices rise or supply is cut, they slow down production "
            f"or switch to more expensive alternatives — raising costs for MSIL."
        )
    if supplier_category == "Metal Suppliers":
        return (
            f"Public supplier matches for this node supply {mat_name}, sheet metal, castings, "
            "forgings, seating structures, or related metal components. "
            "The graph flags the public supplier family; PO-level exposure needs internal validation."
        )
    if supplier_category == "Catalytic Converter Suppliers":
        return (
            f"{mat_name} is used in catalyst coating / washcoat systems for exhaust after-treatment. "
            "The public graph can identify the emission-control supplier family, but exact Tier-1/Tier-2 "
            "allocation should be confirmed with MSIL's internal BOM and supplier master."
        )
    if supplier_category == "Battery and EV Material Suppliers":
        return (
            f"{mat_name} flows through the EV battery and cell-material supply chain. "
            "Public data can flag exposure, but exact model and supplier allocation needs internal EV programme sourcing data."
        )
    return f"Suppliers using {mat_name} will see increased input costs or supply delays."


def get_supplier_plant_reason(supplier_category, plant_name):
    """
    Why does this supplier category affect this plant?
    """
    plant = PLANT_PLAIN.get(plant_name, {})
    models = plant.get("models", "multiple MSIL models")
    if supplier_category == "Petroleum Suppliers":
        return (
            f"If rubber seals, plastic parts, or paint supply is delayed, the {plant_name} assembly line "
            f"must stop — you cannot build a car without these components. "
            f"This directly reduces the number of {models} vehicles that can be produced."
        )
    if supplier_category == "Energy Suppliers":
        return (
            f"Energy-intensive sub-components (forged parts, castings) supplied to {plant_name} "
            f"would arrive late or at higher cost, disrupting the production schedule for {models}."
        )
    if supplier_category == "Metal Suppliers":
        return (
            f"Steel and metal parts form the body and chassis of every vehicle. "
            f"Delays from metal suppliers affect {plant_name}'s entire production of {models}."
        )
    if supplier_category == "Catalytic Converter Suppliers":
        return (
            f"Catalytic converter supply affects petrol/CNG vehicle production at {plant_name}. "
            f"Without emission-control assemblies, finished vehicles cannot be dispatched for {models}."
        )
    if supplier_category == "Battery and EV Material Suppliers":
        return (
            f"Battery-material risk affects EV and hybrid programme readiness linked to {plant_name}. "
            "Exact model allocation should be validated from internal sourcing and launch plans."
        )
    return f"Supply delays from {supplier_category} directly reduce {plant_name}'s production capacity."


_SUPPLIER_CATEGORY_MAP = {
    "crude_oil":   ["plastic_components_bumpers", "exhaust_systems", "seating_systems", "sheet_metal_exhaust", "tyres_rubber"],
    "rubber":      ["tyres_rubber", "sheet_metal_exhaust", "seating_sheet_metal", "plastic_components_bumpers", "exhaust_systems"],
    "pvc_sealant": ["plastic_components_bumpers", "exhaust_systems", "sheet_metal_exhaust"],
    # Public data does not reliably identify MSIL's natural-gas utility supplier.
    "natural_gas": [],
    "steel":       ["steel_flat_products", "sheet_metal_exhaust", "seating_sheet_metal", "forgings_crankshaft"],
    "aluminium":   ["aluminium_castings", "aluminium_sheets_castings"],
    "copper":      ["wiring_harness_mirrors", "electrical_components"],
    "zinc":        ["zinc_lead_aluminium"],
    # Public proxy: exhaust/after-treatment suppliers; exact catalyst/washcoat supplier needs BOM validation.
    "palladium":   ["exhaust_systems", "sheet_metal_exhaust"],
    "platinum":    ["exhaust_systems", "sheet_metal_exhaust"],
    "semiconductor": ["electronics_HVAC", "fuel_systems_electronics", "electrical_components", "instruments_dashboard", "wiring_harness_mirrors"],
    "industrial_gas": [],
    "lithium":     ["batteries_lead_acid"],
    "cobalt":      ["batteries_lead_acid"],
    "nickel":      ["batteries_lead_acid", "steel_flat_products", "aluminium_sheets_castings"],
}

_SPECIAL_PUBLIC_SUPPLIERS = {
    # Mentioned in MSIL annual-report extraction as a battery supplier JV; category was blank in the table.
    "lithium": ["Toshiba Denso Suzuki Gujarat (TDSG)", "Exide Industries", "Amara Raja Batteries"],
    "cobalt":  ["Toshiba Denso Suzuki Gujarat (TDSG)", "Exide Industries", "Amara Raja Batteries"],
    "nickel":  ["Toshiba Denso Suzuki Gujarat (TDSG)", "Exide Industries", "Amara Raja Batteries"],
}

_SUPPLIER_ROWS_CACHE = None


def _load_public_supplier_rows() -> list[dict]:
    """Load public supplier rows used for graph labels. No internal MSIL data is assumed."""
    global _SUPPLIER_ROWS_CACHE
    if _SUPPLIER_ROWS_CACHE is not None:
        return _SUPPLIER_ROWS_CACHE
    path = os.path.join(ROOT, "05_Knowledge_Graph", "kg", "nodes", "suppliers.csv")
    rows = []
    try:
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                name = (row.get("supplier_name") or "").strip()
                cat = (row.get("material_category") or "").strip()
                if not name or name.lower().startswith("tier-"):
                    continue
                rows.append(row)
    except Exception:
        rows = []
    _SUPPLIER_ROWS_CACHE = rows
    return rows


def _public_supplier_matches(canons: list[str], limit: int = 4) -> tuple[list[dict], list[str]]:
    """
    Return named public supplier matches and canonical materials still unmapped.
    This is intentionally transparent: no name is invented when the public KG lacks a link.
    """
    rows = _load_public_supplier_rows()
    matches = []
    matched_materials = set()
    seen_names = set()
    for canon in canons:
        targets = _SUPPLIER_CATEGORY_MAP.get(canon, [])
        for row in rows:
            cat = (row.get("material_category") or "")
            if not targets or not any(t in cat for t in targets):
                continue
            name = (row.get("supplier_name") or "").strip()
            if not name or name in seen_names:
                continue
            seen_names.add(name)
            matched_materials.add(canon)
            priority = min(
                [idx for idx, target in enumerate(targets) if target in cat] or [99]
            )
            matches.append({
                "name": name,
                "tier": (row.get("tier") or "").strip(),
                "state": (row.get("state") or "").strip(),
                "city": (row.get("city") or "").strip(),
                "material_category": cat,
                "substitutability": (row.get("substitutability") or "").strip(),
                "material": canon,
                "priority": priority,
            })

        for special_name in _SPECIAL_PUBLIC_SUPPLIERS.get(canon, []):
            if special_name not in seen_names:
                seen_names.add(special_name)
                matched_materials.add(canon)
                matches.append({
                    "name": special_name,
                    "tier": "Public mention",
                    "state": "",
                    "city": "",
                    "material_category": "battery / EV material public mention",
                    "substitutability": "",
                    "material": canon,
                    "priority": 0,
                })

    tier_order = {"Tier1": 0, "Public mention": 1, "Tier2_cluster": 2, "Tier2_material": 3, "Related": 4, "": 5}
    sub_order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "": 3}
    matches.sort(key=lambda r: (
        r.get("priority", 99),
        tier_order.get(r.get("tier", ""), 5),
        sub_order.get(r.get("substitutability", ""), 3),
        r.get("name", ""),
    ))
    missing = [c for c in canons if c not in matched_materials]
    return matches[:limit], missing


def _supplier_sub(matches: list[dict], fallback: str) -> str:
    if not matches:
        return fallback
    return " · ".join(m["name"] for m in matches[:3])


def _supplier_detail(base: str, matches: list[dict], missing_canons: list[str], caveat: str = "") -> str:
    pieces = [base]
    if matches:
        named = []
        for m in matches[:5]:
            loc = ", ".join(x for x in [m.get("city"), m.get("state")] if x)
            extra = f" ({m.get('tier') or 'public'}, {loc})" if loc or m.get("tier") else ""
            named.append(f"{m['name']}{extra}")
        pieces.append("Public supplier matches shown in this graph: " + "; ".join(named) + ".")
    if missing_canons:
        missing = ", ".join(MATERIAL_PLAIN.get(c, (c.replace("_", " ").title(), ""))[0] for c in missing_canons)
        pieces.append(
            f"Public data gap: no named MSIL supplier-to-plant linkage is available for {missing}; "
            "validate with internal BOM, supplier master, and Tier-2/Tier-3 sourcing data."
        )
    if caveat:
        pieces.append(caveat)
    return " ".join(pieces)


def get_plant_plain(plant_name, plant_data):
    """
    Plain English summary for a plant node.
    """
    info   = PLANT_PLAIN.get(plant_name, {})
    rsi    = plant_data.get("adjusted_RSI", 0)
    pct    = plant_data.get("pct_capacity_at_risk", 0)
    units  = plant_data.get("units_at_risk_monthly", 0)

    if rsi >= 0.6:
        risk_word = "most exposed"
    elif rsi >= 0.35:
        risk_word = "significantly exposed"
    else:
        risk_word = "partially exposed"

    return (
        f"{info.get('name', plant_name)} — makes {info.get('models','MSIL vehicles')}. "
        f"This factory is {risk_word} to this event. "
        f"About {round(pct)}% of its monthly production capacity is at risk — "
        f"that is approximately {int(round(units)):,} vehicles this month."
    )


def build_reasoning(scoring_result: dict) -> dict:
    """
    Takes score_event() output and returns a reasoning dict with plain English
    explanations for every node and every connection in the graph.

    Output structure used by the dynamic visualization and PDF.
    """
    meta      = scoring_result.get("metadata", {})
    event_type = meta.get("event_type", "unknown")
    geography  = meta.get("affected_geography", meta.get("geography", "the affected region"))
    severity   = meta.get("severity", "MEDIUM")
    duration   = meta.get("expected_duration_weeks", 4)
    commodity  = meta.get("affected_commodity", "")
    rating     = scoring_result.get("overall_risk_rating", "MEDIUM")
    channel    = scoring_result.get("primary_impact_channel", "supply")

    mc         = scoring_result.get("monte_carlo", {})
    plant_imp  = scoring_result.get("plant_impact", {})
    materials  = scoring_result.get("top_materials_at_risk", [])
    demand     = scoring_result.get("demand_impact", {})
    warnings   = scoring_result.get("warnings", [])

    # ── Event node ────────────────────────────────────────────────────
    event_node = {
        "id":    "event",
        "label": f"{EVENT_PLAIN.get(event_type, event_type)} in {geography}",
        "sub":   f"Severity: {severity} · Expected duration: {duration} weeks",
        "badge": RISK_PLAIN.get(rating, rating),
        "type":  "event",
        "detail": CHANNEL_PLAIN.get(channel, ""),
    }

    if channel == "no_material_impact":
        reason = meta.get("no_material_reason") or "No credible MSIL supply, demand, plant, supplier, or commodity linkage was detected."
        impact_node = {
            "id": "impact",
            "label": "No Material MSIL Impact Detected",
            "type": "impact",
            "plain": plain_impact(0, 0, 0, 0),
            "detail": (
                f"{reason} The event is kept as LOW and no supplier, material, plant, "
                "or financial-loss path is shown. Re-score only if a direct automotive, "
                "MSIL, commodity, logistics, policy, or demand linkage appears."
            ),
        }
        return {
            "event_node": event_node,
            "material_nodes": [],
            "supplier_nodes": [],
            "plant_nodes": [],
            "model_nodes": [],
            "impact_node": impact_node,
            "edges": {
                "event_to_material": [],
                "event_to_supplier": [],
                "material_to_supplier": [],
                "supplier_to_plant": [],
                "plant_to_model": [],
                "supplier_to_model": [],
                "supplier_to_impact": [],
                "model_to_impact": [],
                "plant_to_impact": [],
            },
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }

    # ── Material nodes ────────────────────────────────────────────────
    material_nodes = []
    event_to_material_edges = []
    _seen_canons = set()

    for mat_entry in materials[:6]:  # top 6 materials
        # Handle both (name, dict) tuples and other formats
        if isinstance(mat_entry, (list, tuple)) and len(mat_entry) == 2:
            mat_name, mat_data = mat_entry
        elif isinstance(mat_entry, dict):
            mat_name = mat_entry.get("material", mat_entry.get("name", "unknown"))
            mat_data = mat_entry
        else:
            continue

        canon      = _canonical(mat_name)
        if canon in _seen_canons:
            continue
        _seen_canons.add(canon)
        mat_info   = MATERIAL_PLAIN.get(canon, (_display_name(mat_name), _description(mat_name)))
        risk_score = mat_data.get("risk_score", 0) if isinstance(mat_data, dict) else 0
        cost_share = mat_data.get("cost_share_pct", 0) if isinstance(mat_data, dict) else 0

        # Determine direction from warnings
        direction = "up"
        saving_flag = False
        for w in warnings:
            if isinstance(w, dict) and w.get("commodity") == mat_name:
                direction = w.get("direction", "up")
                if w.get("msil_impact") == "COST_SAVING_OPPORTUNITY":
                    saving_flag = True

        if saving_flag:
            node_type = "saving"
            badge     = "📉 Price Falling — Procurement Opportunity"
            detail    = (
                f"{mat_info[0]} prices are currently FALLING. "
                f"This is GOOD for MSIL — it means lower input costs. "
                f"Recommendation: consider locking in forward purchase contracts now "
                f"to secure the lower price for the next 3–6 months."
            )
        elif risk_score >= 0.6:
            node_type = "HIGH"
            badge     = "🔴 High Risk"
            detail    = get_event_material_reason(event_type, geography, canon, direction)
        elif risk_score >= 0.3:
            node_type = "MEDIUM"
            badge     = "🟠 Moderate Risk"
            detail    = get_event_material_reason(event_type, geography, canon, direction)
        else:
            node_type = "LOW"
            badge     = "🟡 Low Risk"
            detail    = get_event_material_reason(event_type, geography, canon, direction)

        material_nodes.append({
            "id":         f"mat_{canon}",   # stable canonical ID for edge matching
            "label":      mat_info[0],      # clean display name
            "sub":        f"{round(cost_share)}% of MSIL's material cost",
            "badge":      badge,
            "type":       node_type,
            "detail":     f"{mat_info[1]}\n\n{detail}",
        })
        event_to_material_edges.append({
            "from":   "event",
            "to":     f"mat_{canon}",
            "color":  "green" if saving_flag else ("red" if node_type=="HIGH" else ("orange" if node_type=="MEDIUM" else "yellow")),
            "reason": detail[:120] + "..." if len(detail) > 120 else detail,
        })

    if channel != "no_material_impact" and material_nodes:
        active_canons = set()
        for m in materials:
            if isinstance(m, (list, tuple)) and len(m) == 2:
                active_canons.add(_canonical(m[0]))
            elif isinstance(m, dict):
                active_canons.add(_canonical(m.get("material", m.get("name", ""))))
        monitored = [
            MATERIAL_PLAIN[k][0]
            for k in ["steel", "aluminium", "copper", "palladium", "lithium", "cobalt", "rubber"]
            if k not in active_canons and k in MATERIAL_PLAIN
        ][:5]
        if monitored:
            material_nodes.append({
                "id": "mat_watchlist_checked",
                "label": "Other input materials checked",
                "sub": ", ".join(monitored),
                "badge": "🟢 Checked · no active risk path",
                "type": "saving",
                "detail": (
                    "The model also checked other MSIL-relevant input categories. "
                    "They are shown here to make the reasoning exhaustive, but they are not treated as active impact paths for this event."
                ),
            })
            event_to_material_edges.append({
                "from": "event",
                "to": "mat_watchlist_checked",
                "color": "green",
                "reason": "Checked for relevance; no strong active material-risk path found for these inputs.",
            })

    # ── Supplier nodes ────────────────────────────────────────────────
    # Use canonical names so matching works regardless of KG node ID format
    canon_names = []
    for m in materials:
        if isinstance(m, (list, tuple)) and len(m) == 2:
            canon_names.append(_canonical(m[0]))
        elif isinstance(m, dict):
            canon_names.append(_canonical(m.get("material", m.get("name", ""))))

    sup_categories = []
    event_to_supplier_edges = []
    supplier_to_impact_edges = []
    petro_canons    = [m for m in canon_names if m in ("crude_oil", "rubber", "natural_gas", "pvc_sealant")]
    metal_canons    = [m for m in canon_names if m in ("steel", "aluminium", "zinc", "copper")]
    catalyst_canons = [m for m in canon_names if m in ("palladium", "platinum")]
    battery_canons  = [m for m in canon_names if m in ("lithium", "cobalt", "nickel")]
    has_petro       = bool(petro_canons)
    has_metal       = bool(metal_canons)
    has_catalyst    = bool(catalyst_canons)
    has_battery     = bool(battery_canons)
    has_electronics = "semiconductor" in canon_names
    has_ind_gas     = "industrial_gas" in canon_names

    if has_petro:
        petro_matches, petro_missing = _public_supplier_matches(petro_canons)
        petro_badge = "🔴 High Exposure" if "crude_oil" in canon_names else "🟠 Moderate Exposure"
        sup_categories.append({
            "id":     "sup_petro",
            "label":  "Petroleum-Based Suppliers",
            "sub":    _supplier_sub(petro_matches, "Named public supplier not identified"),
            "badge":  petro_badge,
            "type":   "supplier",
            "detail": _supplier_detail(
                "These suppliers make rubber seals, plastic parts, foam seats, underbody sealants, and exhaust systems that are exposed to petroleum-linked inputs.",
                petro_matches,
                petro_missing,
                "Names shown are public-data matches or proxies; exact part-level exposure should be confirmed from MSIL's internal BOM."
            ),
        })
    if has_catalyst:
        catalyst_matches, catalyst_missing = _public_supplier_matches(catalyst_canons)
        sup_categories.append({
            "id":     "sup_catalyst",
            "label":  "Catalytic Converter Suppliers",
            "sub":    _supplier_sub(catalyst_matches, "Emission-control supplier name not public"),
            "badge":  "🟠 Moderate Exposure · public linkage caveat",
            "type":   "supplier",
            "detail": _supplier_detail(
                "Palladium and platinum do not enter MSIL plants as raw metal bars; they flow through catalyst coating, washcoat, and exhaust after-treatment suppliers.",
                catalyst_matches,
                catalyst_missing,
                "These are public exhaust/emission-control proxy matches. Exact catalyst/washcoat Tier-1/Tier-2 allocation must be validated from MSIL's internal BOM and supplier master."
            ),
        })
    if has_battery:
        battery_matches, battery_missing = _public_supplier_matches(battery_canons)
        sup_categories.append({
            "id":     "sup_battery",
            "label":  "Battery & EV Material Suppliers",
            "sub":    _supplier_sub(battery_matches, "EV battery supplier allocation not public"),
            "badge":  "🟡 Watchlist Exposure · model allocation caveat",
            "type":   "supplier",
            "detail": _supplier_detail(
                "Lithium, cobalt, and nickel risks travel through the battery-material and cell supply chain.",
                battery_matches,
                battery_missing,
                "Plant/model allocation depends on internal EV programme sourcing and launch plans."
            ),
        })
    if has_metal:
        metal_matches, metal_missing = _public_supplier_matches(metal_canons)
        sup_categories.append({
            "id":     "sup_metal",
            "label":  "Metal & Steel Suppliers",
            "sub":    _supplier_sub(metal_matches, "Named public supplier not identified"),
            "badge":  "🟡 Low-Moderate Exposure",
            "type":   "supplier",
            "detail": _supplier_detail(
                "These suppliers press, forge, cast, and supply steel/aluminium parts for MSIL's body, chassis, seating, and powertrain supply chain.",
                metal_matches,
                metal_missing,
                "The graph uses public KG matches; internal PO/BOM data is needed to confirm exact plant-wise dependency."
            ),
        })
    if has_electronics:
        electronics_matches, electronics_missing = _public_supplier_matches(["semiconductor"])
        sup_categories.append({
            "id":     "sup_electronics",
            "label":  "Electronics & Semiconductor Suppliers",
            "sub":    _supplier_sub(electronics_matches, "Named public supplier not identified"),
            "badge":  "🔴 High Exposure",
            "type":   "supplier",
            "detail": _supplier_detail(
                "These suppliers provide ECUs, instrument clusters, electrical parts, wiring, and soldered circuit boards.",
                electronics_matches,
                electronics_missing,
                "Chip fab and Tier-2 semiconductor allocation is not fully visible publicly, so confirm critical chips with internal electronics BOM."
            ),
        })
    if has_ind_gas:
        gas_matches, gas_missing = _public_supplier_matches(["industrial_gas"])
        sup_categories.append({
            "id":     "sup_ind_gas",
            "label":  "Industrial Gas Suppliers",
            "sub":    _supplier_sub(gas_matches, "Named public gas supplier not identified"),
            "badge":  "🟠 Moderate Exposure",
            "type":   "supplier",
            "detail": _supplier_detail(
                "Industrial gases such as argon and CO2 are used in body-shop welding and process operations.",
                gas_matches,
                gas_missing,
                "Named gas utility / cylinder supplier linkage is not available in the public KG; validate from plant utility contracts."
            ),
        })
    if isinstance(demand, dict) and demand.get("applicable"):
        demand_is_positive = demand.get("demand_direction") == "positive"
        if demand_is_positive:
            uplift_units = demand.get("demand_uplift_units", 0)
            uplift_rev   = demand.get("demand_uplift_revenue_inr_cr", 0.0)
            demand_badge  = "🟢 Demand Opportunity"
            demand_detail = (
                f"This policy is expected to INCREASE vehicle sales. "
                f"Lower taxes / subsidies / incentives make cars more affordable, "
                f"driving more walk-ins at MSIL dealerships and higher finance approvals. "
                f"Estimated uplift: ~{uplift_units:,} additional vehicles "
                f"worth ~₹{uplift_rev} Crore in additional revenue."
            )
        else:
            demand_badge  = "🟠 Demand at Risk"
            demand_detail = (
                "This event reduces customer purchasing power or vehicle loan availability. "
                "MSIL's dealer network will see fewer walk-ins. "
                "The risk is on the sales side, not the manufacturing side."
            )
        sup_categories.append({
            "id":     "sup_demand",
            "label":  "Dealer & Finance Network",
            "sub":    "Retail outlets · Auto loan providers",
            "badge":  demand_badge,
            "type":   "supplier",
            "detail": demand_detail,
        })
        event_to_supplier_edges.append({
            "from": "event",
            "to": "sup_demand",
            "color": "green" if demand_is_positive else "orange",
            "reason": (
                "The event first changes customer affordability, enquiries, and finance approvals, "
                "so it enters MSIL through the dealer and finance network."
            ),
        })
        supplier_to_impact_edges.append({
            "from": "sup_demand",
            "to": "impact",
            "color": "green" if demand_is_positive else "blue",
            "reason": "Dealer and finance network changes convert directly into demand, units, and revenue impact.",
        })

    mat_to_supplier_edges = []
    for sup in sup_categories:
        if sup["id"] == "sup_petro":
            petro_mats = [c for c in canon_names if c in ("crude_oil", "rubber", "natural_gas", "pvc_sealant")]
            if not petro_mats:
                # Fall back: connect first material node to supplier so graph stays connected
                petro_mats = canon_names[:1]
            for c in petro_mats:
                mat_to_supplier_edges.append({
                    "from":   f"mat_{c}",
                    "to":     "sup_petro",
                    "color":  "red",
                    "reason": get_material_supplier_reason(c, "Petroleum Suppliers")[:120],
                })
        if sup["id"] == "sup_catalyst":
            for c in canon_names:
                if c in ("palladium", "platinum"):
                    mat_to_supplier_edges.append({
                        "from":   f"mat_{c}",
                        "to":     "sup_catalyst",
                        "color":  "orange",
                        "reason": get_material_supplier_reason(c, "Catalytic Converter Suppliers")[:120],
                    })
        if sup["id"] == "sup_battery":
            for c in canon_names:
                if c in ("lithium", "cobalt", "nickel"):
                    mat_to_supplier_edges.append({
                        "from":   f"mat_{c}",
                        "to":     "sup_battery",
                        "color":  "yellow",
                        "reason": get_material_supplier_reason(c, "Battery and EV Material Suppliers")[:120],
                    })
        if sup["id"] == "sup_metal":
            for c in canon_names:
                if c in ("steel", "aluminium", "zinc", "copper"):
                    mat_to_supplier_edges.append({
                        "from":   f"mat_{c}",
                        "to":     "sup_metal",
                        "color":  "yellow",
                        "reason": get_material_supplier_reason(c, "Metal Suppliers")[:120],
                    })
        if sup["id"] == "sup_electronics":
            for c in canon_names:
                if c == "semiconductor":
                    mat_to_supplier_edges.append({
                        "from":   "mat_semiconductor",
                        "to":     "sup_electronics",
                        "color":  "red",
                        "reason": "Tin solder and electronics chips flow from electronics suppliers into MSIL's instrument clusters, ECUs, and ignition systems.",
                    })
        if sup["id"] == "sup_ind_gas":
            for c in canon_names:
                if c == "industrial_gas":
                    mat_to_supplier_edges.append({
                        "from":   "mat_industrial_gas",
                        "to":     "sup_ind_gas",
                        "color":  "orange",
                        "reason": "Argon and CO₂ welding gas is supplied daily by industrial gas producers; body-shop welding halts if supply is interrupted.",
                    })

    active_material_canons = [
        n["id"].replace("mat_", "", 1)
        for n in material_nodes
        if str(n.get("id", "")).startswith("mat_")
        and n.get("id") != "mat_watchlist_checked"
    ]
    linked_material_canons = {
        str(e.get("from", "")).replace("mat_", "", 1)
        for e in mat_to_supplier_edges
        if str(e.get("from", "")).startswith("mat_")
    }
    unmapped_canons = [c for c in active_material_canons if c not in linked_material_canons]
    if unmapped_canons:
        unmapped_names = [
            MATERIAL_PLAIN.get(c, (c.replace("_", " ").title(), ""))[0]
            for c in unmapped_canons
        ]
        sup_categories.append({
            "id":     "sup_data_gap",
            "label":  "Supplier Linkage Unknown",
            "sub":    ", ".join(unmapped_names[:4]),
            "badge":  "🟡 Public data gap · internal BOM needed",
            "type":   "gap",
            "detail": (
                "This material has an active risk signal, but the public data currently does not identify a reliable "
                "MSIL supplier-to-plant path. The model is intentionally showing the gap instead of silently stopping. "
                "Close this gap with internal BOM, supplier master, Tier-2/Tier-3 locations, and part-level sourcing data."
            ),
        })
        for c in unmapped_canons:
            mat_to_supplier_edges.append({
                "from":   f"mat_{c}",
                "to":     "sup_data_gap",
                "color":  "yellow",
                "reason": (
                    "Active material risk is known, but named supplier and plant allocation are unknown in public data; "
                    "requires internal BOM/supplier master validation."
                ),
            })
        supplier_to_impact_edges.append({
            "from":   "sup_data_gap",
            "to":     "impact",
            "color":  "yellow",
            "reason": (
                "Unmapped material exposure is carried as a quantified uncertainty / data gap, not as a confirmed plant shutdown path."
            ),
        })

    # ── Plant nodes ───────────────────────────────────────────────────
    plant_nodes = []
    sup_to_plant_edges = []

    for plant_name, plant_data in plant_imp.items():
        rsi    = plant_data.get("adjusted_RSI", 0)
        pct    = plant_data.get("pct_capacity_at_risk", 0)
        units  = plant_data.get("units_at_risk_monthly", 0)
        info   = PLANT_PLAIN.get(plant_name, {})

        if rsi >= 0.6:   badge = "🔴 Severely Exposed"
        elif rsi >= 0.35: badge = "🟠 Moderately Exposed"
        else:             badge = "🟡 Partially Exposed"

        plant_nodes.append({
            "id":     f"plant_{plant_name.replace(' ','_')}",
            "label":  info.get("name", plant_name),
            "sub":    f"Makes: {info.get('models','MSIL vehicles')}",
            "badge":  f"{badge} · {round(pct)}% of monthly output at risk",
            "type":   "plant",
            "detail": get_plant_plain(plant_name, plant_data),
        })

        # Connect suppliers → this plant
        _sup_display = {
            "sup_petro":       "Petroleum Suppliers",
            "sup_metal":       "Metal Suppliers",
            "sup_catalyst":    "Catalytic Converter Suppliers",
            "sup_battery":     "Battery and EV Material Suppliers",
            "sup_electronics": "Electronics Suppliers",
            "sup_ind_gas":     "Industrial Gas Suppliers",
        }
        for sup in sup_categories:
            if sup["id"] in ("sup_demand", "sup_data_gap"):
                continue
            color    = "red" if rsi >= 0.6 else ("orange" if rsi >= 0.35 else "yellow")
            sup_name = _sup_display.get(sup["id"], sup["label"])
            sup_to_plant_edges.append({
                "from":   sup["id"],
                "to":     f"plant_{plant_name.replace(' ','_')}",
                "color":  color,
                "reason": get_supplier_plant_reason(sup_name, plant_name)[:120],
            })

    # ── Impact node ───────────────────────────────────────────────────
    p50_units = mc.get("units_lost", {}).get("P50", 0)
    p90_units = mc.get("units_lost", {}).get("P90", 0)
    p50_cr    = mc.get("revenue_impact_inr_cr", {}).get("P50", 0)
    p90_cr    = mc.get("revenue_impact_inr_cr", {}).get("P90", 0)

    impact_node = {
        "id":    "impact",
        "label": "Financial Impact on MSIL",
        "type":  "impact",
        "plain": plain_impact(p50_cr, p90_cr, p50_units, p90_units),
        "detail": (
            f"Base Case: MSIL loses about {int(round(p50_units)):,} vehicles "
            f"worth of production over {duration} weeks — roughly "
            f"₹{int(round(p50_cr)):,} Crore in revenue. "
            f"Adverse Scenario (1-in-10 chance): {int(round(p90_units)):,} vehicles lost, "
            f"₹{int(round(p90_cr)):,} Crore. "
            f"These numbers come from running 10,000 different scenarios through our model."
        ),
    }

    # ── Vehicle / model family nodes ─────────────────────────────────
    # This tier keeps the graph human-complete: after plant exposure, show
    # which output/model families management should think about.
    model_nodes = []
    plant_to_model_edges = []
    supplier_to_model_edges = []
    model_to_impact_edges = []

    demand_models = []
    if isinstance(demand, dict) and demand.get("applicable"):
        demand_models = sorted(
            [
                (model, data)
                for model, data in (demand.get("model_impacts", {}) or {}).items()
                if abs(data.get("units_at_risk", 0)) > 0
            ],
            key=lambda item: abs(item[1].get("units_at_risk", 0)),
            reverse=True,
        )[:4]

    if demand_models:
        for model, data in demand_models:
            score = abs(data.get("demand_impact_score", 0))
            units = abs(int(data.get("units_at_risk", 0)))
            direction = demand.get("demand_direction")
            if direction == "positive":
                badge = f"🟢 Demand Upside · {units:,} vehicles"
                detail = (
                    f"{model} is one of the model lines expected to benefit from the event. "
                    "The effect comes through customer affordability, dealer enquiries, and finance approvals."
                )
            else:
                if score >= 0.12:
                    badge = f"🔴 High Demand Risk · {units:,} vehicles"
                elif score >= 0.06:
                    badge = f"🟠 Moderate Demand Risk · {units:,} vehicles"
                else:
                    badge = f"🟡 Low Demand Risk · {units:,} vehicles"
                detail = (
                    f"{model} is exposed on the customer-demand side. "
                    "This is not a parts shortage; it is a sales/retail conversion risk."
                )
            node_id = "model_" + model.lower().replace(" ", "_").replace(",", "").replace("*", "")
            model_nodes.append({
                "id": node_id,
                "label": model,
                "sub": "Vehicle model demand exposure",
                "badge": badge,
                "type": "model",
                "detail": detail,
            })
            supplier_to_model_edges.append({
                "from": "sup_demand",
                "to": node_id,
                "color": "green" if direction == "positive" else "orange",
                "reason": "Dealer and finance network movement changes customer conversion for this model line.",
            })
            model_to_impact_edges.append({
                "from": node_id,
                "to": "impact",
                "color": "green" if direction == "positive" else "blue",
                "reason": f"Model-level demand movement for {model} converts directly into revenue impact.",
            })
    else:
        for plant_name, plant_data in plant_imp.items():
            rsi = plant_data.get("adjusted_RSI", 0)
            pct = plant_data.get("pct_capacity_at_risk", 0)
            info = PLANT_PLAIN.get(plant_name, {})
            models = info.get("models", "MSIL vehicles")
            if rsi >= 0.35:
                badge = f"🟠 Output Mix at Risk · {round(pct)}%"
            elif rsi > 0.01:
                badge = f"🟡 Low Output Risk · {round(pct)}%"
            else:
                badge = "🟢 Checked · No active model risk"
            node_id = f"model_{plant_name.replace(' ','_')}"
            model_nodes.append({
                "id": node_id,
                "label": f"{plant_name} model family",
                "sub": f"Makes: {models}",
                "badge": badge,
                "type": "model",
                "detail": (
                    f"This node translates plant exposure into vehicle output exposure. "
                    f"{plant_name} makes {models}. A higher plant RSI means these model families "
                    "are more likely to face dispatch or production pressure."
                ),
            })
            plant_to_model_edges.append({
                "from": f"plant_{plant_name.replace(' ','_')}",
                "to": node_id,
                "color": "orange" if rsi >= 0.35 else ("yellow" if rsi > 0.01 else "green"),
                "reason": f"Any production pressure at {plant_name} flows into the models made at that plant.",
            })
            model_to_impact_edges.append({
                "from": node_id,
                "to": "impact",
                "color": "blue" if rsi > 0.01 else "green",
                "reason": "Vehicle output exposure is converted into units and revenue at risk.",
            })

    plant_to_impact_edges = [
        {"from": f"plant_{p.replace(' ','_')}", "to": "impact", "color": "blue",
         "reason": f"Production losses at {p} feed directly into MSIL's revenue shortfall."}
        for p, d in plant_imp.items()
        if d.get("adjusted_RSI", 0) > 0.01
    ]

    return {
        "event_node":             event_node,
        "material_nodes":         material_nodes,
        "supplier_nodes":         sup_categories,
        "plant_nodes":            plant_nodes,
        "model_nodes":            model_nodes,
        "impact_node":            impact_node,
        "edges": {
            "event_to_material":    event_to_material_edges,
            "event_to_supplier":    event_to_supplier_edges,
            "material_to_supplier": mat_to_supplier_edges,
            "supplier_to_plant":    sup_to_plant_edges,
            "plant_to_model":       plant_to_model_edges,
            "supplier_to_model":    supplier_to_model_edges,
            "supplier_to_impact":   supplier_to_impact_edges,
            "model_to_impact":      model_to_impact_edges,
            "plant_to_impact":      plant_to_impact_edges,
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


if __name__ == "__main__":
    sys.path.insert(0, ROOT + "/04_Scripts/scripts")
    from scoring_engine import score_event

    test_event = {
        "event_description": "Iran-Israel armed conflict; Strait of Hormuz shipping at risk",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }

    print("Scoring event...")
    result = score_event(test_event)

    print("Building reasoning...")
    reasoning = build_reasoning(result)

    print(f"\nEvent: {reasoning['event_node']['label']}")
    print(f"Risk:  {reasoning['event_node']['badge']}")
    print(f"\nMaterials identified: {len(reasoning['material_nodes'])}")
    for m in reasoning['material_nodes']:
        print(f"  [{m['badge']}] {m['label']} — {m['sub']}")
    print(f"\nSupplier categories: {len(reasoning['supplier_nodes'])}")
    print(f"Plants exposed: {len(reasoning['plant_nodes'])}")
    for p in reasoning['plant_nodes']:
        print(f"  {p['label']}: {p['badge']}")
    print(f"\nImpact: {reasoning['impact_node']['plain']['plain_summary']}")

    os.makedirs(ROOT + "/05_Knowledge_Graph/processed/reports", exist_ok=True)
    out = f"{ROOT}/05_Knowledge_Graph/processed/reports/reasoning_test_{datetime.today().strftime('%Y%m%d')}.json"
    with open(out, "w") as f:
        json.dump(reasoning, f, indent=2, ensure_ascii=False)
    print(f"\nReasoning saved: {out}")
    print("\nPHASE 7 TASK A COMPLETE")
