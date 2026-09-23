"""
Alert engine — combines GDELT daily feed with the Phase 3 scoring engine.
Runs relevant GDELT events through score_event() and outputs a ranked alert list.

Usage: python3 31_alert_engine.py [--date YYYYMMDD]
"""

import pandas as pd
import json
import sys
import os
import glob
from datetime import datetime, timedelta

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

from scoring_engine import score_event
from relevance_filter import filter_relevant_events, row_has_business_context

ALERT_THRESHOLD = 0.65
MIN_IMPACT_INR_CR = 100
MIN_ARTICLES_FOR_DIGEST = 3

DEFAULT_DURATION = {
    'armed_conflict':          12,
    'sanctions_export_control':26,
    'commodity_price_shock':    8,
    'logistics_disruption':     4,
    'natural_disaster':         6,
    'regulatory_tax_change':   52,
    'labor_disruption':         3,
    'technology_shortage':     16,
    'currency_macro_shock':     8,
    'demand_shock':            12,
    'financial_credit_shock':  16,
    'epidemic_health_domestic':10,
    'government_policy_domestic':26,
    'default':                  8,
}

def build_event_dict_from_gdelt(row: pd.Series) -> dict:
    """Convert a GDELT row to a scoring engine event dict."""

    geo = str(row.get('ActionGeo_FullName', row.get('Actor1Geo_FullName', '')))
    country = str(row.get('ActionGeo_CountryCode', row.get('Actor1CountryCode', '')))

    goldstein = float(row.get('GoldsteinScale', 0)) if pd.notna(row.get('GoldsteinScale')) else 0
    if abs(goldstein) >= 8:
        severity = 'CRITICAL'
    elif abs(goldstein) >= 5:
        severity = 'HIGH'
    elif abs(goldstein) >= 3:
        severity = 'MEDIUM'
    else:
        severity = 'LOW'

    event_type = str(row.get('taxonomy_type', 'other'))
    duration_wks = DEFAULT_DURATION.get(event_type, DEFAULT_DURATION['default'])

    sql_date = str(row.get('SQLDATE', datetime.today().strftime('%Y%m%d')))
    # Convert GDELT YYYYMMDD to YYYY-MM-DD
    if len(sql_date) == 8 and sql_date.isdigit():
        sql_date = f"{sql_date[:4]}-{sql_date[4:6]}-{sql_date[6:8]}"

    return {
        "event_description": f"{row.get('Actor1Name', 'Unknown')} vs {row.get('Actor2Name', 'Unknown')}: {geo}",
        "event_type": event_type,
        "affected_geography": geo if geo and geo != 'nan' else country,
        "affected_commodity": None,
        "event_date": sql_date,
        "severity": severity,
        "expected_duration_weeks": duration_wks,
        "source_url": str(row.get('SOURCEURL', '')),
        "gdelt_event_code": str(row.get('EventCode', '')),
        "num_articles": int(row.get('NumArticles', 0)) if pd.notna(row.get('NumArticles')) else 0,
    }

def run_alerts(gdelt_file: str) -> list:
    """Run the alert engine on a GDELT daily file. Returns sorted alert list."""

    df = pd.read_csv(gdelt_file)
    print(f"Loaded {len(df)} GDELT events")

    relevant = filter_relevant_events(
        df,
        threshold=ALERT_THRESHOLD,
        require_business_context=True,
    )
    print(f"Events above relevance threshold ({ALERT_THRESHOLD}): {len(relevant)}")

    # Deduplicate: same event code + country should not be scored 100 times
    relevant = relevant.drop_duplicates(
        subset=['EventCode', 'ActionGeo_CountryCode', 'taxonomy_type']
    ).head(50)
    print(f"Unique events after dedup (cap 50): {len(relevant)}")

    alerts = []
    for _, row in relevant.iterrows():
        num_articles = int(row.get('NumArticles', 0)) if pd.notna(row.get('NumArticles')) else 0
        if num_articles < MIN_ARTICLES_FOR_DIGEST and not row_has_business_context(row):
            continue

        event_dict = build_event_dict_from_gdelt(row)

        if event_dict['event_type'] in ('other', 'unknown'):
            continue

        try:
            result = score_event(event_dict)
            p50_impact = result['key_numbers'].get('revenue_impact_P50_inr_cr', 0)

            if p50_impact >= MIN_IMPACT_INR_CR:
                alerts.append({
                    'event_description': event_dict['event_description'],
                    'event_type': event_dict['event_type'],
                    'geography': event_dict['affected_geography'],
                    'severity': event_dict['severity'],
                    'overall_risk_rating': result['overall_risk_rating'],
                    'p50_revenue_impact_inr_cr': p50_impact,
                    'p90_revenue_impact_inr_cr': result['key_numbers'].get('revenue_impact_P90_inr_cr', 0),
                    'p50_units_at_risk': result['key_numbers'].get('units_at_risk_P50', 0),
                    'msil_relevance_score': float(row.get('msil_relevance_score', 0)),
                    'num_articles': event_dict['num_articles'],
                    'source_url': event_dict['source_url'],
                    'gdelt_event_code': event_dict['gdelt_event_code'],
                })
        except Exception:
            pass

    alerts.sort(key=lambda x: x['p50_revenue_impact_inr_cr'], reverse=True)
    return alerts

def format_digest(alerts: list, date_str: str) -> str:
    """Format top alerts as a daily digest markdown."""
    lines = [
        f"# MSIL Supply Chain Risk Digest - {date_str}",
        f"*Generated by MSIL Intelligence System | {len(alerts)} alerts above Rs.100 Cr P50 impact threshold*",
        f"",
    ]

    if not alerts:
        lines.append("*No significant supply chain risk events detected today.*")
        return '\n'.join(lines)

    for i, a in enumerate(alerts[:5], 1):
        src = str(a['source_url'])
        src_display = (src[:80] + '...') if len(src) > 80 else src
        lines.extend([
            f"## Alert {i}: {a['overall_risk_rating']} - {a['event_type'].replace('_', ' ').title()}",
            f"**{a['event_description']}**",
            f"Geography: {a['geography']} | Severity: {a['severity']} | Articles: {a['num_articles']}",
            f"",
            f"| P50 Revenue Impact | P90 Revenue Impact | Units at Risk (P50) |",
            f"|-------------------|-------------------|---------------------|",
            f"| Rs.{a['p50_revenue_impact_inr_cr']} Cr | Rs.{a['p90_revenue_impact_inr_cr']} Cr | {a['p50_units_at_risk']:,.0f} |",
            f"",
            f"*Source: {src_display}*",
            f"",
        ])

    return '\n'.join(lines)

if __name__ == "__main__":
    gdelt_files = sorted(glob.glob(f"{ROOT}/05_Knowledge_Graph/raw_data/gdelt_daily/*.csv"))
    if not gdelt_files:
        print("No GDELT files found. Run 29_gdelt_daily.py first.")
        sys.exit(1)

    latest_file = gdelt_files[-1]
    date_str = datetime.today().strftime('%Y-%m-%d')

    print(f"Running alert engine on: {os.path.basename(latest_file)}")
    alerts = run_alerts(latest_file)

    print(f"\nAlerts generated: {len(alerts)}")

    out_dir = f"{ROOT}/05_Knowledge_Graph/processed/reports"
    os.makedirs(out_dir, exist_ok=True)
    out_json = f"{out_dir}/alerts_{date_str}.json"
    out_md   = f"{out_dir}/digest_{date_str}.md"

    with open(out_json, 'w') as f:
        json.dump(alerts, f, indent=2)

    digest = format_digest(alerts, date_str)
    with open(out_md, 'w') as f:
        f.write(digest)

    print(digest)
    print(f"\nSaved: {out_json}")
    print(f"Saved: {out_md}")
