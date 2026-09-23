"""
System health check for the MSIL Supply Chain Intelligence System.

Purpose:
    Fast robustness audit before demos or handoff.

Checks:
    - Required files and generated artifacts exist.
    - Key CSVs are readable and have expected minimum row counts.
    - Knowledge graph loads and has the expected rough scale.
    - Core scoring and reasoning engines run.
    - Generated outputs are written to processed/reports/.

Usage:
    python3 04_Scripts/scripts/41_system_health_check.py
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd


ROOT = Path(os.environ.get(
    "MSIL_ROOT",
    Path(__file__).resolve().parents[2],
))
SCRIPTS = ROOT / "04_Scripts" / "scripts"
KG = ROOT / "05_Knowledge_Graph" / "kg"
PROCESSED = ROOT / "05_Knowledge_Graph" / "processed"
REPORTS = PROCESSED / "reports"
LIVE_CACHE = PROCESSED / "live_cache"
REPORTS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(SCRIPTS))

from env_loader import load_project_env
load_project_env(str(ROOT))


CHECKS: list[dict] = []


def record(name: str, status: str, detail: str = "", severity: str = "INFO"):
    CHECKS.append({
        "name": name,
        "status": status,
        "severity": severity,
        "detail": detail,
    })


def require_file(path: Path, label: str, severity: str = "ERROR"):
    if path.exists():
        record(label, "PASS", str(path))
        return True
    record(label, "FAIL", f"Missing: {path}", severity)
    return False


def check_csv(path: Path, label: str, min_rows: int = 1, severity: str = "ERROR"):
    if not require_file(path, label, severity):
        return
    try:
        rows = len(pd.read_csv(path, usecols=[0]))
        if rows >= min_rows:
            record(f"{label} row count", "PASS", f"{rows:,} rows")
        else:
            record(f"{label} row count", "FAIL", f"{rows:,} rows < expected {min_rows:,}", severity)
    except Exception as exc:
        record(f"{label} readable", "FAIL", str(exc), severity)


def check_files():
    required = [
        ROOT / "PROGRESS.md",
        ROOT / "METHODOLOGY.md",
        ROOT / "requirements.txt",
        SCRIPTS / "app.py",
        SCRIPTS / "26_scoring_engine.py",
        SCRIPTS / "40_reasoning_engine.py",
        SCRIPTS / "38_board_pdf.py",
        KG / "msil_supply_chain_kg.pkl",
        KG / "msil_supply_chain_kg.graphml",
    ]
    for path in required:
        require_file(path, f"Required file: {path.name}")


def check_datasets():
    checks = [
        (KG / "nodes" / "plants.csv", "KG plants", 5),
        (KG / "nodes" / "vehicle_models.csv", "KG vehicle models", 20),
        (KG / "nodes" / "materials.csv", "KG materials", 10),
        (KG / "nodes" / "suppliers.csv", "KG suppliers", 20),
        (KG / "edges" / "model_uses_material.csv", "KG model-material edges", 100),
        (PROCESSED / "worldbank_pinksheet_msil_focus.csv", "World Bank focus data", 1000),
        (PROCESSED / "ppac_retail_fuel_prices.csv", "PPAC fuel prices", 1000),
        (PROCESSED / "siam_msil_model_volumes.csv", "MSIL production volumes", 100),
        (PROCESSED / "fada_msil_retail_monthly.csv", "FADA retail data", 24),
        (PROCESSED / "rbi_inr_usd_2015_2026.csv", "USD/INR FX data", 1000),
    ]
    for path, label, min_rows in checks:
        check_csv(path, label, min_rows)

    advisory = [
        (ROOT / "05_Knowledge_Graph" / "raw_data" / "comtrade_india_imports_public.csv", "Comtrade public preview", 30),
        (PROCESSED / "freight_cost_index.csv", "Freight proxy", 1),
    ]
    for path, label, min_rows in advisory:
        check_csv(path, label, min_rows, severity="WARN")


def check_graph():
    try:
        import pickle
        with open(KG / "msil_supply_chain_kg.pkl", "rb") as f:
            graph = pickle.load(f)
        nodes = graph.number_of_nodes()
        edges = graph.number_of_edges()
        if nodes >= 150 and edges >= 500:
            record("Knowledge graph scale", "PASS", f"{nodes} nodes, {edges} edges")
        else:
            record("Knowledge graph scale", "FAIL", f"{nodes} nodes, {edges} edges", "ERROR")
    except Exception as exc:
        record("Knowledge graph load", "FAIL", str(exc), "ERROR")


def check_engines():
    event = {
        "event_description": "Iran-Israel armed conflict; Strait of Hormuz disrupted",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": datetime.today().strftime("%Y-%m-%d"),
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }
    try:
        from scoring_engine import score_event
        result = score_event(event)
        p50 = result["key_numbers"]["revenue_impact_P50_inr_cr"]
        rating = result["overall_risk_rating"]
        record("Scoring engine", "PASS", f"rating={rating}, P50={p50} Cr")
    except Exception as exc:
        record("Scoring engine", "FAIL", str(exc), "ERROR")
        return

    try:
        from reasoning_engine import build_reasoning
        reasoning = build_reasoning(result)
        edge_count = len(reasoning.get("edges", []))
        if edge_count:
            record("Reasoning engine", "PASS", f"{edge_count} explained connections")
        else:
            record("Reasoning engine", "FAIL", "No explanation edges generated", "ERROR")
    except Exception as exc:
        record("Reasoning engine", "FAIL", str(exc), "ERROR")

    try:
        from relevance_filter import filter_relevant_events, row_has_business_context
        sample = pd.DataFrame([{
            "taxonomy_type": "armed_conflict",
            "Actor1CountryCode": "IRN",
            "Actor2CountryCode": "ISR",
            "ActionGeo_CountryCode": "IRN",
            "Actor1Name": "IRAN",
            "Actor2Name": "ISRAEL",
            "ActionGeo_FullName": "Strait of Hormuz",
            "NumArticles": 20,
            "GoldsteinScale": -8,
            "SOURCEURL": "https://example.com/oil-shipping-risk",
        }])
        filtered = filter_relevant_events(sample, threshold=0.65, require_business_context=True)
        if len(filtered) == 1 and row_has_business_context(sample.iloc[0]):
            record("GDELT relevance filter", "PASS", "Sample high-impact event retained")
        else:
            record("GDELT relevance filter", "FAIL", "Sample high-impact event was filtered out", "ERROR")
    except Exception as exc:
        record("GDELT relevance filter", "FAIL", str(exc), "ERROR")


def check_docs():
    cowork = ROOT / "COWORK_RESTART_PROMPT.md"
    if cowork.exists():
        text = cowork.read_text(encoding="utf-8")
        if "Phase 7 is in progress" in text:
            record("Restart prompt freshness", "FAIL", "Still says Phase 7 is in progress", "WARN")
        else:
            record("Restart prompt freshness", "PASS", "Reflects Phase 7 completion")


def check_demo_readiness():
    today = datetime.today().strftime("%Y%m%d")

    live_manifest = LIVE_CACHE / f"live_manifest_{today}.json"
    if live_manifest.exists():
        try:
            manifest = json.loads(live_manifest.read_text(encoding="utf-8"))
            required = [
                manifest.get("daily_intelligence_json"),
                manifest.get("prophet_csv"),
                manifest.get("lstm_csv"),
                manifest.get("risk_outlook_json"),
                manifest.get("alerts_json"),
            ]
            missing = [str(p) for p in required if not p or not Path(p).exists()]
            if manifest.get("cache_date") == today and not missing:
                record("Today's live dashboard cache", "PASS", f"cache_date={manifest.get('cache_date')}")
            else:
                record("Today's live dashboard cache", "FAIL", f"Missing cache artifacts: {missing[:3]}", "WARN")
        except Exception as exc:
            record("Today's live dashboard cache", "FAIL", f"Unreadable manifest: {exc}", "WARN")
    else:
        record("Today's live dashboard cache", "FAIL", f"No manifest for {today}; dashboard will refresh on open", "WARN")

    latest_report = REPORTS / "data_refresh_latest.json"
    if latest_report.exists():
        try:
            report = json.loads(latest_report.read_text(encoding="utf-8"))
            generated = str(report.get("generated_at", ""))
            freshness = report.get("freshness", []) or []
            stale = [r for r in freshness if r.get("status") != "FRESH"]
            if generated.startswith(datetime.today().strftime("%Y-%m-%d")) and not stale:
                record("Public data refresh report", "PASS", f"generated_at={generated}")
            else:
                record("Public data refresh report", "FAIL", f"generated_at={generated}; stale datasets={len(stale)}", "WARN")
        except Exception as exc:
            record("Public data refresh report", "FAIL", f"Unreadable refresh report: {exc}", "WARN")
    else:
        record("Public data refresh report", "FAIL", "No data_refresh_latest.json found", "WARN")

    if os.environ.get("GOOGLE_API_KEY"):
        record("Gemini API key configuration", "PASS", "GOOGLE_API_KEY is configured; runtime network/quota is checked during app use")
    else:
        record("Gemini API key configuration", "PASS", "Optional GOOGLE_API_KEY not set; app will use deterministic local scoring and template fallback")

    stress_files = sorted(REPORTS.glob(f"stress_test_{today}.json"))
    extended_files = sorted(REPORTS.glob(f"extended_validation_{today}.csv"))
    if stress_files:
        record("Today's stress-test report", "PASS", stress_files[-1].name)
    else:
        record("Today's stress-test report", "FAIL", "Run 42_scenario_stress_test.py before demo", "WARN")
    if extended_files:
        record("Today's extended-validation report", "PASS", extended_files[-1].name)
    else:
        record("Today's extended-validation report", "FAIL", "Run 43_extended_validation.py before demo", "WARN")


def write_outputs():
    hard_failures = [c for c in CHECKS if c["status"] == "FAIL" and c["severity"] == "ERROR"]
    warnings = [c for c in CHECKS if c["status"] == "FAIL" and c["severity"] == "WARN"]
    counts = {
        "PASS": sum(c["status"] == "PASS" for c in CHECKS),
        "ERROR_FAIL": len(hard_failures),
        "WARN": len(warnings),
    }
    overall = "PASS" if not hard_failures else "FAIL"

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "overall_status": overall,
        "counts": counts,
        "hard_failures": hard_failures,
        "warnings": warnings,
        "checks": CHECKS,
    }
    json_path = REPORTS / f"system_health_{datetime.today().strftime('%Y%m%d')}.json"
    md_path = REPORTS / f"system_health_{datetime.today().strftime('%Y%m%d')}.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# MSIL System Health Check",
        "",
        f"Generated: {payload['generated_at']}",
        f"Overall status: **{overall}**",
        f"Checks: {counts['PASS']} pass, {counts['ERROR_FAIL']} hard fail, {counts['WARN']} warning",
        "",
        "## Findings",
        "",
    ]
    for c in CHECKS:
        mark = "PASS" if c["status"] == "PASS" else ("WARN" if c["severity"] == "WARN" else "FAIL")
        lines.append(f"- **{mark}** — {c['name']}: {c['detail']}")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Overall status: {overall}")
    print(f"Checks: {counts['PASS']} pass, {counts['ERROR_FAIL']} hard fail, {counts['WARN']} warning")
    if warnings:
        print(f"Warnings: {len(warnings)}")
    print(f"Saved: {json_path}")
    print(f"Saved: {md_path}")
    return 1 if hard_failures else 0


def main():
    check_files()
    check_datasets()
    check_graph()
    check_engines()
    check_docs()
    check_demo_readiness()
    return write_outputs()


if __name__ == "__main__":
    raise SystemExit(main())
