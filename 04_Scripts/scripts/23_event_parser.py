"""
Layer 1: Event Parser
Converts a structured event input dict into a standardised internal event object
that the scoring engine can process.

Input format:
{
    "event_description": "Iran attacks Israel, Strait of Hormuz threatened",
    "event_type": "armed_conflict",          # from event_taxonomy.csv
    "affected_geography": "Middle East",     # matches geography node name
    "affected_commodity": "crude_oil",       # optional — if known
    "affected_supplier": None,               # optional — if specific supplier known
    "event_date": "2026-05-01",
    "severity": "HIGH",                      # LOW / MEDIUM / HIGH / CRITICAL
    "expected_duration_weeks": 8             # analyst estimate
}

Output: EventObject with all fields validated + KG node IDs resolved
"""

import pandas as pd
import pickle
import networkx as nx
from dataclasses import dataclass, field
from typing import Optional, List, Dict
import sys
import os

ROOT = os.environ.get(
    "MSIL_ROOT",
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

SEVERITY_SCORES = {'LOW': 0.25, 'MEDIUM': 0.50, 'HIGH': 0.75, 'CRITICAL': 1.00}

# Plant city keyword → canonical plant name (matches node 'city' attribute)
PLANT_CITY_MAP = {
    'manesar':    'Manesar',
    'gurugram':   'Gurugram',
    'gurgaon':    'Gurugram',
    'hansalpur':  'Hansalpur',
    'gujarat':    'Hansalpur',   # Suzuki Motor Gujarat is in Hansalpur, Gujarat
    'rohtak':     'Rohtak',
    'kharkhoda':  'Kharkhoda',    # Greenfield plant (plant_kharkhoda in KG since May 2026)
    'sonepat':    'Kharkhoda',    # Kharkhoda is in Sonepat district, Haryana
    'haryana':    None,           # ambiguous — matches multiple plants, no override
}

@dataclass
class EventObject:
    event_description: str
    event_type: str
    affected_geography: str
    affected_commodity: Optional[str]
    affected_supplier: Optional[str]
    event_date: str
    severity: str
    severity_score: float
    expected_duration_weeks: int
    affected_kg_nodes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    node_risk_override: Dict[str, float] = field(default_factory=dict)

def parse_event(event_dict: dict, graph_path: str) -> EventObject:
    # Load knowledge graph
    with open(graph_path, 'rb') as f:
        G = pickle.load(f)

    # Load taxonomy to validate event_type
    taxonomy = pd.read_csv(f"{ROOT}/05_Knowledge_Graph/seed/event_taxonomy.csv")
    valid_types = taxonomy['event_type'].tolist()

    event_type = event_dict.get('event_type', '')

    # Support both string severity ("HIGH") and float severity_score (0.80)
    _raw_sev_score = event_dict.get('severity_score')
    if _raw_sev_score is not None and isinstance(_raw_sev_score, (int, float)):
        # Float severity_score passed directly (e.g. from test scripts or API)
        severity_score = float(_raw_sev_score)
        if severity_score >= 0.75:   severity = 'CRITICAL'
        elif severity_score >= 0.55: severity = 'HIGH'
        elif severity_score >= 0.35: severity = 'MEDIUM'
        else:                        severity = 'LOW'
    else:
        severity = event_dict.get('severity', 'MEDIUM').upper()
        if severity not in SEVERITY_SCORES:
            severity = 'MEDIUM'
        severity_score = SEVERITY_SCORES[severity]

    warnings = []
    if event_type not in valid_types:
        warnings.append(f"WARNING: event_type '{event_type}' not in taxonomy. Valid: {valid_types}")

    # Resolve KG node IDs for affected entities
    affected_nodes = []
    node_risk_override = {}
    geo = event_dict.get('affected_geography', '') or ''
    commodity = event_dict.get('affected_commodity', '') or ''
    supplier = event_dict.get('affected_supplier', '') or ''

    # PLANT-TARGETED OVERRIDE
    # company_specific_event → full severity seed (event IS at the plant)
    # proximity events (armed_conflict, natural_disaster, labour_strike,
    #   labor_disruption, geopolitical_instability, infrastructure_failure) → 0.85× seed
    #   when geography/description resolves to a specific plant city
    PROXIMITY_EVENT_TYPES = {
        'company_specific_event',
        'armed_conflict',
        'natural_disaster',
        'labour_strike',
        'labor_disruption',   # workers strike at specific plant → direct high-severity seed
        'geopolitical_instability',
        'infrastructure_failure',
    }
    if event_type in PROXIMITY_EVENT_TYPES:
        search_text = (geo + ' ' + event_dict.get('event_description', '')).lower()
        matched_plant = None
        for city_key, plant_canonical in PLANT_CITY_MAP.items():
            if plant_canonical and city_key in search_text:
                matched_plant = plant_canonical
                break
        if matched_plant:
            # Direct seed: full severity for company_specific, 85% for proximity events
            direct_seed = severity_score if event_type == 'company_specific_event' else severity_score * 0.85
            for node in G.nodes():
                node_data = G.nodes[node]
                if node_data.get('node_type') == 'plants':
                    city = str(node_data.get('city', '')).strip().lower()
                    if matched_plant.lower() == city:
                        affected_nodes.append(node)
                        node_risk_override[node] = direct_seed
                        break

    for node in G.nodes():
        node_data = G.nodes[node]
        # Match geography
        if geo and node_data.get('node_type') == 'geographies':
            if geo.lower() in str(node_data.get('name', '')).lower():
                affected_nodes.append(node)
        # Match commodity
        if commodity and node_data.get('node_type') == 'commodities':
            if commodity.lower() in str(node_data.get('commodity_name', '')).lower():
                affected_nodes.append(node)
        # Match supplier
        if supplier and node_data.get('node_type') == 'suppliers':
            if supplier.lower() in str(node_data.get('supplier_name', '')).lower():
                affected_nodes.append(node)
        # Match event_type node
        if node_data.get('node_type') == 'event_types':
            if event_type in str(node_data.get('event_type', '')):
                affected_nodes.append(node)

    if not affected_nodes:
        warnings.append(f"WARNING: No KG nodes matched for geography='{geo}', commodity='{commodity}'")

    return EventObject(
        event_description=event_dict.get('event_description') or event_dict.get('description', ''),
        event_type=event_type,
        affected_geography=geo,
        affected_commodity=commodity if commodity else None,
        affected_supplier=supplier if supplier else None,
        event_date=event_dict.get('event_date', ''),
        severity=severity,
        severity_score=severity_score,
        expected_duration_weeks=int(event_dict.get('expected_duration_weeks', 4)),
        affected_kg_nodes=affected_nodes,
        warnings=warnings,
        node_risk_override=node_risk_override,
    )

if __name__ == "__main__":
    graph_path = f"{ROOT}/05_Knowledge_Graph/kg/msil_supply_chain_kg.pkl"

    print("=== Test 1: Iran-Israel armed_conflict ===")
    test_event = {
        "event_description": "Iran attacks Israel; Strait of Hormuz shipping disrupted",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }
    event = parse_event(test_event, graph_path)
    print(f"  Nodes: {event.affected_kg_nodes}")
    print(f"  Override: {event.node_risk_override}")

    print("\n=== Test 2: BT-005 Manesar company_specific_event ===")
    bt005 = {
        "event_description": "Manesar plant shut following labor violence",
        "event_type": "company_specific_event",
        "affected_geography": "Manesar",
        "event_date": "2012-07-18",
        "severity": "HIGH",
        "expected_duration_weeks": 4,
    }
    event2 = parse_event(bt005, graph_path)
    print(f"  Nodes: {event2.affected_kg_nodes}")
    print(f"  Override: {event2.node_risk_override}")
