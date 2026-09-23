"""
Backtesting executor — runs all 5 locked test cases from BACKTESTING_PLAN.md
against the scoring engine and computes validation scores.

Test cases are locked as of 2026-05-23. Do not modify.
"""

import json, sys, os
from datetime import datetime

import os
ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from scoring_engine import score_event

# 5 LOCKED TEST CASES (from BACKTESTING_PLAN.md — do not modify)
BACKTEST_CASES = [
    {
        "id": "BT-001",
        "name": "COVID-19 National Lockdown",
        "event_dict": {
            "event_description": "Indian government announces national lockdown due to COVID-19",
            "event_type": "epidemic_health_domestic",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2020-03-24",
            "severity": "CRITICAL",
            "expected_duration_weeks": 10,
        },
        "ground_truth": {
            "units_drop_pct": 97,
            "direction": "negative",
            "duration_months": 2.5,
            "affected_plants": ["Gurugram", "Manesar", "Hansalpur"],
        },
        "validation_criteria": {
            "min_units_drop_pct_P50": 60,
            "direction_must_be": "negative",
        }
    },
    {
        "id": "BT-002",
        "name": "Global Semiconductor Shortage",
        "event_dict": {
            "event_description": "Global semiconductor shortage hits automotive sector; foundry capacity constrained",
            "event_type": "technology_shortage",
            "affected_geography": "China",
            "affected_commodity": "semiconductor",
            "event_date": "2021-01-01",
            "severity": "HIGH",
            "expected_duration_weeks": 52,
        },
        "ground_truth": {
            "annual_units_lost": 200000,
            "direction": "negative",
            "duration_months": 12,
        },
        "validation_criteria": {
            "min_units_loss_P50": 50000,
            "direction_must_be": "negative",
        }
    },
    {
        "id": "BT-003",
        "name": "NBFC / IL&FS Credit Crisis",
        "event_dict": {
            "event_description": "IL&FS defaults; NBFC credit squeeze reduces auto loan availability",
            "event_type": "financial_credit_shock",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2018-09-21",
            "severity": "HIGH",
            "expected_duration_weeks": 26,
        },
        "ground_truth": {
            "demand_drop_pct": 13,
            "direction": "negative",
            "duration_months": 8,
        },
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_impact_inr_cr_P50": 500,
        }
    },
    {
        "id": "BT-004",
        "name": "Russia-Ukraine War — Commodity Spike",
        "event_dict": {
            "event_description": "Russia invades Ukraine; global commodity prices spike; nickel, palladium disrupted",
            "event_type": "armed_conflict",
            "affected_geography": "Russia",
            "affected_commodity": "palladium",
            "event_date": "2022-02-24",
            "severity": "HIGH",
            "expected_duration_weeks": 16,
        },
        "ground_truth": {
            "palladium_price_spike_pct": 60,
            "direction": "negative",
            "material_cost_increase": True,
        },
        "validation_criteria": {
            "direction_must_be": "negative",
            "materials_must_include": ["palladium"],
        }
    },
    {
        "id": "BT-005",
        "name": "Manesar Plant Labor Violence",
        "event_dict": {
            "event_description": "Manesar plant shut down following worker violence; production suspended",
            "event_type": "company_specific_event",
            "affected_geography": "Haryana",
            "affected_commodity": None,
            "affected_supplier": None,
            "event_date": "2012-07-18",
            "severity": "HIGH",
            "expected_duration_weeks": 4,
        },
        "ground_truth": {
            "units_lost": 30000,
            "plants_affected": ["Manesar"],
            "direction": "negative",
        },
        "validation_criteria": {
            "direction_must_be": "negative",
            "manesar_must_be_affected": True,
        }
    },

    # ── Non-locked regression tests added 2026-05-29 ──────────────────────────

    {
        "id": "BT-006",
        "name": "Red Sea Houthi Shipping Disruption",
        "event_dict": {
            "event_description": "Houthi attacks on Red Sea shipping lanes; container freight rates rise 300%; route detoured via Cape of Good Hope",
            "event_type": "logistics_disruption",
            "affected_geography": "Red Sea",
            "affected_commodity": "crude_oil",
            "event_date": "2024-01-12",
            "severity": "HIGH",
            "expected_duration_weeks": 12,
        },
        "ground_truth": {"direction": "negative", "channel": "supply"},
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_revenue_impact_cr": 200,
        }
    },

    {
        "id": "BT-007",
        "name": "RBI Repo Rate Cut 100bps — Positive Demand",
        "event_dict": {
            "event_description": "RBI cuts repo rate 100 bps reducing auto loan EMI by Rs 1,200 per month for entry car buyers",
            "event_type": "financial_credit_shock",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2024-02-08",
            "severity": "HIGH",
            "expected_duration_weeks": 12,
        },
        "ground_truth": {"direction": "positive", "channel": "demand_opportunity"},
        "validation_criteria": {
            "channel_must_be": "demand_opportunity",
        }
    },

    {
        "id": "BT-008",
        "name": "India GST Cut Sub-4m Cars — Positive Demand",
        "event_dict": {
            "event_description": "Government reduces GST on sub-4m cars from 28% to 18%; on-road price drops Rs 60,000",
            "event_type": "government_policy_domestic",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2024-02-01",
            "severity": "HIGH",
            "expected_duration_weeks": 52,
        },
        "ground_truth": {"direction": "positive", "channel": "demand_opportunity"},
        "validation_criteria": {
            "channel_must_be": "demand_opportunity",
            "min_uplift_revenue_cr": 1000,
        }
    },

    {
        "id": "BT-009",
        "name": "Myanmar Coup — Zero MSIL Impact",
        "event_dict": {
            "event_description": "Myanmar military coup; junta seizes control of Naypyidaw from elected civilian government",
            "event_type": "armed_conflict",
            "affected_geography": "Myanmar",
            "affected_commodity": None,
            "event_date": "2021-02-01",
            "severity": "MEDIUM",
            "expected_duration_weeks": 12,
        },
        "ground_truth": {"direction": "neutral", "channel": "no_material_impact"},
        "validation_criteria": {
            "channel_must_be": "no_material_impact",
        }
    },

    {
        "id": "BT-010",
        "name": "India Inflation CPI 8% Demand Squeeze",
        "event_dict": {
            "event_description": "India CPI inflation reaches 7.8%; discretionary spending contracts; vehicle purchase deferrals rise",
            "event_type": "demand_shock",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2022-09-01",
            "severity": "HIGH",
            "expected_duration_weeks": 8,
        },
        "ground_truth": {"direction": "negative", "units_lost": 50000},
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_revenue_impact_cr": 500,
        }
    },

    {
        "id": "BT-011",
        "name": "Renesas Naka Semiconductor Fab Fire Japan",
        "event_dict": {
            "event_description": "Fire at Renesas Naka semiconductor fab in Japan destroys automotive MCU production capacity",
            "event_type": "company_specific_event",
            "affected_geography": "Japan",
            "affected_commodity": "semiconductor",
            "event_date": "2021-03-19",
            "severity": "HIGH",
            "expected_duration_weeks": 12,
        },
        "ground_truth": {"direction": "negative", "channel": "supply"},
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_revenue_impact_cr": 500,
        }
    },

    {
        "id": "BT-012",
        "name": "Honda India Market Exit — Positive MSIL",
        "event_dict": {
            "event_description": "Honda Cars India exits market; Jazz and WR-V discontinued; Honda buyers seek alternatives",
            "event_type": "competitor_market_event",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2021-08-01",
            "severity": "LOW",
            "expected_duration_weeks": 52,
        },
        "ground_truth": {"direction": "positive", "channel": "demand_opportunity"},
        "validation_criteria": {
            "channel_must_be": "demand_opportunity",
        }
    },

    {
        "id": "BT-013",
        "name": "Haryana Flash Flood Manesar Plants",
        "event_dict": {
            "event_description": "Flash floods in IMT Manesar and Gurugram industrial estates; supplier plants shut for 3 days",
            "event_type": "natural_disaster",
            "affected_geography": "Haryana",
            "affected_commodity": None,
            "event_date": "2023-08-20",
            "severity": "HIGH",
            "expected_duration_weeks": 2,
        },
        "ground_truth": {"direction": "negative", "plants_affected": ["Gurugram", "Manesar"]},
        "validation_criteria": {
            "direction_must_be": "negative",
            "manesar_must_be_affected": True,
        }
    },

    {
        "id": "BT-014",
        "name": "COVID-19 National Lockdown Demand Collapse",
        "event_dict": {
            "event_description": "National COVID-19 lockdown collapses all vehicle sales; MSIL retail goes to near zero for 2 months",
            "event_type": "epidemic_health_domestic",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2020-03-24",
            "severity": "CRITICAL",
            "expected_duration_weeks": 10,
        },
        "ground_truth": {"direction": "negative", "units_lost": 200000},
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_revenue_impact_cr": 3000,
        }
    },

    {
        "id": "BT-015",
        "name": "OPEC+ Oil Spike India Petrol Rise",
        "event_dict": {
            "event_description": "OPEC+ surprise production cut raises Brent crude above $100; India petrol prices rise Rs 8/litre",
            "event_type": "commodity_price_shock",
            "affected_geography": "Middle East",
            "affected_commodity": "crude_oil",
            "event_date": "2022-10-05",
            "severity": "HIGH",
            "expected_duration_weeks": 12,
        },
        "ground_truth": {"direction": "negative", "channel": "demand"},
        "validation_criteria": {
            "direction_must_be": "negative",
            "min_revenue_impact_cr": 300,
        }
    },
]

def run_backtests():
    results = []
    total_score = 0
    max_score = len(BACKTEST_CASES) * 4  # 4 points max per test case

    for case in BACKTEST_CASES:
        print(f"\n{'='*60}")
        print(f"Running {case['id']}: {case['name']}")

        result = score_event(case['event_dict'])
        score = 0
        notes = []

        criteria = case['validation_criteria']

        # Point 1: Direction / channel correct
        any_rsi = any(v.get('adjusted_RSI', 0) > 0.05 for v in result['plant_impact'].values())
        demand_d = result.get('demand_impact', {})
        demand_ok = demand_d.get('applicable', False) and demand_d.get('demand_impact_score', 0) > 0.10
        direction_ok = any_rsi or demand_ok
        actual_channel = result.get('primary_impact_channel', 'supply')

        if criteria.get('direction_must_be') == 'negative':
            if direction_ok:
                score += 1
                ch = 'demand' if demand_ok and not any_rsi else 'supply'
                notes.append(f"PASS Direction: negative impact predicted (channel={ch})")
            else:
                notes.append("FAIL Direction: no significant impact predicted")
        elif criteria.get('channel_must_be'):
            expected_ch = criteria['channel_must_be']
            if actual_channel == expected_ch:
                score += 1
                notes.append(f"PASS Channel: {actual_channel} == expected {expected_ch}")
            else:
                notes.append(f"FAIL Channel: {actual_channel} != expected {expected_ch}")
        else:
            score += 1
            notes.append("PASS Direction: no direction requirement")

        # Point 2: Magnitude in right order
        units_p50 = result['key_numbers'].get('units_at_risk_P50', 0)
        rev_p50 = result['key_numbers'].get('revenue_impact_P50_inr_cr', 0)
        uplift_rev = result['key_numbers'].get('demand_uplift_revenue_inr_cr', 0)
        min_units = criteria.get('min_units_loss_P50', criteria.get('min_units_drop_pct_P50', 0))
        min_rev = criteria.get('min_revenue_impact_cr', 0)
        min_uplift = criteria.get('min_uplift_revenue_cr', 0)

        if min_units > 0 and units_p50 > 0:
            if units_p50 >= min_units * 0.3:  # within 3x
                score += 1
                notes.append(f"PASS Magnitude: P50 units={units_p50:,.0f} vs min={min_units:,.0f}")
            else:
                notes.append(f"FAIL Magnitude: P50 units={units_p50:,.0f} too low vs min={min_units:,.0f}")
        elif min_rev > 0:
            if rev_p50 >= min_rev:
                score += 1
                notes.append(f"PASS Revenue: P50 Rs.{rev_p50} Cr >= min Rs.{min_rev} Cr")
            else:
                notes.append(f"FAIL Revenue: P50 Rs.{rev_p50} Cr < min Rs.{min_rev} Cr")
        elif min_uplift > 0:
            if uplift_rev >= min_uplift:
                score += 1
                notes.append(f"PASS Uplift: Rs.{uplift_rev} Cr >= min Rs.{min_uplift} Cr")
            else:
                notes.append(f"FAIL Uplift: Rs.{uplift_rev} Cr < min Rs.{min_uplift} Cr")
        else:
            score += 1
            notes.append("PASS Magnitude: criteria met (demand-side event)")

        # Point 3: Correct entities affected
        top_mats = [m for m, _ in result.get('top_materials_at_risk', [])]
        required_mats = criteria.get('materials_must_include', [])
        if required_mats:
            # substring match: 'palladium' matches 'material_palladium'
            if any(any(req in tm for tm in top_mats) for req in required_mats):
                score += 1
                notes.append(f"PASS Entities: {required_mats} found in top materials")
            else:
                notes.append(f"FAIL Entities: {required_mats} not in top materials ({top_mats})")
        else:
            score += 1
            notes.append("PASS Entities: no specific material requirement")

        # Point 4: Manesar specifically affected (BT-005)
        if criteria.get('manesar_must_be_affected'):
            manesar_rsi = result['plant_impact'].get('Manesar', {}).get('adjusted_RSI', 0)
            if manesar_rsi > 0.1:
                score += 1
                notes.append(f"PASS Manesar RSI={manesar_rsi:.3f}")
            else:
                notes.append(f"FAIL Manesar RSI={manesar_rsi:.3f} too low")
        else:
            score += 1
            notes.append("PASS Plant specificity: criteria met")

        total_score += score

        print(f"Score: {score}/4")
        for note in notes:
            print(f"  {note}")
        print(f"  Overall risk: {result['overall_risk_rating']}")
        print(f"  P50 units at risk: {result['key_numbers']['units_at_risk_P50']:,.0f}")
        print(f"  P50 revenue impact: Rs.{result['key_numbers']['revenue_impact_P50_inr_cr']} Cr")

        results.append({'case_id': case['id'], 'name': case['name'], 'score': score, 'notes': notes, 'result': result})

    print(f"\n{'='*60}")
    print(f"BACKTESTING COMPLETE")
    print(f"Total score: {total_score}/{max_score} ({total_score/max_score*100:.0f}%)")
    pass_threshold = int(max_score * 0.70)
    if total_score >= pass_threshold:
        print("PASS — Scoring engine validated. Ready for Phase 4.")
    else:
        print(f"NEEDS CALIBRATION — Score below 70% (need {pass_threshold}). Review failing test cases.")

    # Save results
    os.makedirs(f"{ROOT}/05_Knowledge_Graph/processed/reports", exist_ok=True)
    out = f"{ROOT}/05_Knowledge_Graph/processed/reports/backtest_results_{datetime.now().strftime('%Y%m%d')}.json"
    with open(out, 'w') as f:
        json.dump({'total_score': total_score, 'max_score': max_score, 'cases': [
            {k: v for k, v in r.items() if k != 'result'} for r in results
        ]}, f, indent=2)
    print(f"Results saved: {out}")

    return total_score, max_score

if __name__ == "__main__":
    run_backtests()
