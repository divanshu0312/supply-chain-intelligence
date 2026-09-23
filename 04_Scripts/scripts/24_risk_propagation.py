"""
Layer 2: Graph Walk — propagates event risk from directly affected nodes
         through the KG to downstream nodes (plants, models).
Layer 3: REI/RSI Calculation — Risk Exposure Index and Risk Sensitivity Index
         per plant and per vehicle model.

REI/RSI methodology adapted from:
Ojha R, et al. (2018) "Bayesian network modelling for supply chain risk propagation"
International Journal of Production Research.
"""

import pickle
import networkx as nx
import pandas as pd
import numpy as np
from collections import defaultdict
import sys
import os

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from msil_constants import PLANT_CAPACITY, INVENTORY_BUFFER_WEEKS, MATERIAL_COST_SHARE

def load_graph(graph_path: str) -> nx.MultiDiGraph:
    with open(graph_path, 'rb') as f:
        return pickle.load(f)

def propagate_risk(G: nx.MultiDiGraph, event_obj, decay_factor: float = 0.7) -> dict:
    """
    Weighted BFS from affected nodes. Risk score decays by decay_factor per hop.
    Edge weight modifies the decay (high confidence edges decay less).

    Returns: dict of {node_id: risk_score (0-1)}
    """
    node_risk = defaultdict(float)

    # Seed: directly affected nodes get full severity score
    for node in event_obj.affected_kg_nodes:
        node_risk[node] = event_obj.severity_score

    # Apply parser overrides (e.g., plant-targeted events bypass the normal BFS seed)
    for node, forced_risk in getattr(event_obj, 'node_risk_override', {}).items():
        node_risk[node] = forced_risk

    # Load event→material impact table
    impact_df = pd.read_csv(f"{ROOT}/05_Knowledge_Graph/kg/edges/eventtype_impacts_material.csv")

    def _row_event_type(row) -> str:
        if 'event_type' in row and pd.notna(row.get('event_type')):
            return str(row.get('event_type'))
        from_node = str(row.get('from_node', ''))
        return from_node.replace('event_', '', 1)

    def _row_material_node(row) -> str:
        if 'material' in row and pd.notna(row.get('material')):
            return str(row.get('material'))
        return str(row.get('to_node', ''))

    magnitude_map = {'HIGH': 1.0, 'MEDIUM': 0.6, 'LOW': 0.3}

    # Commodity-specific material filter for commodity-led events.
    # When a specific commodity is named (e.g. "petroleum"), only materials
    # causally linked to that commodity are seeded — steel/aluminium/palladium
    # should NOT be affected by a petrol price increase.
    COMMODITY_SCOPED_EVENT_TYPES = {
        'commodity_price_shock',
        'armed_conflict',
        'logistics_disruption',
        'geopolitical_instability',
        'sanctions_export_control',
    }
    COMMODITY_MATERIAL_FILTER = {
        'petroleum':  ['petroleum', 'plastic', 'rubber', 'paint', 'coating'],
        'crude_oil':  ['petroleum', 'plastic', 'rubber', 'paint', 'coating'],
        'crude oil':  ['petroleum', 'plastic', 'rubber', 'paint', 'coating'],
        'petrol':     ['petroleum', 'plastic', 'rubber', 'paint', 'coating'],
        'fuel':       ['petroleum', 'plastic', 'rubber', 'paint', 'coating'],
        'natural_gas':['petroleum', 'plastic', 'rubber', 'paint', 'coating', 'energy'],
        # Gas (CNG/LNG/LPG/PNG) heats paint shop ovens. A shortage that forces a fuel switch
        # changes the temperature profile, which is a paint quality risk.
        'cng':        ['energy', 'paint', 'coating'],
        'lng':        ['energy', 'paint', 'coating', 'petroleum'],
        'lpg':        ['energy', 'paint', 'coating'],
        'gas':        ['energy', 'paint', 'coating'],
        'argon':      ['argon', 'welding', 'energy'],
        'industrial gas': ['argon', 'welding', 'energy'],
        'steel':      ['steel', 'zinc', 'iron'],
        'iron':       ['steel', 'zinc', 'iron'],
        'aluminium':  ['aluminium', 'aluminum'],
        'aluminum':   ['aluminium', 'aluminum'],
        'copper':     ['copper', 'wiring', 'electrical'],
        'palladium':  ['palladium', 'platinum', 'catalytic'],
        'platinum':   ['palladium', 'platinum', 'catalytic'],
        'rubber':     ['rubber'],
        'nickel':     ['nickel'],
        'cobalt':        ['cobalt', 'lithium', 'battery'],
        'lithium':       ['lithium', 'cobalt', 'battery'],
        # Semiconductors / electronics
        'semiconductor': ['semiconductor', 'electronic', 'tin', 'solder', 'copper', 'wiring'],
        'chip':          ['semiconductor', 'electronic', 'tin', 'solder', 'copper', 'wiring'],
        'chips':         ['semiconductor', 'electronic', 'tin', 'solder', 'copper', 'wiring'],
        # Metals not yet mapped
        'zinc':          ['zinc'],
        'lead':          ['lead', 'battery'],
        'tin':           ['tin', 'solder', 'electronic'],
    }
    _affected_commodity_lower = str(getattr(event_obj, 'affected_commodity', '') or '').lower().strip()

    def _passes_commodity_filter(mat_name_lower: str) -> bool:
        """Return True if this material should be seeded for the current commodity."""
        if event_obj.event_type not in COMMODITY_SCOPED_EVENT_TYPES:
            return True
        if not _affected_commodity_lower:
            return True   # no specific commodity → apply all (generic shock)
        allowed_keywords = COMMODITY_MATERIAL_FILTER.get(_affected_commodity_lower)
        if not allowed_keywords:
            return True   # commodity not in filter map → apply all
        return any(kw in mat_name_lower for kw in allowed_keywords)

    # ── Geography exposure check ──────────────────────────────────────────────
    # For geography-specific event types (natural disasters, labour, armed conflict,
    # infrastructure failures, company events), a geography with NO known MSIL
    # supply-chain exposure should produce near-zero impact — not full material seeds.
    # If geography IS linked (Japan → natural_disaster, Haryana → labor_disruption),
    # seeds run at full strength. If not, seeds are dampened to 10%.
    _GEO_SENSITIVE_ETYPES = {
        'natural_disaster', 'labor_disruption', 'armed_conflict',
        'infrastructure_failure', 'company_specific_event',
    }
    _event_geo = str(getattr(event_obj, 'affected_geography', '') or '').strip().lower()
    _geo_dampening = 1.0
    if (event_obj.event_type in _GEO_SENSITIVE_ETYPES
            and _event_geo
            and not _affected_commodity_lower):
        try:
            _geo_exp_df = pd.read_csv(
                f"{ROOT}/05_Knowledge_Graph/kg/edges/geography_exposes_eventtype.csv"
            )
            _precise_match = False
            _et_lower = event_obj.event_type.lower().replace('_', ' ')
            for _, _gr in _geo_exp_df.iterrows():
                _gname = str(_gr.get('from_node', '')).replace('geo_', '', 1).lower().replace('_', ' ')
                _etype = str(_gr.get('to_node',   '')).replace('event_', '', 1).lower().replace('_', ' ')
                if (_gname in _event_geo or _event_geo in _gname) and (_et_lower in _etype or _etype in _et_lower):
                    _precise_match = True
                    break
            if not _precise_match:
                _geo_dampening = 0.10   # unknown geography → 10% seed intensity
        except Exception:
            pass  # if edge CSV missing, default to no dampening

    # ── PRE-STEP: Apply CSV event→material seeds UNCONDITIONALLY ─────────────
    # This runs BEFORE the BFS loop so that global events (Russia, Taiwan, etc.)
    # with no local KG nodes still get their material risks scored via the table.
    # Without this, events with empty affected_kg_nodes score zero for everything.
    _csv_seeded = []
    for _, row in impact_df.iterrows():
        if event_obj.event_type == _row_event_type(row):
            mat_name = _row_material_node(row)
            if not _passes_commodity_filter(mat_name.lower()):
                continue   # skip materials not causal for this specific commodity
            for candidate in G.nodes():
                if 'material' in str(G.nodes[candidate].get('node_type', '')):
                    if mat_name.lower() == str(candidate).lower() or mat_name.lower() in str(candidate).lower():
                        mag   = magnitude_map.get(str(row.get('magnitude', 'MEDIUM')), 0.5)
                        raw_c = row.get('confidence', 0.7)
                        conf  = float(raw_c) if not isinstance(raw_c, str) else {'High':0.9,'Medium':0.6,'Low':0.3}.get(raw_c, 0.7)
                        direct_risk = event_obj.severity_score * mag * conf * _geo_dampening
                        if direct_risk > node_risk.get(candidate, 0):
                            node_risk[candidate] = direct_risk
                            _csv_seeded.append(candidate)

    # BFS with decay
    visited = set(event_obj.affected_kg_nodes) | set(_csv_seeded)
    frontier = list(event_obj.affected_kg_nodes) + _csv_seeded
    # Remember which material nodes are allowed for post-BFS cleanup
    _commodity_filter_active = (event_obj.event_type in COMMODITY_SCOPED_EVENT_TYPES
                                and bool(_affected_commodity_lower)
                                and _affected_commodity_lower in COMMODITY_MATERIAL_FILTER)

    for hop in range(1, 6):  # Max 5 hops through the graph
        next_frontier = []
        for node in frontier:
            if node not in G:
                continue

            # Graph walk to neighbours
            for successor in G.successors(node):
                edges = G.get_edge_data(node, successor)
                max_edge_weight = 0.5
                for k, edata in edges.items():
                    w_str = str(edata.get('weight', edata.get('dependency_strength', 'MEDIUM')))
                    w = {'HIGH': 1.0, 'MEDIUM': 0.6, 'LOW': 0.3}.get(w_str, 0.5)
                    raw_conf2 = edata.get('confidence', 0.7)
                    conf = {'High': 0.9, 'Medium': 0.6, 'Low': 0.3}.get(str(raw_conf2), 0.7) if isinstance(raw_conf2, str) else float(raw_conf2)
                    max_edge_weight = max(max_edge_weight, w * conf)

                propagated_risk = node_risk[node] * decay_factor * max_edge_weight
                if propagated_risk > node_risk.get(successor, 0):
                    node_risk[successor] = propagated_risk
                    if successor not in visited:
                        next_frontier.append(successor)
                        visited.add(successor)

        frontier = next_frontier
        if not frontier:
            break

    # ── POST-BFS: commodity filter cleanup ────────────────────────────────
    # BFS from the event_type node propagates risk to ALL material nodes it
    # touches in the KG, even those unrelated to the specific commodity.
    # Example: a petrol price shock should NOT raise steel/palladium risk.
    # Zero out any material node that doesn't pass the commodity filter.
    if _commodity_filter_active:
        for node in list(node_risk.keys()):
            if 'material' in str(G.nodes.get(node, {}).get('node_type', '')):
                if not _passes_commodity_filter(str(node).lower()):
                    node_risk[node] = 0.0

    return dict(node_risk)

MATERIAL_CATEGORY_TO_COST_KEY = {
    'polymer':    'petroleum_plastics',
    'rubber':     'rubber',
    'chemicals':  'paint_chemicals',
    'electronics':'semiconductor',
    'energy':     'other',
    'metal':      'other',  # refined per node ID below
}

MATERIAL_NODE_KEYWORDS = {
    'steel':      'steel',
    'aluminium':  'aluminium',
    'aluminum':   'aluminium',
    'copper':     'copper',
    'palladium':  'palladium',
    'platinum':   'platinum',
    'nickel':     'nickel',
    'lead':       'lead',
    'zinc':       'zinc',
    'cobalt':     'cobalt',
    'lithium':    'lithium',
    'glass':      'glass',
    'semiconductor': 'semiconductor',
    'paint':      'paint_chemicals',
    'rubber':     'rubber',
    'plastic':    'petroleum_plastics',
}

def _material_cost_key(node_id: str, category: str) -> str:
    node_lower = node_id.lower()
    for kw, key in MATERIAL_NODE_KEYWORDS.items():
        if kw in node_lower:
            return key
    return MATERIAL_CATEGORY_TO_COST_KEY.get(category, 'other')

def _normalize_plant_key(node_attrs: dict) -> str:
    """Return city name used as key in PLANT_CAPACITY."""
    city = str(node_attrs.get('city', node_attrs.get('location_city', ''))).strip()
    plant_name = str(node_attrs.get('plant_name', '')).strip()

    # Rohtak is an R&D/testing centre, not production capacity. Kharkhoda must
    # exist as its own plant node; do not proxy Rohtak into production risk.
    if city.lower() == 'rohtak' and 'r&d' in plant_name.lower():
        return 'Rohtak'

    for cap_key in PLANT_CAPACITY:
        if cap_key.lower() in city.lower():
            return cap_key
    return city

def compute_rei_rsi(G: nx.MultiDiGraph, node_risk: dict, event_obj) -> dict:
    """
    REI (Risk Exposure Index) per plant:
      Plant → Model (plant_produces_model) → Material (model_uses_material).
      REI = mean risk of materials used by models produced at the plant.
    RSI = REI × event_severity, adjusted for inventory buffer.

    Returns dict with plant-level, model-level, and material-level impact.
    """
    results = {
        'plant_impact': {},
        'model_impact': {},
        'material_impact': {},
    }

    # Model-level risk: weighted blend of mean + max material risk per model.
    # Rationale: a single critical material (e.g., semiconductor, petroleum-plastics)
    # can halt an entire production line even if other materials are unaffected.
    # Formula: 0.55 × mean + 0.45 × max  (validated against known disruption events)
    MODEL_REI_MEAN_WEIGHT = 0.55
    MODEL_REI_MAX_WEIGHT  = 0.45

    model_nodes = [n for n in G.nodes() if G.nodes[n].get('node_type') == 'vehicle_models']
    model_risk_scores = {}
    for model_node in model_nodes:
        mat_risks = []
        for mat_node in G.successors(model_node):
            if G.nodes.get(mat_node, {}).get('node_type') == 'materials':
                mat_risks.append(node_risk.get(mat_node, 0.0))
        if mat_risks:
            mean_r = float(np.mean(mat_risks))
            max_r  = float(np.max(mat_risks))
            model_risk_scores[model_node] = MODEL_REI_MEAN_WEIGHT * mean_r + MODEL_REI_MAX_WEIGHT * max_r
        else:
            model_risk_scores[model_node] = 0.0

    # Plant-level REI: weighted blend of mean + max model risk
    plant_nodes = [n for n in G.nodes() if G.nodes[n].get('node_type') == 'plants']
    for plant_node in plant_nodes:
        city_key = _normalize_plant_key(G.nodes[plant_node])

        model_risks = []
        for model_node in G.successors(plant_node):
            if G.nodes.get(model_node, {}).get('node_type') == 'vehicle_models':
                model_risks.append(model_risk_scores.get(model_node, 0.0))

        if model_risks:
            mean_r = float(np.mean(model_risks))
            max_r  = float(np.max(model_risks))
            material_rei = MODEL_REI_MEAN_WEIGHT * mean_r + MODEL_REI_MAX_WEIGHT * max_r
        else:
            material_rei = 0.0

        # If the plant itself was directly seeded (e.g., company_specific_event override), use max
        direct_plant_risk = node_risk.get(plant_node, 0.0)
        rei = max(material_rei, direct_plant_risk)
        rsi = rei * event_obj.severity_score

        # Inventory buffer: collect unique material categories for this plant's models
        mat_categories = set()
        for model_node in G.successors(plant_node):
            if G.nodes.get(model_node, {}).get('node_type') == 'vehicle_models':
                for mat_node in G.successors(model_node):
                    if G.nodes.get(mat_node, {}).get('node_type') == 'materials':
                        cat = G.nodes[mat_node].get('material_category', 'default')
                        mat_categories.add(cat)

        # Reduce risk for each material category whose buffer exceeds event duration
        buffer_adjustment = 1.0
        for cat in mat_categories:
            buf_wks = INVENTORY_BUFFER_WEEKS.get(cat, INVENTORY_BUFFER_WEEKS['default'])
            if buf_wks >= event_obj.expected_duration_weeks:
                buffer_adjustment *= 0.8  # 20% risk reduction per buffered category

        adjusted_rsi = rsi * buffer_adjustment
        capacity = PLANT_CAPACITY.get(city_key, 100000)
        units_at_risk = capacity * adjusted_rsi / 12  # monthly fraction

        results['plant_impact'][city_key] = {
            'REI': round(rei, 4),
            'RSI': round(rsi, 4),
            'adjusted_RSI': round(adjusted_rsi, 4),
            'buffer_adjustment': round(buffer_adjustment, 4),
            'annual_capacity': capacity,
            'units_at_risk_monthly': round(units_at_risk),
            'pct_capacity_at_risk': round(adjusted_rsi * 100, 1),
        }

    # Model-level results (now populated from above)
    for model_node in model_nodes:
        model_name = G.nodes[model_node].get('model_name', model_node)
        model_risk = model_risk_scores.get(model_node, 0.0)
        avg_monthly = G.nodes[model_node].get('avg_monthly_units', 10000)
        if isinstance(avg_monthly, str):
            try:
                avg_monthly = float(avg_monthly)
            except Exception:
                avg_monthly = 10000

        results['model_impact'][model_name] = {
            'risk_score': round(model_risk, 4),
            'avg_monthly_units': avg_monthly,
            'units_at_risk': round(float(avg_monthly) * model_risk),
        }

    # Material-level impact
    for node, risk in node_risk.items():
        if G.nodes.get(node, {}).get('node_type') == 'materials':
            cat = G.nodes[node].get('material_category', 'default')
            cost_key = _material_cost_key(node, cat)
            cost_share = MATERIAL_COST_SHARE.get(cost_key, MATERIAL_COST_SHARE['other'])
            results['material_impact'][node] = {
                'risk_score': round(risk, 4),
                'cost_share_pct': round(cost_share * 100, 1),
            }

    return results

if __name__ == "__main__":
    from event_parser import parse_event

    test_event = {
        "event_description": "Iran-Israel conflict; Strait of Hormuz at risk",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }
    graph_path = f"{ROOT}/05_Knowledge_Graph/kg/msil_supply_chain_kg.pkl"
    G = load_graph(graph_path)
    event = parse_event(test_event, graph_path)
    node_risk = propagate_risk(G, event)
    results = compute_rei_rsi(G, node_risk, event)

    print("=== TOP 10 NODES BY RISK ===")
    top_nodes = sorted(node_risk.items(), key=lambda x: x[1], reverse=True)[:10]
    for node, risk in top_nodes:
        print(f"  {node}: {risk:.3f}")

    print("\n=== PLANT IMPACT ===")
    for plant, impact in results['plant_impact'].items():
        print(f"  {plant}: RSI={impact['adjusted_RSI']:.3f}, units at risk/month={impact['units_at_risk_monthly']:,}")

    print("\n=== TOP MATERIAL IMPACTS ===")
    sorted_mat = sorted(results['material_impact'].items(), key=lambda x: x[1]['risk_score'], reverse=True)[:5]
    for mat, impact in sorted_mat:
        print(f"  {mat}: risk={impact['risk_score']:.3f}, cost share={impact['cost_share_pct']}%")
