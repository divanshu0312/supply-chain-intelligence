"""
Generates a 12-week forward-looking risk outlook for MSIL supply chain.
Combines commodity price forecasts with the scoring engine to produce
a week-by-week risk trajectory.

Output: processed/forecasts/risk_outlook_{date}.json + .md
"""

import pandas as pd
import numpy as np
import json
import os
import glob
from datetime import datetime, timedelta
import sys

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

from scoring_engine import score_event
from msil_constants import MSIL_ANNUAL_REVENUE_INR_CR

PROCESSED = f"{ROOT}/05_Knowledge_Graph/processed"
FORECASTS = f"{PROCESSED}/forecasts"

COMMODITY_EVENT_TYPE_MAP = {
    'Crude oil':  ('commodity_price_shock', 'Middle East',  'crude_oil'),
    'Aluminum':   ('commodity_price_shock', 'China',        'aluminium'),
    'Iron ore':   ('commodity_price_shock', 'China',        'steel'),
    'Rubber':     ('commodity_price_shock', 'Thailand',     'rubber'),
    'Copper':     ('commodity_price_shock', 'Chile',        'copper'),
    'Nickel':     ('commodity_price_shock', 'Indonesia',    'nickel'),
    'Zinc':       ('commodity_price_shock', 'China',        'zinc'),
    'Lead':       ('commodity_price_shock', 'China',        'lead'),
    'Natural gas':('commodity_price_shock', 'USA',          'crude_oil'),  # proxy
    # MCX commodities from LSTM
    'aluminium':  ('commodity_price_shock', 'China',        'aluminium'),
    'copper':     ('commodity_price_shock', 'Chile',        'copper'),
    'crudeoil':   ('commodity_price_shock', 'Middle East',  'crude_oil'),
    'zinc':       ('commodity_price_shock', 'China',        'zinc'),
    'naturalgas': ('commodity_price_shock', 'USA',          'crude_oil'),
}


def load_active_warnings() -> list:
    """Load latest price shock warnings file."""
    pinksheet = f"{PROCESSED}/worldbank_pinksheet_msil_focus.csv"
    prophet_files = sorted(glob.glob(f"{FORECASTS}/commodity_forecasts_prophet_*.csv"))
    lstm_files = sorted(glob.glob(f"{FORECASTS}/commodity_forecasts_lstm_*.csv"))

    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("psd", f"{ROOT}/04_Scripts/scripts/34_price_shock_detector.py")
    _psd = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_psd)
    check_prophet_shock = _psd.check_prophet_shock
    check_lstm_acceleration = _psd.check_lstm_acceleration

    warnings = []
    if prophet_files:
        warnings += check_prophet_shock(prophet_files[-1], pinksheet)
    if lstm_files:
        warnings += check_lstm_acceleration(lstm_files[-1])
    return warnings


def generate_outlook(n_weeks: int = 12) -> dict:
    today = datetime.today()

    active_warnings = load_active_warnings()
    print(f"Active price shock warnings loaded: {len(active_warnings)}")

    # Separate upward (risk) from downward (cost-saving) signals
    risk_warnings = [w for w in active_warnings
                     if w.get('direction', 'up') == 'up'
                     or w.get('msil_impact', '') == 'COST_INCREASE_RISK']
    saving_signals = [w for w in active_warnings
                      if w.get('direction', '') == 'down'
                      or w.get('msil_impact', '') == 'COST_SAVING_OPPORTUNITY']
    print(f"  Risk warnings (upward): {len(risk_warnings)} | Cost-saving signals (downward): {len(saving_signals)}")

    # Also add standing commodity risk for top MSIL materials
    # even without a warning signal — represents baseline volatility exposure
    BASELINE_COMMODITIES = [
        {'commodity': 'Crude oil', 'severity': 'MEDIUM'},
        {'commodity': 'Aluminum', 'severity': 'MEDIUM'},
        {'commodity': 'Rubber',   'severity': 'LOW'},
    ]

    combined_risks = risk_warnings[:5] + [
        b for b in BASELINE_COMMODITIES
        if not any(b['commodity'].lower() in w.get('commodity', '').lower()
                   for w in risk_warnings)
    ]

    week_risk = []

    for week in range(1, n_weeks + 1):
        week_date = (today + timedelta(weeks=week)).strftime('%Y-%m-%d')
        week_impacts = []

        for warning in combined_risks:
            commodity = warning.get('commodity', '')

            event_info = None
            for comm_key, (etype, geo, comm_code) in COMMODITY_EVENT_TYPE_MAP.items():
                if comm_key.lower() in commodity.lower():
                    event_info = (etype, geo, comm_code)
                    break

            if not event_info:
                continue

            event_type, geography, commodity_code = event_info
            severity = warning.get('severity', 'MEDIUM')
            if severity not in ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'):
                severity = 'MEDIUM'

            event_dict = {
                "event_description": f"Commodity price risk: {commodity}",
                "event_type": event_type,
                "affected_geography": geography,
                "affected_commodity": commodity_code,
                "event_date": week_date,
                "severity": severity,
                "expected_duration_weeks": max(1, n_weeks - week + 1),
            }

            try:
                result = score_event(event_dict)
                week_impacts.append({
                    'commodity': commodity,
                    'p50_revenue_inr_cr': result['key_numbers']['revenue_impact_P50_inr_cr'],
                    'risk_rating': result['overall_risk_rating'],
                })
            except Exception as e:
                pass

        total_p50 = sum(w['p50_revenue_inr_cr'] for w in week_impacts)
        rating_order = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']
        max_rating = max(
            (w['risk_rating'] for w in week_impacts),
            key=lambda x: rating_order.index(x) if x in rating_order else 0,
            default='LOW'
        ) if week_impacts else 'LOW'

        week_risk.append({
            'week': week,
            'week_date': week_date,
            'total_p50_revenue_inr_cr': round(total_p50, 1),
            'overall_risk_rating': max_rating,
            'active_commodity_risks': len(week_impacts),
            'top_risk': week_impacts[0]['commodity'] if week_impacts else 'None',
        })

    peak_week = max(week_risk, key=lambda x: x['total_p50_revenue_inr_cr'])

    outlook = {
        'generated': today.strftime('%Y-%m-%d'),
        'horizon_weeks': n_weeks,
        'active_commodity_warnings': len(risk_warnings),
        'cost_saving_signals': saving_signals,
        'peak_risk_week': peak_week,
        'week_by_week': week_risk,
        'summary': (
            f"Over the next {n_weeks} weeks, peak MSIL supply chain risk is forecast in "
            f"week {peak_week['week']} ({peak_week['week_date']}) with estimated "
            f"Rs.{peak_week['total_p50_revenue_inr_cr']} Cr base-case revenue exposure. "
            f"Primary driver: {peak_week['top_risk']}. "
            f"Active risk warnings: {len(risk_warnings)} | "
            f"Cost-saving opportunities: {len(saving_signals)}."
        )
    }
    return outlook


def format_outlook_md(outlook: dict) -> str:
    lines = [
        f"# MSIL Supply Chain -- 12-Week Risk Outlook",
        f"*Generated: {outlook['generated']} | Horizon: {outlook['horizon_weeks']} weeks*",
        f"",
        f"## Summary",
        f"{outlook['summary']}",
        f"",
        f"## Week-by-Week Risk Trajectory",
        f"",
        f"| Week | Date       | Risk Rating | Revenue Exposure (Rs. Cr Base Case) | Primary Driver |",
        f"|------|------------|-------------|-------------------------------|----------------|",
    ]
    rating_symbol = {'LOW': '[LOW]', 'MEDIUM': '[MED]', 'HIGH': '[HIGH]', 'CRITICAL': '[CRIT]'}
    for w in outlook['week_by_week']:
        sym = rating_symbol.get(w['overall_risk_rating'], '[ ? ]')
        lines.append(
            f"| {w['week']:>4} | {w['week_date']} | {sym} {w['overall_risk_rating']:<8} | "
            f"Rs.{w['total_p50_revenue_inr_cr']:>8.1f} Cr | {w['top_risk'][:30]} |"
        )
    lines += [
        f"",
        f"## Peak Risk",
        f"**Week {outlook['peak_risk_week']['week']}** ({outlook['peak_risk_week']['week_date']}) — "
        f"Rs.{outlook['peak_risk_week']['total_p50_revenue_inr_cr']} Cr | "
        f"{outlook['peak_risk_week']['overall_risk_rating']}",
    ]
    return '\n'.join(lines)


if __name__ == "__main__":
    outlook = generate_outlook(n_weeks=12)

    today = datetime.today().strftime('%Y%m%d')
    json_path = f"{FORECASTS}/risk_outlook_{today}.json"
    md_path = f"{FORECASTS}/risk_outlook_{today}.md"

    with open(json_path, 'w') as f:
        json.dump(outlook, f, indent=2)

    md = format_outlook_md(outlook)
    with open(md_path, 'w') as f:
        f.write(md)

    print(md)
    print(f"\nSaved: {json_path}")
    print(f"Saved: {md_path}")
