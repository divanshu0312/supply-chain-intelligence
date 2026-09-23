"""
Layer 4: Monte Carlo Simulation
10,000 trials sampling uncertain parameters to produce P10/P50/P90 impact ranges.

Uncertain parameters per trial:
- Event severity multiplier: triangular distribution (min=0.5x, mode=1.0x, max=1.5x)
- Duration uncertainty: triangular(min=0.5x expected, mode=1.0x, max=2.0x)
- Commodity price change: normal(mean=historical_shock, std=historical_volatility)
- Substitution probability: bernoulli(1 - substitutability_score)
- Supplier partial-supply probability: uniform(0, 1-dependency_strength)

Output: P10/P50/P90 in units lost and INR crore impact
"""

import numpy as np
import pandas as pd
from scipy.stats import triang
import sys

import os
ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from msil_constants import (
    MSIL_ANNUAL_REVENUE_INR_CR, MSIL_ANNUAL_UNITS_SOLD,
    MSIL_EBITDA_MARGIN, MATERIAL_COST_SHARE,
    MSIL_MONTHLY_PRODUCTION_UNITS
)

AVG_REVENUE_PER_VEHICLE = (MSIL_ANNUAL_REVENUE_INR_CR * 1e7) / MSIL_ANNUAL_UNITS_SOLD  # INR

def run_monte_carlo(
    rei_rsi_results: dict,
    event_obj,
    commodity_price_data: dict,   # {commodity_name: {'mean_shock_pct': float, 'volatility_pct': float}}
    n_trials: int = 10000,
    random_seed: int = 42
) -> dict:

    np.random.seed(random_seed)

    # Total base units at risk (deterministic estimate from REI/RSI)
    total_base_units = sum(
        v.get('units_at_risk_monthly', 0)
        for v in rei_rsi_results.get('plant_impact', {}).values()
    )

    # Severity multiplier: triangular(0.5, 1.0, 1.5)
    severity_mult = np.random.triangular(0.5, 1.0, 1.5, n_trials)

    # Duration multiplier: triangular(0.5, 1.0, 2.0) applied to months affected
    base_duration_months = event_obj.expected_duration_weeks / 4.33
    duration_mult = np.random.triangular(0.5, 1.0, 2.0, n_trials)
    duration_months = base_duration_months * duration_mult

    # Substitution relief: some % of supply can be substituted
    substitutability_relief = np.random.uniform(0.0, 0.25, n_trials)  # 0-25% substitution

    # Supplier partial-supply: not all suppliers fail completely
    supplier_partial = np.random.uniform(0.5, 1.0, n_trials)  # 50-100% of impact materializes

    # Units lost per trial
    units_lost_per_month = total_base_units * severity_mult * supplier_partial * (1 - substitutability_relief)
    total_units_lost = units_lost_per_month * duration_months

    # Revenue impact (INR crore)
    revenue_impact_inr_cr = (total_units_lost * AVG_REVENUE_PER_VEHICLE) / 1e7

    # EBITDA impact (operating profit lost)
    ebitda_impact_inr_cr = revenue_impact_inr_cr * MSIL_EBITDA_MARGIN

    # Material cost impact (commodity price change)
    material_cost_impact = np.zeros(n_trials)
    for commodity, data in commodity_price_data.items():
        mean_shock = data.get('mean_shock_pct', 10) / 100
        volatility = data.get('volatility_pct', 5) / 100
        cost_share = MATERIAL_COST_SHARE.get(commodity, 0.02)

        price_change = np.random.normal(mean_shock, volatility, n_trials)
        annual_material_cost = MSIL_ANNUAL_REVENUE_INR_CR * 0.725  # 72.5% material ratio
        commodity_cost_impact = annual_material_cost * cost_share * price_change * (duration_months / 12)
        material_cost_impact += commodity_cost_impact

    total_financial_impact = revenue_impact_inr_cr + material_cost_impact

    def percentiles(arr):
        return {
            'P10': round(float(np.percentile(arr, 10)), 1),
            'P25': round(float(np.percentile(arr, 25)), 1),
            'P50': round(float(np.percentile(arr, 50)), 1),
            'P75': round(float(np.percentile(arr, 75)), 1),
            'P90': round(float(np.percentile(arr, 90)), 1),
            'mean': round(float(np.mean(arr)), 1),
        }

    return {
        'n_trials': n_trials,
        'units_lost': percentiles(total_units_lost),
        'revenue_impact_inr_cr': percentiles(revenue_impact_inr_cr),
        'ebitda_impact_inr_cr': percentiles(ebitda_impact_inr_cr),
        'total_financial_impact_inr_cr': percentiles(total_financial_impact),
        'duration_months': percentiles(duration_months),
    }

if __name__ == "__main__":
    # Test with Iran-Israel scenario
    from event_parser import parse_event
    from risk_propagation import load_graph, propagate_risk, compute_rei_rsi

    test_event = {
        "event_description": "Iran-Israel conflict; Strait of Hormuz disrupted",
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
    rei_rsi = compute_rei_rsi(G, node_risk, event)

    commodity_data = {
        'crude_oil': {'mean_shock_pct': 25, 'volatility_pct': 12},
        'petroleum_plastics': {'mean_shock_pct': 18, 'volatility_pct': 8},
        'rubber': {'mean_shock_pct': 8, 'volatility_pct': 5},
    }

    mc_results = run_monte_carlo(rei_rsi, event, commodity_data)

    print("=== MONTE CARLO RESULTS (10,000 trials) ===")
    print(f"Units at risk:   P10={mc_results['units_lost']['P10']:,.0f}  P50={mc_results['units_lost']['P50']:,.0f}  P90={mc_results['units_lost']['P90']:,.0f}")
    print(f"Revenue impact:  P10=Rs.{mc_results['revenue_impact_inr_cr']['P10']}Cr  P50=Rs.{mc_results['revenue_impact_inr_cr']['P50']}Cr  P90=Rs.{mc_results['revenue_impact_inr_cr']['P90']}Cr")
    print(f"EBITDA impact:   P10=Rs.{mc_results['ebitda_impact_inr_cr']['P10']}Cr  P50=Rs.{mc_results['ebitda_impact_inr_cr']['P50']}Cr  P90=Rs.{mc_results['ebitda_impact_inr_cr']['P90']}Cr")
    print(f"Duration months: P50={mc_results['duration_months']['P50']:.1f} months")
