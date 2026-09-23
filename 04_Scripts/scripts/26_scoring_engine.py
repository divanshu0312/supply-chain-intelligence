"""
Master scoring engine — orchestrates all layers and produces final output.
This is the main entry point for the MSIL Supply Chain Intelligence System.

Usage:
    python3 26_scoring_engine.py

Or import and call score_event(event_dict) from other scripts.
"""

import json
import pickle
import pandas as pd
import numpy as np
from datetime import datetime
import sys, os

ROOT = os.environ.get(
    "MSIL_ROOT",
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

from event_parser import parse_event
from risk_propagation import load_graph, propagate_risk, compute_rei_rsi
from monte_carlo import run_monte_carlo
from demand_impact import compute_demand_impact, DEMAND_EVENT_TYPES, _is_price_crash, detect_policy_sentiment
from msil_constants import MSIL_ANNUAL_REVENUE_INR_CR, MSIL_MONTHLY_PRODUCTION_UNITS, PLANT_CAPACITY

GRAPH_PATH = f"{ROOT}/05_Knowledge_Graph/kg/msil_supply_chain_kg.pkl"

# ── Section G: Seasonal / cyclical production multiplier ─────────────────────
# MSIL festive season (Oct-Nov) is peak production/retail; disruptions there cost more.
# May-June is annual model-change shutdown window; baseline is already reduced.
# Source: MSIL Annual Reports + SIAM monthly wholesale/retail data patterns.
SEASONAL_RISK_MULTIPLIER = {
    10: 1.20,   # October — Navratri/Dussehra; peak dispatch; supply shock most costly
    11: 1.25,   # November — Diwali; highest run-rate; any disruption has maximum impact
    12: 1.10,   # December — year-end booking push
    1:  1.05,   # January — Republic Day deals; partial peak
    3:  1.10,   # March — FY year-end booking rush; dealers need stock
    5:  0.85,   # May-June — annual model-change shutdown; planned low production
    6:  0.80,
    7:  0.90,   # July — post-shutdown ramp-up; monsoon rural demand uncertainty
}

def _seasonal_risk_multiplier(event_date_str: str) -> float:
    """
    Returns a multiplier (0.8–1.25) based on calendar month of the event.
    A disruption during Diwali costs more than one during the annual shutdown.
    """
    try:
        month = int(str(event_date_str)[5:7])
        return SEASONAL_RISK_MULTIPLIER.get(month, 1.0)
    except Exception:
        return 1.0

def _risk_action_mode(rating: str, channel: str) -> str:
    if channel == 'demand_opportunity':
        return 'Capture upside while monitoring supply bottlenecks'
    if channel == 'no_material_impact':
        return 'No MSIL action required beyond monitoring'
    return {
        'CRITICAL': 'Escalate to war-room / leadership review',
        'HIGH': 'Mitigate within 48 hours',
        'MEDIUM': 'Prepare contingency and monitor weekly',
        'LOW': 'Monitor and document assumptions',
    }.get(rating, 'Monitor')

MATERIAL_COVERAGE_LABELS = {
    'material_petroleum-based_plastics': 'Crude oil / petroleum plastics',
    'material_rubber_components': 'Rubber components',
    'material_steel_and_sheet_metal': 'Steel and sheet metal',
    'material_aluminium_components': 'Aluminium components',
    'material_copper_wiring_electrical': 'Copper wiring / electricals',
    'material_palladium': 'Palladium / catalytic converters',
    'material_platinum': 'Platinum / catalytic converters',
    'material_lithium': 'Lithium / battery inputs',
    'material_cobalt': 'Cobalt / battery inputs',
    'material_tin_solder_electronics': 'Electronics / semiconductors',
    # Process energy and utility inputs
    'material_paint_shop_gas_energy': 'Plant gas / CNG (captive power + paint shop ovens)',
    'material_argon_co2_welding_gas': 'Argon/CO2 welding gas (weld shop)',
    'material_underbody_pvc_sealant': 'Underbody PVC / sealant (paint shop)',
    'material_phosphating_pretreatment_chemicals': 'Phosphating chemicals (paint shop pre-treatment)',
}

SUPPLIER_COVERAGE_GROUPS = [
    'Petroleum-based suppliers', 'Metal and steel suppliers',
    'Electronics and semiconductor suppliers', 'Battery / EV input suppliers',
    'Logistics and freight providers', 'Dealer and finance network',
]

EVENT_CHANNELS_CHECKED = [
    'commodity price shock', 'armed conflict / geopolitical disruption',
    'shipping / logistics disruption', 'policy or tax change',
    'demand affordability change', 'competitor OEM disruption',
    'plant-specific disruption', 'currency / exchange-rate shock',
    'cyber / reputation / non-material event guardrail',
]


def _short_join(items, limit=4, empty='None material'):
    items = [str(x) for x in items if str(x).strip()]
    if not items:
        return empty
    shown = items[:limit]
    suffix = f" +{len(items) - limit} more" if len(items) > limit else ""
    return ", ".join(shown) + suffix


def _model_coverage_summary(demand: dict) -> tuple[str, str, str]:
    if not demand.get('applicable'):
        return (
            'Watchlist',
            'Entry, compact, premium, SUV, CNG, hybrid and fleet-oriented model families',
            'Demand module found no dominant customer-demand channel; keep model mix as watchlist only.',
        )

    model_impacts = demand.get('model_impacts', {}) or {}
    rows = sorted(
        (
            (model, data)
            for model, data in model_impacts.items()
            if abs(data.get('units_at_risk', 0)) > 0
        ),
        key=lambda item: abs(item[1].get('units_at_risk', 0)),
        reverse=True,
    )
    top_models = [name for name, _ in rows[:6]]
    direction = demand.get('demand_direction', 'negative')
    if direction == 'positive':
        status = 'Opportunity'
        action = (
            f"Demand upside scanned by model; highest uplift candidates: "
            f"{_short_join(top_models, empty='model mix still being estimated')}."
        )
    else:
        status = 'Impacted'
        action = (
            f"Demand downside scanned by model; most exposed candidates: "
            f"{_short_join(top_models, empty='model mix still being estimated')}."
        )
    return status, 'All available model families in public production/retail proxy data', action


def _build_impact_coverage(result: dict) -> list[dict]:
    """Full checklist of layers scanned, including active, watchlist and rejected paths."""
    meta = result.get('metadata', {})
    channel = result.get('primary_impact_channel', 'supply')
    rating = result.get('overall_risk_rating', 'LOW')
    kn = result.get('key_numbers', {})
    plants = result.get('plant_impact', {}) or {}
    demand = result.get('demand_impact', {}) or {}
    materials = result.get('top_materials_at_risk', []) or []

    active_materials = []
    for mat, impact in materials:
        label = MATERIAL_COVERAGE_LABELS.get(mat, mat.replace('_', ' ').title())
        active_materials.append(f"{label} ({round(impact.get('risk_score', 0), 2)})")
    active_material_keys = {mat for mat, _ in materials}
    monitored_materials = [
        label for key, label in MATERIAL_COVERAGE_LABELS.items()
        if key not in active_material_keys
    ]

    active_plants = [
        f"{plant} ({impact.get('pct_capacity_at_risk', 0)}%)"
        for plant, impact in plants.items()
        if impact.get('adjusted_RSI', 0) > 0.01
    ]
    all_plants = ', '.join(plants.keys()) if plants else 'Gurugram, Manesar, Hansalpur, Kharkhoda'

    model_status, model_checked, model_action = _model_coverage_summary(demand)
    no_material_reason = meta.get('no_material_reason')

    material_status = 'Not material' if channel == 'no_material_impact' else ('Impacted' if active_materials else 'Watchlist')
    plant_status = 'Not material' if channel == 'no_material_impact' else ('Impacted' if active_plants else 'Watchlist')
    financial_status = 'Opportunity' if channel == 'demand_opportunity' else ('Quantified' if kn.get('revenue_impact_P50_inr_cr', 0) else 'Not material')

    rows = [
        {
            'Layer checked': 'Event channel classification',
            'Status': 'Not material' if channel == 'no_material_impact' else 'Impacted',
            'Items checked': _short_join(EVENT_CHANNELS_CHECKED, limit=9),
            'Interpretation / next action': (
                no_material_reason or
                f"Primary channel is {channel.replace('_', ' ')}; event type is {meta.get('event_type', 'unknown')} with {rating} rating."
            ),
        },
        {
            'Layer checked': 'Raw materials and input costs',
            'Status': material_status,
            'Items checked': (
                f"Active: {_short_join(active_materials)}. "
                f"Also checked: {_short_join(monitored_materials, limit=6, empty='all mapped materials active')}"
            ),
            'Interpretation / next action': (
                'No credible material-cost path found for this event.'
                if channel == 'no_material_impact'
                else (
                    f"Procurement should validate cover for {_short_join(active_materials, limit=3)}."
                    if active_materials else
                    'No material crossed the active-risk threshold; keep prices and lead times on watch.'
                )
            ),
        },
        {
            'Layer checked': 'Supplier and network exposure',
            'Status': 'Impacted' if active_materials else ('Not material' if channel == 'no_material_impact' else 'Watchlist'),
            'Items checked': _short_join(SUPPLIER_COVERAGE_GROUPS, limit=6),
            'Interpretation / next action': (
                'Supplier graph kept out of active propagation because event linkage is weak.'
                if channel == 'no_material_impact'
                else 'Supplier groups are activated only when their linked material or demand channel is active; validate named Tier-1/Tier-2 exposure with internal supplier master.'
            ),
        },
        {
            'Layer checked': 'Plants and production sites',
            'Status': plant_status,
            'Items checked': all_plants,
            'Interpretation / next action': (
                f"Active exposure: {_short_join(active_plants, limit=4)}."
                if active_plants else
                'No plant crosses active production-risk threshold; maintain monitoring through supply and demand indicators.'
            ),
        },
        {
            'Layer checked': 'Vehicle models and demand',
            'Status': model_status if channel != 'no_material_impact' else 'Not material',
            'Items checked': model_checked,
            'Interpretation / next action': model_action if channel != 'no_material_impact' else 'Demand module suppressed because the event has no credible MSIL market linkage.',
        },
        {
            'Layer checked': 'Logistics, freight and route risk',
            'Status': (
                'Not material' if channel == 'no_material_impact'
                else (
                    'Impacted' if channel == 'supply'
                    and any(t in str(meta.get('event_description', '')).lower() for t in ['shipping', 'freight', 'port', 'strait', 'suez', 'hormuz', 'route', 'gas', 'cng', 'pipeline', 'power', 'grid'])
                    else 'Watchlist'
                )
            ),
            'Items checked': 'Ports, shipping lanes, freight rates, import/export disruption, alternate routes',
            'Interpretation / next action': (
                'No logistics route linkage found for this event.'
                if channel == 'no_material_impact'
                else 'Validate route dependency and freight escalation for affected materials; keep as watchlist when route linkage is indirect.'
            ),
        },
        {
            'Layer checked': 'Financial exposure',
            'Status': financial_status,
            'Items checked': 'Units at risk, revenue at risk, EBITDA impact — Base Case / Adverse scenario range',
            'Interpretation / next action': (
                f"Base Case revenue impact: Rs.{kn.get('revenue_impact_P50_inr_cr', 0)} Cr; "
                f"Adverse Scenario: Rs.{kn.get('revenue_impact_P90_inr_cr', 0)} Cr. "
                "Base Case is the central estimate; Adverse is a severe but plausible downside."
            ),
        },
        {
            'Layer checked': 'Management levers',
            'Status': 'Actionable' if channel != 'no_material_impact' else 'Monitor only',
            'Items checked': 'Procurement, alternate sourcing, inventory cover, logistics rerouting, production planning, dealer allocation, finance tolerance',
            'Interpretation / next action': 'Actions are generated from active impact drivers; low-linkage events are documented but not escalated.',
        },
        {
            'Layer checked': 'Data gaps and accuracy boosters',
            'Status': 'Data gap',
            'Items checked': 'Internal BOM, supplier master, inventory cover, Tier-2/Tier-3 locations, live commodity/freight feeds, confirmed model mix',
            'Interpretation / next action': 'These data feeds would improve attribution, timing, supplier specificity and confidence; current result uses public-data proxies.',
        },
    ]
    return rows


def _fmt_cr(value) -> str:
    try:
        return f"Rs.{float(value):,.1f} Cr"
    except Exception:
        return "Rs.0.0 Cr"


def _fmt_units(value) -> str:
    try:
        return f"{float(value):,.0f} vehicles"
    except Exception:
        return "0 vehicles"


def _active_plant_summary(plants: dict, channel: str) -> str:
    if channel == 'no_material_impact':
        return 'No active MSIL plant exposure found.'
    active = [
        f"{plant} ({impact.get('pct_capacity_at_risk', 0)}% capacity exposed)"
        for plant, impact in (plants or {}).items()
        if impact.get('adjusted_RSI', 0) > 0.01 or impact.get('pct_capacity_at_risk', 0) > 0
    ]
    return _short_join(active, limit=4, empty='No plant crosses active exposure threshold.')


def _active_material_summary(materials: list) -> str:
    active = []
    for mat, impact in materials or []:
        label = MATERIAL_COVERAGE_LABELS.get(mat, mat.replace('_', ' ').title())
        active.append(f"{label} (score {round(impact.get('risk_score', 0), 2)})")
    return _short_join(active, limit=4, empty='No raw material path activated.')


SUPPLIER_CONTEXT_BY_MATERIAL = {
    'material_paint_shop_gas_energy': {
        'suppliers': 'plant gas/CNG utility suppliers; exact contract vendor not available in public data',
        'checklist': 'daily gas nomination, CNG/LNG backup, captive-power fuel stock, paint-oven uptime plan',
        'evidence': 'inventory days, utility nomination, open POs, backup-fuel stock, plant energy controller confirmation',
    },
    'material_argon_co2_welding_gas': {
        'suppliers': 'industrial gas suppliers for weld shop; exact plant-level vendor not available in public data',
        'checklist': 'cylinder-bank cover, bulk-tank level, welding gas delivery schedule, emergency refill option',
        'evidence': 'bulk tank level, cylinder stock, supplier delivery ETA, welding line consumption rate',
    },
    'material_underbody_pvc_sealant': {
        'suppliers': 'underbody PVC/sealant suppliers; public KG does not confirm plant split',
        'checklist': 'sealant SKU cover, batch approval status, alternate-grade qualification, supplier dispatch ETA',
        'evidence': 'SKU inventory days, batch quality release, open POs, supplier ASN, alternate-grade sign-off',
    },
    'material_phosphating_pretreatment_chemicals': {
        'suppliers': 'paint-shop chemical suppliers; public KG does not confirm exact Tier-1/Tier-2 split',
        'checklist': 'chemical tank cover, replenishment ETA, approved alternate chemical grade, bath-life impact',
        'evidence': 'tank level, consumption rate, supplier dispatch ETA, process-engineering approval',
    },
    'material_steel_and_sheet_metal': {
        'suppliers': 'SKH Metals, Manesar Steel Processing, Krishna Maruti metal/body suppliers',
        'checklist': 'coil/sheet stock, blanking line cover, steel grade substitution, supplier allocation',
        'evidence': 'grade-wise inventory days, supplier allocation letter, open PO ETA, alternate-grade approval',
    },
    'material_petroleum-based_plastics': {
        'suppliers': 'Jay Bharat Maruti, Bharat Seats, Mark Exhaust and polymer-linked Tier-1 suppliers',
        'checklist': 'resin-linked plastic parts, fuel/exhaust inputs, inbound polymer cost escalation, supplier cover',
        'evidence': 'part-wise cover, resin index movement, supplier ETA, quote revision, stock transfer option',
    },
    'material_rubber_components': {
        'suppliers': 'rubber, hose, seal and tyre-linked suppliers; exact public plant split unavailable',
        'checklist': 'rubber compound cover, imported additive exposure, moulded-part inventory, alternate compound readiness',
        'evidence': 'part inventory days, supplier call-off, compound approval, route ETA',
    },
    'material_palladium': {
        'suppliers': 'Sharda Motor Industries and catalytic-converter suppliers',
        'checklist': 'catalyst loading plan, precious-metal pass-through clause, converter inventory, BS6 part availability',
        'evidence': 'converter stock, supplier allocation, precious-metal surcharge note, model-wise part cover',
    },
    'material_platinum': {
        'suppliers': 'Sharda Motor Industries and catalytic-converter suppliers',
        'checklist': 'catalyst loading plan, precious-metal pass-through clause, converter inventory, BS6 part availability',
        'evidence': 'converter stock, supplier allocation, precious-metal surcharge note, model-wise part cover',
    },
    'material_tin_solder_electronics': {
        'suppliers': 'electronics/ECU suppliers; named Tier-2 semiconductor exposure not available publicly',
        'checklist': 'ECU/controller part cover, semiconductor lead time, allocation risk, substitute chip approval',
        'evidence': 'ECU inventory, supplier allocation, chip lead-time quote, engineering deviation approval',
    },
    'material_lithium': {
        'suppliers': 'battery and EV input suppliers; exact cell/material chain not available publicly',
        'checklist': 'battery pack/cell material cover, import route, supplier allocation, alternate chemistry availability',
        'evidence': 'battery input inventory, supplier ETA, route documents, approved alternate source',
    },
    'material_cobalt': {
        'suppliers': 'battery and EV input suppliers; exact cobalt chain not available publicly',
        'checklist': 'battery material cover, import route, supplier allocation, alternate chemistry availability',
        'evidence': 'battery input inventory, supplier ETA, route documents, approved alternate source',
    },
    'material_aluminium_components': {
        'suppliers': 'aluminium casting/extrusion suppliers; public KG does not confirm exact plant split',
        'checklist': 'casting/extrusion stock, alloy grade substitution, supplier furnace capacity, import exposure',
        'evidence': 'grade-wise inventory days, supplier allocation, alternate-alloy sign-off, shipment ETA',
    },
    'material_copper_wiring_electrical': {
        'suppliers': 'wiring harness and electrical suppliers; exact copper Tier-2 exposure not available publicly',
        'checklist': 'harness inventory, copper pass-through clause, imported connector exposure, alternate harness cover',
        'evidence': 'harness stock, supplier call-off, copper surcharge note, route ETA',
    },
}


def _material_label(material_id: str | None) -> str:
    if not material_id:
        return 'affected material'
    return MATERIAL_COVERAGE_LABELS.get(
        material_id,
        str(material_id).replace('material_', '').replace('_', ' ').replace('-', ' ').title(),
    )


def _material_focus(materials: list, limit: int = 3) -> str:
    rows = []
    for mat, impact in (materials or [])[:limit]:
        score = round(float((impact or {}).get('risk_score', 0) or 0), 2)
        rows.append(f"{_material_label(mat)} (risk score {score})")
    return _short_join(rows, limit=limit, empty='no active input material')


def _supplier_focus(materials: list, limit: int = 3) -> tuple[str, str, str]:
    suppliers, checklists, evidences = [], [], []
    for mat, _impact in (materials or [])[:limit]:
        ctx = SUPPLIER_CONTEXT_BY_MATERIAL.get(mat, {})
        suppliers.append(ctx.get('suppliers') or f"{_material_label(mat)} supplier names not confirmed in public data")
        checklists.append(ctx.get('checklist') or f"{_material_label(mat)} supplier confirmation and inventory cover")
        evidences.append(ctx.get('evidence') or 'inventory days, open POs, supplier ETA, allocation confirmation')
    suppliers = list(dict.fromkeys(suppliers))
    checklists = list(dict.fromkeys(checklists))
    evidences = list(dict.fromkeys(evidences))
    return (
        _short_join(suppliers, limit=limit, empty='supplier linkage unknown in public data'),
        _short_join(checklists, limit=limit, empty='material-specific checklist unavailable'),
        _short_join(evidences, limit=limit, empty='inventory days, open POs, supplier ETA'),
    )


def _plant_focus(plants: dict, limit: int = 3) -> str:
    ranked = sorted(
        (plants or {}).items(),
        key=lambda item: (
            float((item[1] or {}).get('adjusted_RSI', 0) or 0),
            float((item[1] or {}).get('units_at_risk_monthly', 0) or 0),
        ),
        reverse=True,
    )
    rows = []
    for plant, impact in ranked:
        pct = float((impact or {}).get('pct_capacity_at_risk', 0) or 0)
        units = float((impact or {}).get('units_at_risk_monthly', 0) or 0)
        if pct <= 0 and units <= 0:
            continue
        rows.append(f"{plant}: {pct:g}% / {_fmt_units(units)} per month")
    return _short_join(rows, limit=limit, empty='no active plant exposure')


def _demand_model_focus(demand: dict, limit: int = 4) -> str:
    model_impacts = (demand or {}).get('model_impacts') or {}
    if not isinstance(model_impacts, dict) or not model_impacts:
        return 'model family not identified; validate with dealer enquiries and segment mix'
    ranked = sorted(
        model_impacts.items(),
        key=lambda item: abs(float((item[1] or {}).get('revenue_impact_inr_cr', 0) or (item[1] or {}).get('uplift_revenue_inr_cr', 0) or 0)),
        reverse=True,
    )
    rows = []
    for model, impact in ranked[:limit]:
        units = (impact or {}).get('units_at_risk') or (impact or {}).get('uplift_units') or 0
        rows.append(f"{model}: {_fmt_units(units)}")
    return _short_join(rows, limit=limit, empty='model family not identified')


def _event_geo_context(meta: dict) -> str:
    geo = str((meta or {}).get('geography') or '').strip()
    if geo:
        return geo
    text = str((meta or {}).get('event_description') or '').lower()
    geo_rules = [
        (('hormuz', 'iran', 'israel', 'middle east', 'gulf'), 'Middle East / Strait of Hormuz'),
        (('red sea', 'yemen', 'suez'), 'Red Sea / Suez route'),
        (('ukraine', 'russia'), 'Russia / Ukraine corridor'),
        (('china', 'taiwan'), 'China / Taiwan / East Asia'),
        (('india', 'bharat', 'delhi', 'haryana', 'gujarat'), 'India'),
        (('europe', 'germany', 'italy', 'france'), 'Europe'),
        (('japan', 'korea'), 'Japan / Korea'),
        (('asean', 'thailand', 'vietnam', 'indonesia'), 'ASEAN'),
    ]
    for needles, label in geo_rules:
        if any(needle in text for needle in needles):
            return label
    return 'affected geography'


def _action_row(owner: str, timing: str, question: str, action: str, evidence: str,
                trigger: str, target: str, logic: str) -> dict:
    return {
        'owner': owner,
        'timing': timing,
        'decision question': question,
        'specific action': action,
        'evidence needed': evidence,
        'trigger': trigger,
        'target / exposure': target,
        'impact logic': logic,
        # Backward-compatible fields used by older UI/PDF paths.
        'action': action,
    }


def _build_cxo_brief(result: dict, action_plan: list[dict], action_impact: dict) -> dict:
    """Answer the first questions a CXO will ask before reading any chart."""
    meta = result.get('metadata', {})
    channel = result.get('primary_impact_channel', 'supply')
    rating = result.get('overall_risk_rating', 'LOW')
    kn = result.get('key_numbers', {}) or {}
    demand = result.get('demand_impact', {}) or {}
    plants = result.get('plant_impact', {}) or {}
    materials = result.get('top_materials_at_risk', []) or []
    no_material_reason = meta.get('no_material_reason')
    duration_weeks = meta.get('expected_duration_weeks') or result.get('forecast_horizon_weeks') or 0
    duration_months = round(float(duration_weeks or 0) / 4.33, 1) if duration_weeks else 0

    if channel == 'demand_opportunity':
        verdict = 'Opportunity to capture demand upside'
        business = (
            f"{_fmt_cr(kn.get('demand_uplift_revenue_inr_cr', 0))} upside "
            f"from about {_fmt_units(kn.get('demand_uplift_units', 0))}; "
            f"supply-side base risk is {_fmt_cr(kn.get('revenue_impact_P50_inr_cr', 0))}."
        )
        why = demand.get('demand_opportunity_note') or 'Customer affordability or competitor-shift signal creates positive demand for MSIL.'
    elif channel == 'no_material_impact':
        verdict = 'No material MSIL action required beyond monitoring'
        business = 'No material revenue, EBITDA, plant, or model exposure quantified from current public-data linkage.'
        why = no_material_reason or 'The event does not map to a credible MSIL supply, demand, commodity, policy, or plant path.'
    else:
        verdict = f"{rating} risk requiring {_risk_action_mode(rating, channel).lower()}"
        business = (
            f"Base case: {_fmt_cr(kn.get('revenue_impact_P50_inr_cr', 0))} and "
            f"{_fmt_units(kn.get('units_at_risk_P50', 0))}; "
            f"adverse case: {_fmt_cr(kn.get('revenue_impact_P90_inr_cr', 0))}."
        )
        why = (
            f"The event activates {channel.replace('_', ' ')} exposure through "
            f"{_active_material_summary(materials)}"
        )

    first_action = action_plan[0] if action_plan else {}
    action_text = (
        f"{first_action.get('owner', 'Risk/Strategy')}: "
        f"{first_action.get('action', 'Monitor the event and refresh assumptions as facts change.')}"
    )
    if action_impact.get('rows'):
        action_text += (
            f" Estimated controllable effect: "
            f"{_fmt_cr(action_impact.get('controllable_total_inr_cr', 0))}; "
            f"residual after actions: {_fmt_cr(action_impact.get('residual_inr_cr', 0))}."
        )

    causal_path = (
        'Event suppressed by materiality guardrails; no active propagation path is shown.'
        if channel == 'no_material_impact'
        else (
            f"{meta.get('event_type', 'event').replace('_', ' ')} -> "
            f"{_active_material_summary(materials)} -> "
            f"{_active_plant_summary(plants, channel)} -> financial/demand impact."
        )
    )
    where = _active_plant_summary(plants, channel)
    if channel not in {'no_material_impact', 'demand_opportunity'}:
        where += f" Key input path: {_active_material_summary(materials)}"

    questions = [
        {
            'Management question': 'What happened?',
            'Answer': (
                f"{meta.get('event_description', 'Event not described')} "
                f"(classified as {meta.get('event_type', 'unknown').replace('_', ' ')}, "
                f"{meta.get('severity', rating)} severity)."
            ),
        },
        {
            'Management question': 'Why does MSIL care?',
            'Answer': why,
        },
        {
            'Management question': 'How does the impact travel?',
            'Answer': causal_path,
        },
        {
            'Management question': 'Where is the exposure?',
            'Answer': where,
        },
        {
            'Management question': 'Business impact',
            'Answer': business,
        },
        {
            'Management question': 'Time window',
            'Answer': (
                f"Assumed event duration: {duration_weeks} weeks"
                + (f" (~{duration_months} months)." if duration_months else ".")
                + f" Analysis date: {meta.get('analysis_date', datetime.now().strftime('%Y-%m-%d'))}."
            ),
        },
        {
            'Management question': 'Decision / owner',
            'Answer': action_text,
        },
    ]
    return {
        'verdict': verdict,
        'questions': questions,
        'validity_note': (
            'Logical consistency is tested through health, stress, and extended validation. '
            'Real-world accuracy still improves with internal BOM, supplier master, inventory cover, and live paid market feeds.'
        ),
    }

def _has_any(text: str, terms) -> bool:
    return any(term in text for term in terms)

AUTO_CONTEXT_TERMS = [
    'msil', 'maruti', 'suzuki', 'nexa', 'arena', 'car', 'cars', 'vehicle',
    'vehicles', 'automotive', 'auto ', 'automaker', 'oem', 'dealer', 'dealers',
    'plant', 'factory', 'supplier', 'component', 'parts', 'production',
    'dispatch', 'hyundai', 'tata motors', 'tata', 'toyota', 'kia', 'honda',
    'mahindra', 'renault', 'nissan', 'skoda', 'volkswagen',
    'ford', 'mg motor', 'mg ', 'ola electric', 'ola ', 'byd', 'isuzu', 'jeep',
    'citroen', 'stellantis', 'saic', 'great wall',
    'scooter', 'two-wheeler', 'two wheeler', 'motorcycle',
]

MSIL_COMMODITY_TERMS = [
    'crude', 'oil', 'petrol', 'diesel', 'fuel', 'gas', 'lng', 'cng', 'lpg',
    'steel', 'aluminium', 'aluminum', 'copper', 'rubber', 'plastic', 'polymer',
    'paint', 'palladium', 'platinum', 'lithium', 'cobalt', 'nickel',
    'zinc', 'lead', 'semiconductor', 'chip', 'ecu', 'battery', 'glass',
    'argon', 'welding', 'energy', 'power', 'electricity',
    'phosphat', 'pretreatment', 'sealant', 'underbody', 'pvc',
]

SUPPLY_CONTEXT_TERMS = [
    'shipping', 'freight', 'port', 'container', 'route', 'red sea',
    'strait', 'hormuz', 'suez', 'export', 'import', 'sanction', 'shortage',
    'disrupt', 'delay', 'blocked', 'shutdown',
]

def _is_no_material_event(event) -> tuple[bool, str]:
    """
    Guard against false positives: not every world event should enter the MSIL
    supply-chain graph. Keep broad macro/supply events, but suppress events
    with no credible automotive, commodity, policy, or demand linkage.
    """
    event_type = str(getattr(event, 'event_type', '') or '').lower()
    desc = str(getattr(event, 'event_description', '') or '').lower()
    geo = str(getattr(event, 'affected_geography', '') or '').lower()
    commodity = str(getattr(event, 'affected_commodity', '') or '').lower()
    text = f"{desc} {geo} {commodity}"

    if event_type in {'other', 'unknown', ''}:
        return True, 'Event type is not mapped to an MSIL supply, demand, or commodity channel.'

    if event_type == 'social_reputational':
        if not _has_any(text, AUTO_CONTEXT_TERMS):
            return True, 'Reputation/social event has no automotive or MSIL linkage.'

    if event_type == 'technology_shortage':
        tech_terms = ['semiconductor', 'chip', 'ecu', 'microcontroller', 'battery', 'lithium', 'cobalt']
        shortage_terms = ['shortage', 'disrupt', 'delay', 'halt', 'allocation', 'fire', 'earthquake', 'flood']
        if not (_has_any(text, tech_terms) and (_has_any(text, shortage_terms) or _has_any(text, AUTO_CONTEXT_TERMS))):
            return True, 'Technology event does not indicate an automotive-critical shortage.'

    if event_type == 'commodity_price_shock':
        if not commodity and not _has_any(text, MSIL_COMMODITY_TERMS):
            return True, 'Commodity shock is not linked to an MSIL-relevant input material.'

    if event_type == 'labor_disruption':
        local_terms = ['india', 'haryana', 'gurugram', 'gurgaon', 'manesar', 'kharkhoda', 'hansalpur', 'gujarat', 'chennai']
        logistics_terms = ['shipping', 'freight', 'port', 'container', 'rail', 'road', 'truck', 'logistics', 'warehouse']
        plant_terms = ['haryana', 'gurugram', 'gurgaon', 'manesar', 'kharkhoda', 'hansalpur', 'gujarat', 'chennai']
        if not (_has_any(text, AUTO_CONTEXT_TERMS) or _has_any(text, logistics_terms) or _has_any(text, plant_terms)):
            return True, 'Labour disruption is not linked to MSIL plants, suppliers, logistics, or Indian auto demand.'
        if event.severity == 'LOW' and _has_any(text, local_terms) and not (_has_any(text, AUTO_CONTEXT_TERMS) or _has_any(text, logistics_terms) or _has_any(text, plant_terms)):
            return True, 'Low-severity labour event has no direct MSIL plant, supplier, or logistics linkage.'

    if event_type == 'government_policy_domestic':
        policy_terms = [
            'gst', 'tax', 'duty', 'tariff', 'subsidy', 'incentive', 'rebate',
            'ev subsidy', 'ev policy', 'electric vehicle', 'hybrid', 'emission', 'fuel', 'petrol',
            'diesel', 'loan', 'nbfc', 'repo', 'interest rate', 'salary',
            'income', 'middle class', 'scrappage', 'import', 'export',
            'e20', 'ethanol', 'ethanol blending', 'ethanol-blended', 'blended petrol',
        ]
        e20_terms = ['e20', 'ethanol', 'ethanol blending', 'ethanol-blended', 'blended petrol']
        confirmed_e20_impact_terms = [
            'sales fall', 'sales drop', 'sales decline', 'booking drop', 'bookings drop',
            'demand drop', 'demand decline', 'warranty claim', 'warranty claims',
            'engine failure', 'engine failures', 'recall', 'repair cost', 'repair costs',
            'confirmed mileage loss', 'confirmed damage', 'price increase', 'price hike',
            'dealer complaints', 'customer complaints',
        ]
        if _has_any(text, e20_terms) and detect_policy_sentiment(event) == 'neutral':
            if not _has_any(text, confirmed_e20_impact_terms):
                return True, (
                    'E20 / ethanol-blending item is currently a debated policy signal. '
                    'Keep it on watchlist until a source confirms MSIL demand, warranty, cost, '
                    'dealer, or regulatory impact.'
                )
        # Block domestic policies from geographies with no India auto market linkage.
        # MSIL operates exclusively in India; German/EU/US domestic policy doesn't affect India demand.
        non_india_policy_geos = [
            'germany', 'france', 'europe', 'eu', 'uk', 'united kingdom',
            'usa', 'united states', 'china', 'australia', 'spain',
            'italy', 'korea', 'south korea', 'brazil', 'canada', 'norway',
        ]
        india_policy_terms = ['india', 'indian', 'msil', 'maruti', 'rupee', 'inr', 'rbi']
        if geo and any(ng in geo.lower() for ng in non_india_policy_geos):
            if not _has_any(text, india_policy_terms):
                return True, f"Domestic policy in '{geo}' has no India automotive market or MSIL linkage."
        if event.severity == 'LOW' and not (_has_any(text, AUTO_CONTEXT_TERMS) or _has_any(text, policy_terms)):
            return True, 'Low-severity domestic policy event has no MSIL demand, tax, auto, fuel, or trade linkage.'

    if event_type == 'sanctions_export_control':
        if event.severity == 'LOW' and not (commodity or _has_any(text, MSIL_COMMODITY_TERMS) or _has_any(text, SUPPLY_CONTEXT_TERMS) or _has_any(text, AUTO_CONTEXT_TERMS)):
            return True, 'Low-severity sanctions/export-control event has no MSIL material, supplier, or trade linkage.'

    if event_type == 'financial_credit_shock':
        # MSIL sells entirely in India; Indian rupee financing; Indian NBFC/bank credit.
        # A credit shock in Switzerland, EU, or USA does NOT affect Indian auto loan availability.
        india_terms = ['india', 'indian', 'rbi', 'nbfc', 'sebi', 'npa', 'south asia',
                       'repo rate', 'credit crunch', 'auto loan', 'vehicle loan']
        geo_lower = geo.lower()
        non_india_geos = ['switzerland', 'uk', 'united kingdom', 'europe', 'usa', 'united states',
                          'australia', 'brazil', 'mexico', 'argentina', 'korea', 'canada',
                          'norway', 'singapore', 'new zealand', 'japan', 'china', 'russia',
                          'germany', 'france', 'italy', 'spain', 'global']
        if geo and any(ng in geo_lower for ng in non_india_geos):
            if not _has_any(text, india_terms):
                return True, f"Credit shock in '{geo}' has no known linkage to MSIL's India-centric financing or demand."

    if event_type == 'demand_shock':
        # MSIL's demand base is 100% India; overseas demand shocks don't affect India auto sales.
        india_demand_terms = ['india', 'indian', 'rural', 'urban', 'msil', 'maruti', 'festive',
                              'diwali', 'navratri', 'monsoon', 'gdp', 'consumer confidence',
                              'employment', 'income', 'salary', 'booking', 'dispatch']
        non_india_demand_geos = ['usa', 'united states', 'uk', 'united kingdom', 'europe',
                                 'eu', 'germany', 'france', 'canada', 'australia', 'mexico',
                                 'brazil', 'korea', 'singapore', 'norway', 'argentina']
        if geo and any(ng in geo.lower() for ng in non_india_demand_geos):
            if not _has_any(text, india_demand_terms):
                return True, f"Demand shock in '{geo}' has no connection to India's domestic vehicle market."

    if event_type == 'currency_macro_shock':
        # Only INR/JPY/USD movements materially affect MSIL (royalties, imports, crude pricing).
        # Mexican, Canadian, European or other minor currency swings have no MSIL impact.
        relevant_currency_geos = ['india', 'japan', 'global', 'usa', 'united states', 'middle east']
        relevant_currency_terms = ['inr', 'rupee', 'jpy', 'yen', 'dollar', 'usd', 'india', 'forex reserve',
                                   'suzuki', 'royalt', 'import cost', 'crude']
        if geo and not any(rg in geo.lower() for rg in relevant_currency_geos):
            if not _has_any(text, relevant_currency_terms):
                return True, f"Currency shock in '{geo}' has no material INR/JPY/USD linkage to MSIL operations."

    # Geography supply-chain guard: natural_disaster / armed_conflict / labor_disruption from
    # geographies with NO MSIL supply-chain linkage and no commodity specified should not fire.
    # This prevents far-away events (Florida hurricane, Brazilian strike, Pakistan cricket) from
    # seeding material risk through the graph even with the 0.10x geo dampening already applied.
    #
    # NOTE: 'power' and 'energy' are excluded from the text check here because they appear in
    # common non-supply phrases ("junta takes power", "energy drink") and would suppress the guard.
    # We check for specific electricity/industrial-power terms instead.
    if event_type in {'natural_disaster', 'armed_conflict', 'labor_disruption', 'company_specific_event'}:
        _GUARD_MATERIAL_TERMS = [
            'crude', 'oil', 'petrol', 'diesel', 'fuel', 'gas', 'lng', 'cng', 'lpg',
            'steel', 'aluminium', 'aluminum', 'copper', 'rubber', 'plastic', 'polymer',
            'paint', 'palladium', 'platinum', 'lithium', 'cobalt', 'nickel',
            'zinc', 'lead', 'semiconductor', 'chip', 'ecu', 'battery', 'glass',
            'argon', 'welding', 'electricity', 'electric power', 'power grid', 'power cut',
            'phosphat', 'sealant', 'pvc', 'coal', 'nuclear',
        ]
        # Comprehensive India location vocabulary — scanned against the full text (description + geo).
        # Any recognisable Indian state, city, port, or landmark bypasses the geo guard because
        # MSIL's plants, suppliers, and logistics are all India-based.
        _INDIA_LOCATION_TERMS = [
            # Country / identity
            'india', 'indian', 'bharat',
            # States and UTs (all 28 states + key UTs)
            'gujarat', 'haryana', 'maharashtra', 'rajasthan', 'karnataka',
            'tamil', 'andhra', 'telangana', 'odisha', 'orissa',
            'uttarakhand', 'uttaranchal', 'punjab', 'uttar pradesh',
            'west bengal', 'jharkhand', 'assam', 'kerala', 'goa',
            'himachal', 'chhattisgarh', 'madhya pradesh', 'bihar',
            'manipur', 'meghalaya', 'mizoram', 'nagaland', 'tripura',
            'sikkim', 'arunachal', 'jammu', 'kashmir', 'ladakh',
            'delhi', 'ncr', 'puducherry', 'pondicherry', 'chandigarh',
            # MSIL plant cities
            'manesar', 'gurugram', 'gurgaon', 'kharkhoda', 'sonepat',
            'hansalpur', 'rohtak', 'haridwar', 'pantnagar',
            # Major metros & industrial cities
            'mumbai', 'bombay', 'pune', 'bengaluru', 'bangalore',
            'hyderabad', 'secunderabad', 'chennai', 'madras',
            'kolkata', 'calcutta', 'ahmedabad', 'surat', 'rajkot',
            'vadodara', 'baroda', 'jaipur', 'lucknow', 'nagpur',
            'nashik', 'agra', 'varanasi', 'indore', 'bhopal',
            'patna', 'amritsar', 'ludhiana', 'coimbatore', 'madurai',
            'visakhapatnam', 'vizag', 'noida', 'ghaziabad', 'faridabad',
            'meerut', 'aurangabad', 'kolhapur', 'mangaluru', 'mangalore',
            'hubli', 'dharwad', 'mysuru', 'mysore', 'kochi', 'cochin',
            'trivandrum', 'thiruvananthapuram', 'kozhikode', 'calicut',
            'bhubaneswar', 'cuttack', 'raipur', 'ranchi', 'guwahati',
            'rewari', 'bawal', 'bhiwadi', 'dharuhera', 'panipat',
            'kundli', 'bahadurgarh', 'palwal', 'ballabhgarh',
            'talegaon', 'ranjangaon', 'chakan', 'pimpri', 'chinchwad',
            'sanand', 'anand', 'bharuch', 'mehsana', 'jamnagar',
            'bhavnagar', 'porbandar', 'gandhidham', 'morbi',
            # Indian ports (all major commercial)
            'kandla', 'mundra', 'pipavav', 'nhava', 'jnpt', 'nhava sheva',
            'ennore', 'kamarajar', 'haldia', 'paradip', 'mormugao',
            'new mangalore', 'krishnapatnam', 'gangavaram', 'gopalpur',
            'tuticorin', 'thoothukudi', 'cochin port', 'kochi port',
            'kolkata port', 'visakhapatnam port',
            # Key highway / logistics references
            'nh48', 'nh8', 'nh44', 'nh58', 'nh24', 'nh19', 'nh16',
            'dedicated freight corridor', 'western dfc', 'eastern dfc',
            'icd', 'inland container',
        ]
        if not commodity and not _has_any(text, _GUARD_MATERIAL_TERMS + AUTO_CONTEXT_TERMS):
            # Pass if the description or geo text contains any recognisable India location.
            # This is a second-layer safety net: even if auto_detect_geography missed the
            # location, the description text carries enough signal to avoid false zero-scoring.
            _NEGATED_INDIA_LINK_TERMS = [
                'no india supply linkage',
                'no indian supply linkage',
                'no india linkage',
                'no indian linkage',
                'not linked to india',
                'not connected to india',
                'outside india supply',
                'outside indian supply',
                'no msil linkage',
                'no maruti linkage',
            ]
            if _has_any(text, _INDIA_LOCATION_TERMS) and not _has_any(text, _NEGATED_INDIA_LINK_TERMS):
                pass  # Indian location confirmed in text — proceed to full scoring
            else:
                # Only check if sg is a substring of geo (not the other way round) to avoid
                # 'africa' falsely matching 'south africa' in the supply-geo set.
                MSIL_SUPPLY_GEOS = [
                    # India — country + plant sites
                    'india', 'haryana', 'gurugram', 'manesar', 'kharkhoda', 'hansalpur',
                    'gujarat', 'uttarakhand',
                    # India — states returned by auto_detect_geography
                    'maharashtra', 'tamil', 'rajasthan', 'andhra', 'odisha', 'kerala',
                    'karnataka', 'punjab', 'uttar pradesh', 'west bengal', 'jharkhand',
                    'madhya pradesh', 'chhattisgarh', 'assam', 'goa', 'delhi', 'bihar',
                    # Japan
                    'japan', 'nagoya', 'osaka', 'hamamatsu', 'kyushu', 'kumamoto',
                    # East Asia — specific countries only ("east asia" is NOT here)
                    'china', 'taiwan',
                    # Southeast Asia — specific countries only
                    'thailand', 'indonesia', 'malaysia',
                    # Russia / Ukraine
                    'russia', 'ukraine',
                    # Middle East
                    'middle east', 'iran', 'iraq', 'saudi', 'uae', 'gulf', 'hormuz', 'red sea',
                    # Africa — cobalt/platinum/palladium sources
                    'south africa',   # exact prefix match prevents bare 'africa' from matching
                    'zimbabwe', 'congo', 'drc',
                    # Europe
                    'germany',
                ]
                if geo and not any(sg in geo.lower() for sg in MSIL_SUPPLY_GEOS):
                    return True, (
                        f"'{geo}' is not in MSIL's known supply-chain geography and no commodity link is specified. "
                        "No material exposure expected."
                    )

    if event_type == 'competitor_market_event':
        if not _has_any(text, AUTO_CONTEXT_TERMS):
            return True, 'Competitor event is not linked to an automotive OEM or vehicle segment.'

    return False, ''

def _zero_percentiles() -> dict:
    return {'P10': 0.0, 'P25': 0.0, 'P50': 0.0, 'P75': 0.0, 'P90': 0.0, 'mean': 0.0}

def _build_no_material_result(event, reason: str) -> dict:
    """Return a complete low-impact result when the event has no MSIL linkage."""
    zero_plants = {
        plant: {
            'REI': 0.0,
            'RSI': 0.0,
            'adjusted_RSI': 0.0,
            'buffer_adjustment': 1.0,
            'annual_capacity': cap,
            'units_at_risk_monthly': 0,
            'pct_capacity_at_risk': 0.0,
        }
        for plant, cap in PLANT_CAPACITY.items()
        if cap > 0
    }
    result = {
        'metadata': {
            'event_description': event.event_description,
            'event_type': event.event_type,
            'severity': event.severity,
            'geography': event.affected_geography,
            'commodity': event.affected_commodity,
            'event_date': event.event_date,
            'analysis_date': datetime.now().strftime('%Y-%m-%d'),
            'model_version': 'Phase4-v1.1',
            'expected_duration_weeks': event.expected_duration_weeks,
            'no_material_reason': reason,
        },
        'overall_risk_rating': 'LOW',
        'primary_impact_channel': 'no_material_impact',
        'plant_impact': zero_plants,
        'top_materials_at_risk': [],
        'monte_carlo': {
            'n_trials': 0,
            'units_lost': _zero_percentiles(),
            'revenue_impact_inr_cr': _zero_percentiles(),
            'ebitda_impact_inr_cr': _zero_percentiles(),
            'total_financial_impact_inr_cr': _zero_percentiles(),
            'duration_months': _zero_percentiles(),
        },
        'demand_impact': {
            'applicable': False,
            'demand_impact_score': 0.0,
            'demand_direction': 'neutral',
            'model_impacts': {},
        },
        'key_numbers': {
            'units_at_risk_P50': 0,
            'units_at_risk_P90': 0,
            'revenue_impact_P50_inr_cr': 0.0,
            'revenue_impact_P90_inr_cr': 0.0,
            'ebitda_impact_P50_inr_cr': 0.0,
            'pct_annual_revenue_P50': 0.0,
            'demand_uplift_units': 0,
            'demand_uplift_revenue_inr_cr': 0.0,
            'demand_uplift_pct_annual_revenue': 0.0,
        },
        'warnings': [reason],
    }
    result['decision_support'] = _build_decision_support(result)
    return result

def _build_decision_support(result: dict) -> dict:
    """Create management decision aids from the quantified scoring result."""
    rating = result.get('overall_risk_rating', 'LOW')
    channel = result.get('primary_impact_channel', 'supply')
    meta = result.get('metadata', {})
    kn = result.get('key_numbers', {})
    mc = result.get('monte_carlo', {})
    demand = result.get('demand_impact', {})
    plants = result.get('plant_impact', {})
    materials = result.get('top_materials_at_risk', [])
    warnings = result.get('warnings', [])

    top_plant, top_plant_data = None, {}
    if plants:
        top_plant, top_plant_data = max(
            plants.items(),
            key=lambda item: item[1].get('adjusted_RSI', 0),
        )

    top_material, top_material_data = None, {}
    if materials:
        top_material, top_material_data = materials[0]

    forecast_source = result.get('forecast_params_used', {}).get('source', 'historical_fallback')
    forecast_label = (
        '12-week commodity forecast' if forecast_source == 'prophet_forecast'
        else 'historical shock fallback'
    )

    confidence_score = 68
    if forecast_source == 'prophet_forecast':
        confidence_score += 8
    if top_material:
        confidence_score += 5
    if top_plant_data.get('adjusted_RSI', 0) > 0:
        confidence_score += 5
    if demand.get('applicable'):
        confidence_score -= 4
    if warnings:
        confidence_score -= min(12, 4 * len(warnings))
    confidence_score = max(35, min(88, confidence_score))
    confidence_band = 'HIGH' if confidence_score >= 78 else ('MEDIUM' if confidence_score >= 58 else 'LOW')

    p10 = mc.get('revenue_impact_inr_cr', {}).get('P10', 0)
    p50 = kn.get('revenue_impact_P50_inr_cr', mc.get('revenue_impact_inr_cr', {}).get('P50', 0))
    p90 = kn.get('revenue_impact_P90_inr_cr', mc.get('revenue_impact_inr_cr', {}).get('P90', 0))
    upside = demand.get('demand_uplift_revenue_inr_cr', 0.0)
    downside_multiple = round(p90 / p50, 2) if p50 else 0

    if channel == 'demand_opportunity':
        decision_rule = (
            f"Commercial upside is modelled at ₹{upside} Cr, against supply-side base case risk "
            f"of ₹{p50} Cr. Prioritise demand capture unless supply risk crosses ₹{p90} Cr."
        )
    elif rating in ('CRITICAL', 'HIGH'):
        decision_rule = (
            f"Act immediately if the event persists beyond {meta.get('expected_duration_weeks', 0)} weeks "
            f"or if adverse scenario exposure remains above ₹{p90} Cr after supplier confirmation."
        )
    elif rating == 'MEDIUM':
        decision_rule = (
            f"Prepare mitigation now; escalate if spot prices, supplier lead times, or plant exposure "
            f"move 25% above the current base case estimate of ₹{p50} Cr."
        )
    else:
        decision_rule = (
            f"No immediate intervention required; rescore if the event severity increases or if "
            f"base case exposure rises above ₹{max(250, round(p50 * 1.5, 1))} Cr."
        )

    plant_phrase = (
        f"{top_plant}: {top_plant_data.get('pct_capacity_at_risk', 0)}% capacity at risk"
        if top_plant else "No material plant exposure detected"
    )
    material_phrase = (
        f"{top_material.replace('_', ' ').title()}: risk score {top_material_data.get('risk_score', 0)}"
        if top_material else "No material concentration detected"
    )

    impact_drivers = [
        {'driver': 'Primary channel', 'signal': channel.replace('_', ' ').title(), 'why_it_matters': _risk_action_mode(rating, channel)},
        {'driver': 'Most exposed plant', 'signal': plant_phrase, 'why_it_matters': 'Shows where production continuity should be checked first.'},
        {'driver': 'Highest-risk material', 'signal': material_phrase, 'why_it_matters': 'Identifies the commodity/supplier stream driving modelled exposure.'},
        {'driver': 'Price basis', 'signal': forecast_label, 'why_it_matters': 'Explains whether the model used fresh forecast data or historical shock assumptions.'},
    ]

    if demand.get('applicable'):
        demand_signal = (
            f"Opportunity: ₹{upside} Cr / {demand.get('demand_uplift_units', 0):,} units"
            if demand.get('demand_direction') == 'positive'
            else f"Demand loss: ₹{demand.get('revenue_at_risk_inr_cr', 0)} Cr / {demand.get('total_units_at_risk', 0):,} units"
        )
        impact_drivers.append({
            'driver': 'Demand-side signal',
            'signal': demand_signal,
            'why_it_matters': 'Separates market demand movement from physical supply disruption.',
        })

    action_plan = []
    material_focus = _material_focus(materials)
    supplier_focus, material_checklist, evidence_pack = _supplier_focus(materials)
    plant_focus = _plant_focus(plants)
    event_geo = _event_geo_context(meta)
    event_type_label = str(meta.get('event_type') or channel).replace('_', ' ')
    duration_weeks = int(meta.get('expected_duration_weeks', 0) or 0)
    duration_label = f"{duration_weeks} weeks" if duration_weeks else "selected duration"
    p50_label = _fmt_cr(p50)
    p90_label = _fmt_cr(p90)
    units_label = _fmt_units(kn.get('units_at_risk_P50', 0))
    primary_target = f"Materials: {material_focus}; Suppliers/data gap: {supplier_focus}; Plants: {plant_focus}; Base exposure: {p50_label} / {units_label}"

    if channel == 'no_material_impact':
        reason = meta.get('no_material_reason') or 'No credible MSIL supply, plant, commodity, logistics, policy, or demand linkage found.'
        action_plan.append(_action_row(
            'Risk/Strategy',
            'Weekly',
            'What fact would make this event material to MSIL?',
            f"Keep the event on watchlist only. Document why mitigation is blocked: {reason}",
            'New source showing India auto, MSIL plant, named supplier, critical input, logistics route, or demand-affordability linkage.',
            'Escalate only if a new article/source creates one of those links or the score crosses materiality threshold.',
            'No active plant/material exposure in current public-data graph.',
            'Avoids false-positive mitigation spend while preserving an audit trail for why the event was not escalated.',
        ))
    elif channel == 'demand_opportunity':
        model_focus = _demand_model_focus(demand)
        action_plan.extend([
            _action_row(
                'Sales & Network',
                '0-48 hours',
                'Which models/dealers can convert the demand tailwind before competitors react?',
                f"Build a dealer allocation and enquiry-conversion list for {model_focus}; prioritise locations where the policy/price benefit is most visible.",
                'Dealer enquiry spike, booking cancellation trend, discount movement, finance approval rate, city/segment split.',
                'Policy benefit confirmed, enquiry conversion improves, or competitor supply tightens in the same segment.',
                f"Modelled upside: {_fmt_cr(upside)} / {_fmt_units(demand.get('demand_uplift_units', 0))}.",
                'Demand upside is controllable only if MSIL converts it into bookings and dispatches before the market normalises.',
            ),
            _action_row(
                'Production Planning',
                'This week',
                'Can production and dispatch support the demand capture plan?',
                f"Check plant and dispatch capacity for {model_focus}; reserve build slots only where supplier cover and dealer demand both exist.",
                'Plant build plan, model-wise dispatch backlog, dealer stock, transport capacity, constraint part cover.',
                f"Demand upside remains above {_fmt_cr(round(upside * 0.5, 1))} or dealer stock falls below target days.",
                f"Supply-side watch: {plant_focus}.",
                'Prevents the opportunity from turning into stockout, premium freight, or wrong-model inventory.',
            ),
        ])
    else:
        action_plan.extend([
            _action_row(
                'Procurement',
                '0-48 hours',
                f"Can MSIL cover {duration_label} of {material_focus} without a line stoppage?",
                f"Call the named/likely supplier path ({supplier_focus}) and collect {material_checklist}. Start alternate-source quotation only for inputs below 14 days cover.",
                evidence_pack,
                'Any critical input has <14 days cover, supplier allocation <90% of call-off, or ETA slips by >7 days.',
                primary_target,
                'Procurement can reduce the stoppage window by converting a market shock into confirmed cover, allocation, or a qualified alternate source.',
            ),
            _action_row(
                'Logistics',
                '0-48 hours',
                f"Are shipments linked to {event_geo} exposed by route, port, carrier, or freight escalation?",
                f"Match affected material POs to bill-of-lading/forwarder routes. For {event_geo}, compare current ETA and freight against alternate port/origin/reroute options.",
                'PO-to-shipment list, bill of lading, port pair, carrier/forwarder ETA, alternate-route quote, freight delta.',
                'ETA delay >5 days, freight quote >15% above baseline, port closure/advisory, or forwarder refuses booking.',
                f"Route scope: {event_geo}; event type: {event_type_label}; affected inputs: {material_focus}.",
                'Logistics action protects value only when it is tied to shipment-level evidence, not a generic route check.',
            ),
            _action_row(
                'Production Planning',
                'This week',
                'Which plant/model sequence should be protected first if supply cover tightens?',
                f"Use the exposure ranking to create a sequencing buffer for {plant_focus}; protect models that can keep takt time with available material cover.",
                'Plant-wise material cover, model mix, daily production plan, constraint-part list, dispatch priority, dealer stock.',
                'Any plant loses >10% of monthly output at risk, or one constraint input blocks more than one model family.',
                f"Plant exposure: {plant_focus}.",
                'A plant sequence plan turns supplier uncertainty into a controlled production decision instead of an unplanned stoppage.',
            ),
        ])
    _p50_rescore_threshold = max(round(p50 * 1.5, 1), round(p50 + 300, 1))
    if channel != 'no_material_impact':
        action_plan.extend([
            _action_row(
                'Finance',
                'Weekly',
                'Is the mitigation spend justified by protected revenue/EBITDA?',
                f"Open a scenario watch for base {p50_label} and adverse {p90_label}; approve premium freight, spot buys, or inventory build only where expected protected value is at least 2x mitigation cost.",
                'Mitigation quote, premium freight/spot-buy cost, revenue protected, EBITDA impact, approval owner, variance against budget.',
                f"Adverse-to-base multiple rises above {downside_multiple}x or base case exceeds {_fmt_cr(_p50_rescore_threshold)} on next rescore.",
                f"Current downside range: base {p50_label}; adverse {p90_label}.",
                'Finance makes the response actionably commercial by separating controllable mitigation cost from uncontrollable market movement.',
            ),
            _action_row(
                'Risk/Strategy',
                'Weekly',
                'What new fact should change the risk rating or action level?',
                f"Refresh the scenario when commodity, freight, supplier, or news signals move. Keep a one-page change log: event fact, source, score change, owner decision.",
                'Latest news/source, commodity/freight change, supplier confirmation, plant cover update, event duration change.',
                'Severity, geography, duration, commodity price, freight quote, or supplier allocation changes materially.',
                f"Current mode: {_risk_action_mode(rating, channel)}; confidence {confidence_band} ({confidence_score}/100).",
                'A defined refresh trigger prevents stale assumptions and keeps repeated assessments explainable and auditable.',
            ),
        ])

    action_impact = _build_action_impact(action_plan, result)
    return {
        'recommended_mode': _risk_action_mode(rating, channel),
        'decision_rule': decision_rule,
        'confidence_score': confidence_score,
        'confidence_band': confidence_band,
        'impact_drivers': impact_drivers,
        'action_plan': action_plan,
        'action_impact': action_impact,
        'cxo_brief': _build_cxo_brief(result, action_plan, action_impact),
        'impact_coverage': _build_impact_coverage(result),
        'sensitivity': {
            'p10_revenue_inr_cr': p10,
            'p50_revenue_inr_cr': p50,
            'p90_revenue_inr_cr': p90,
            'p90_vs_p50_multiple': downside_multiple,
            'net_opportunity_inr_cr': round(upside - p50, 1) if channel == 'demand_opportunity' else None,
        },
        'assumptions': [
            f"Duration assumed at {meta.get('expected_duration_weeks', 0)} weeks.",
            f"Commodity shock basis: {forecast_label}.",
            f"Seasonal adjustment applied: {meta.get('seasonal_multiplier', 1.0)}× (1.0 = neutral month; >1 = peak season; <1 = planned shutdown window).",
            "Plant capacity, cost share, and inventory buffers use public-data proxies.",
            "Tier-2/Tier-3 supplier exposure is approximated through the knowledge graph, not confirmed supplier master data.",
        ],
        'data_upgrades': [
            {'data': 'Internal supplier master and plant BOM', 'effect': 'Improves plant/supplier attribution and reduces false positives.'},
            {'data': 'Live inventory cover by material', 'effect': 'Improves timing accuracy and distinguishes manageable shocks from stoppage risk.'},
            {'data': 'SIAM/model-level production and retail mix', 'effect': 'Improves demand-side and model-level impact estimates.'},
            {'data': 'Paid commodity/freight feeds', 'effect': 'Improves real-time price and logistics sensitivity.'},
        ],
    }


def _build_action_impact(action_plan: list[dict], result: dict) -> dict:
    """
    Estimate controllable impact of recommended actions.

    This is intentionally not another Monte Carlo run. It answers:
    "If MSIL takes this action, how much of the modelled downside/upside is
    plausibly inside management control?"
    """
    channel = result.get('primary_impact_channel', 'supply')
    kn = result.get('key_numbers', {})
    demand = result.get('demand_impact', {}) or {}
    p50 = float(kn.get('revenue_impact_P50_inr_cr', 0) or 0)
    p90 = float(kn.get('revenue_impact_P90_inr_cr', 0) or 0)
    units = float(kn.get('units_at_risk_P50', 0) or 0)
    upside = float(demand.get('demand_uplift_revenue_inr_cr', 0) or 0)
    upside_units = float(demand.get('demand_uplift_units', 0) or 0)

    if channel == 'no_material_impact' or (p50 <= 0 and p90 <= 0 and upside <= 0):
        return {
            'mode': 'monitor_only',
            'baseline': 'No material financial exposure quantified',
            'controllable_total_inr_cr': 0.0,
            'residual_inr_cr': 0.0,
            'rows': [],
            'note': 'No supplier, plant, or demand mitigation is recommended unless new facts create an MSIL linkage.',
        }

    supply_rates = {
        'Procurement': (0.28, 'Inventory cover, alternate sourcing, and supplier escalation reduce stoppage/input-cost exposure.'),
        'Logistics': (0.14, 'Shipment-level route validation and rerouting reduce delay-driven plant exposure.'),
        'Production Planning': (0.10, 'Plant sequencing protects the highest-value build plan when one input becomes constrained.'),
        'Finance': (0.05, 'Budget and approval discipline reduces avoidable escalation and late decision loss.'),
        'Risk/Strategy': (0.08, 'Refresh cadence shortens detection delay and prevents stale assumptions.'),
    }
    opportunity_rates = {
        'Sales & Network': (0.35, 'Dealer allocation and enquiry conversion capture demand that may otherwise leak to competitors.'),
        'Production Planning': (0.25, 'Capacity check converts policy tailwind into dispatchable vehicles.'),
        'Finance': (0.05, 'Commercial guardrails protect margin while volume is pushed.'),
        'Risk/Strategy': (0.05, 'Refresh cadence keeps the demand plan aligned with latest policy/customer signal.'),
    }

    rows = []
    if channel == 'demand_opportunity':
        remaining = upside
        remaining_units = upside_units
        for action in action_plan:
            owner = action.get('owner', '')
            rate, rationale = opportunity_rates.get(owner, (0.03, 'Governance action improves execution discipline.'))
            lever = action.get('specific action') or action.get('action', '')
            captured = round(remaining * rate, 1)
            captured_units = round(remaining_units * rate, 0)
            remaining = max(0.0, remaining - captured)
            remaining_units = max(0.0, remaining_units - captured_units)
            rows.append({
                'owner': owner,
                'timing': action.get('timing', ''),
                'controllable lever': lever,
                'evidence needed': action.get('evidence needed', ''),
                'target / exposure': action.get('target / exposure', ''),
                'estimated effect': f"Capture ~{int(rate * 100)}% of remaining upside",
                'impact if taken': f"~₹{captured:,.1f} Cr upside / {captured_units:,.0f} vehicles converted",
                'residual after action': f"₹{remaining:,.1f} Cr upside still unconverted",
                'rationale': action.get('impact logic') or rationale,
            })
        total = round(upside - remaining, 1)
        return {
            'mode': 'opportunity_capture',
            'baseline': f"₹{upside:,.1f} Cr modelled upside",
            'baseline_upside_inr_cr': round(upside, 1),
            'baseline_units': round(upside_units, 0),
            'controllable_total_inr_cr': total,
            'residual_inr_cr': round(remaining, 1),
            'rows': rows,
            'note': 'These are controllable capture estimates; they do not include macro demand movement outside MSIL control.',
        }

    remaining = p50
    remaining_p90 = p90
    remaining_units = units
    for action in action_plan:
        owner = action.get('owner', '')
        rate, rationale = supply_rates.get(owner, (0.03, 'Governance action reduces avoidable execution loss.'))
        lever = action.get('specific action') or action.get('action', '')
        protected = round(remaining * rate, 1)
        protected_p90 = round(remaining_p90 * rate, 1)
        protected_units = round(remaining_units * rate, 0)
        remaining = max(0.0, remaining - protected)
        remaining_p90 = max(0.0, remaining_p90 - protected_p90)
        remaining_units = max(0.0, remaining_units - protected_units)
        rows.append({
            'owner': owner,
            'timing': action.get('timing', ''),
            'controllable lever': lever,
            'evidence needed': action.get('evidence needed', ''),
            'target / exposure': action.get('target / exposure', ''),
            'estimated effect': f"Protect ~{int(rate * 100)}% of remaining base-case exposure",
            'impact if taken': f"~₹{protected:,.1f} Cr / {protected_units:,.0f} vehicles protected",
            'residual after action': f"Base ₹{remaining:,.1f} Cr; adverse ₹{remaining_p90:,.1f} Cr",
            'rationale': action.get('impact logic') or rationale,
        })
    total = round(p50 - remaining, 1)
    return {
        'mode': 'risk_reduction',
        'baseline': f"Base ₹{p50:,.1f} Cr; adverse ₹{p90:,.1f} Cr",
        'baseline_p50_inr_cr': round(p50, 1),
        'baseline_p90_inr_cr': round(p90, 1),
        'baseline_units_p50': round(units, 0),
        'controllable_total_inr_cr': total,
        'residual_inr_cr': round(remaining, 1),
        'rows': rows,
        'note': 'These are management-control estimates; they exclude favourable market moves or event de-escalation outside MSIL control.',
    }

def get_commodity_shock_params(event_type: str, affected_commodity: str) -> dict:
    """
    Returns historical commodity shock parameters for Monte Carlo.
    Derived from observed shocks in processed data (World Bank + MCX).
    """
    COMMODITY_SHOCK_PARAMS = {
        'crude_oil':         {'mean_shock_pct': 25, 'volatility_pct': 15},
        'petroleum_plastics':{'mean_shock_pct': 18, 'volatility_pct': 10},
        'steel':             {'mean_shock_pct': 20, 'volatility_pct': 12},
        'aluminium':         {'mean_shock_pct': 15, 'volatility_pct': 10},
        'rubber':            {'mean_shock_pct': 12, 'volatility_pct': 8},
        'copper':            {'mean_shock_pct': 12, 'volatility_pct': 8},
        'palladium':         {'mean_shock_pct': 35, 'volatility_pct': 20},
        'platinum':          {'mean_shock_pct': 20, 'volatility_pct': 15},
        'nickel':            {'mean_shock_pct': 25, 'volatility_pct': 18},
        'zinc':              {'mean_shock_pct': 15, 'volatility_pct': 10},
        'lead':              {'mean_shock_pct': 10, 'volatility_pct': 7},
        'semiconductor':     {'mean_shock_pct': 0,  'volatility_pct': 0},  # availability, not price
        'lithium':           {'mean_shock_pct': 30, 'volatility_pct': 25},
        'default':           {'mean_shock_pct': 10, 'volatility_pct': 8},
    }
    result = {}
    if affected_commodity:
        result[affected_commodity] = COMMODITY_SHOCK_PARAMS.get(
            affected_commodity, COMMODITY_SHOCK_PARAMS['default']
        )
    return result

def score_event(event_dict: dict) -> dict:
    """Main scoring function. Returns full impact assessment dict."""

    G = load_graph(GRAPH_PATH)
    event = parse_event(event_dict, GRAPH_PATH)
    no_material, no_material_reason = _is_no_material_event(event)
    if no_material:
        return _build_no_material_result(event, no_material_reason)

    node_risk = propagate_risk(G, event)
    rei_rsi = compute_rei_rsi(G, node_risk, event)

    # ── Apply node_risk_override directly to plant_impact display ──────────
    # The override sets the BFS seed but compute_rei_rsi's buffer-adjustment
    # can suppress it below the actual event severity. For directly-seeded
    # plant events (plant fire, proximity conflict), the override IS the signal.
    # We inline the city-key lookup to avoid importing private module symbols.
    _PLANT_CAPS = dict(PLANT_CAPACITY)
    def _city_key(node_attrs):
        city = str(node_attrs.get('city', node_attrs.get('location_city', ''))).strip()
        for cap_key in _PLANT_CAPS:
            if cap_key.lower() in city.lower():
                return cap_key
        if city.lower() == 'rohtak':
            return 'Rohtak'
        return city
    for _node_id, _ov in getattr(event, 'node_risk_override', {}).items():
        if _node_id not in G.nodes():
            continue
        _ck = _city_key(G.nodes[_node_id])
        if _ck in rei_rsi['plant_impact']:
            _cur = rei_rsi['plant_impact'][_ck]['adjusted_RSI']
            if _ov > _cur:
                _cap = _PLANT_CAPS.get(_ck, 200000)
                rei_rsi['plant_impact'][_ck]['adjusted_RSI']         = round(_ov, 4)
                rei_rsi['plant_impact'][_ck]['RSI']                  = round(_ov, 4)
                rei_rsi['plant_impact'][_ck]['REI']                  = round(_ov, 4)
                rei_rsi['plant_impact'][_ck]['units_at_risk_monthly'] = round(_ov * _cap / 12)
                rei_rsi['plant_impact'][_ck]['pct_capacity_at_risk']  = round(_ov * 100, 1)

    # ── Section G: Apply seasonal multiplier to plant-level exposure ──────────
    # Festive season (Oct-Nov) → disruption more costly; shutdown months (May-Jun) → less
    seasonal_mult = _seasonal_risk_multiplier(event.event_date)
    if seasonal_mult != 1.0:
        for _plant_name, _pi in rei_rsi['plant_impact'].items():
            _pi['adjusted_RSI'] = round(
                min(_pi.get('adjusted_RSI', 0) * seasonal_mult, 1.0), 4
            )
            _pi['units_at_risk_monthly'] = round(
                _pi.get('units_at_risk_monthly', 0) * seasonal_mult
            )
            _pi['pct_capacity_at_risk'] = round(
                min(_pi.get('pct_capacity_at_risk', 0) * seasonal_mult, 100.0), 1
            )

    commodity_params = get_commodity_shock_params(
        event.event_type, event.affected_commodity
    )
    mc_results = run_monte_carlo(rei_rsi, event, commodity_params)

    # Compute overall risk rating — also consider override seeds directly
    max_plant_rsi = max(
        (v.get('adjusted_RSI', 0) for v in rei_rsi['plant_impact'].values()), default=0
    )
    # If a direct override exceeds the material-propagated RSI, it drives the rating
    max_override = max(getattr(event, 'node_risk_override', {}).values(), default=0)
    max_plant_rsi = max(max_plant_rsi, max_override)

    if max_plant_rsi >= 0.75:
        overall_rating = 'CRITICAL'
    elif max_plant_rsi >= 0.50:
        overall_rating = 'HIGH'
    elif max_plant_rsi >= 0.25:
        overall_rating = 'MEDIUM'
    else:
        overall_rating = 'LOW'

    # Supply-side materiality upgrade (two triggers, either is sufficient):
    # 1) Financial: P50 revenue impact ≥ 3% of annual revenue → MEDIUM (≥ 7% → HIGH)
    # 2) Material criticality: top material risk_score ≥ 0.40 with high severity →
    #    means a critical material (palladium, cobalt, semiconductor) is significantly
    #    disrupted, warranting at least MEDIUM even if no single plant is shut.
    _sup_rev_p50 = mc_results.get('revenue_impact_inr_cr', {}).get('P50', 0)
    _sup_rev_pct = _sup_rev_p50 / MSIL_ANNUAL_REVENUE_INR_CR * 100   # % of annual revenue
    _top_mat_score = max(
        (v.get('risk_score', 0) if isinstance(v, dict) else 0
         for _, v in rei_rsi.get('material_impact', {}).items()),
        default=0
    )
    if overall_rating == 'LOW' and (_sup_rev_pct >= 3.0 or _top_mat_score >= 0.40):
        overall_rating = 'MEDIUM'   # Material-critical or financially material event
    if overall_rating in ('LOW', 'MEDIUM') and _sup_rev_pct >= 7.0:
        overall_rating = 'HIGH'     # ≥ 7% annual revenue → HIGH (systemic supply crisis)

    # Demand-side impact (parallel to supply-side REI/RSI)
    model_volumes = {
        model: data.get('avg_monthly_units', 10000)
        for model, data in rei_rsi.get('model_impact', {}).items()
    }
    demand_result = compute_demand_impact(event, model_volumes)

    # Build key numbers — if demand channel dominates, use it as primary
    units_p50 = mc_results['units_lost']['P50']
    units_p90 = mc_results['units_lost']['P90']
    rev_p50   = mc_results['revenue_impact_inr_cr']['P50']
    rev_p90   = mc_results['revenue_impact_inr_cr']['P90']
    ebitda_p50 = mc_results['ebitda_impact_inr_cr']['P50']

    primary_channel = 'supply'
    demand_is_positive = demand_result.get('demand_direction') == 'positive'
    if demand_result.get('applicable') and demand_is_positive:
        primary_channel = 'demand_opportunity'
    if (demand_result.get('applicable')
            and not demand_is_positive
            and demand_result.get('demand_impact_score', 0) > max_plant_rsi):
        primary_channel = 'demand'
        units_p50 = max(units_p50, demand_result['total_units_at_risk'])
        rev_p50   = max(rev_p50, demand_result['revenue_at_risk_inr_cr'])
        # Recalculate P90 as 1.6× P50 for demand events (no full MC for demand side)
        units_p90 = max(units_p90, round(units_p50 * 1.6))
        rev_p90   = max(rev_p90, round(rev_p50 * 1.6, 1))
        # Upgrade rating for demand-led events based on commercial materiality.
        demand_pct_revenue = rev_p50 / MSIL_ANNUAL_REVENUE_INR_CR * 100
        if demand_pct_revenue >= 10 or demand_result['demand_impact_score'] >= 0.80:
            overall_rating = 'CRITICAL'
        elif demand_pct_revenue >= 5 or demand_result['demand_impact_score'] >= 0.65:
            overall_rating = 'HIGH'
        elif demand_pct_revenue >= 2 or demand_result['demand_impact_score'] >= 0.45:
            overall_rating = 'MEDIUM'

    result = {
        'metadata': {
            'event_description': event.event_description,
            'event_type': event.event_type,
            'severity': event.severity,
            'geography': event.affected_geography,
            'commodity': event.affected_commodity,
            'event_date': event.event_date,
            'analysis_date': datetime.now().strftime('%Y-%m-%d'),
            'model_version': 'Phase4-v1.1',
            'seasonal_multiplier': seasonal_mult,
            'expected_duration_weeks': event.expected_duration_weeks,
        },
        'overall_risk_rating': overall_rating,
        'primary_impact_channel': primary_channel,
        'plant_impact': rei_rsi['plant_impact'],
        'top_materials_at_risk': sorted(
            [
                item for item in rei_rsi['material_impact'].items()
                if item[1].get('risk_score', 0) > 0.01
            ],
            key=lambda x: x[1]['risk_score'], reverse=True
        )[:5],
        'monte_carlo': mc_results,
        'demand_impact': demand_result,
        'key_numbers': {
            'units_at_risk_P50': units_p50,
            'units_at_risk_P90': units_p90,
            'revenue_impact_P50_inr_cr': rev_p50,
            'revenue_impact_P90_inr_cr': rev_p90,
            'ebitda_impact_P50_inr_cr': ebitda_p50,
            'pct_annual_revenue_P50': round(rev_p50 / MSIL_ANNUAL_REVENUE_INR_CR * 100, 2),
            'demand_uplift_units': demand_result.get('demand_uplift_units', 0),
            'demand_uplift_revenue_inr_cr': demand_result.get('demand_uplift_revenue_inr_cr', 0.0),
            'demand_uplift_pct_annual_revenue': round(
                demand_result.get('demand_uplift_revenue_inr_cr', 0.0) / MSIL_ANNUAL_REVENUE_INR_CR * 100,
                2,
            ),
        },
        'warnings': event.warnings,
    }
    _event_desc_lower = str(event.event_description).lower()
    _positive_price_move = (
        event.event_type == 'commodity_price_shock'
        and demand_is_positive
        and _is_price_crash(event)
    )
    pure_positive_demand = (
        primary_channel == 'demand_opportunity'
        and (
            _positive_price_move
            or (
                event.event_type in {'government_policy_domestic', 'regulatory_tax_change', 'demand_shock', 'financial_credit_shock'}
                and not event.affected_commodity
                and not _has_any(_event_desc_lower, MSIL_COMMODITY_TERMS + SUPPLY_CONTEXT_TERMS)
            )
        )
    )
    if pure_positive_demand:
        result['top_materials_at_risk'] = []
        result['monte_carlo']['units_lost'] = _zero_percentiles()
        result['monte_carlo']['revenue_impact_inr_cr'] = _zero_percentiles()
        result['monte_carlo']['ebitda_impact_inr_cr'] = _zero_percentiles()
        result['monte_carlo']['total_financial_impact_inr_cr'] = _zero_percentiles()
        result['key_numbers']['units_at_risk_P50'] = 0
        result['key_numbers']['units_at_risk_P90'] = 0
        result['key_numbers']['revenue_impact_P50_inr_cr'] = 0.0
        result['key_numbers']['revenue_impact_P90_inr_cr'] = 0.0
        result['key_numbers']['ebitda_impact_P50_inr_cr'] = 0.0
        result['key_numbers']['pct_annual_revenue_P50'] = 0.0
        for impact in result['plant_impact'].values():
            impact['REI'] = 0.0
            impact['RSI'] = 0.0
            impact['adjusted_RSI'] = 0.0
            impact['units_at_risk_monthly'] = 0
            impact['pct_capacity_at_risk'] = 0.0
    result['decision_support'] = _build_decision_support(result)
    return result

def get_forecasted_commodity_params(commodity: str, forecast_horizon_weeks: int = 12) -> dict:
    """
    Load Prophet/LSTM forecast for a commodity and return shock params
    for Monte Carlo based on forecasted price trajectory.

    Returns: {'mean_shock_pct': float, 'volatility_pct': float, 'source': str}
    """
    import glob

    forecast_dir = f"{ROOT}/05_Knowledge_Graph/processed/forecasts"

    COMMODITY_NAME_MAP = {
        'crude_oil':  'Crude oil',
        'steel':      'Iron ore',   # best proxy available in focus file
        'aluminium':  'Aluminum',
        'rubber':     'Rubber',
        'copper':     'Copper',
        'zinc':       'Zinc',
        'nickel':     'Nickel',
        'lead':       'Lead',
        'palladium':  'Palladium',
        'platinum':   'Platinum',
    }

    prophet_files = sorted(glob.glob(f"{forecast_dir}/commodity_forecasts_prophet_*.csv"))
    if prophet_files:
        df = pd.read_csv(prophet_files[-1])
        search_name = COMMODITY_NAME_MAP.get(commodity, commodity)
        mask = df['commodity'].str.contains(search_name, case=False, na=False)

        if mask.sum() > 0:
            comm_df = df[mask].sort_values('forecast_date')
            horizon_months = min(int(forecast_horizon_weeks / 4.33), len(comm_df) - 1)
            row = comm_df.iloc[horizon_months]

            p50 = float(row.get('price_p50', 0))
            p10 = float(row.get('price_p10', p50 * 0.9))
            p90 = float(row.get('price_p90', p50 * 1.1))

            if p10 > 0:
                mean_shock = (p50 - p10) / p10 * 100
                volatility = (p90 - p10) / (2 * p10) * 100
                return {
                    'mean_shock_pct': round(mean_shock, 1),
                    'volatility_pct': round(max(volatility, 3.0), 1),
                    'source': 'prophet_forecast',
                }

    # Fall back to historical params
    historical = get_commodity_shock_params('commodity_price_shock', commodity)
    params = historical.get(commodity, {'mean_shock_pct': 10, 'volatility_pct': 8})
    params['source'] = 'historical_fallback'
    return params


def score_event_with_forecast(event_dict: dict, forecast_horizon_weeks: int = 12) -> dict:
    """
    Score an event using forecasted commodity prices instead of historical averages.
    Adds forward-looking context to the impact assessment.
    """
    result = score_event(event_dict)

    commodity = event_dict.get('affected_commodity', '')
    if commodity:
        forecast_params = get_forecasted_commodity_params(commodity, forecast_horizon_weeks)
        result['forecast_params_used'] = forecast_params
        result['forecast_horizon_weeks'] = forecast_horizon_weeks
        result['note'] = (
            f"Impact quantified using {forecast_horizon_weeks}-week price forecast "
            f"({forecast_params.get('source', 'historical')})"
        )
        result['decision_support'] = _build_decision_support(result)

    return result


def format_report(result: dict) -> str:
    """Converts scoring result to readable markdown summary."""
    r = result
    m = r['metadata']
    kn = r['key_numbers']
    mc = r['monte_carlo']

    lines = [
        f"# MSIL Supply Chain Impact Assessment",
        f"**Event:** {m['event_description']}",
        f"**Date:** {m['event_date']} | **Analysis:** {m['analysis_date']}",
        f"**Type:** {m['event_type']} | **Severity:** {m['severity']} | **Geography:** {m['geography']}",
        f"",
        f"## Overall Risk Rating: {r['overall_risk_rating']}",
        f"",
        f"## Financial Impact (P10 / P50 / P90)",
        f"| Metric | Optimistic (P10) | Base Case (P50) | Adverse (P90) |",
        f"|--------|-----------------|-----------------|---------------|",
        f"| Units at risk | {mc['units_lost']['P10']:,.0f} | {mc['units_lost']['P50']:,.0f} | {mc['units_lost']['P90']:,.0f} |",
        f"| Revenue impact (Rs. Cr) | {mc['revenue_impact_inr_cr']['P10']} | {mc['revenue_impact_inr_cr']['P50']} | {mc['revenue_impact_inr_cr']['P90']} |",
        f"| EBITDA impact (Rs. Cr) | {mc['ebitda_impact_inr_cr']['P10']} | {mc['ebitda_impact_inr_cr']['P50']} | {mc['ebitda_impact_inr_cr']['P90']} |",
        f"| Duration (months) | {mc['duration_months']['P10']:.1f} | {mc['duration_months']['P50']:.1f} | {mc['duration_months']['P90']:.1f} |",
        f"",
        f"*P50 revenue impact = {kn['pct_annual_revenue_P50']}% of MSIL annual revenue*",
        f"",
        f"## Plant-Level Impact",
    ]
    for plant, impact in r['plant_impact'].items():
        lines.append(f"- **{plant}**: RSI={impact['adjusted_RSI']:.3f} | {impact['pct_capacity_at_risk']}% capacity at risk | ~{impact['units_at_risk_monthly']:,} units/month")

    lines.append(f"\n## Top Materials at Risk")
    for mat, impact in r['top_materials_at_risk']:
        lines.append(f"- **{mat}**: risk score={impact['risk_score']:.3f} | cost share={impact['cost_share_pct']}%")

    if r['warnings']:
        lines.append(f"\n## Warnings")
        for w in r['warnings']:
            lines.append(f"- {w}")

    return '\n'.join(lines)

if __name__ == "__main__":
    test_event = {
        "event_description": "Iran-Israel armed conflict escalates; Strait of Hormuz shipping at risk",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }

    print("Running scoring engine...")
    result = score_event(test_event)

    # Save JSON
    out_path = f"{ROOT}/05_Knowledge_Graph/processed/reports/impact_assessment_iran_israel_phase3.json"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2)

    # Print markdown report
    report = format_report(result)
    print(report)
    print(f"\nJSON saved: {out_path}")
