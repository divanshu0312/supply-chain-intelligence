"""
Demand-side impact module — parallel to the supply-side REI/RSI engine.

Supply-side (Phase 3) propagates risk from materials → suppliers → plants → models.
Demand-side propagates risk from the customer end:
    credit availability / rural income / policy → demand drop → production curtailment.

This module is activated when event_type is one of:
    demand_shock, financial_credit_shock, agricultural_weather_domestic,
    government_policy_domestic, social_reputational, epidemic_health_domestic
"""

import pandas as pd
import numpy as np
import sys
import re

import os
ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from msil_constants import MSIL_MONTHLY_PRODUCTION_UNITS, MSIL_ANNUAL_REVENUE_INR_CR

# Demand-side event types
DEMAND_EVENT_TYPES = {
    'demand_shock',
    'financial_credit_shock',
    'agricultural_weather_domestic',
    'government_policy_domestic',
    'social_reputational',
    'epidemic_health_domestic',   # also has supply impact, but demand matters too
    'competitor_market_event',    # competitor recall/scandal → MSIL gains market share
    'commodity_price_shock',      # fuel/commodity price rise → higher running cost → lower demand
    'currency_macro_shock',       # INR depreciation / rate hike → affordability squeeze → lower demand
    # Section F: CNG infrastructure failure → CNG model demand drop
    'infrastructure_failure',     # CNG/gas station shortage → CNG model buyers switch to petrol
    # Section H: dealer network DMS cyber attack → retail throughput disruption
    'cyber_data_event',           # DMS attack disrupts dealer order booking/dispatch
    # Regulatory/tax change: GST hike/cut, import duty, scrappage policy → demand shift
    # Treated like government_policy_domestic but scoped to regulatory/compliance changes
    'regulatory_tax_change',
}

# Section F — CNG model share by name (approx. % of variant mix that is CNG)
# Source: MSIL annual reports FY2023-24; CNG share ~25% of overall volumes.
# Models with CNG variants and their approximate CNG-buyer fraction:
CNG_SENSITIVITY = {
    'Wagon R':    0.90,   # Wagon R CNG is highest-volume CNG model; dominant variant
    'Ertiga':     0.80,   # Ertiga CNG has very high take-rate in its segment
    'S-Presso':   0.85,   # S-Presso CNG is default trim for entry buyers
    'Eeco':       0.75,   # Eeco CNG widely used for commercial/fleet use
    'Alto':       0.55,   # Alto CNG significant but lower share than Wagon R
    'Celerio':    0.60,   # Celerio CNG has reasonable CNG take-rate
    'XL6':        0.50,   # XL6 CNG variant introduced FY2023
    'Brezza':     0.10,   # Limited CNG variant
    'default':    0.05,   # Non-CNG models minimally affected by CNG station shortage
}

# How sensitive each model's buyers are to fuel price increases
# (entry buyers are most sensitive; hybrid/SUV buyers less so)
FUEL_SENSITIVITY = {
    'Alto':         0.85,  # entry petrol, very price-sensitive buyers
    'S-Presso':     0.80,
    'Eeco':         0.70,
    'Wagon R':      0.65,
    'Swift':        0.60,
    'Dzire':        0.60,
    'Baleno':       0.45,
    'Brezza':       0.45,
    'Fronx':        0.35,
    'Ertiga':       0.40,
    'Grand Vitara': 0.25,  # strong Hybrid variant available
    'Jimny':        0.40,
    'XL6':          0.30,
    'Invicto':      0.10,  # strong hybrid — effectively insulated from petrol costs
    'Super Carry':  0.55,
    'default':      0.50,
}

# How sensitive each segment is to INR weakness (higher import content = more exposed)
MACRO_SENSITIVITY = {
    'Alto':         0.30,  # low import content
    'S-Presso':     0.30,
    'Eeco':         0.30,
    'Wagon R':      0.35,
    'Swift':        0.35,
    'Dzire':        0.35,
    'Baleno':       0.45,
    'Brezza':       0.45,
    'Fronx':        0.50,
    'Ertiga':       0.45,
    'Grand Vitara': 0.55,  # more imported components / semi-CBU
    'Jimny':        0.60,
    'XL6':          0.50,
    'Invicto':      0.65,  # rebadged Toyota, higher import content
    'Super Carry':  0.30,
    'default':      0.40,
}

PRICE_DROP_BLOCKERS = [
    'production cut', 'production cuts', 'cut production', 'cuts production',
    'output cut', 'output cuts', 'cut output', 'cuts output',
    'supply cut', 'supply cuts', 'cut supply', 'cuts supply',
    'gas supply cut', 'oil supply cut', 'export cut', 'export cuts',
    'reduced production', 'reduced output', 'reduced supply',
    'production reduced', 'output reduced', 'supply reduced',
    'supply threat', 'supply shortage', 'supply disruption',
]

PRICE_DROP_DIRECT_PHRASES = [
    'price cut', 'prices are cut', 'prices cut', 'fuel price cut',
    'petrol price cut', 'diesel price cut', 'fuel prices are cut',
    'petrol prices are cut', 'diesel prices are cut',
    'cheap fuel', 'cheaper fuel', 'cheap petrol', 'cheap diesel',
    'cheap crude', 'cheap oil', 'fuel relief', 'petrol relief',
    'diesel relief', 'negative oil price', 'negative crude price',
]

PRICE_DROP_CONTEXT_PATTERNS = [
    r'\b(?:price|prices|cost|costs|tariff|tariffs|freight rate|freight rates)\s+'
    r'(?:crash(?:ed|es|ing)?|drop(?:ped|s|ping)?|fall(?:s|ing)?|fell|fallen|'
    r'collapse(?:d|s|ing)?|declin(?:e|ed|es|ing)|plung(?:e|ed|es|ing)|'
    r'slump(?:ed|s|ing)|eas(?:e|ed|es|ing)|lower(?:ed|s|ing)?|'
    r'reduc(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|slash(?:ed|es|ing)|'
    r'cut(?:s|ting)?)\b',
    r'\b(?:petrol|diesel|fuel|crude|oil|gasoline|steel|aluminium|aluminum|'
    r'copper|rubber|lithium|cobalt|palladium|natural gas)\s+'
    r'(?:futures|benchmarks|contracts|markets|rates)?\s*'
    r'(?:price|prices|cost|costs)?\s*'
    r'(?:crash(?:ed|es|ing)?|drop(?:ped|s|ping)?|fall(?:s|ing)?|fell|fallen|'
    r'collapse(?:d|s|ing)?|declin(?:e|ed|es|ing)|plung(?:e|ed|es|ing)|'
    r'slump(?:ed|s|ing)|eas(?:e|ed|es|ing)|lower(?:ed|s|ing)?|'
    r'reduc(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|retreat(?:s|ed|ing)?|'
    r'slip(?:s|ped|ping)?|slash(?:ed|es|ing)|'
    r'cut(?:s|ting)?|cheap(?:er|ened)?)\b',
    r'\b(?:crash(?:ed)?|drop(?:ped)?|fall(?:en)?|fell|collapse(?:d)?|'
    r'declin(?:ed|e)|plunged|slumped|eased|lowered|reduced|decreased|'
    r'slashed|cut)\s+(?:in|of|for)\s+'
    r'(?:price|prices|cost|costs|petrol|diesel|fuel|crude|oil|steel|commodity|input)\b',
    r'\b(?:falling|lower|lowered|reduced|cheaper|declining|slumping|easing|'
    r'crashing|dropping|slashed)\s+'
    r'(?:petrol|diesel|fuel|crude|oil|gasoline|steel|aluminium|aluminum|'
    r'copper|rubber|lithium|cobalt|palladium|natural gas)?\s*'
    r'(?:price|prices|cost|costs)\b',
    r'\b(?:price|prices|cost|costs|petrol|diesel|fuel|crude|oil|steel).{0,40}'
    r'\b(?:down|lower|cheaper|reduced|decreased|cut|slashed)\b',
    r'\b(?:cut|reduced|lowered|slashed)\s+by\s+(?:rs\.?|₹|inr|\d).{0,30}'
    r'(?:per\s+litre|per\s+liter|fuel|petrol|diesel|price|prices)?\b',
    r'\b(?:rs\.?|₹|inr)\s*\d+(?:\.\d+)?\s*(?:per\s+litre|per\s+liter)?\s+'
    r'(?:cut|reduction|drop|decrease)\b',
    r'\b(?:crash|crashed|falls|fell|drops|dropped|down)\s+to\s+\$?\d+(?:\.\d+)?'
    r'\s*(?:/barrel|per barrel)?\b',
]

def _event_type(event_obj) -> str:
    if isinstance(event_obj, dict):
        return str(event_obj.get('event_type', '') or '')
    return str(getattr(event_obj, 'event_type', '') or '')


def _event_text(event_obj) -> str:
    if isinstance(event_obj, dict):
        return str(
            event_obj.get('event_description')
            or event_obj.get('description')
            or ''
        ).lower()
    return str(
        getattr(event_obj, 'event_description', None)
        or getattr(event_obj, 'description', '')
        or ''
    ).lower()


def _is_price_crash(event_obj) -> bool:
    """Returns True if the event description indicates a price DECREASE (not a spike)."""
    desc = _event_text(event_obj)
    if any(blocker in desc for blocker in PRICE_DROP_BLOCKERS):
        return False
    if any(phrase in desc for phrase in PRICE_DROP_DIRECT_PHRASES):
        return True
    return any(re.search(pattern, desc) for pattern in PRICE_DROP_CONTEXT_PATTERNS)

def _is_petroleum_shock(event_obj) -> bool:
    """True if this commodity_price_shock is specifically about petroleum/fuel."""
    if _event_type(event_obj) != 'commodity_price_shock':
        return False
    commodity = str(
        event_obj.get('affected_commodity', '') if isinstance(event_obj, dict)
        else getattr(event_obj, 'affected_commodity', '')
        or ''
    ).lower()
    desc = _event_text(event_obj)
    fuel_terms = ['petroleum', 'petrol', 'crude', 'fuel', 'diesel', 'oil', 'energy']
    return any(t in commodity or t in desc for t in fuel_terms)

# Keywords for social_reputational direction detection
POSITIVE_SOCIAL_KEYWORDS = [
    'award', 'win', 'won', 'top', 'best', 'rating improved', 'safety rating',
    'quality award', 'jd power', 'customer satisfaction', 'praised', 'celebrated',
    'recognition', 'milestone', 'record sales', 'market share gain',
]
NEGATIVE_SOCIAL_KEYWORDS = [
    'recall', 'scandal', 'lawsuit', 'death', 'accident', 'safety concern',
    'negative', 'criticism', 'boycott', 'protest', 'rating fell', 'poor',
    'defect', 'fire', 'crash', 'injury', 'fraud', 'investigation',
]

def detect_social_sentiment(event_obj) -> str:
    if _event_type(event_obj) != 'social_reputational':
        return 'negative'
    desc = _event_text(event_obj)
    pos_hits = sum(1 for kw in POSITIVE_SOCIAL_KEYWORDS if kw in desc)
    neg_hits = sum(1 for kw in NEGATIVE_SOCIAL_KEYWORDS if kw in desc)
    return 'positive' if pos_hits > neg_hits else 'negative'

# Keywords for competitor_market_event direction detection
# Positive = competitor suffers (recall, scandal) → MSIL gains
# Negative = competitor launches strong product → MSIL loses share
POSITIVE_COMPETITOR_KEYWORDS = [
    'recall', 'defect', 'scandal', 'accident', 'fire', 'injury', 'lawsuit',
    'safety issue', 'plant shutdown', 'strike', 'investigation', 'ban',
    'delayed', 'delay', 'delays', 'shortage', 'shortages', 'disrupt',
    'disruption', 'shutdown', 'inventory shortage', 'dealer inventory shortage',
    'quality issue',
    # Market exit — competitor leaving creates demand opportunity for MSIL
    'exit', 'exits', 'exiting', 'exited', 'exits market', 'exit market',
    'discontinued', 'discontinue', 'discontinues', 'market exit', 'leaves market',
    'withdraws', 'withdrawn', 'wind down', 'pulled out', 'closing down', 'cease',
    'ceases', 'shut down india', 'halt', 'waiting list', 'long wait',
    # Labour/supply disruption at competitor
    'labour dispute', 'labor dispute', 'labour unrest', 'labor unrest',
    'constrained', 'constraint', 'constrain', 'production halt', 'production cut',
    'waiting period', 'long waiting', 'supply gap',
]
NEGATIVE_COMPETITOR_KEYWORDS = [
    'launch', 'launched', 'new model', 'strong sales', 'record', 'market share gain',
    'cuts price', 'price cut', 'festive', 'dominates', 'overtakes',
]

def detect_competitor_sentiment(event_obj) -> str:
    if _event_type(event_obj) != 'competitor_market_event':
        return 'negative'
    desc = _event_text(event_obj)
    pos_hits = sum(1 for kw in POSITIVE_COMPETITOR_KEYWORDS if kw in desc)
    neg_hits = sum(1 for kw in NEGATIVE_COMPETITOR_KEYWORDS if kw in desc)
    return 'positive' if pos_hits > neg_hits else 'negative'

# Model segment → rural exposure (rural models more exposed to agricultural/credit events)
RURAL_EXPOSURE = {
    'Alto':          0.55,
    'S-Presso':      0.50,
    'Eeco':          0.60,
    'Wagon R':       0.35,
    'Swift':         0.20,
    'Dzire':         0.20,
    'Baleno':        0.10,
    'Brezza':        0.15,
    'Grand Vitara':  0.05,
    'Jimny':         0.05,
    'Fronx':         0.10,
    'Ertiga':        0.25,
    'XL6':           0.10,
    'Invicto':       0.02,
    'Super Carry':   0.45,
    'default':       0.20,
}

# Auto loan penetration by segment (higher = more sensitive to credit shocks)
LOAN_PENETRATION = {
    'entry':   0.80,   # Alto, S-Presso — largely financed
    'mid':     0.72,   # Swift, Dzire, Wagon R
    'premium': 0.60,   # Baleno, Brezza, Grand Vitara
    'suv':     0.55,
    'default': 0.70,
}

SEGMENT_MAP = {
    'Alto': 'entry', 'S-Presso': 'entry', 'Eeco': 'entry',
    'Wagon R': 'mid', 'Swift': 'mid', 'Dzire': 'mid', 'Ertiga': 'mid',
    'Baleno': 'premium', 'Brezza': 'premium', 'Fronx': 'premium',
    'Grand Vitara': 'suv', 'Jimny': 'suv', 'XL6': 'suv', 'Invicto': 'suv',
    'Super Carry': 'mid',
}

CANONICAL_MODEL_NAMES = {
    'Alto', 'S-Presso', 'Wagon R', 'Celerio', 'Ignis', 'Swift', 'Baleno',
    'Dzire', 'Eeco', 'Brezza', 'Ertiga', 'Fronx', 'Grand Vitara', 'Jimny',
    'XL6', 'Invicto', 'Super Carry', 'Ciaz', 'S-Cross', 'e Vitara',
    'Victoris',
}

MODEL_ALIASES = {
    'wagonr': 'Wagon R',
    'wagon r': 'Wagon R',
    'new wagonr': 'Wagon R',
    'old wagonr': 'Wagon R',
    'vitara brezza': 'Brezza',
    'omni': 'Eeco',
    'eeco': 'Eeco',
    'e vitara': 'e Vitara',
}

DROP_MODEL_TOKENS = {
    '', 'oem model', 'oem models', 'model', 'models', 'new model line-up',
}

def _clean_model_token(token: str) -> str:
    t = str(token or "").replace("\n", " ").replace("*", " ")
    t = re.sub(r"\s+", " ", t).strip(" ,")
    t = re.sub(r"^(new|old)\s+", "", t, flags=re.I).strip()
    key = t.lower().replace("-", " ").strip()
    key = re.sub(r"\s+", " ", key)
    if key in DROP_MODEL_TOKENS:
        return ""
    if key in MODEL_ALIASES:
        return MODEL_ALIASES[key]
    for canonical in CANONICAL_MODEL_NAMES:
        if key == canonical.lower().replace("-", " "):
            return canonical
    return t if t in CANONICAL_MODEL_NAMES else ""

def normalize_model_volumes(model_volumes: dict) -> dict:
    """
    KG model nodes sometimes contain grouped labels like
    'WagonR, Celerio, Ignis, Swift, Baleno, OEM Model'. Split them into
    clean vehicle model names and aggregate volume so the UI does not show
    repeated group rows.
    """
    normalized = {}
    for raw_name, raw_volume in (model_volumes or {}).items():
        try:
            volume = float(raw_volume)
        except Exception:
            volume = 10000.0
        parts = [p.strip() for p in re.split(r",|/|\n", str(raw_name or "")) if p.strip()]
        models = []
        for part in parts or [raw_name]:
            clean = _clean_model_token(part)
            if clean and clean not in models:
                models.append(clean)
        if not models:
            continue
        share = volume / len(models)
        for model in models:
            normalized[model] = normalized.get(model, 0.0) + share
    return normalized

# ── Positive policy keyword detection ────────────────────────────────────
# These keywords indicate the policy HELPS demand (GST cut, EV subsidy, loan relaxation)
# Matched against event_description (case-insensitive)
POSITIVE_POLICY_KEYWORDS = [
    "reduction", "reduce", "cut", "cuts", "decrease", "lower", "waiver", "waive",
    "subsidy", "subsidies", "incentive", "rebate", "relaxation", "relax",
    "exemption", "exempt", "boost", "increase demand", "stimulus", "support",
    "scrap", "scrappage", "gst cut", "gst reduction", "tax cut", "tax reduction",
    "tax reduced", "income tax reduced", "income tax", "zero tax", "tax to zero",
    "emi reduction", "loan relaxation", "rate cut", "repo rate cut",
    # Additional positive policy indicators
    "eliminates", "eliminate", "elimination", "removal", "removed", "zero tariff",
    "tariff-free", "tariff free", "free trade", "trade deal", "trade agreement",
    "extended", "extension", "extend", "continues", "continued", "scheme extended",
    "access", "formal credit", "credit access", "vehicle loan", "rural credit",
    "kisan", "enhanced", "doubled", "increased allocation", "budget boost",
    "approved", "awarded", "pli", "production linked",
]

NEGATIVE_POLICY_KEYWORDS = [
    "increase", "hike", "raised", "additional", "levy", "surcharge", "penalty",
    "tighter", "tighten", "stricter", "norm", "compliance", "mandatory",
    "ban", "phase out", "phase-out", "restrict", "restriction",
    "withdraws", "withdraw", "withdrawn", "withdrawal", "abolish", "abolishes",
    "abolished", "ends subsidy", "end subsidy", "scraps subsidy", "removes subsidy",
    "revokes", "revoke", "cancelled", "cancels", "suspend", "suspended",
]

UNCERTAIN_POLICY_KEYWORDS = [
    "debate", "debated", "disputed", "uncertain", "uncertainty", "concern",
    "concerns", "fear", "fears", "mixed reaction", "mixed reactions",
    "under review", "trial phase", "status quo", "not confirmed",
    "no conclusive", "inconclusive", "may affect", "could affect",
    "e20", "ethanol", "ethanol blending", "ethanol-blended",
    "blended petrol", "mileage loss", "engine concern", "engine concerns",
]

POSITIVE_AGRI_KEYWORDS = [
    "good monsoon", "excellent monsoon", "above normal monsoon", "above-normal monsoon",
    "bumper crop", "crop income", "farm income", "rural income improve",
    "rural demand improve", "harvest strong", "higher msp", "msp increase",
    # Additional positive rural signals
    "mgnregs", "rural wages", "rural wage", "wages rise", "wage income", "wage boost",
    "rural income rise", "rural income grow", "rural income boost", "rural consumption",
    "bumper harvest", "record harvest", "good harvest", "record kharif", "bumper kharif",
    "above average harvest", "above average crop", "rural employment",
    "kisan credit", "mspin", "rural purchasing", "farm wages",
    # NOTE: "normal monsoon" removed — substring-matches "below-normal monsoon"
]

NEGATIVE_AGRI_KEYWORDS = [
    "drought", "deficit monsoon", "poor monsoon", "crop failure", "flood",
    "unseasonal rain", "rural distress", "farm income fall", "weak harvest",
    "below-normal monsoon", "below normal monsoon", "30% below", "20% below",
    "deficient monsoon", "sub-normal monsoon",
]


def detect_agri_sentiment(event_obj) -> str:
    if _event_type(event_obj) != 'agricultural_weather_domestic':
        return 'negative'
    desc = _event_text(event_obj)
    pos_hits = sum(1 for kw in POSITIVE_AGRI_KEYWORDS if kw in desc)
    neg_hits = sum(1 for kw in NEGATIVE_AGRI_KEYWORDS if kw in desc)
    return 'positive' if pos_hits > neg_hits else 'negative'

POSITIVE_CREDIT_KEYWORDS = [
    'rate cut', 'rate cuts', 'repo rate cut', 'cut repo', 'repo cut', 'cuts repo',
    'emi reduction', 'emi drops', 'emi drop', 'emi reduces', 'reduces emi',
    'lower emi', 'lowering emi', 'loan cheaper', 'cheaper loan', 'easy credit',
    'credit easing', 'credit availability improves', 'liquidity injection',
    'stimulus', 'credit stimulus', 'relaxation', 'repo reduces', 'rate reduces',
    'rate reduced', 'reducing emi', 'cut interest', 'rate slashed', 'bps cut',
]

POSITIVE_DEMAND_KEYWORDS = [
    'surge', 'surges', 'boost', 'boosts', 'jump', 'jumps',
    'growing', 'grow', 'growth', 'beats', 'beat', 'record', 'record high',
    'strong demand', 'demand recovery', 'recovery', 'revival', 'revives',
    'confidence', 'positive', 'festive', 'diwali', 'navratri', 'season',
    'high', 'multi-year high', 'upgrades', 'upgraded', 'better than expected',
    'optimistic', 'uptick', 'upswing',
]

NEGATIVE_DEMAND_KEYWORDS = [
    'collapse', 'crash', 'fall', 'falls', 'drop', 'drops', 'decline', 'declines',
    'slowdown', 'contraction', 'recession', 'unemployment', 'job loss',
    'lockdown', 'restriction', 'inflation squeeze', 'affordability', 'crisis',
    'deficit', 'negative', 'below', 'weak', 'cautious',
    'contracts', 'contracting', 'deferred', 'deferrals', 'deferral',
    'slows', 'slowing', 'weakness', 'suppressed', 'squeezed',
]


def detect_credit_sentiment(event_obj) -> str:
    """
    Returns 'positive' for credit-easing events (rate cuts, EMI drops) and
    'negative' for credit-tightening events (rate hikes, NBFC crisis).
    """
    if _event_type(event_obj) != 'financial_credit_shock':
        return 'negative'
    desc = _event_text(event_obj)
    pos_hits = sum(1 for kw in POSITIVE_CREDIT_KEYWORDS if kw in desc)
    # Negative keywords are things like "hike", "crisis", "squeeze", "default"
    neg_kws = ['hike', 'hiked', 'crisis', 'squeeze', 'default', 'npa', 'il&fs',
               'bankrupt', 'collapse', 'tight', 'tighten', 'restrict', 'nbfc crisis',
               'rises', 'rise', 'increases', 'increased', 'increase', 'higher rate']
    neg_hits = sum(1 for kw in neg_kws if kw in desc)
    return 'positive' if pos_hits > neg_hits else 'negative'


def detect_demand_sentiment(event_obj) -> str:
    """
    Returns 'positive' for demand-boosting shock events (GDP boom, festive season,
    consumer confidence surge) and 'negative' for demand-suppressing shocks.
    """
    if _event_type(event_obj) != 'demand_shock':
        return 'negative'
    desc = _event_text(event_obj)
    pos_hits = sum(1 for kw in POSITIVE_DEMAND_KEYWORDS if kw in desc)
    neg_hits = sum(1 for kw in NEGATIVE_DEMAND_KEYWORDS if kw in desc)
    return 'positive' if pos_hits > neg_hits else 'negative'


def detect_policy_sentiment(event_obj) -> str:
    """
    Returns 'positive', 'negative', or 'neutral' for a government_policy event.
    Checks event_description first (most specific). Unconfirmed/debated policy
    news is kept neutral so the system does not invent a positive or negative
    demand impact before evidence is firm.
    """
    if _event_type(event_obj) not in {'government_policy_domestic', 'regulatory_tax_change'}:
        return 'negative'

    desc = _event_text(event_obj)
    
    pos_hits = sum(1 for kw in POSITIVE_POLICY_KEYWORDS if kw in desc)
    neg_hits = sum(1 for kw in NEGATIVE_POLICY_KEYWORDS if kw in desc)
    uncertain_hits = sum(1 for kw in UNCERTAIN_POLICY_KEYWORDS if kw in desc)

    if pos_hits > neg_hits:
        return 'positive'
    elif neg_hits > 0 and uncertain_hits == 0:
        return 'negative'
    elif uncertain_hits > 0:
        return 'neutral'
    else:
        return 'negative'   # default conservative


def policy_segment_multiplier(event_obj, model_name: str) -> float:
    """Target policy effects to the segments named in the event description."""
    desc = _event_text(event_obj)
    segment = SEGMENT_MAP.get(model_name, 'default')

    small_car_terms = ["small car", "small cars", "entry", "hatchback", "compact"]
    suv_terms = ["suv", "utility vehicle", "cess"]
    ev_terms = ["ev", "electric", "hybrid", "battery"]
    mass_income_terms = ["income tax", "salary", "12 lakh", "12 lac", "middle class", "less than 12"]

    if any(term in desc for term in small_car_terms):
        return {'entry': 1.45, 'mid': 1.15, 'premium': 0.70, 'suv': 0.35, 'default': 0.80}.get(segment, 0.80)
    if any(term in desc for term in mass_income_terms):
        return {'entry': 1.35, 'mid': 1.25, 'premium': 0.75, 'suv': 0.45, 'default': 0.90}.get(segment, 0.90)
    if any(term in desc for term in suv_terms):
        return {'entry': 0.20, 'mid': 0.35, 'premium': 0.80, 'suv': 1.35, 'default': 0.70}.get(segment, 0.70)
    if any(term in desc for term in ev_terms):
        model = model_name.lower()
        if any(term in model for term in ["grand vitara", "invicto", "ev", "hybrid"]):
            return 1.35
        return 0.35
    return 1.0


def compute_demand_impact(event_obj, model_volumes: dict) -> dict:
    """
    Returns demand-side impact per model and overall.

    model_volumes: {model_name: avg_monthly_units}
    Model volumes are normalized to sum to MSIL_MONTHLY_PRODUCTION_UNITS to prevent
    default 10k-per-model inflation when KG nodes lack actual volume data.
    """
    if event_obj.event_type not in DEMAND_EVENT_TYPES:
        return {'applicable': False, 'demand_impact_score': 0.0, 'model_impacts': {}}

    severity = event_obj.severity_score
    duration_months = event_obj.expected_duration_weeks / 4.33

    # Normalize volumes to real MSIL monthly total
    model_volumes = normalize_model_volumes(model_volumes)
    cleaned = {}
    for model_name, v in model_volumes.items():
        if isinstance(v, str):
            try:
                v = float(v)
            except Exception:
                v = 10000
        cleaned[model_name] = float(v) if v else 10000

    raw_total = sum(cleaned.values())
    scale = MSIL_MONTHLY_PRODUCTION_UNITS / max(raw_total, 1)
    normalized_volumes = {m: v * scale for m, v in cleaned.items()}

    model_impacts = {}
    total_units_at_risk = 0

    for model_name, monthly_units in normalized_volumes.items():

        if event_obj.event_type == 'financial_credit_shock':
            segment = SEGMENT_MAP.get(model_name, 'default')
            loan_pen = LOAN_PENETRATION.get(segment, LOAN_PENETRATION['default'])
            credit_sentiment = detect_credit_sentiment(event_obj)
            if credit_sentiment == 'positive':
                # Rate cut / credit easing → lower EMI → demand stimulus (negative = demand gain)
                base_impact = -(severity * loan_pen * 0.25)
            else:
                # Credit squeeze / rate hike → higher EMI → demand suppression
                base_impact = severity * loan_pen * 0.30

        elif event_obj.event_type == 'agricultural_weather_domestic':
            rural_exp = RURAL_EXPOSURE.get(model_name, RURAL_EXPOSURE['default'])
            base_impact = severity * rural_exp * 0.7
            if detect_agri_sentiment(event_obj) == 'positive':
                base_impact = -base_impact

        elif event_obj.event_type == 'demand_shock':
            rural_exp = RURAL_EXPOSURE.get(model_name, RURAL_EXPOSURE['default'])
            demand_sentiment = detect_demand_sentiment(event_obj)
            if demand_sentiment == 'positive':
                # GDP boom, festive surge, confidence revival → demand gain
                base_impact = -(severity * (0.2 + rural_exp * 0.2))
            else:
                base_impact = severity * (0.4 + rural_exp * 0.4)

        elif event_obj.event_type == 'government_policy_domestic':
            policy_sentiment = detect_policy_sentiment(event_obj)
            segment_multiplier = policy_segment_multiplier(event_obj, model_name)
            if policy_sentiment == 'positive':
                # Positive policy (GST cut, EV subsidy, loan relaxation) → demand INCREASE
                # Use negative base_impact so units_at_risk is negative (= demand gain)
                base_impact = -(severity * 0.3 * segment_multiplier)
            elif policy_sentiment == 'neutral':
                base_impact = 0.0
            else:
                base_impact = severity * 0.3 * segment_multiplier

        elif event_obj.event_type == 'social_reputational':
            social_sentiment = detect_social_sentiment(event_obj)
            if social_sentiment == 'positive':
                base_impact = -(severity * 0.12)   # Positive brand news → modest demand uplift
            else:
                base_impact = severity * 0.25       # Scandal/safety → demand loss

        elif event_obj.event_type == 'competitor_market_event':
            comp_sentiment = detect_competitor_sentiment(event_obj)
            if comp_sentiment == 'positive':
                # Competitor suffers → MSIL captures displaced demand
                # MSIL market share ~41% → gains fraction of displaced competitor demand
                base_impact = -(severity * 0.15)   # Negative = demand gain for MSIL
            else:
                # Strong competitor launch → MSIL loses market share
                base_impact = severity * 0.10       # Modest negative demand impact

        elif event_obj.event_type == 'epidemic_health_domestic':
            base_impact = severity * 0.85

        elif event_obj.event_type == 'commodity_price_shock':
            if _is_petroleum_shock(event_obj):
                fuel_sens = FUEL_SENSITIVITY.get(model_name, FUEL_SENSITIVITY['default'])
                if _is_price_crash(event_obj):
                    # Fuel price crash → lower running costs → more buyers can afford vehicles
                    # Especially benefits entry/mass market buyers. Negative base_impact = demand gain.
                    # 0.20 multiplier: price crash effect on demand is slightly smaller than spike
                    # (buyers anchor to current price, not windfall savings)
                    base_impact = -(severity * fuel_sens * 0.20)
                else:
                    # Fuel price spike → higher running cost → buyers delay / downsize
                    base_impact = severity * fuel_sens * 0.25
            else:
                if _is_price_crash(event_obj):
                    # Steel/rubber/aluminium crash → MSIL cost savings → modest positive signal
                    base_impact = -(severity * 0.04)
                else:
                    # Non-fuel commodity shock → cost pass-through to margin, minimal demand effect
                    base_impact = severity * 0.08

        elif event_obj.event_type == 'currency_macro_shock':
            macro_sens = MACRO_SENSITIVITY.get(model_name, MACRO_SENSITIVITY['default'])
            _cur_desc = (getattr(event_obj, 'event_description', '') or '').lower()
            _positive_currency_terms = [
                'inr stable', 'inr strengthens', 'inr appreciates', 'rupee stable',
                'rupee strengthens', 'rupee appreciates', 'forex reserve', 'yen weakens',
                'yen weak', 'jpy weakens', 'jpy deprecia', 'cheap yen', 'weak yen',
                'dollar cheap', 'dollar weakens', 'usd weak', 'import costs fall',
                'import cost fall', 'import cost reduces', 'royalty cost fall',
            ]
            if any(t in _cur_desc for t in _positive_currency_terms):
                # INR stable/strong or yen weak → lower import costs → positive for MSIL
                base_impact = -(severity * macro_sens * 0.10)
            else:
                # INR depreciation → imported component costs rise → vehicle prices rise
                # → affordability squeeze → lower demand, especially in premium segments
                base_impact = severity * macro_sens * 0.20

        elif event_obj.event_type == 'infrastructure_failure':
            # Section F: CNG station / gas pipeline failure reduces CNG model demand.
            # Buyers anticipate fuelling difficulty and switch to petrol alternatives.
            # Guard: only apply if the event is CNG/gas-related (not power grid failure).
            desc = (getattr(event_obj, 'event_description', '') or '').lower()
            cng_terms = ['cng', 'gas', 'lng', 'png', 'pipeline', 'fuel station', 'petrol pump']
            if any(t in desc for t in cng_terms):
                cng_sens = CNG_SENSITIVITY.get(model_name, CNG_SENSITIVITY['default'])
                base_impact = severity * cng_sens * 0.30
            else:
                base_impact = 0.0   # Power/water infra failure → supply impact only, no demand shift

        elif event_obj.event_type == 'regulatory_tax_change':
            # Regulatory/tax changes affect demand through price and affordability channels.
            # Uses same sentiment detection as government_policy_domestic:
            # GST cut / scrappage scheme → positive; GST hike / BS compliance levy → negative.
            policy_sentiment = detect_policy_sentiment(event_obj)
            segment_multiplier = policy_segment_multiplier(event_obj, model_name)
            if policy_sentiment == 'positive':
                base_impact = -(severity * 0.25 * segment_multiplier)  # demand gain
            elif policy_sentiment == 'neutral':
                base_impact = 0.0
            else:
                base_impact = severity * 0.25 * segment_multiplier     # demand loss

        elif event_obj.event_type == 'cyber_data_event':
            # Section H: Dealer Management System (DMS) cyber attack.
            # MSIL's 3,500+ dealers use centralized DMS for order booking, billing, dispatch.
            # A national-level cyber incident (ransomware, IT outage) disrupts retail throughput.
            # Precedent: 2024 CDK Global cyber attack shut down thousands of US dealer DMS systems.
            # Impact is roughly uniform across segments (~20% retail throughput loss during outage).
            base_impact = severity * 0.20

        else:
            base_impact = severity * 0.2

        units_at_risk = monthly_units * base_impact * duration_months
        total_units_at_risk += units_at_risk

        model_impacts[model_name] = {
            'demand_impact_score': round(base_impact, 3),
            'monthly_units_base': monthly_units,
            'units_at_risk': round(units_at_risk),
        }

    total_demand_score = min(severity * 0.85, 1.0)
    avg_rev_per_unit = (MSIL_ANNUAL_REVENUE_INR_CR * 1e7) / (MSIL_MONTHLY_PRODUCTION_UNITS * 12)
    revenue_at_risk_inr_cr = (total_units_at_risk * avg_rev_per_unit) / 1e7

    # Detect if this is a net-positive demand event
    is_positive_demand = total_units_at_risk < 0

    result = {
        'applicable': True,
        'event_type': event_obj.event_type,
        'demand_impact_score': round(total_demand_score, 3),
        'duration_months': round(duration_months, 1),
        'model_impacts': model_impacts,
    }

    if is_positive_demand:
        # Positive event: report as demand uplift opportunity
        units_uplift = abs(round(total_units_at_risk))
        revenue_uplift_inr_cr = round(abs(revenue_at_risk_inr_cr), 1)
        result.update({
            'total_units_at_risk': 0,
            'revenue_at_risk_inr_cr': 0.0,
            'demand_direction': 'positive',
            'demand_uplift_units': units_uplift,
            'demand_uplift_revenue_inr_cr': revenue_uplift_inr_cr,
            'demand_opportunity_note': (
                f"This event is expected to INCREASE vehicle demand for MSIL. "
                f"Estimated uplift: ~{units_uplift:,} additional vehicles over "
                f"{round(duration_months, 1)} months, worth ~₹{revenue_uplift_inr_cr} Crore in additional revenue."
            ),
        })
    else:
        result.update({
            'total_units_at_risk': round(total_units_at_risk),
            'revenue_at_risk_inr_cr': round(revenue_at_risk_inr_cr, 1),
            'demand_direction': 'negative',
        })

    return result
