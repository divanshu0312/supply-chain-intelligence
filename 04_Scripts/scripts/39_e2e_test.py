"""
End-to-end integration test: event input → full PDF report in one command.
Tests the complete Phase 1–6 pipeline.
"""
import sys, os, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MPLCONFIGDIR", os.path.join(ROOT, ".matplotlib-cache"))
os.makedirs(os.environ["MPLCONFIGDIR"], exist_ok=True)
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

from board_pdf import generate_full_report
from datetime import datetime

TEST_EVENTS = [
    {
        "name": "Iran-Israel (armed conflict + crude oil)",
        "event_dict": {
            "event_description": "Iran-Israel armed conflict; Strait of Hormuz disrupted",
            "event_type": "armed_conflict",
            "affected_geography": "Middle East",
            "affected_commodity": "crude_oil",
            "event_date": "2026-05-01",
            "severity": "HIGH",
            "expected_duration_weeks": 8,
        }
    },
    {
        "name": "India NBFC credit crisis (demand shock)",
        "event_dict": {
            "event_description": "NBFC credit squeeze; auto loan availability drops sharply",
            "event_type": "financial_credit_shock",
            "affected_geography": "India",
            "affected_commodity": None,
            "event_date": "2026-05-01",
            "severity": "HIGH",
            "expected_duration_weeks": 20,
        }
    },
]

print("=== MSIL SC Intelligence System — End-to-End Test ===\n")
results = []

for test in TEST_EVENTS:
    print(f"Testing: {test['name']}")
    start = time.time()
    try:
        pdf_path = generate_full_report(test["event_dict"], use_llm=bool(os.environ.get("ANTHROPIC_API_KEY")))
        size_kb = os.path.getsize(pdf_path) / 1024
        elapsed = time.time() - start
        print(f"  ✅ PDF: {os.path.basename(pdf_path)} ({size_kb:.0f} KB, {elapsed:.1f}s)")
        results.append({"test": test["name"], "status": "PASS", "pdf": pdf_path, "size_kb": size_kb})
    except Exception as e:
        print(f"  ❌ FAILED: {e}")
        results.append({"test": test["name"], "status": "FAIL", "error": str(e)})

print(f"\n=== Results: {sum(1 for r in results if r['status'] == 'PASS')}/{len(results)} passed ===")
