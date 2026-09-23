"""Importable wrapper for 37_narrative_engine.py."""
import importlib.util, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "_ne37", f"{ROOT}/04_Scripts/scripts/37_narrative_engine.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

generate_narrative  = _mod.generate_narrative
classify_event_llm  = _mod.classify_event_llm
