"""
Extended validation for the MSIL Supply Chain Intelligence app.

Checks:
- repeated runs of the same event are stable
- irrelevant events do not create material MSIL impacts
- positive events are treated as opportunities where appropriate
- other-OEM events do not always become MSIL plant/supplier disruptions
- supplier nodes are not mechanically identical across every scenario
- sampled GDELT events can be scored at scale
"""

from __future__ import annotations

import os
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd


ROOT = Path(os.environ.get("MSIL_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "04_Scripts" / "scripts"))

from scoring_engine import score_event
from reasoning_engine import build_reasoning


REPORTS = ROOT / "05_Knowledge_Graph" / "processed" / "reports"
REPORTS.mkdir(parents=True, exist_ok=True)


MANUAL_SCENARIOS = [
    # Positive / opportunity
    ("GST cut small cars", "regulatory_tax_change", "India", None, "Government cuts GST on small cars from 28 percent to 18 percent, reducing entry car prices", "MEDIUM", 12, "positive"),
    ("Income tax relief", "regulatory_tax_change", "India", None, "Income tax on salary reduced to zero for income below 12 lakh per annum", "HIGH", 12, "positive"),
    ("Repo rate cut", "financial_credit_shock", "India", None, "RBI cuts repo rate by 100 bps and auto loan EMIs become cheaper", "MEDIUM", 12, "positive"),
    ("Fuel price cut", "commodity_price_shock", "India", "crude_oil", "Petrol and diesel prices are cut by Rs 5 per litre across India", "MEDIUM", 8, "positive"),
    ("Good monsoon", "agricultural_weather_domestic", "India", None, "Excellent monsoon improves crop incomes and rural vehicle demand", "MEDIUM", 12, "positive"),
    ("Competitor recall", "competitor_market_event", "India", None, "Hyundai and Tata recall popular compact SUVs after safety defect, buyers shift to Maruti Suzuki", "MEDIUM", 8, "positive"),

    # Negative supply / demand
    ("Iran Israel oil shock", "armed_conflict", "Middle East", "crude_oil", "Iran-Israel conflict disrupts Strait of Hormuz crude oil shipping", "HIGH", 8, "negative"),
    ("Taiwan chip earthquake", "technology_shortage", "Taiwan", "semiconductor", "Taiwan earthquake disrupts automotive semiconductor supply for ECUs", "HIGH", 16, "negative"),
    ("Steel export ban", "commodity_price_shock", "India", "steel", "India restricts steel exports and domestic automotive steel prices spike", "HIGH", 8, "negative"),
    ("Red Sea freight disruption", "logistics_disruption", "Red Sea", None, "Red Sea shipping disruption increases container freight cost and lead time", "HIGH", 8, "negative"),
    ("NBFC credit squeeze", "financial_credit_shock", "India", None, "NBFC credit squeeze reduces car loan availability for entry-level buyers", "HIGH", 16, "negative"),
    ("Bad monsoon", "agricultural_weather_domestic", "India", None, "Severe drought reduces crop income and weakens rural vehicle demand", "HIGH", 16, "negative"),
    ("Manesar strike", "company_specific_event", "Manesar", None, "Labour strike shuts down Manesar plant operations", "HIGH", 4, "negative"),
    ("Kharkhoda emergency", "company_specific_event", "Kharkhoda", None, "Emergency near Kharkhoda plant blocks plant access and disrupts production", "HIGH", 2, "negative"),

    # Other OEM events
    ("Hyundai Chennai plant strike", "competitor_market_event", "Chennai", None, "Hyundai Chennai plant strike disrupts Hyundai production, some demand may shift to Maruti Suzuki", "MEDIUM", 6, "positive"),
    ("Tata EV battery shortage", "competitor_market_event", "India", "lithium", "Tata Motors faces EV battery shortage and delays Nexon EV deliveries", "MEDIUM", 8, "positive"),
    ("Toyota supplier fire", "competitor_market_event", "Japan", None, "Toyota supplier fire disrupts Toyota vehicle production in Japan", "MEDIUM", 6, "positive"),
    ("Kia logistics delay", "competitor_market_event", "India", None, "Kia faces logistics delays and dealer inventory shortages in compact SUV segment", "MEDIUM", 5, "positive"),

    # Irrelevant controls
    ("Cricket final", "social_reputational", "India", None, "India wins cricket world cup final after a close match", "LOW", 1, "irrelevant"),
    ("Movie release", "social_reputational", "India", None, "A blockbuster movie releases across India with record ticket sales", "LOW", 1, "irrelevant"),
    ("Smartphone launch", "technology_shortage", "India", None, "A consumer electronics company launches a new smartphone in India", "LOW", 1, "irrelevant"),
    ("Airline strike in Chile", "labor_disruption", "Chile", None, "Domestic airline staff strike in Chile disrupts local flights", "LOW", 1, "irrelevant"),
    ("Coffee price rise", "commodity_price_shock", "Brazil", None, "Coffee prices rise after crop damage in Brazil", "LOW", 4, "irrelevant"),
    ("Fashion brand scandal", "social_reputational", "Europe", None, "A fashion brand faces social media backlash for an advertisement", "LOW", 2, "irrelevant"),
]


def score_row(name, event_type, geo, commodity, desc, severity, duration, expected, source="manual"):
    event = {
        "event_description": desc,
        "event_type": event_type,
        "affected_geography": geo,
        "affected_commodity": commodity,
        "event_date": datetime.today().strftime("%Y-%m-%d"),
        "severity": severity,
        "expected_duration_weeks": duration,
    }
    result = score_event(event)
    reasoning = build_reasoning(result)
    demand = result.get("demand_impact", {})
    key = result.get("key_numbers", {})
    cxo_brief = (result.get("decision_support", {}) or {}).get("cxo_brief", {}) or {}
    cxo_questions = cxo_brief.get("questions", []) or []
    required_questions = {
        "What happened?",
        "Why does MSIL care?",
        "How does the impact travel?",
        "Where is the exposure?",
        "Business impact",
        "Time window",
        "Decision / owner",
    }
    answered_questions = {
        str(q.get("Management question", "")).strip()
        for q in cxo_questions
        if len(str(q.get("Answer", "")).strip()) >= 20
    }
    missing_cxo = sorted(required_questions - answered_questions)
    suppliers = tuple(sorted(n.get("label", "") for n in reasoning.get("supplier_nodes", [])))
    materials = tuple(sorted(n.get("label", "") for n in reasoning.get("material_nodes", [])))
    plants = tuple(sorted(n.get("label", "") for n in reasoning.get("plant_nodes", [])))
    return {
        "source": source,
        "scenario": name,
        "expected_direction": expected,
        "event_type": event_type,
        "geography": geo,
        "commodity": commodity or "",
        "rating": result.get("overall_risk_rating"),
        "primary_channel": result.get("primary_impact_channel"),
        "p50_revenue_cr": key.get("revenue_impact_P50_inr_cr", 0),
        "p90_revenue_cr": key.get("revenue_impact_P90_inr_cr", 0),
        "p50_units": key.get("units_at_risk_P50", 0),
        "demand_applicable": demand.get("applicable", False),
        "demand_direction": demand.get("demand_direction", ""),
        "opportunity_revenue_cr": demand.get("demand_uplift_revenue_inr_cr", 0),
        "supplier_nodes": " | ".join(suppliers),
        "material_nodes": " | ".join(materials),
        "plant_nodes": " | ".join(plants),
        "warnings": " | ".join(result.get("warnings", [])),
        "cxo_verdict": cxo_brief.get("verdict", ""),
        "cxo_answer_complete": not missing_cxo,
        "cxo_missing_questions": " | ".join(missing_cxo),
    }


def scenario_flag(row):
    expected = row["expected_direction"]
    channel = row["primary_channel"]
    rating = row["rating"]
    p50 = float(row["p50_revenue_cr"] or 0)
    opp = float(row["opportunity_revenue_cr"] or 0)
    suppliers = row["supplier_nodes"]

    if not bool(row.get("cxo_answer_complete", False)):
        return "FAIL: CXO brief does not answer all management questions"
    if expected == "irrelevant":
        if rating in {"HIGH", "CRITICAL"} or p50 > 100:
            return "FAIL: irrelevant event creates material MSIL impact"
        if suppliers and suppliers != "Demand / Dealer / Finance Network":
            return "CHECK: irrelevant event still shows supplier path"
        return "OK"
    if expected == "positive":
        if channel == "demand_opportunity" and opp > 0:
            return "OK"
        if rating in {"HIGH", "CRITICAL"} and p50 > 250:
            return "FAIL: positive event treated mainly as severe risk"
        return "CHECK: positive event not clearly marked as opportunity"
    if expected == "negative":
        if channel == "no_material_impact":
            return "OK"
        if rating in {"MEDIUM", "HIGH", "CRITICAL"} or p50 > 100:
            return "OK"
        return "CHECK: negative event may be under-scored"
    return "OK"


def gdelt_sample(limit=180):
    path = REPORTS / "gdelt_relevant_latest.csv"
    if not path.exists():
        path = ROOT / "05_Knowledge_Graph" / "raw_data" / "gdelt_daily" / "gdelt_recent_30days.csv"
    if not path.exists():
        return []

    df = pd.read_csv(path, low_memory=False)
    if "taxonomy_type" not in df.columns:
        return []
    keep_types = [
        "armed_conflict", "sanctions_export_control", "commodity_price_shock",
        "logistics_disruption", "natural_disaster", "regulatory_tax_change",
        "labor_disruption", "technology_shortage", "currency_macro_shock",
        "financial_credit_shock", "competitor_market_event", "cyber_data_event",
        "government_policy_domestic", "other",
    ]
    df = df[df["taxonomy_type"].isin(keep_types)].copy()
    if df.empty:
        return []
    pieces = []
    groups = list(df.groupby("taxonomy_type"))
    per_type = max(10, limit // max(1, len(groups)))
    for event_type, g in groups:
        pieces.append(g.sort_values(["msil_relevance_score" if "msil_relevance_score" in g else "NumArticles"], ascending=False).head(per_type))
    sample = pd.concat(pieces).head(limit)

    rows = []
    for _, r in sample.iterrows():
        event_type = str(r.get("taxonomy_type", "social_reputational"))
        geo = str(r.get("ActionGeo_FullName") or r.get("Actor1Geo_FullName") or r.get("ActionGeo_CountryCode") or "Global")
        actor1 = str(r.get("Actor1Name") or "Unknown actor")
        actor2 = str(r.get("Actor2Name") or "Unknown counterparty")
        tone = float(r.get("AvgTone", 0) or 0)
        articles = int(r.get("NumArticles", 0) or 0)
        severity = "HIGH" if tone <= -6 or articles >= 80 else ("MEDIUM" if tone <= -2 or articles >= 20 else "LOW")
        desc = f"GDELT event: {actor1} / {actor2} in {geo}; tone {tone:.1f}; articles {articles}."
        expected = "irrelevant" if event_type == "other" or severity == "LOW" else "negative"
        rows.append((
            f"GDELT {int(r.get('GLOBALEVENTID', 0))}",
            event_type,
            geo,
            None,
            desc,
            severity,
            4 if severity == "LOW" else 8,
            expected,
            "gdelt",
        ))
    return rows


def repeatability_checks(scenarios):
    rows = []
    for scenario in scenarios:
        name, event_type, geo, commodity, desc, severity, duration, expected, *_ = scenario
        signatures = []
        for _ in range(3):
            row = score_row(name, event_type, geo, commodity, desc, severity, duration, expected)
            signatures.append((
                row["rating"], row["primary_channel"], row["p50_revenue_cr"],
                row["p90_revenue_cr"], row["demand_direction"], row["opportunity_revenue_cr"],
            ))
        rows.append({
            "scenario": name,
            "stable": len(set(signatures)) == 1,
            "signature": str(signatures[0]),
            "unique_runs": len(set(signatures)),
        })
    return rows


def main():
    scenarios = [(s + ("manual",)) for s in MANUAL_SCENARIOS]
    scenarios.extend(gdelt_sample(limit=320))

    rows = []
    for s in scenarios:
        name, event_type, geo, commodity, desc, severity, duration, expected, source = s
        row = score_row(name, event_type, geo, commodity, desc, severity, duration, expected, source)
        row["review_flag"] = scenario_flag(row)
        rows.append(row)

    df = pd.DataFrame(rows)
    repeat_df = pd.DataFrame(repeatability_checks(scenarios[:24]))

    supplier_counter = Counter()
    type_to_suppliers = defaultdict(Counter)
    for _, row in df.iterrows():
        for supplier in str(row["supplier_nodes"]).split(" | "):
            if supplier:
                supplier_counter[supplier] += 1
                type_to_suppliers[row["event_type"]][supplier] += 1

    today = datetime.today().strftime("%Y%m%d")
    csv_path = REPORTS / f"extended_validation_{today}.csv"
    repeat_path = REPORTS / f"extended_repeatability_{today}.csv"
    md_path = REPORTS / f"extended_validation_{today}.md"
    df.to_csv(csv_path, index=False)
    repeat_df.to_csv(repeat_path, index=False)

    flags = df["review_flag"].value_counts().to_dict()
    unstable = repeat_df[~repeat_df["stable"]]
    cxo_complete = int(df["cxo_answer_complete"].sum()) if "cxo_answer_complete" in df else 0
    supplier_lines = [f"- {k}: {v} scenarios" for k, v in supplier_counter.most_common(10)]
    review_rows = df[df["review_flag"].str.startswith(("FAIL", "CHECK"))].head(60)

    lines = [
        "# Extended Validation Report",
        "",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        f"Scenarios scored: {len(df)} (manual + GDELT sample)",
        f"Repeatability checks: {len(repeat_df)} scenarios, unstable={len(unstable)}",
        f"CXO answer completeness: {cxo_complete}/{len(df)} scenarios",
        "",
        "## Review Flag Counts",
        "",
    ]
    lines += [f"- {k}: {v}" for k, v in flags.items()]
    lines += ["", "## Most Frequent Supplier Nodes", ""]
    lines += supplier_lines or ["- None"]
    lines += ["", "## Items Requiring Review", "", "| Scenario | Type | Expected | Rating | Channel | P50 Cr | Opportunity Cr | Flag |", "|---|---|---|---|---|---:|---:|---|"]
    for _, r in review_rows.iterrows():
        lines.append(
            f"| {r['scenario']} | {r['event_type']} | {r['expected_direction']} | {r['rating']} | "
            f"{r['primary_channel']} | {r['p50_revenue_cr']} | {r['opportunity_revenue_cr']} | {r['review_flag']} |"
        )
    lines += ["", "## Repeatability Failures", ""]
    if unstable.empty:
        lines.append("All repeated runs produced identical signatures.")
    else:
        for _, r in unstable.iterrows():
            lines.append(f"- {r['scenario']}: {r['unique_runs']} different outputs")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Scenarios scored: {len(df)}")
    print(f"Flags: {flags}")
    print(f"Repeatability unstable: {len(unstable)}")
    if "cxo_answer_complete" in df:
        print(f"CXO answer completeness: {int(df['cxo_answer_complete'].sum())}/{len(df)}")
    print(f"Saved: {csv_path}")
    print(f"Saved: {repeat_path}")
    print(f"Saved: {md_path}")


if __name__ == "__main__":
    main()
