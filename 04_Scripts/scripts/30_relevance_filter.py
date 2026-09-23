"""
Scores each GDELT event for MSIL supply chain relevance.
Outputs a ranked list of events above relevance threshold.

Relevance score = f(taxonomy_type, country_exposure, actor_type, goldstein, num_articles)
"""

import pandas as pd
import numpy as np
import sys
import os
from urllib.parse import urlparse

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

# Base relevance weight by taxonomy type for MSIL
TAXONOMY_WEIGHTS = {
    'armed_conflict':              0.85,
    'sanctions_export_control':    0.90,
    'commodity_price_shock':       0.95,
    'logistics_disruption':        0.80,
    'natural_disaster':            0.75,
    'regulatory_tax_change':       0.70,
    'labor_disruption':            0.75,
    'technology_shortage':         0.90,
    'currency_macro_shock':        0.80,
    'demand_shock':                0.85,
    'financial_credit_shock':      0.80,
    'company_specific_event':      0.70,
    'competitor_market_event':     0.65,
    'infrastructure_failure':      0.70,
    'agricultural_weather_domestic':0.65,
    'government_policy_domestic':  0.75,
    'cyber_data_event':            0.60,
    'social_reputational':         0.55,
    'epidemic_health_domestic':    0.85,
    'other':                       0.20,
    'unknown':                     0.10,
}

# Country exposure weight for MSIL supply chain
COUNTRY_EXPOSURE_WEIGHTS = {
    'IND': 1.00,
    'JPN': 0.90,
    'CHN': 0.85,
    'RUS': 0.80,
    'ZAF': 0.75,
    'IRN': 0.75,
    'SAU': 0.70,
    'THA': 0.70,
    'MYS': 0.65,
    'IDN': 0.65,
    'KOR': 0.65,
    'DEU': 0.60,
    'USA': 0.60,
    'CHL': 0.55,
    'COD': 0.55,
    'ARE': 0.55,
    'default': 0.30,
}

# GDELT is intentionally broad and can misclassify entertainment, local crime,
# and political commentary as supply-chain-relevant events. These controls keep
# the daily digest closer to MSIL decision-maker use.
LOW_SIGNAL_DOMAINS = {
    "deadline.com",
    "dailymail.com",
    "themarysue.com",
    "townhall.com",
    "pjmedia.com",
}

SUPPLY_CHAIN_CONTEXT_TERMS = {
    "auto", "automotive", "vehicle", "car", "factory", "plant", "production",
    "supplier", "supply", "shipment", "shipping", "port", "freight", "rail",
    "semiconductor", "chip", "steel", "aluminium", "aluminum", "copper",
    "crude", "oil", "gas", "lng", "cng", "lpg", "rubber", "battery",
    "tariff", "sanction", "export", "import", "strike", "logistics",
}

HIGH_IMPACT_EVENT_TYPES = {
    "armed_conflict",
    "sanctions_export_control",
    "commodity_price_shock",
    "logistics_disruption",
    "technology_shortage",
    "currency_macro_shock",
    "epidemic_health_domestic",
}


def _domain(source_url: str) -> str:
    try:
        host = urlparse(str(source_url)).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def row_has_business_context(row: pd.Series) -> bool:
    """Return True when a GDELT row has enough supply-chain/business context."""
    event_type = str(row.get("taxonomy_type", "unknown"))
    countries = [
        str(row.get("Actor1CountryCode", "")),
        str(row.get("Actor2CountryCode", "")),
        str(row.get("ActionGeo_CountryCode", "")),
    ]
    country_weight = max(
        COUNTRY_EXPOSURE_WEIGHTS.get(c, COUNTRY_EXPOSURE_WEIGHTS["default"])
        for c in countries
    )
    if event_type in HIGH_IMPACT_EVENT_TYPES and country_weight >= 0.70:
        return True

    text = " ".join(
        str(row.get(col, ""))
        for col in [
            "Actor1Name", "Actor2Name", "ActionGeo_FullName",
            "Actor1Geo_FullName", "Actor2Geo_FullName", "SOURCEURL",
        ]
    ).lower()
    return any(term in text for term in SUPPLY_CHAIN_CONTEXT_TERMS)

def score_event_relevance(row: pd.Series) -> float:
    """Score a single GDELT event row for MSIL relevance (0-1)."""

    tax_weight = TAXONOMY_WEIGHTS.get(row.get('taxonomy_type', 'unknown'), 0.10)

    countries = [
        str(row.get('Actor1CountryCode', '')),
        str(row.get('Actor2CountryCode', '')),
        str(row.get('ActionGeo_CountryCode', '')),
    ]
    country_weight = max(
        COUNTRY_EXPOSURE_WEIGHTS.get(c, COUNTRY_EXPOSURE_WEIGHTS['default'])
        for c in countries
    )

    articles = float(row.get('NumArticles', 1)) if pd.notna(row.get('NumArticles')) else 1
    signal_quality = min(np.log1p(articles) / np.log1p(100), 1.0)

    goldstein = float(row.get('GoldsteinScale', 0)) if pd.notna(row.get('GoldsteinScale')) else 0
    goldstein_weight = min(abs(goldstein) / 10.0, 1.0)

    relevance = (
        tax_weight * 0.40 +
        country_weight * 0.30 +
        signal_quality * 0.15 +
        goldstein_weight * 0.15
    )

    source_domain = _domain(row.get("SOURCEURL", ""))
    if source_domain in LOW_SIGNAL_DOMAINS:
        relevance *= 0.65
    if not row_has_business_context(row):
        relevance *= 0.70

    return round(relevance, 3)

def filter_relevant_events(
    df: pd.DataFrame,
    threshold: float = 0.50,
    require_business_context: bool = False,
) -> pd.DataFrame:
    """Apply relevance scoring and filter to events above threshold."""
    df = df.copy()
    df['msil_relevance_score'] = df.apply(score_event_relevance, axis=1)
    if require_business_context:
        df = df[df.apply(row_has_business_context, axis=1)].copy()
    relevant = df[df['msil_relevance_score'] >= threshold].copy()
    relevant = relevant.sort_values('msil_relevance_score', ascending=False)
    return relevant

if __name__ == "__main__":
    import os, glob
    gdelt_files = sorted(glob.glob(f"{ROOT}/05_Knowledge_Graph/raw_data/gdelt_daily/*.csv"))
    if not gdelt_files:
        print("No GDELT daily files found. Run 29_gdelt_daily.py first.")
    else:
        latest = gdelt_files[-1]
        df = pd.read_csv(latest)
        print(f"Loaded {len(df)} GDELT events from {os.path.basename(latest)}")

        relevant = filter_relevant_events(df, threshold=0.50)
        print(f"\nHigh-relevance events (score >= 0.50): {len(relevant)}")

        top20 = relevant.head(20)[['SQLDATE','Actor1Name','Actor2Name','taxonomy_type',
                                    'ActionGeo_CountryCode','NumArticles','GoldsteinScale',
                                    'msil_relevance_score','SOURCEURL']]
        print(top20.to_string(index=False))

        out = f"{ROOT}/05_Knowledge_Graph/processed/reports/gdelt_relevant_latest.csv"
        relevant.to_csv(out, index=False)
        print(f"\nSaved to {out}")
