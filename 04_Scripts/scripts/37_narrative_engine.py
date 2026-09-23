"""
Narrative Engine — converts scoring engine JSON into board-ready prose.

Primary:  Google Gemini API (default chain: gemini-2.5-flash → gemini-2.0-flash → gemini-2.0-flash-lite)
          Set env var: export GOOGLE_API_KEY="AIza..."
Fallback: Deterministic template engine (no API, always works)

Output dict keys (same in both modes — Task D uses these):
  executive_summary, impact_assessment, mitigation_recommendations,
  watchlist, confidence_disclosure, generated_at, engine
"""

import json
import os
import re
import sys
import signal
import hashlib
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from env_loader import load_project_env
load_project_env(ROOT)

_KG_SIZE_CACHE: dict = {}

def _get_kg_size() -> tuple:
    """Return (n_nodes, n_edges) from the KG pickle. Cached after first load."""
    if _KG_SIZE_CACHE:
        return _KG_SIZE_CACHE["nodes"], _KG_SIZE_CACHE["edges"]
    try:
        import pickle
        kg_path = os.path.join(ROOT, "05_Knowledge_Graph", "kg", "msil_supply_chain_kg.pkl")
        with open(kg_path, "rb") as f:
            G = pickle.load(f)
        _KG_SIZE_CACHE["nodes"] = G.number_of_nodes()
        _KG_SIZE_CACHE["edges"] = G.number_of_edges()
    except Exception:
        _KG_SIZE_CACHE["nodes"] = 0
        _KG_SIZE_CACHE["edges"] = 0
    return _KG_SIZE_CACHE["nodes"], _KG_SIZE_CACHE["edges"]

# ============================================================
# SHARED CONSTANTS
# ============================================================

EVENT_TYPE_LABELS = {
    "armed_conflict":               "armed conflict",
    "sanctions_export_control":     "sanctions or export controls",
    "commodity_price_shock":        "commodity price shock",
    "logistics_disruption":         "logistics disruption",
    "natural_disaster":             "natural disaster",
    "regulatory_tax_change":        "regulatory or tax change",
    "labor_disruption":             "labour disruption",
    "technology_shortage":          "technology or semiconductor shortage",
    "currency_macro_shock":         "currency or macroeconomic shock",
    "demand_shock":                 "demand-side shock",
    "financial_credit_shock":       "financial or credit market shock",
    "company_specific_event":       "company-specific operational event",
    "competitor_market_event":      "competitor market event",
    "infrastructure_failure":       "infrastructure failure",
    "agricultural_weather_domestic":"agricultural or weather event",
    "government_policy_domestic":   "domestic government policy change",
    "cyber_data_event":             "cyber or data security event",
    "social_reputational":          "social or reputational event",
    "epidemic_health_domestic":     "epidemic or health crisis",
}

MATERIAL_LABELS = {
    # Short commodity IDs (from event input)
    "crude_oil": "crude oil", "aluminium": "aluminium",
    "copper": "copper", "steel": "steel", "natural_gas": "natural gas",
    "zinc": "zinc", "palladium": "palladium", "platinum": "platinum",
    "rubber": "rubber", "lithium": "lithium", "cobalt": "cobalt",
    "semiconductor": "semiconductors", "nickel": "nickel",
    # Full KG node IDs (from scoring engine top_materials_at_risk)
    "material_steel_and_sheet_metal": "Steel & Sheet Metal",
    "material_rubber_components": "Rubber Components",
    "material_copper_wiring_electrical": "Copper Wiring & Electricals",
    "material_paint_shop_gas_energy": "Paint Shop & Energy",
    "material_aluminium_components": "Aluminium Components",
    "material_semiconductor_ecu": "Semiconductors & ECUs",
    "material_glass_windshield": "Glass & Windshields",
    "material_batteries_lead_acid": "Lead-Acid Batteries",
    "material_plastic_polymer_parts": "Plastic & Polymer Parts",
    "material_seating_interior": "Seating & Interior",
    "material_tyres_rubber": "Tyres & Rubber",
    "material_brake_suspension": "Brakes & Suspension",
    "material_engine_components": "Engine Components",
    "material_transmission_gearbox": "Transmission & Gearbox",
    "material_fasteners_hardware": "Fasteners & Hardware",
    "material_wiring_harness": "Wiring Harness",
    "material_fuel_system": "Fuel System Components",
    "material_cooling_system": "Cooling System",
    "material_exhaust_system": "Exhaust System",
    "material_airbag_safety": "Airbag & Safety Systems",
}

# Maps internal material key → real market-observable price reference for watchlist.
# Use this instead of "MCX <label>" so management always has an actionable data source.
_MCX_PRICE_REF = {
    "material_paint_shop_gas_energy":           "India CNG / LNG natural gas price (GAIL / IEX Gas Exchange)",
    "material_rubber_components":               "NMCE Natural Rubber price (India) or MCX Crude Oil (synthetic rubber proxy)",
    "material_tyres_rubber":                    "NMCE Natural Rubber price (India)",
    "material_steel_and_sheet_metal":           "MCX Steel (HRC) futures",
    "material_aluminium_components":            "MCX Aluminium price",
    "material_copper_wiring_electrical":        "MCX Copper price",
    "material_wiring_harness":                  "MCX Copper price (copper content proxy)",
    "material_palladium":                       "LPPM Palladium fix (London) or MCX Gold as PGM proxy",
    "material_platinum":                        "LPPM Platinum fix (London)",
    "material_lithium":                         "LME Lithium Carbonate (CME) price",
    "material_cobalt":                          "LME Cobalt price",
    "material_petroleum-based_plastics":        "MCX Crude Oil (Brent/WTI) price",
    "material_plastic_polymer_parts":           "MCX Crude Oil (Brent/WTI) price",
    "material_semiconductor_ecu":               "Philadelphia SOX Semiconductor Index (weekly close)",
    "crude_oil":                                "MCX Crude Oil (Brent/WTI) price",
    "steel":                                    "MCX Steel (HRC) futures",
    "aluminium":                                "MCX Aluminium price",
    "copper":                                   "MCX Copper price",
    "rubber":                                   "NMCE Natural Rubber price (India)",
    "palladium":                                "LPPM Palladium fix (London) or MCX Gold as proxy",
    "natural_gas":                              "India CNG / LNG price (IEX Gas Exchange)",
}

def _market_price_ref(material_key: str) -> str:
    """Return a real market-observable price reference for watchlist bullets."""
    ref = _MCX_PRICE_REF.get(material_key)
    if ref:
        return ref
    label = _mat(material_key)
    return f"{label} spot price (India/global commodity exchange)"

_NARRATIVE_CACHE = {}
_CACHE_DIR = Path(ROOT) / "05_Knowledge_Graph" / "processed" / "llm_cache"
_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _read_cache_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_cache_json(path: Path, payload: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass

GEMINI_SYSTEM_PROMPT = """You are a senior supply chain risk analyst writing a concise intelligence brief for MSIL (Maruti Suzuki India Limited) senior management.

STRICT RULES — follow all exactly:
1. Use ONLY facts, figures, and entity names present in the JSON input. Do not invent supplier names, production volumes, or impact values not in the data.
2. All financial figures must be prefixed with estimated or modelled — they are scenario projections, not verified actuals.
3. Write in clear, board-level English. Avoid jargon. Use plain sentences. NEVER write P10, P50, P90, or any Pxx notation. Instead use: "Base Case" for P50, "Adverse Scenario" for P90, "Optimistic Scenario" for P10.
4. Maximum lengths: Executive Summary = 3 sentences. Impact Assessment = 2 paragraphs. Mitigations = exactly 4 bullet points starting with •. Watchlist = exactly 3 bullet points starting with •. Confidence section = 1 paragraph + 4 data limitation bullets.
5. Do not use markdown headers like ## in the output. Use plain text section labels as shown below.
6. Every mitigation must be actionable by MSIL procurement or operations within their existing capabilities.
6a. If the event is positive or demand-side upside is active, distinguish opportunity from supply-side risk. Do not describe an opportunity as a risk unless the JSON shows a real downside.
6b. Avoid generic language. Mention the specific event description, affected channel, top exposed materials/plants/models, and the decision mode from the JSON when present.
7. Return the response in this exact plain text structure — no deviations:

EXECUTIVE SUMMARY
[3 sentences]

IMPACT ASSESSMENT
[paragraph 1]

[paragraph 2]

MITIGATION RECOMMENDATIONS
• [action 1]
• [action 2]
• [action 3]
• [action 4]

WATCHLIST — NEXT 30 DAYS
• [item 1]
• [item 2]
• [item 3]

CONFIDENCE AND DATA LIMITATIONS
[confidence paragraph]
• [limitation 1]
• [limitation 2]
• [limitation 3]
• [limitation 4]
"""

def _fmt_inr(val):
    try: return f"₹{int(round(val)):,} Cr"
    except: return "N/A"

def _fmt_units(val):
    try: return f"{int(round(val)):,} units"
    except: return "N/A"

def _mat(m):
    if m in MATERIAL_LABELS:
        return MATERIAL_LABELS[m]
    # strip leading "material_" prefix if present, then title-case
    clean = m.removeprefix("material_").replace("_", " ")
    return clean.title()

def _evt(e): return EVENT_TYPE_LABELS.get(e, e.replace("_", " "))
def _article(word): return "An" if word[:1].lower() in "aeiou" else "A"
def _top_plant(pi): return max(pi, key=lambda x: pi[x].get("adjusted_RSI", 0)) if pi else None


def _safe_error_detail(exc: Exception, limit: int = 240) -> str:
    """Return a short Gemini/API error detail without leaking credentials."""
    text = (str(exc) or type(exc).__name__).replace("\n", " ").strip()
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if api_key:
        text = text.replace(api_key, "[GOOGLE_API_KEY]")
    text = re.sub(r"key=([^&\\s]+)", "key=[redacted]", text)
    return text[:limit] + ("..." if len(text) > limit else "")


def _gemini_failure_summary(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    low = text.lower()
    if "429" in text or "quota" in low or "rate" in low:
        return "Gemini rate limit/quota reached; template fallback used."
    if "api key" in low or "permission" in low or "403" in text or "401" in text:
        return "Gemini authentication/key issue; template fallback used."
    if "timeout" in low or "deadline" in low:
        return "Gemini request timed out; template fallback used."
    if "dns" in low or "name resolution" in low or "network" in low:
        return "Gemini network connection failed; template fallback used."
    return f"Gemini call failed ({type(exc).__name__}: {_safe_error_detail(exc)}); template fallback used."


def _extract_gemini_text(payload: dict) -> str:
    """Return text from either SDK-like or REST Gemini response payload."""
    parts = (
        payload.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [])
    )
    return "\n".join(str(part.get("text", "")) for part in parts if part.get("text")).strip()


def _generate_content_rest(
    *,
    api_key: str,
    model_name: str,
    user_prompt: str,
    system_prompt: str,
    max_output_tokens: int,
    timeout_seconds: int,
    json_mode: bool = False,
) -> str:
    """Gemini REST fallback used when google-genai is not installed."""
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_name}:generateContent?key={api_key}"
    )
    generation_config = {
        "temperature": 0.0,
        "maxOutputTokens": max_output_tokens,
    }
    if json_mode:
        generation_config["responseMimeType"] = "application/json"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": generation_config,
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Gemini HTTP {exc.code}: {body[:500]}") from exc
    text = _extract_gemini_text(data)
    if not text:
        raise RuntimeError("Gemini REST response returned no text")
    return text


# ============================================================
# GEMINI LLM ENGINE (primary)
# ============================================================

def _generate_gemini(scoring_result: dict) -> dict:
    """Call Gemini API with automatic model fallback on quota exhaustion."""
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY not set")

    # Model fallback chain — tried in order; quota-exhausted models are skipped.
    # Override the primary model via GEMINI_MODEL env var.
    _default_chain = ["gemini-2.5-flash-lite", "gemini-2.0-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
    _primary = os.environ.get("GEMINI_MODEL", _default_chain[0])
    _seen: set = set()
    model_chain = []
    for _m in [_primary] + _default_chain:
        if _m not in _seen:
            _seen.add(_m)
            model_chain.append(_m)

    timeout_seconds = max(10, int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30")))
    max_prompt_chars = int(os.environ.get("GEMINI_MAX_PROMPT_CHARS", "6500"))
    max_output_tokens = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "1200"))
    sdk_available = True
    genai = None
    types = None
    client = None
    try:
        from google import genai as _genai
        from google.genai import types as _types
        genai = _genai
        types = _types
    except Exception:
        sdk_available = False

    model_name = model_chain[0]  # updated to actual model used inside the loop

    meta      = scoring_result.get("metadata", {})
    mc        = scoring_result.get("monte_carlo", {})
    plant_imp = scoring_result.get("plant_impact", {})
    materials = scoring_result.get("top_materials_at_risk", [])
    demand    = scoring_result.get("demand_impact", {})
    kn        = scoring_result.get("key_numbers", {})
    decision  = scoring_result.get("decision_support", {})

    prompt_data = {
        "event_description":    meta.get("event_description"),
        "event_type":          meta.get("event_type"),
        "affected_geography":  meta.get("geography") or meta.get("affected_geography"),
        "affected_commodity":  meta.get("affected_commodity"),
        "severity":            meta.get("severity"),
        "duration_weeks":      meta.get("expected_duration_weeks"),
        "overall_risk_rating": scoring_result.get("overall_risk_rating"),
        "primary_channel":     scoring_result.get("primary_impact_channel", "supply"),
        "key_numbers": {
            "units_at_risk_P50":          kn.get("units_at_risk_P50"),
            "units_at_risk_P90":          kn.get("units_at_risk_P90"),
            "revenue_impact_P50_inr_cr":  kn.get("revenue_impact_P50_inr_cr"),
            "revenue_impact_P90_inr_cr":  kn.get("revenue_impact_P90_inr_cr"),
            "ebitda_impact_P50_inr_cr":   kn.get("ebitda_impact_P50_inr_cr"),
            "pct_annual_revenue_P50":     kn.get("pct_annual_revenue_P50"),
        },
        "decision_support": {
            "recommended_mode": decision.get("recommended_mode"),
            "decision_rule":    decision.get("decision_rule"),
            "confidence_band":  decision.get("confidence_band"),
            "confidence_score": decision.get("confidence_score"),
            "top_drivers":      decision.get("impact_drivers", [])[:4],
            "impact_coverage":  decision.get("impact_coverage", [])[:9],
        },
        "demand_side_active":  demand.get("applicable", False),
        "demand_impact": {
            "direction":                 demand.get("demand_direction"),
            "opportunity_note":          demand.get("demand_opportunity_note"),
            "uplift_units":              demand.get("demand_uplift_units"),
            "uplift_revenue_inr_cr":     demand.get("demand_uplift_revenue_inr_cr"),
            "revenue_at_risk_inr_cr":    demand.get("revenue_at_risk_inr_cr"),
            "most_affected_models":      sorted(
                [
                    {"model": m, "score": round(v.get("demand_impact_score", 0), 3), "units": int(v.get("units_at_risk", 0))}
                    for m, v in demand.get("model_impacts", {}).items()
                ],
                key=lambda x: abs(x["score"]),
                reverse=True,
            )[:5],
        },
        "plant_impact": {
            p: {
                "pct_capacity_at_risk":  round(d.get("pct_capacity_at_risk", 0), 1),
                "units_at_risk_monthly": int(d.get("units_at_risk_monthly", 0)),
                "adjusted_RSI":          round(d.get("adjusted_RSI", 0), 3),
            }
            for p, d in plant_imp.items()
        },
        "top_materials_at_risk": [
            {"material": m[0], "risk_score": round(m[1].get("risk_score", 0), 3)}
            for m in materials[:3]
        ],
        "monte_carlo": {
            "units_lost": {
                "P50": mc.get("units_lost", {}).get("P50"),
                "P90": mc.get("units_lost", {}).get("P90"),
            },
            "revenue_impact_inr_cr": {
                "P10": mc.get("revenue_impact_inr_cr", {}).get("P10"),
                "P50": mc.get("revenue_impact_inr_cr", {}).get("P50"),
                "P90": mc.get("revenue_impact_inr_cr", {}).get("P90"),
            },
            "ebitda_impact_inr_cr": {
                "P50": mc.get("ebitda_impact_inr_cr", {}).get("P50"),
            },
        },
        "data_limitations": [
            "SIAM model-level production data (paywalled at INR 4400/month)",
            "Bloomberg commodity price feeds (subscription required)",
            "Internal MSIL inventory buffer levels (internal data only)",
            "Tier-2 and Tier-3 supplier locations (not publicly available)",
        ],
    }

    user_prompt = (
        "Generate the intelligence brief for MSIL senior management using this data:\n\n"
        + json.dumps(prompt_data, indent=2)
    )
    if len(user_prompt) > max_prompt_chars:
        user_prompt = user_prompt[:max_prompt_chars] + "\n\n[Input truncated to control free-tier API load.]"

    if sdk_available:
        # Don't auto-retry 429 at SDK level — we handle quota fallback ourselves.
        # Do retry transient server errors (5xx).
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_seconds * 1000,
                retryOptions=types.HttpRetryOptions(
                    attempts=2,
                    httpStatusCodes=[500, 502, 503, 504],
                ),
            ),
        )

    _last_exc: Exception = RuntimeError("No models available")
    raw_text = ""
    response_time_s = 0.0
    for model_name in model_chain:
        try:
            t0 = time.time()
            if sdk_available:
                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        systemInstruction=GEMINI_SYSTEM_PROMPT,
                        temperature=0.0,
                        maxOutputTokens=max_output_tokens,
                    ),
                )
                raw_text = (response.text or "").strip()
            else:
                raw_text = _generate_content_rest(
                    api_key=api_key,
                    model_name=model_name,
                    user_prompt=user_prompt,
                    system_prompt=GEMINI_SYSTEM_PROMPT,
                    max_output_tokens=max_output_tokens,
                    timeout_seconds=timeout_seconds,
                )
            response_time_s = round(time.time() - t0, 2)
            break  # success — exit fallback loop
        except Exception as exc:
            _last_exc = exc
            err_str = str(exc)
            is_quota = "RESOURCE_EXHAUSTED" in err_str or "quota" in err_str.lower()
            is_not_found = "NOT_FOUND" in err_str or "404" in err_str
            if is_quota or is_not_found:
                print(f"  {model_name}: {'quota exhausted' if is_quota else 'not found'}, trying next model…")
                continue
            raise  # auth / timeout / unknown error — don't try other models

    if not raw_text:
        raise _last_exc

    if not raw_text:
        raise RuntimeError("Gemini returned an empty response")

    sections = {}
    section_map = {
        "EXECUTIVE SUMMARY":            "executive_summary",
        "IMPACT ASSESSMENT":            "impact_assessment",
        "MITIGATION RECOMMENDATIONS":   "mitigation_recommendations",
        "WATCHLIST":                    "watchlist",
        "CONFIDENCE AND DATA":          "confidence_disclosure",
    }

    lines = raw_text.split("\n")
    current_key = None
    buffer = []

    for line in lines:
        matched = False
        for header, key in section_map.items():
            if line.strip().upper().startswith(header):
                if current_key and buffer:
                    sections[current_key] = "\n".join(buffer).strip()
                current_key = key
                buffer = []
                matched = True
                break
        if not matched and current_key is not None:
            buffer.append(line)

    if current_key and buffer:
        sections[current_key] = "\n".join(buffer).strip()

    sections["raw_text"]     = raw_text
    sections["engine"]       = f"{model_name} (Google AI Studio{' REST' if not sdk_available else ''})"
    sections["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    sections["api_error"]    = ""
    sections["api_load"]     = {
        "prompt_chars": len(user_prompt),
        "max_output_tokens": max_output_tokens,
        "timeout_seconds": timeout_seconds,
        "response_time_s": response_time_s,
        "calls_this_assessment": 1,
    }
    return sections


# ============================================================
# SUPPLIER INTELLIGENCE HELPERS
# ============================================================

_MAT_NORM = {
    'crude': 'crude_oil', 'petroleum': 'crude_oil', 'crudeoil': 'crude_oil',
    'rubber': 'rubber',
    'natgas': 'natural_gas', 'natural_gas': 'natural_gas',
    'naturalgas': 'natural_gas', 'paint_shop_gas': 'natural_gas',
    'steel': 'steel', 'sheet_metal': 'steel',
    'alumin': 'aluminium',
    'copper': 'copper', 'zinc': 'zinc', 'palladium': 'palladium',
    'platinum': 'platinum', 'lithium': 'lithium',
    'cobalt': 'cobalt', 'nickel': 'nickel',
    'semiconductor': 'semiconductor', 'tin_solder': 'semiconductor',
    'electronic': 'semiconductor',
}

def _canonical(mat_name: str) -> str:
    n = mat_name.lower().replace('-', '_').replace(' ', '_')
    for kw, canon in _MAT_NORM.items():
        if kw in n:
            return canon
    return mat_name

# Maps canonical material names → supplier material_category keywords in KG
_MATERIAL_TO_SUPPLIER_CATS = {
    "rubber":        ["tyres_rubber", "sheet_metal_exhaust", "seating_sheet_metal",
                      "plastic_components_bumpers", "exhaust_systems", "seating_systems"],
    "crude_oil":     ["plastic_components_bumpers", "exhaust_systems", "seating_systems",
                      "sheet_metal_exhaust"],
    "natural_gas":   ["gas_energy_supply", "gas_energy_cng", "cng_cylinders_vehicles"],
    "steel":         ["steel_flat_products", "sheet_metal_exhaust", "seating_sheet_metal",
                      "forgings_crankshaft"],
    "aluminium":     ["aluminium_castings", "aluminium_sheets_castings"],
    "copper":        ["wiring_harness_mirrors", "electrical_components"],
    "semiconductor": ["electronics_HVAC", "fuel_systems_electronics",
                      "instruments_dashboard", "ignition_systems"],
    "palladium":     ["exhaust_systems"],
    "platinum":      ["exhaust_systems"],
    "lithium":       ["batteries_lead_acid"],
    "cobalt":        ["batteries_lead_acid"],
    "zinc":          ["zinc_lead_aluminium"],
    "nickel":        ["steel_flat_products", "aluminium_sheets_castings"],
}

_SUPPLIER_DATA_CACHE: dict = {}

def _load_supplier_data() -> tuple:
    """Load suppliers.csv and supplier_in_geography.csv. Cached after first load."""
    if _SUPPLIER_DATA_CACHE:
        return _SUPPLIER_DATA_CACHE["suppliers"], _SUPPLIER_DATA_CACHE["geo"]
    try:
        import csv
        kg_base = os.path.join(ROOT, "05_Knowledge_Graph", "kg")
        suppliers = {}
        with open(os.path.join(kg_base, "nodes", "suppliers.csv")) as f:
            for row in csv.DictReader(f):
                if row.get("supplier_name") and row.get("material_category"):
                    suppliers[row["node_id"]] = row
        geo_map = {}  # geography_node_id → set of supplier_node_ids
        with open(os.path.join(kg_base, "edges", "supplier_in_geography.csv")) as f:
            for row in csv.DictReader(f):
                g = row.get("to_node", "")
                s = row.get("from_node", "")
                if g and s:
                    geo_map.setdefault(g, set()).add(s)
        _SUPPLIER_DATA_CACHE["suppliers"] = suppliers
        _SUPPLIER_DATA_CACHE["geo"] = geo_map
    except Exception:
        _SUPPLIER_DATA_CACHE["suppliers"] = {}
        _SUPPLIER_DATA_CACHE["geo"] = {}
    return _SUPPLIER_DATA_CACHE["suppliers"], _SUPPLIER_DATA_CACHE["geo"]


def _get_named_suppliers(canon_materials: list, geography: str) -> list:
    """
    For a list of canonical material names, return named suppliers from the KG
    annotated with tier, substitutability, location, and whether they are
    geographically exposed to the event.

    Returns list of dicts, sorted: LOW substitutability first, then by tier.
    """
    suppliers, geo_map = _load_supplier_data()
    if not suppliers:
        return []

    # Normalise geography to a KG geo node id (e.g. "Gujarat" → "geo_gujarat")
    geo_node = "geo_" + geography.lower().replace(" ", "_")
    exposed_suppliers = geo_map.get(geo_node, set())

    results = []
    seen = set()
    for mat_canon in canon_materials:
        target_cats = _MATERIAL_TO_SUPPLIER_CATS.get(mat_canon, [])
        for node_id, s in suppliers.items():
            cat = s.get("material_category", "")
            if not any(tc in cat for tc in target_cats):
                continue
            if node_id in seen:
                continue
            seen.add(node_id)
            results.append({
                "node_id":          node_id,
                "name":             s["supplier_name"],
                "tier":             s.get("tier", ""),
                "state":            s.get("state", ""),
                "city":             s.get("city", ""),
                "material_category":cat,
                "substitutability": s.get("substitutability", "MEDIUM"),
                "bse_code":         s.get("bse_code", ""),
                "material":         mat_canon,
                "geo_exposed":      node_id in exposed_suppliers,
            })

    # Sort: geo-exposed first, then LOW substitutability, then Tier1 before Tier2
    tier_order = {"Tier1": 0, "Tier1_energy": 1, "Tier2_cluster": 2,
                  "Tier2_material": 3, "Tier2_energy": 4, "Related": 5, "": 6}
    sub_order  = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "": 3}
    results.sort(key=lambda x: (
        0 if x["geo_exposed"] else 1,
        sub_order.get(x["substitutability"], 3),
        tier_order.get(x["tier"], 6),
    ))
    return results


# ── PLANT METADATA ────────────────────────────────────────────────────────────
_PLANT_MODELS_NE = {
    "Hansalpur":    "Jimny, Fronx, Baleno, Grand Vitara",
    "Gurugram":     "Alto K10, S-Presso, WagonR, Swift, Dzire",
    "Manesar":      "Baleno, Brezza, Grand Vitara, Ertiga, XL6",
    "Kharkhoda":    "Brezza, Victoris (public reports; exact line mix to confirm)",
    "SMG Gujarat":  "Jimny, Fronx, Baleno",
    "Rohtak":       "R&D / testing centre only",
}
_PLANT_LOCATION_NE = {
    "Hansalpur":    "Gujarat",
    "Gurugram":     "Haryana",
    "Manesar":      "Haryana",
    "Kharkhoda":    "Haryana",
    "SMG Gujarat":  "Gujarat",
    "Rohtak":       "Haryana",
}
_MAT_BUFFER_WEEKS = {
    "rubber": 4, "natural_gas": 0, "steel": 3, "aluminium": 3,
    "copper": 3, "semiconductor": 1, "industrial_gas": 0, "crude_oil": 2,
}


def _build_risk_areas_table(event_type, geography, materials, plant_imp,
                             named_supp, demand, duration_wks):
    """Return list of {area, rating, evidence} dicts covering every risk dimension."""
    geo_exp   = [s for s in named_supp if s["geo_exposed"]]
    low_sub   = [s for s in named_supp if s["substitutability"] == "LOW"]
    areas     = []

    # 1. Per-material supply risk
    for mat_id, mat_data in materials[:4]:
        rs    = mat_data.get("risk_score", 0)
        cs    = mat_data.get("cost_share_pct", 0)
        canon = _canonical(mat_id)
        label = _mat(mat_id)
        buf   = _MAT_BUFFER_WEEKS.get(canon, 3)
        rating = "HIGH" if rs >= 0.6 else ("MEDIUM" if rs >= 0.3 else "LOW")

        geo_for_mat  = [s["name"] for s in geo_exp
                        if label.lower() in s.get("material", "").lower()
                        or canon in s.get("material", "").lower().replace(" ", "_")]
        low_for_mat  = [s["name"] for s in low_sub
                        if label.lower() in s.get("material", "").lower()
                        or canon in s.get("material", "").lower().replace(" ", "_")]

        buf_note = ("No buffer — daily delivery required" if buf == 0
                    else f"{buf}-wk buffer (JIT — most vulnerable)" if buf <= 1
                    else f"{buf}-wk safety stock")
        ev = f"{cs:.0f}% of MSIL material cost. {buf_note}."
        if geo_for_mat:
            ev += f" Direct exposure: {', '.join(geo_for_mat[:2])} in {geography}."
        if low_for_mat:
            ev += f" No pre-qualified alternate: {', '.join(low_for_mat[:2])}."
        areas.append({"area": f"Supply — {label}", "rating": rating, "evidence": ev})

    # 2. Supplier geographic concentration
    n_geo = len(geo_exp)
    if n_geo:
        areas.append({
            "area": "Supplier Geographic Exposure",
            "rating": "HIGH",
            "evidence": (f"{n_geo} Tier-1 supplier(s) physically located in {geography}: "
                         f"{', '.join(s['name'] for s in geo_exp[:3])}. "
                         f"Facility operational status unknown until confirmed."),
        })
    else:
        areas.append({
            "area": "Supplier Geographic Exposure",
            "rating": "LOW",
            "evidence": f"No Tier-1 suppliers based in {geography}. Risk is via freight routes and commodity pricing only.",
        })

    # 3. Substitutability
    n_low = len(low_sub)
    if n_low:
        areas.append({
            "area": "Supply Substitutability",
            "rating": "HIGH",
            "evidence": (f"{n_low} supplier(s) rated LOW substitutability — no pre-qualified alternate: "
                         f"{', '.join(s['name'] for s in low_sub[:3])}. "
                         f"A disruption here cannot be rerouted without a qualification lead time of 3–6 months."),
        })

    # 4. Production capacity (top 2 exposed plants)
    for pname, pd in sorted(plant_imp.items(),
                             key=lambda x: x[1].get("pct_capacity_at_risk", 0),
                             reverse=True)[:2]:
        pct  = pd.get("pct_capacity_at_risk", 0)
        cap  = pd.get("annual_capacity", 0)
        um   = pd.get("units_at_risk_monthly", 0)
        if pct < 5:
            continue
        rat  = "HIGH" if pct >= 50 else ("MEDIUM" if pct >= 20 else "LOW")
        mdls = _PLANT_MODELS_NE.get(pname, "MSIL vehicles")
        loc  = _PLANT_LOCATION_NE.get(pname, "")
        areas.append({
            "area": f"Production — {pname}{(' (' + loc + ')') if loc else ''}",
            "rating": rat,
            "evidence": (f"{cap // 1000}K-unit/year plant. {round(pct, 1)}% capacity index exposed "
                         f"= ~{int(um):,} units/month at risk. Makes: {mdls}."),
        })

    # 5. Vehicle output
    top_models = []
    for p, pd in sorted(plant_imp.items(),
                         key=lambda x: x[1].get("pct_capacity_at_risk", 0),
                         reverse=True)[:2]:
        if pd.get("pct_capacity_at_risk", 0) > 5:
            for m in _PLANT_MODELS_NE.get(p, "").split(",")[:2]:
                top_models.append(m.strip())
    if top_models:
        areas.append({
            "area": "Vehicle Model Output",
            "rating": "HIGH",
            "evidence": (f"Most at-risk models: {', '.join(top_models[:4])}. "
                         f"Dispatch delays expected for {duration_wks} weeks. "
                         f"Export orders (if applicable) are also affected."),
        })

    # 6. Customer demand
    demand_neg = demand.get("applicable") and demand.get("demand_direction") == "negative"
    if demand_neg:
        areas.append({
            "area": "Customer Demand",
            "rating": "MEDIUM",
            "evidence": (f"Event also suppresses retail demand. "
                         f"~{demand.get('total_units_at_risk', 0):,} fewer vehicles estimated "
                         f"over the disruption window."),
        })
    else:
        areas.append({
            "area": "Customer Demand",
            "rating": "NONE",
            "evidence": (f"Supply-side event only. Retail buyer demand in India is unaffected — "
                         f"the {geography} disruption does not alter purchasing decisions."),
        })

    # 7. Logistics / port access
    port_events = ("natural_disaster", "logistics_disruption", "labor_disruption", "armed_conflict")
    port_geos   = ("gujarat", "mumbai", "kandla", "mundra", "chennai", "kolkata", "coast", "port", "sea")
    if event_type in port_events and any(t in geography.lower() for t in port_geos):
        areas.append({
            "area": "Logistics & Port Access",
            "rating": "HIGH",
            "evidence": (f"Kandla / Mundra port disruption affects inbound freight. "
                         f"Alternate routing via JNPT or Chennai adds 3–5 days lead time "
                         f"and ~8–12% freight cost premium."),
        })

    # 8. Emergency procurement cost
    areas.append({
        "area": "Emergency Procurement Cost",
        "rating": "MEDIUM",
        "evidence": (f"Spot purchases to cover {duration_wks}-week gap estimated at "
                     f"10–15% premium over contracted price. "
                     f"Pre-approved budget needed within 48 hours to avoid production stoppage."),
    })

    return areas


def _build_quant_logic(plant_imp, kn, duration_wks):
    """Return step-by-step quantification reasoning as a formatted multi-line string."""
    units_p50  = kn.get("units_at_risk_P50", 0)
    units_p90  = kn.get("units_at_risk_P90", 0)
    rev_p50    = kn.get("revenue_impact_P50_inr_cr", 0)
    rev_p90    = kn.get("revenue_impact_P90_inr_cr", 0)
    ebitda_p50 = kn.get("ebitda_impact_P50_inr_cr", 0)
    pct_rev    = kn.get("pct_annual_revenue_P50", 0)

    # STEP 1 — monthly deterministic base per plant
    active_plants = [(pn, pd) for pn, pd in sorted(
        plant_imp.items(), key=lambda x: x[1].get("pct_capacity_at_risk", 0), reverse=True
    ) if pd.get("annual_capacity", 0) > 0 and pd.get("pct_capacity_at_risk", 0) >= 1]

    lines = [f"STEP 1 — Monthly units at risk by plant (deterministic base, before Monte Carlo):"]
    total_base = 0
    for pname, pd in active_plants:
        cap = pd.get("annual_capacity", 0)
        pct = pd.get("pct_capacity_at_risk", 0)
        um  = pd.get("units_at_risk_monthly", 0)
        total_base += um
        lines.append(
            f"  {pname}: {cap // 1000}K/yr ÷ 12 = {int(cap // 12):,}/mo"
            f" × {round(pct, 1)}% risk index = {int(um):,} units/month"
        )
    lines.append(f"  Total monthly base: {int(total_base):,} units/month")

    # STEP 2 — Monte Carlo translation to disruption-window total
    base_dur_mo = round(duration_wks / 4.33, 2)
    if total_base > 0 and units_p50 > 0:
        mc_mult = round(units_p50 / total_base, 2)
        mult_note = f"{mc_mult}x"
    else:
        mult_note = "n/a"
    lines += [
        "",
        f"STEP 2 — Monte Carlo Base Case over {duration_wks}-week disruption (10,000 trials):",
        f"  Monthly base: {int(total_base):,} units/mo × {base_dur_mo} months ({duration_wks} wks / 4.33)",
        f"  Applied: severity distribution + partial-supply probability + substitution relief",
        f"  Base Case result: {int(units_p50):,} units at risk  [{mult_note} ratio vs monthly base x duration]",
        "",
        f"STEP 3 — Revenue conversion (Base Case):",
        f"  {int(units_p50):,} units × Rs.6.68L avg revenue/vehicle (MSIL FY25) = Rs.{rev_p50:.0f} Cr",
        f"  = {pct_rev:.2f}% of MSIL annual revenue (Rs.1,45,000 Cr base)",
        "",
        f"STEP 4 — EBITDA sensitivity (Base Case):",
        f"  Rs.{rev_p50:.0f} Cr × 13.3% EBITDA margin (FY25 reported) = Rs.{ebitda_p50:.0f} Cr profit at risk",
    ]

    if rev_p50 > 0:
        mult = round(rev_p90 / rev_p50, 2)
        lines += [
            "",
            f"STEP 5 — Adverse scenario stress (1-in-10 downside):",
            f"  {int(units_p90):,} units | Rs.{rev_p90:.0f} Cr | {mult:.2f}x base case",
            f"  (Stress factor: longer disruption, broader supply failure, spot-price spike)",
        ]

    return "\n".join(lines)


def _build_vehicle_impact(plant_imp, kn):
    """Return list of dicts for a plant → vehicle model → units impact table."""
    rev_p50 = kn.get("revenue_impact_P50_inr_cr", 0)
    total_u = sum(pd.get("units_at_risk_monthly", 0) for pd in plant_imp.values())
    rows    = []
    for pname, pd in sorted(plant_imp.items(),
                             key=lambda x: x[1].get("units_at_risk_monthly", 0),
                             reverse=True):
        um  = pd.get("units_at_risk_monthly", 0)
        pct = pd.get("pct_capacity_at_risk", 0)
        cap = pd.get("annual_capacity", 0)
        if um < 100:
            continue
        loc  = _PLANT_LOCATION_NE.get(pname, "")
        mdls = _PLANT_MODELS_NE.get(pname, "MSIL vehicles")
        rev  = round(rev_p50 * um / total_u, 0) if total_u else 0
        rows.append({
            "plant":          f"{pname}{(' (' + loc + ')') if loc else ''}",
            "models":         mdls,
            "annual_capacity": cap,
            "units_at_risk":  int(um),
            "pct_capacity":   round(pct, 1),
            "revenue_cr":     int(rev),
        })
    return rows


def _build_radar_scores(scoring_result: dict, risk_areas: list) -> dict:
    """
    Derive per-dimension radar scores (0.0–1.0) from actual scoring data.
    Each axis is computed from real event/material/supplier data — not hardcoded.
    Returns dict: {dimension_label: score}
    """
    meta       = scoring_result.get("metadata", {})
    event_type = meta.get("event_type", "")
    geography  = (meta.get("geography") or meta.get("affected_geography") or "").lower()
    materials  = scoring_result.get("top_materials_at_risk", [])
    demand     = scoring_result.get("demand_impact", {})

    _r2s = {"HIGH": 0.85, "MEDIUM": 0.55, "LOW": 0.25, "NONE": 0.07}

    def _ra(label_substr):
        """Return score for the first risk area whose label contains label_substr."""
        for row in risk_areas:
            if label_substr.lower() in row["area"].lower():
                return _r2s.get(row["rating"], 0.10)
        return 0.10

    # ── Energy / Fuel ─────────────────────────────────────────────────────────
    _energy_kw = ("crude", "oil", "natural_gas", "gas", "energy", "paint_shop", "petro")
    energy_mats = [m for m in materials if any(k in m[0].lower() for k in _energy_kw)]
    energy_score = max((m[1].get("risk_score", 0) for m in energy_mats), default=0.0)
    if not energy_mats:
        # armed conflict near Hormuz/Middle East carries implicit oil risk
        if event_type == "armed_conflict" and any(t in geography for t in
                ("middle east", "iran", "gulf", "hormuz", "saudi")):
            energy_score = 0.65
        else:
            energy_score = 0.15
    energy_score = max(energy_score, _ra("Paint Shop") * 0.9)

    # ── Logistics ─────────────────────────────────────────────────────────────
    _log_hi_evt = ("natural_disaster", "logistics_disruption", "labor_disruption", "armed_conflict")
    _port_geo   = ("gujarat", "mumbai", "kandla", "mundra", "chennai", "kolkata",
                   "coast", "port", "sea", "middle east", "strait", "hormuz")
    logistics_score = 0.55 if event_type in _log_hi_evt else 0.20
    if any(t in geography for t in _port_geo):
        logistics_score = min(1.0, logistics_score + 0.30)
    # override from risk_areas if logistics row exists
    logistics_score = max(logistics_score, _ra("Logistics"))

    # ── Commodity Prices ──────────────────────────────────────────────────────
    commodity_score = max((m[1].get("risk_score", 0) for m in materials), default=0.15)
    if event_type == "commodity_price_shock":
        commodity_score = max(commodity_score, 0.80)

    # ── Supplier Exposure ─────────────────────────────────────────────────────
    geo_sc  = _ra("Supplier Geographic")
    sub_sc  = _ra("Substitutability")
    supplier_score = (geo_sc + sub_sc) / 2

    # ── Demand Impact ─────────────────────────────────────────────────────────
    demand_score = 0.10
    if demand.get("applicable"):
        if demand.get("demand_direction") == "negative":
            rev_at_risk = demand.get("revenue_at_risk_inr_cr") or 0
            demand_score = min(0.90, 0.25 + rev_at_risk / 1000)
        else:
            demand_score = 0.15
    demand_score = max(demand_score, _ra("Customer Demand") * 0.80)

    # ── FX / Financial ────────────────────────────────────────────────────────
    if event_type in ("currency_macro_shock", "financial_credit_shock"):
        fx_score = 0.82
    elif event_type in ("commodity_price_shock", "regulatory_tax_change",
                        "sanctions_export_control"):
        fx_score = 0.55
    elif event_type == "armed_conflict":
        fx_score = 0.45   # oil → INR/USD pressure
    else:
        fx_score = 0.20

    # ── Regulatory ────────────────────────────────────────────────────────────
    if event_type in ("regulatory_tax_change", "sanctions_export_control",
                      "government_policy_domestic"):
        reg_score = 0.82
    elif event_type in ("armed_conflict", "financial_credit_shock"):
        reg_score = 0.40
    else:
        reg_score = 0.15

    return {
        "Energy / Fuel":      round(energy_score,    2),
        "Logistics":          round(logistics_score,  2),
        "Commodity\nPrices":  round(commodity_score,  2),
        "Supplier\nExposure": round(supplier_score,   2),
        "Demand\nImpact":     round(demand_score,     2),
        "FX / Financial":     round(fx_score,         2),
        "Regulatory":         round(reg_score,        2),
    }


def _short_ribbon_label(text: str, max_chars: int = 30) -> str:
    """Compact labels so Sankey/ribbon charts do not overflow."""
    text = str(text or "").replace("\n", " ").strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars - 3].rstrip() + "..."


def _supplier_matches_material(supplier_row: dict, material_id: str) -> bool:
    """Match narrative supplier rows to a material using canonical material keys."""
    supplier_mat = _canonical(supplier_row.get("material", ""))
    material_key = _canonical(material_id)
    if supplier_mat == material_key:
        return True
    # Petroleum/plastics and rubber frequently travel together in the public KG.
    coupled = {
        "crude_oil": {"rubber", "crude_oil"},
        "rubber": {"rubber", "crude_oil"},
        "natural_gas": {"natural_gas", "crude_oil"},
    }
    return supplier_mat in coupled.get(material_key, set())


def _build_consequence_ribbon(scoring_result: dict, supplier_rows: list,
                              vehicle_rows: list) -> dict:
    """
    Build a compact alluvial/ribbon dataset that shows which consequence path
    carries the largest estimated impact. It complements the propagation graph:
    propagation = causal map; ribbon = concentration of value at risk.
    """
    meta = scoring_result.get("metadata", {})
    channel = scoring_result.get("primary_impact_channel", "supply")
    if channel == "no_material_impact":
        return {}

    kn = scoring_result.get("key_numbers", {})
    demand = scoring_result.get("demand_impact", {}) or {}
    materials = scoring_result.get("top_materials_at_risk", []) or []

    if channel == "demand_opportunity":
        total_value = float(
            kn.get("demand_uplift_revenue_inr_cr")
            or demand.get("demand_uplift_revenue_inr_cr")
            or 0
        )
        if total_value <= 0:
            return {}
        model_impacts = sorted(
            (demand.get("model_impacts", {}) or {}).items(),
            key=lambda item: abs(item[1].get("units_at_risk", 0)),
            reverse=True,
        )[:5]
        if not model_impacts:
            model_impacts = [("Model mix to be confirmed", {"units_at_risk": total_value})]

        nodes = [
            {"id": "event", "label": "Event trigger", "stage": "Event", "color": "#003087"},
            {"id": "demand_tailwind", "label": "Demand uplift", "stage": "Demand channel", "color": "#16a34a"},
            {"id": "dealer_network", "label": "Dealer allocation", "stage": "Action channel", "color": "#0ea5e9"},
            {"id": "impact", "label": f"Opportunity Rs.{total_value:,.0f} Cr", "stage": "Financial impact", "color": "#059669"},
        ]
        links = [
            {"source": "event", "target": "demand_tailwind", "value": total_value, "color": "rgba(22,163,74,0.35)",
             "detail": "Positive demand channel activated by the event."},
            {"source": "demand_tailwind", "target": "dealer_network", "value": total_value, "color": "rgba(14,165,233,0.30)",
             "detail": "Commercial action needed to convert demand into retail volume."},
        ]
        model_total = sum(abs(v.get("units_at_risk", 0)) for _, v in model_impacts) or 1
        for idx, (model, vals) in enumerate(model_impacts, start=1):
            node_id = f"model_{idx}"
            val = total_value * abs(vals.get("units_at_risk", 0)) / model_total
            nodes.append({"id": node_id, "label": _short_ribbon_label(model, 24), "stage": "Model families", "color": "#22c55e"})
            links.append({"source": "dealer_network", "target": node_id, "value": max(val, 0.1),
                          "color": "rgba(34,197,94,0.28)",
                          "detail": f"Estimated opportunity concentration: Rs.{val:,.0f} Cr"})
            links.append({"source": node_id, "target": "impact", "value": max(val, 0.1),
                          "color": "rgba(34,197,94,0.28)",
                          "detail": f"Flows into total modelled opportunity of Rs.{total_value:,.0f} Cr"})
        return {
            "mode": "opportunity",
            "unit": "Rs. Cr",
            "title": "Consequence Ribbon - Demand Opportunity Flow",
            "subtitle": "Ribbon width is proportional to estimated revenue opportunity, not generic risk score.",
            "nodes": nodes,
            "links": links,
        }

    total_value = float(kn.get("revenue_impact_P50_inr_cr") or 0)
    if total_value <= 0 or not materials:
        return {}

    nodes = [
        {"id": "event", "label": "Event trigger", "stage": "Event", "color": "#003087"},
        {"id": "impact", "label": f"Impact Rs.{total_value:,.0f} Cr", "stage": "Financial impact", "color": "#c0392b"},
    ]
    links = []
    node_ids = {"event", "impact"}

    def add_node(node_id, label, stage, color):
        if node_id in node_ids:
            return
        node_ids.add(node_id)
        nodes.append({"id": node_id, "label": _short_ribbon_label(label), "stage": stage, "color": color})

    mat_weights = []
    for mat_id, mat_data in materials[:4]:
        risk = float(mat_data.get("risk_score", 0) or 0)
        cost_share = float(mat_data.get("cost_share_pct", 0) or 0)
        weight = max(0.01, risk * max(cost_share, 1.0))
        mat_weights.append((mat_id, mat_data, weight))
    total_weight = sum(w for _, _, w in mat_weights) or 1

    plant_rows = vehicle_rows[:4]
    if not plant_rows:
        plant_imp = scoring_result.get("plant_impact", {}) or {}
        total_units = sum(v.get("units_at_risk_monthly", 0) for v in plant_imp.values()) or 1
        plant_rows = [
            {
                "plant": plant,
                "revenue_cr": total_value * vals.get("units_at_risk_monthly", 0) / total_units,
            }
            for plant, vals in sorted(
                plant_imp.items(),
                key=lambda item: item[1].get("units_at_risk_monthly", 0),
                reverse=True,
            )[:4]
        ]
    plant_total = sum(float(p.get("revenue_cr", 0) or 0) for p in plant_rows) or total_value

    for mat_idx, (mat_id, mat_data, weight) in enumerate(mat_weights, start=1):
        mat_value = total_value * weight / total_weight
        mat_node = f"mat_{mat_idx}"
        mat_label = _mat(mat_id)
        mat_color = "#ef4444" if mat_data.get("risk_score", 0) >= 0.6 else "#f97316"
        add_node(mat_node, mat_label, "Material / input", mat_color)
        links.append({
            "source": "event", "target": mat_node, "value": max(mat_value, 0.1),
            "color": "rgba(239,68,68,0.30)" if mat_color == "#ef4444" else "rgba(249,115,22,0.28)",
            "detail": f"{mat_label}: Rs.{mat_value:,.0f} Cr share, risk score {mat_data.get('risk_score', 0):.2f}",
        })

        matched_suppliers = [s for s in supplier_rows if _supplier_matches_material(s, mat_id)]
        matched_suppliers = sorted(
            matched_suppliers,
            key=lambda s: (0 if s.get("risk") == "HIGH" else 1, 0 if s.get("geo_exposed") else 1, s.get("name", "")),
        )[:2]
        if not matched_suppliers:
            matched_suppliers = [{
                "name": f"{mat_label} supplier validation gap",
                "risk": "MEDIUM",
                "why_it_matters": "Internal supplier master/BOM is needed to confirm exact supplier linkage.",
            }]

        supplier_value = mat_value / max(len(matched_suppliers), 1)
        for sup_idx, sup in enumerate(matched_suppliers, start=1):
            sup_node = f"s_{mat_idx}_{sup_idx}"
            add_node(sup_node, sup.get("name", "Supplier validation gap"), "Named supplier / gap", "#6366f1")
            links.append({
                "source": mat_node, "target": sup_node, "value": max(supplier_value, 0.1),
                "color": "rgba(99,102,241,0.26)",
                "detail": sup.get("why_it_matters", "Supplier exposure from public-data knowledge graph."),
            })
            for plant_idx, plant in enumerate(plant_rows, start=1):
                plant_value = supplier_value * float(plant.get("revenue_cr", 0) or 0) / plant_total
                if plant_value <= 0:
                    continue
                plant_node = f"plant_{plant_idx}"
                add_node(plant_node, plant.get("plant", "Plant exposure"), "Plant / output", "#0ea5e9")
                links.append({
                    "source": sup_node, "target": plant_node, "value": max(plant_value, 0.1),
                    "color": "rgba(14,165,233,0.24)",
                    "detail": f"Estimated plant consequence routed via {plant.get('plant', 'plant exposure')}.",
                })

    for plant_idx, plant in enumerate(plant_rows, start=1):
        plant_value = float(plant.get("revenue_cr", 0) or 0)
        if plant_value <= 0:
            continue
        plant_node = f"plant_{plant_idx}"
        add_node(plant_node, plant.get("plant", "Plant exposure"), "Plant / output", "#0ea5e9")
        links.append({
            "source": plant_node, "target": "impact", "value": max(plant_value, 0.1),
            "color": "rgba(192,57,43,0.30)",
            "detail": f"{plant.get('plant', 'Plant')}: Rs.{plant_value:,.0f} Cr estimated base-case exposure.",
        })

    return {
        "mode": "risk",
        "unit": "Rs. Cr",
        "title": "Consequence Ribbon - Where Impact Concentrates",
        "subtitle": "Ribbon width is proportional to estimated base-case revenue at risk.",
        "nodes": nodes,
        "links": links,
    }


def _supplier_action_plan(named_suppliers: list, top_mat: str, geography: str,
                          duration_wks: int, mat_list: str) -> tuple:
    """
    Build structured immediate / short-term / long-term actions from named supplier data.
    Returns (mit_lines, wl_lines, supplier_impact_rows).
    supplier_impact_rows: list of dicts for PDF table rendering.
    """
    geo_exposed   = [s for s in named_suppliers if s["geo_exposed"]]
    low_sub       = [s for s in named_suppliers if s["substitutability"] == "LOW"]
    high_sub      = [s for s in named_suppliers if s["substitutability"] == "HIGH"]
    tier1_named   = [s for s in named_suppliers
                     if s["tier"] in ("Tier1", "Tier1_energy") and not s["geo_exposed"]]

    mit = []
    wl  = []

    # ── IMMEDIATE (0-48h) ────────────────────────────────────────────────────
    mit.append("IMMEDIATE ACTIONS (0–48 hours)")

    if geo_exposed:
        names = ", ".join(s["name"] for s in geo_exposed[:3])
        mit.append(
            f"  • Call {names} — these suppliers are located in {geography} and are "
            f"directly in the path of disruption. Confirm: (1) whether their facility "
            f"is operational, (2) current finished-goods stock in weeks, and "
            f"(3) ability to ship to MSIL plants within the next 72 hours."
        )
    if low_sub:
        names = ", ".join(f"{s['name']} ({s['material'].replace('_',' ').title()})"
                          for s in low_sub[:3])
        mit.append(
            f"  • Escalate to VP-Procurement for {names} — substitutability is LOW "
            f"(no near-term alternate qualified). Determine exact days-of-cover in "
            f"MSIL's inbound buffer and calculate the date when production is affected "
            f"if no new shipment arrives."
        )
    else:
        mit.append(
            f"  • Procurement to call top-3 {_mat(top_mat)} suppliers and confirm "
            f"current inventory cover in days and next scheduled dispatch."
        )
    mit.append(
        f"  • Logistics to validate that no in-transit shipments from {geography} "
        f"are stranded. Identify any consignments at Kandla / Mundra port and "
        f"initiate diversion to alternate port (JNPT / Chennai) if required."
    )

    # ── SHORT-TERM (Week 1–2) ────────────────────────────────────────────────
    mit.append("SHORT-TERM ACTIONS (Week 1–2)")

    if high_sub:
        names = ", ".join(f"{s['name']} ({s['state']})" for s in high_sub[:3])
        mit.append(
            f"  • Activate alternate sourcing from {names} — substitutability is HIGH "
            f"meaning these suppliers can be ramped up with short lead time. "
            f"Issue spot purchase orders to cover the {duration_wks}-week disruption window."
        )
    if tier1_named:
        names = ", ".join(f"{s['name']} ({s['state']})" for s in tier1_named[:3])
        mit.append(
            f"  • Request {names} to increase dispatch frequency or release "
            f"strategic buffer stock on a short-term basis to bridge any supply gap."
        )
    mit.append(
        f"  • Finance to pre-approve emergency procurement budget for spot purchases "
        f"of {mat_list} at up to 15% cost premium over last contracted price. "
        f"This is cheaper than a production stoppage."
    )
    mit.append(
        f"  • Production Planning to re-sequence the {duration_wks}-week schedule "
        f"at Hansalpur and Manesar — prioritise higher-margin models (Grand Vitara, "
        f"Brezza) and defer entry-level variants if {_mat(top_mat)} allocation is constrained."
    )

    # ── MEDIUM-TERM (1–3 months) ─────────────────────────────────────────────
    mit.append("MEDIUM-TERM ACTIONS (1–3 months)")
    mit.append(
        f"  • Build safety stock for {mat_list} from {duration_wks} weeks to "
        f"{duration_wks + 4} weeks at the two most exposed plants. "
        f"Benchmark against ACMA industry norm of 4–6 weeks for Tier-1 inputs."
    )
    if low_sub:
        single_names = ", ".join(s["name"] for s in low_sub[:2])
        mit.append(
            f"  • Launch RFQ to qualify at least one additional Tier-1 source for "
            f"{', '.join(set(s['material'].replace('_',' ').title() for s in low_sub[:2]))} "
            f"— currently {single_names} {'is' if len(low_sub) == 1 else 'are'} "
            f"the only qualified source(s). Single-source dependency is the primary "
            f"risk amplifier in this event."
        )

    # ── LONG-TERM (3–12 months) ──────────────────────────────────────────────
    mit.append("LONG-TERM / STRUCTURAL ACTIONS (3–12 months)")
    mit.append(
        f"  • Dual-sourcing mandate: Procurement policy should require a minimum "
        f"two qualified sources for all materials classified LOW substitutability. "
        f"This event exposed {len(low_sub)} such material-supplier pair(s). "
        f"Target: second source qualified within 6 months for each."
    )
    mit.append(
        f"  • Geographic diversification: Assess share of supply from {geography}-based "
        f"suppliers for the top-5 critical materials. Where concentration exceeds 50%, "
        f"develop an out-of-region alternate (e.g. Maharashtra / Tamil Nadu Tier-1 cluster)."
    )
    mit.append(
        f"  • Include supply resilience (substitutability score, geographic concentration, "
        f"days-of-cover) as a mandatory criterion in annual supplier performance reviews."
    )

    # ── WATCHLIST ────────────────────────────────────────────────────────────
    if geo_exposed:
        wl.append(
            f"Daily status update from {', '.join(s['name'] for s in geo_exposed[:2])} "
            f"(located in {geography}) until facility confirms full operational resumption."
        )
    wl.append(
        f"Kandla / Mundra port congestion index — any increase in vessel waiting time "
        f"signals continued logistics blockage beyond the initial disruption window."
    )
    wl.append(
        f"{_market_price_ref(top_mat)} — a sustained >10% move over any "
        f"5-trading-day window triggers model re-score and procurement escalation."
    )
    wl.append(
        f"Tier-1 supplier inventory-cover confirmations for {mat_list} — "
        f"written statements due within 7 days. Flag any supplier reporting "
        f"<2 weeks cover for immediate escalation."
    )

    # ── SUPPLIER IMPACT ROWS for PDF table ───────────────────────────────────
    impact_rows = []
    for s in named_suppliers[:10]:
        risk_lv = ("HIGH" if s["geo_exposed"] else
                   ("HIGH" if s["substitutability"] == "LOW" else "MEDIUM"))
        if s["geo_exposed"]:
            owner = "Procurement + Logistics"
            timing = "0-48 hours"
            action = "Confirm plant operations, shipment release, and alternate dispatch route."
            why = f"Located in {geography}; disruption can hit MSIL before commodity prices show it."
            proof = "Written supplier status, dispatch ETA, and days-of-cover confirmation."
        elif s["substitutability"] == "LOW":
            owner = "Procurement"
            timing = "0-48 hours"
            action = "Escalate single-source risk; identify emergency alternate and qualification lead time."
            why = "LOW substitutability means production risk rises quickly if supply slips."
            proof = "Approved alternate source list, current inventory cover, and qualification timeline."
        else:
            owner = "Procurement"
            timing = "7 days"
            action = "Confirm inventory cover and available surge capacity."
            why = "Material category is activated by this scenario; supplier is a named public-data proxy."
            proof = "Supplier inventory-cover statement and next two dispatch dates."
        impact_rows.append({
            "name":             s["name"],
            "tier":             s["tier"],
            "location":         f"{s['city']}, {s['state']}" if s["city"] else s["state"],
            "material":         s["material"].replace("_", " ").title(),
            "substitutability": s["substitutability"],
            "geo_exposed":      s["geo_exposed"],
            "risk":             risk_lv,
            "owner":            owner,
            "timing":           timing,
            "action":           action,
            "why_it_matters":   why,
            "proof_needed":     proof,
        })

    return mit, wl, impact_rows


# ============================================================
# TEMPLATE FALLBACK ENGINE
# ============================================================

def _generate_template(scoring_result: dict) -> dict:
    """Deterministic template narrative — zero API dependency."""
    meta      = scoring_result.get("metadata", {})
    kn        = scoring_result.get("key_numbers", {})
    plant_imp = scoring_result.get("plant_impact", {})
    materials = scoring_result.get("top_materials_at_risk", [])
    mc        = scoring_result.get("monte_carlo", {})
    demand    = scoring_result.get("demand_impact", {})

    event_type   = meta.get("event_type", "unknown")
    # metadata key is "geography" (scoring engine) not "affected_geography"
    geography    = meta.get("geography") or meta.get("affected_geography") or "the affected region"
    severity     = meta.get("severity", "MEDIUM")
    duration_wks = meta.get("expected_duration_weeks", 4)
    commodity    = meta.get("commodity") or meta.get("affected_commodity") or ""
    rating       = scoring_result.get("overall_risk_rating", "MEDIUM")
    channel      = scoring_result.get("primary_impact_channel", "supply")

    # Use key_numbers (same figures shown in the UI dashboard) for consistency
    units_p50  = kn.get("units_at_risk_P50",  mc.get("units_lost", {}).get("P50", 0))
    units_p90  = kn.get("units_at_risk_P90",  mc.get("units_lost", {}).get("P90", 0))
    rev_p50    = kn.get("revenue_impact_P50_inr_cr", mc.get("revenue_impact_inr_cr", {}).get("P50", 0))
    rev_p90    = kn.get("revenue_impact_P90_inr_cr", mc.get("revenue_impact_inr_cr", {}).get("P90", 0))
    ebitda_p50 = kn.get("ebitda_impact_P50_inr_cr", mc.get("ebitda_impact_inr_cr", {}).get("P50", 0))

    top_plant = _top_plant(plant_imp)
    exposed   = [p for p, d in plant_imp.items() if d.get("adjusted_RSI", 0) >= 0.1]
    plant_str = ", ".join(exposed) if exposed else "MSIL primary facilities"
    top_mat   = materials[0][0] if materials else commodity
    mat_list  = ", ".join(_mat(m[0]) for m in materials[:3]) if materials else _mat(commodity)
    demand_on = demand.get("applicable", False)

    pct_cap = max((d.get("pct_capacity_at_risk", 0) for d in plant_imp.values()), default=0)

    if channel == "no_material_impact":
        evt_label = _evt(event_type)
        exec_summary = (
            f"{_article(evt_label)} {evt_label} centred on {geography} is assessed to have no material "
            f"impact on MSIL's supply chain, production, or demand. "
            f"The event falls outside MSIL's supply base and domestic market exposure. "
            f"No financial impact is modelled; monitoring only is recommended."
        )
        para1 = (
            f"The scoring engine determined that {geography} is not within MSIL's supply base "
            f"or relevant commodity chain. No plant, supplier, or demand pathway is exposed to "
            f"this event type from this geography. The knowledge-graph propagation produced zero "
            f"affected nodes."
        )
        para2 = (
            f"Monte Carlo simulation was not run for this event. All financial impacts are zero "
            f"by design. If new information emerges linking this event to MSIL's supply chain "
            f"(e.g. a Tier-2 supplier in {geography}), re-score with an updated event description."
        )
        mit = [
            f"No immediate procurement or logistics action required.",
            f"Log in watchlist for 30 days in case secondary effects emerge (e.g. freight re-routing, commodity contagion).",
        ]
        wl = [
            f"Secondary commodity or freight effects from {geography} — monitor if any India-linked material (steel, rubber, semiconductor) is sourced from this region.",
        ]

    elif channel == "demand_opportunity":
        uplift_units = kn.get("demand_uplift_units", demand.get("demand_uplift_units", 0))
        uplift_rev   = kn.get("demand_uplift_revenue_inr_cr", demand.get("demand_uplift_revenue_inr_cr", 0.0))
        opp_note     = demand.get("demand_opportunity_note", "")
        evt_label    = _evt(event_type)
        exec_summary = (
            f"{_article(evt_label)} {evt_label} centred on {geography} creates a demand uplift opportunity "
            f"for MSIL over an estimated {duration_wks}-week horizon. "
            f"The base-case scenario models an incremental opportunity of "
            f"{_fmt_units(uplift_units)} and {_fmt_inr(uplift_rev)} in estimated additional revenue. "
            f"No supply-chain disruption is modelled; the pathway is purely demand-side positive."
        )
        para1 = (
            f"The event activates the demand opportunity channel. "
            + (f"{opp_note} " if opp_note else "")
            + f"MSIL's broad domestic portfolio — particularly entry-level and mid-size models — "
            f"is well-positioned to capture the incremental demand. "
            f"No supply or materials constraint is projected to limit production ramp."
        )
        para2 = (
            f"The demand uplift model estimates {_fmt_units(uplift_units)} of incremental demand "
            f"and {_fmt_inr(uplift_rev)} in additional revenue over the {duration_wks}-week window. "
            f"Figures are scenario projections; actual capture depends on dealer inventory "
            f"availability, financing penetration, and competitive response."
        )
        mit = [
            f"Alert commercial and marketing teams to the demand uplift signal; prepare inventory and production ramp recommendations for high-opportunity models.",
            f"Engage dealer network to confirm retail readiness and financing bandwidth to capture incremental volumes within the {duration_wks}-week window.",
            f"Review next monthly production plan for capacity headroom to accommodate the upside scenario.",
            f"Prepare targeted consumer activation (EMI subvention, exchange offers) to accelerate retail conversion during the opportunity window.",
        ]
        wl = [
            f"Retail off-take weekly data from FADA — confirms whether the modelled demand signal is converting to actual bookings.",
            f"Competitor response to the same demand trigger — any price/discount action by Hyundai, Tata, or Kia could dilute MSIL's share capture.",
            f"Policy continuation risk — if the positive trigger (e.g. subsidy, rate cut) is reversed within {duration_wks} weeks, re-score immediately.",
        ]

    else:
        # supply or demand (negative) channel
        if channel == "supply":
            if event_type == "company_specific_event":
                channel_phrase = "halting outbound vehicle production"
            else:
                channel_phrase = "disrupting inbound material supply"
        else:
            channel_phrase = "compressing domestic vehicle demand"
        evt_label = _evt(event_type)

        # ── Pull named supplier intelligence from KG ──────────────────────
        canon_mats    = [_canonical(m[0]) for m in materials[:5]] if materials else []
        named_supp    = _get_named_suppliers(canon_mats, geography)
        geo_exposed   = [s for s in named_supp if s["geo_exposed"]]
        low_sub_supp  = [s for s in named_supp if s["substitutability"] == "LOW"]
        n_geo         = len(geo_exposed)

        # ── Executive Summary ─────────────────────────────────────────────
        geo_supp_phrase = (
            f" {n_geo} named supplier{'s' if n_geo != 1 else ''} "
            f"({', '.join(s['name'] for s in geo_exposed[:2])}{'...' if n_geo > 2 else ''}) "
            f"{'are' if n_geo != 1 else 'is'} directly located in {geography} and at immediate risk."
            if geo_exposed else ""
        )
        exec_summary = (
            f"{_article(evt_label)} {evt_label} centred on {geography} has triggered a "
            f"{rating.lower()}-rated supply chain risk for MSIL by {channel_phrase} "
            f"over an estimated {duration_wks}-week horizon.{geo_supp_phrase} "
            f"Under the base case scenario, the modelled impact is {_fmt_units(units_p50)} "
            f"in lost production and {_fmt_inr(rev_p50)} in estimated revenue exposure. "
            f"Adverse scenario projections reach {_fmt_units(units_p90)} and "
            f"{_fmt_inr(rev_p90)} in revenue, with EBITDA sensitivity of approximately "
            f"{_fmt_inr(ebitda_p50)} in the base case."
        )
        # Add structural vulnerability caveat when overall is LOW but single-source suppliers exist.
        # The LOW rating reflects low event-probability; it does NOT mean impact would be small.
        if rating == "LOW" and low_sub_supp:
            n_low = len(low_sub_supp)
            exec_summary += (
                f" Structural note: the LOW rating reflects low probability of supply disruption "
                f"from this event, not low impact severity. {n_low} supplier"
                f"{'s' if n_low != 1 else ''} "
                f"({', '.join(s['name'] for s in low_sub_supp[:2])}{'...' if n_low > 2 else ''}) "
                f"have no pre-qualified alternate — qualification lead time is 3-6 months minimum. "
                f"This structural gap warrants dual-sourcing action independent of this event."
            )

        # ── Impact Assessment ─────────────────────────────────────────────
        low_sub_phrase = (
            f" Of these, {', '.join(s['name'] for s in low_sub_supp[:2])} "
            f"{'carry' if len(low_sub_supp) > 1 else 'carries'} LOW substitutability — "
            f"no pre-qualified alternate source exists, making {'them' if len(low_sub_supp) > 1 else 'it'} "
            f"the highest-priority escalation point."
            if low_sub_supp else ""
        )
        para1 = (
            f"MSIL's {plant_str} {'facility is' if len(exposed) == 1 else 'facilities are'} "
            f"the primary locus of exposure, with {_mat(top_mat)} identified as the highest-risk "
            f"input material based on graph-propagation across the MSIL knowledge graph "
            f"({_get_kg_size()[0]} nodes, {_get_kg_size()[1]} edges). "
            f"Key materials at risk include {mat_list}."
            f"{low_sub_phrase} "
        )
        para1 += (
            f"The event also triggers a demand-side signal, amplifying the overall risk rating "
            f"beyond the supply channel alone." if demand_on else
            f"The risk pathway is primarily through the supply channel; retail demand is not "
            f"directly impacted by this event type."
        )
        para2 = (
            f"Monte Carlo simulation (10,000 trials) translates exposure into {_fmt_units(units_p50)} "
            f"(base case) and {_fmt_units(units_p90)} (adverse scenario) production impact for the disruption window. "
            f"Up to {round(pct_cap, 1)}% of effective monthly capacity at the most exposed plant is "
            f"assessed to be at risk at peak. Revenue sensitivity is {_fmt_inr(rev_p50)} (base case) to "
            f"{_fmt_inr(rev_p90)} (adverse scenario), with EBITDA sensitivity of {_fmt_inr(ebitda_p50)} in the base case. "
            f"Figures are scenario projections based on public data."
        )

        # ── Risk propagation trail (multi-step evidence chain) ───────────────
        geo_names = ", ".join(s["name"] for s in geo_exposed[:3]) if geo_exposed else None
        sorted_plants = sorted(
            plant_imp.items(),
            key=lambda x: x[1].get("pct_capacity_at_risk", 0),
            reverse=True
        )
        plant_evidence = "; ".join(
            f"{p}: {round(d.get('pct_capacity_at_risk', 0), 1)}% capacity at risk "
            f"({d.get('annual_capacity', 0)//1000}K annual capacity)"
            for p, d in sorted_plants[:3]
            if d.get("pct_capacity_at_risk", 0) > 0
        )
        mat_evidence = "; ".join(
            f"{_mat(mat_id)} (cost share {mat_data.get('cost_share_pct', 0):.0f}%, risk score {mat_data.get('risk_score', 0):.2f})"
            for mat_id, mat_data in materials[:3]
        ) if materials else _mat(top_mat)
        low_sub_names = ", ".join(s["name"] for s in low_sub_supp[:3]) if low_sub_supp else None
        n_geo = len(geo_exposed)
        risk_trail = "\n".join([
            f"[1] TRIGGER: {_evt(event_type)} in {geography} "
            f"({severity.upper()} severity, {duration_wks}-week estimated duration)",

            f"[2] SUPPLY EXPOSURE: {n_geo} supplier(s) directly in {geography} "
            f"({geo_names or 'none identified in our supplier database'}). "
            + (f"Low-substitutability suppliers at risk: {low_sub_names}." if low_sub_names else
               "No low-substitutability exposure identified."),

            f"[3] MATERIALS IMPACTED: {mat_evidence}. "
            f"Propagation traced via MSIL knowledge graph "
            f"({_get_kg_size()[0]} nodes, {_get_kg_size()[1]} edges).",

            f"[4] PLANT EXPOSURE: {plant_evidence or plant_str}. "
            f"Capacity at risk is proportional to each plant's dependency on the affected material mix.",

            f"[5] FINANCIAL QUANTIFICATION: Monte Carlo (10,000 trials) → "
            f"Base Case: {_fmt_inr(rev_p50)} revenue / {_fmt_units(units_p50)} at risk; "
            f"Adverse Scenario: {_fmt_inr(rev_p90)} / {_fmt_units(units_p90)}; "
            f"EBITDA sensitivity: {_fmt_inr(ebitda_p50)} (base case).",
        ])

        # ── Structured action plan (supplier-intelligence driven) ─────────
        if named_supp:
            mit, wl, supplier_impact_rows = _supplier_action_plan(
                named_supp, top_mat, geography, duration_wks, mat_list
            )
        else:
            # Fallback when KG supplier data not available
            mit = ["IMMEDIATE ACTIONS (0–48 hours)"]
            if top_mat in ("crude_oil", "natural_gas"):
                mit.append(f"  • Engage petroleum-linked suppliers to confirm inventory cover and explore forward purchase of {_mat(top_mat)} derivatives at pre-disruption prices.")
            elif top_mat in ("aluminium", "steel", "copper", "zinc"):
                mit.append(f"  • Activate secondary or domestic {_mat(top_mat)} suppliers outside {geography} for spot procurement to reduce geographic concentration.")
            else:
                mit.append(f"  • Review {_mat(top_mat)} inventory at {top_plant or 'key plants'} and initiate supplier discussions to increase safety stock for {duration_wks} weeks.")
            if event_type in ("armed_conflict", "sanctions_export_control", "logistics_disruption", "natural_disaster"):
                mit.append(f"  • Logistics: identify any in-transit shipments from {geography} and divert to alternate port if required.")
            mit.append("SHORT-TERM ACTIONS (Week 1–2)")
            mit.append(f"  • Convene cross-functional task force (Procurement, Logistics, Finance) within 48 hours to review Tier-1 exposure in {geography}.")
            mit.append(f"  • Finance to pre-approve emergency procurement budget for spot purchases at up to 15% cost premium.")
            mit.append("MEDIUM-TERM ACTIONS (1–3 months)")
            mit.append(f"  • Build safety stock for {mat_list} to {duration_wks + 4} weeks at key plants.")
            mit.append("LONG-TERM / STRUCTURAL ACTIONS (3–12 months)")
            mit.append(f"  • Implement dual-sourcing policy for all LOW-substitutability materials; target second source qualified within 6 months.")
            wl = []
            supplier_impact_rows = []
            if event_type in ("armed_conflict", "sanctions_export_control"):
                wl.append(f"Strait of Hormuz / Suez shipping volumes and freight rate indices.")
            elif event_type in ("financial_credit_shock", "demand_shock"):
                wl.append(f"RBI repo rate decisions and NBFC disbursement data.")
            else:
                wl.append(f"Official government announcements from {geography} on duration and scope of the {_evt(event_type)}.")
            wl.append(f"{_market_price_ref(top_mat)} — >10% upward move triggers model re-score.")
            wl.append(f"Tier-1 supplier inventory-cover confirmations for {mat_list} due by {(datetime.today() + timedelta(days=7)).strftime('%d %b %Y')}.")

    # ── Confidence disclosure ─────────────────────────────────────────────────
    _ds = scoring_result.get("decision_support", {})
    _conf_band  = _ds.get("confidence_band", "MEDIUM")
    _conf_score = _ds.get("confidence_score", 68)
    confidence_text = (
        f"Overall Assessment Confidence: {_conf_band} ({_conf_score}/100)\n\n"
        "Model is calibrated at 60/60 (100%) on 15 backtest events (5 locked historical + 10 regression) using public data. "
        "Key inputs are public proxies; actual outcomes depend on live inventory buffers and "
        "procurement decisions not captured in this model.\n"
        "• SIAM model-level production data (paywalled at INR 4,400/month) — BSE SEBI LODR filings used as proxy.\n"
        "• Bloomberg commodity price feeds — MCX India public historical data used; intraday volatility not captured.\n"
        "• Internal MSIL inventory buffer levels — public annual report constants used; actual buffers may differ.\n"
        f"• Tier-2 and Tier-3 supplier locations in {geography} — not publicly available; sub-tier exposure is not directly modelled.\n\n"
        "Upgrade path to HIGH confidence: (1) SIAM subscription, (2) Bloomberg API, (3) internal MSIL supplier database. See PROGRESS.md Way Forward."
    )

    # supplier_impact_rows and risk_trail are only generated for supply/demand channels
    _supplier_rows = locals().get("supplier_impact_rows", [])
    _risk_trail    = locals().get("risk_trail", "")

    # ── Structured analytics sections (always generated) ─────────────────────
    _named_supp_for_areas = locals().get("named_supp", [])
    _risk_areas   = _build_risk_areas_table(
        event_type, geography, materials, plant_imp,
        _named_supp_for_areas, demand, duration_wks
    )
    _quant_logic  = _build_quant_logic(plant_imp, kn, duration_wks)
    _vehicle_rows = _build_vehicle_impact(plant_imp, kn)
    _radar_scores = _build_radar_scores(scoring_result, _risk_areas)
    _ribbon_data  = _build_consequence_ribbon(scoring_result, _supplier_rows, _vehicle_rows)

    return {
        "executive_summary":          exec_summary,
        "impact_assessment":          para1 + "\n\n" + para2,
        "mitigation_recommendations": "\n".join(mit),
        "watchlist":                  "\n".join(f"• {w}" for w in wl),
        "confidence_disclosure":      confidence_text,
        "supplier_impact":            _supplier_rows,
        "risk_trail":                 _risk_trail,
        "risk_areas":                 _risk_areas,
        "quant_logic":                _quant_logic,
        "vehicle_impact":             _vehicle_rows,
        "radar_scores":               _radar_scores,
        "consequence_ribbon":         _ribbon_data,
        "generated_at":               datetime.now().strftime("%Y-%m-%d %H:%M"),
        "engine":                     "template_v1 (no API)",
    }


# ============================================================
# EVENT CLASSIFIER — LLM-powered, called once on form submit
# ============================================================

_VALID_EVENT_TYPES = {
    "armed_conflict", "sanctions_export_control", "commodity_price_shock",
    "logistics_disruption", "natural_disaster", "regulatory_tax_change",
    "labor_disruption", "technology_shortage", "currency_macro_shock",
    "demand_shock", "financial_credit_shock", "company_specific_event",
    "competitor_market_event", "infrastructure_failure",
    "agricultural_weather_domestic", "government_policy_domestic",
    "cyber_data_event", "social_reputational", "epidemic_health_domestic",
}

_CLASSIFY_CACHE: dict = {}

def classify_event_llm(description: str, keyword_type: str = "", keyword_geo: str = "") -> dict:
    """
    Use Gemini to classify event type, geography, and commodity from a free-text
    description. Called once on form submit — NOT on every keystroke.

    Returns:
        {
          "event_type":  str,   # one of _VALID_EVENT_TYPES
          "geography":   str,   # e.g. "Gujarat", "Japan", "Middle East"
          "commodity":   str,   # e.g. "rubber", "semiconductor", or ""
          "source":      str,   # "llm" | "keyword_fallback" | "error_fallback"
          "note":        str,   # human-readable explanation of any override
        }
    Falls back to keyword_type / keyword_geo on any API failure.
    """
    if not description or not description.strip():
        return {"event_type": keyword_type, "geography": keyword_geo,
                "commodity": "", "confidence": "low", "reason": "",
                "needs_human_review": True, "source": "keyword_fallback", "note": ""}

    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        return {"event_type": keyword_type, "geography": keyword_geo,
                "commodity": "", "confidence": "low", "reason": "",
                "needs_human_review": True, "source": "keyword_fallback",
                "note": "GOOGLE_API_KEY not set; keyword detection used."}

    cache_key = hashlib.sha256(("classify_v3|" + description.strip().lower()).encode()).hexdigest()[:16]
    if cache_key in _CLASSIFY_CACHE:
        cached = _CLASSIFY_CACHE[cache_key]
        cached["source"] = "llm_cached"
        return cached
    cache_path = _CACHE_DIR / f"classify_{cache_key}.json"
    disk_cached = _read_cache_json(cache_path)
    if disk_cached.get("event_type"):
        disk_cached["source"] = "llm_disk_cached"
        _CLASSIFY_CACHE[cache_key] = dict(disk_cached)
        return disk_cached

    types_list = ", ".join(sorted(_VALID_EVENT_TYPES))
    prompt = f"""You are a supply-chain risk analyst for Maruti Suzuki India Ltd (MSIL).
Classify the following event description and return ONLY a JSON object — no markdown, no explanation.

Event: "{description.strip()}"

Important classification rules:
- Treat Rs, INR, ₹, rupee, and rupees as currency amounts. Do NOT classify as currency_macro_shock unless the event is about exchange rates, FX, rupee depreciation/appreciation, USD, forex, or macro currency movement.
- Diesel, petrol, fuel, crude oil, OPEC, or oil price up/down is commodity_price_shock and commodity should usually be "crude_oil".
- GST, excise, income tax, tax slab, subsidy, rebate, policy incentive, or regulation changes are government_policy_domestic or regulatory_tax_change, not commodity shocks unless a commodity price is directly mentioned.
- If an Indian state/city/plant is mentioned, return the state/city/plant geography instead of "India".
- If the text is unrelated to MSIL/auto/supply/demand, still classify the closest event type but use confidence "low".

Return JSON with exactly these six keys:
  "event_type"  — one of: {types_list}
  "geography"   — the specific country, Indian state, or region where the event occurs.
                  Use Indian state names when applicable (e.g. "Gujarat", "Tamil Nadu",
                  "Haryana", "Maharashtra", "Kerala"). Use country names for international
                  events (e.g. "Japan", "China", "Thailand", "Middle East").
                  Use "India" only if no more specific state is identifiable.
  "commodity"   — the primary input material affected (e.g. "rubber", "steel",
                  "semiconductor", "crude_oil"), or "" if none.
  "confidence"  — "high", "medium", or "low"
  "reason"      — one short sentence explaining the classification.
  "needs_human_review" — true if confidence is low or the event has ambiguous wording, else false.

Return ONLY the JSON object."""

    try:
        sdk_available = True
        client = None
        genai = None
        gtypes = None
        try:
            from google import genai as _genai
            from google.genai import types as _gtypes
            genai = _genai
            gtypes = _gtypes
            client = genai.Client(api_key=api_key)
        except Exception:
            sdk_available = False

        _default_chain = ["gemini-2.5-flash-lite", "gemini-2.0-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
        _primary = os.environ.get("GEMINI_MODEL", _default_chain[0])
        _seen: set = set()
        model_chain = []
        for _m in [_primary] + _default_chain:
            if _m not in _seen:
                _seen.add(_m); model_chain.append(_m)

        raw = None
        for model_name in model_chain:
            try:
                if sdk_available:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=gtypes.GenerateContentConfig(
                            max_output_tokens=512,
                            temperature=0.0,
                            response_mime_type="application/json",
                        ),
                    )
                    raw = (resp.text or "").strip()
                else:
                    raw = _generate_content_rest(
                        api_key=api_key,
                        model_name=model_name,
                        user_prompt=prompt,
                        system_prompt="Return only a valid compact JSON object. No markdown.",
                        max_output_tokens=512,
                        timeout_seconds=max(10, int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30"))),
                        json_mode=True,
                    )
                if raw:
                    break
            except Exception as exc:
                is_quota = "RESOURCE_EXHAUSTED" in str(exc) or "quota" in str(exc).lower()
                is_nf = "NOT_FOUND" in str(exc) or "404" in str(exc)
                if is_quota or is_nf:
                    continue
                raise

        if not raw:
            raise RuntimeError("All models quota-exhausted or returned empty")

        # Strip markdown fences if model wraps in ```json ... ```
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        # Fallback: extract the first JSON object from the raw text
        # (handles cases where model prepends preamble like "Here is the JSON:")
        if not raw.startswith("{"):
            import re as _re
            _m = _re.search(r'\{[^{}]*\}', raw, _re.DOTALL)
            if _m:
                raw = _m.group()

        parsed = json.loads(raw)

        evt = parsed.get("event_type", "").strip()
        geo = parsed.get("geography", "").strip()
        com = parsed.get("commodity", "").strip()
        confidence = str(parsed.get("confidence", "") or "").strip().lower()
        if confidence not in {"high", "medium", "low"}:
            confidence = "medium"
        reason = str(parsed.get("reason", "") or "").strip()
        needs_human_review = bool(parsed.get("needs_human_review", confidence == "low"))

        # Validate event_type — fall back to keyword if LLM returns garbage
        if evt not in _VALID_EVENT_TYPES:
            evt = keyword_type

        note_parts = []
        if keyword_type and evt != keyword_type:
            note_parts.append(f"type: {keyword_type} → {evt}")
        if keyword_geo and geo and geo.lower() != keyword_geo.lower():
            note_parts.append(f"geography: {keyword_geo} → {geo}")

        result = {
            "event_type": evt,
            "geography":  geo or keyword_geo,
            "commodity":  com,
            "confidence": confidence,
            "reason":     reason,
            "needs_human_review": needs_human_review,
            "source":     "llm",
            "note":       "; ".join(note_parts) if note_parts else "",
        }
        _CLASSIFY_CACHE[cache_key] = dict(result)
        _write_cache_json(cache_path, result)
        return result

    except Exception as exc:
        return {
            "event_type": keyword_type,
            "geography":  keyword_geo,
            "commodity":  "",
            "confidence": "low",
            "reason":     "",
            "needs_human_review": True,
            "source":     "error_fallback",
            "note":       f"LLM classify failed ({type(exc).__name__}: {_safe_error_detail(exc)}); keyword detection used.",
        }


# ============================================================
# PUBLIC API — auto-selects Gemini if key present
# ============================================================

def generate_narrative(scoring_result: dict) -> dict:
    """
    Generate narrative. Uses Gemini API if GOOGLE_API_KEY is set,
    otherwise falls back to deterministic template engine.
    """
    cache_payload = {
        "metadata": scoring_result.get("metadata", {}),
        "rating": scoring_result.get("overall_risk_rating"),
        "channel": scoring_result.get("primary_impact_channel"),
        "key_numbers": scoring_result.get("key_numbers", {}),
        "materials": scoring_result.get("top_materials_at_risk", []),
        "demand": scoring_result.get("demand_impact", {}),
        "decision": scoring_result.get("decision_support", {}),
    }
    cache_key = hashlib.sha256(json.dumps(cache_payload, sort_keys=True, default=str).encode()).hexdigest()
    ttl = int(os.environ.get("GEMINI_CACHE_TTL_SECONDS", "86400"))
    has_gemini_key = bool(os.environ.get("GOOGLE_API_KEY"))
    cached = _NARRATIVE_CACHE.get(cache_key)
    if cached and time.time() - cached["ts"] < ttl:
        out = dict(cached["value"])
        # If an earlier run failed before reaching Gemini, do not keep serving
        # that fallback while a key is configured. Retry the API instead.
        if not (has_gemini_key and out.get("api_error")):
            out["cache_hit"] = True
            return out
    cache_path = _CACHE_DIR / f"narrative_{cache_key}.json"
    disk_cached = _read_cache_json(cache_path)
    if disk_cached and time.time() - float(disk_cached.get("ts", 0)) < ttl:
        out = dict(disk_cached.get("value", {}))
        if out and not (has_gemini_key and out.get("api_error")):
            out["cache_hit"] = True
            out["cache_source"] = "disk"
            _NARRATIVE_CACHE[cache_key] = {"ts": float(disk_cached.get("ts", time.time())), "value": out}
            return out

    # Template is always generated first — it's the guaranteed-complete baseline.
    template_out = _generate_template(scoring_result)

    _NARRATIVE_SECTIONS = [
        "executive_summary", "impact_assessment",
        "mitigation_recommendations", "watchlist", "confidence_disclosure",
    ]

    if os.environ.get("GOOGLE_API_KEY"):
        try:
            import threading as _threading
            timeout_seconds = max(10, int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30")))
            in_main_thread = isinstance(_threading.current_thread(), _threading._MainThread)
            if hasattr(signal, "SIGALRM") and in_main_thread:
                def _timeout_handler(signum, frame):
                    raise TimeoutError(f"Gemini narrative timed out after {timeout_seconds}s")
                old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
                signal.alarm(timeout_seconds)
                try:
                    gemini_out = _generate_gemini(scoring_result)
                finally:
                    signal.alarm(0)
                    signal.signal(signal.SIGALRM, old_handler)
            else:
                # SIGALRM only works in main thread; Streamlit runs in worker threads.
                # The Gemini SDK handles its own timeout via the http_options parameter.
                gemini_out = _generate_gemini(scoring_result)

            # Merge: Gemini may only enhance prose sections.
            # mitigation_recommendations and watchlist always come from the template
            # because the template produces the named-supplier, tiered action plan.
            _GEMINI_ENHANCEABLE = {"executive_summary", "impact_assessment", "confidence_disclosure"}
            out = dict(template_out)  # start with complete template as base
            filled_by_gemini = []
            for sec in _NARRATIVE_SECTIONS:
                if sec not in _GEMINI_ENHANCEABLE:
                    continue
                gemini_val = gemini_out.get(sec, "").strip()
                if gemini_val:
                    out[sec] = gemini_val
                    filled_by_gemini.append(sec)
            # Sanitise: replace any Pxx notation Gemini may have written despite the instruction
            _PXX_SUBS = [
                (" P50 ", " base case "), ("(P50)", "(base case)"), ("P50 scenario", "base case"),
                (" P90 ", " adverse scenario "), ("(P90)", "(adverse scenario)"), ("P90 scenario", "adverse scenario"),
                (" P10 ", " optimistic scenario "), ("(P10)", "(optimistic scenario)"),
                ("P50 is", "the base case is"), ("P90 is", "the adverse scenario is"),
            ]
            for sec in _GEMINI_ENHANCEABLE:
                val = out.get(sec, "")
                for old, new in _PXX_SUBS:
                    val = val.replace(old, new)
                out[sec] = val

            # Non-section metadata always comes from Gemini when available
            for k in ("engine", "generated_at", "raw_text", "api_error", "api_load"):
                if k in gemini_out:
                    out[k] = gemini_out[k]

            template_only = [s for s in _NARRATIVE_SECTIONS if s not in filled_by_gemini]
            _al = out.get("api_load", {})
            print(
                f"  Narrative: {out.get('engine', 'gemini')} | "
                f"prompt {_al.get('prompt_chars', 0)} chars | "
                f"response {_al.get('response_time_s', '?')}s | "
                f"gemini sections: {len(filled_by_gemini)}/3 (prose only)"
                + (f" | template fallback for: {template_only}" if template_only else "")
            )
            _NARRATIVE_CACHE[cache_key] = {"ts": time.time(), "value": out}
            _write_cache_json(cache_path, _NARRATIVE_CACHE[cache_key])
            return out
        except Exception as e:
            summary = _gemini_failure_summary(e)
            print(f"  Narrative: Gemini FAILED ({type(e).__name__}: {e}); using template.")
            template_out["engine"] = "template_v1 (Gemini fallback)"
            template_out["api_error"] = summary
            template_out["api_load"] = {
                "prompt_chars": 0,
                "max_output_tokens": 0,
                "timeout_seconds": max(10, int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "30"))),
                "calls_this_assessment": 1,
            }
            _NARRATIVE_CACHE[cache_key] = {"ts": time.time(), "value": template_out}
            _write_cache_json(cache_path, _NARRATIVE_CACHE[cache_key])
            return template_out
    else:
        print("  Narrative: template_v1 (set GOOGLE_API_KEY for Gemini LLM)")
    out = template_out
    out["api_error"] = "GOOGLE_API_KEY is not configured; template fallback used."
    out["api_load"] = {
        "prompt_chars": 0,
        "max_output_tokens": 0,
        "timeout_seconds": 0,
        "calls_this_assessment": 0,
    }
    _NARRATIVE_CACHE[cache_key] = {"ts": time.time(), "value": out}
    _write_cache_json(cache_path, _NARRATIVE_CACHE[cache_key])
    return out


if __name__ == "__main__":
    sys.path.insert(0, ROOT + "/04_Scripts/scripts")
    from scoring_engine import score_event

    test_event = {
        "event_description": "Iran-Israel armed conflict escalates; Strait of Hormuz shipping at risk",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }

    print("Scoring event...")
    result = score_event(test_event)

    print("Generating narrative...")
    narrative = generate_narrative(result)

    print("\n" + "=" * 70)
    for section in ["executive_summary", "impact_assessment",
                    "mitigation_recommendations", "watchlist", "confidence_disclosure"]:
        print(f"\n--- {section.upper().replace('_', ' ')} ---")
        print(narrative.get(section, "[missing]"))
    print("=" * 70)
    print(f"\nEngine: {narrative['engine']}")

    out = (f"{ROOT}/05_Knowledge_Graph/processed/reports/"
           f"narrative_iran_israel_{datetime.today().strftime('%Y%m%d')}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(narrative, f, indent=2, ensure_ascii=False)
    print(f"Saved: {out}")
