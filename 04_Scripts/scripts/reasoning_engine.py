"""Importable wrapper for 40_reasoning_engine.py."""
import importlib.util
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "_re40", f"{ROOT}/04_Scripts/scripts/40_reasoning_engine.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

build_reasoning  = _mod.build_reasoning
RISK_PLAIN       = _mod.RISK_PLAIN
PLANT_PLAIN      = _mod.PLANT_PLAIN
MATERIAL_PLAIN   = _mod.MATERIAL_PLAIN
plain_impact     = _mod.plain_impact
