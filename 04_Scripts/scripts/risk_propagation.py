import importlib.util, sys, os
_f = os.path.join(os.path.dirname(__file__), "24_risk_propagation.py")
_spec = importlib.util.spec_from_file_location("risk_propagation_impl", _f)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["risk_propagation_impl"] = _mod
_spec.loader.exec_module(_mod)
load_graph = _mod.load_graph
propagate_risk = _mod.propagate_risk
compute_rei_rsi = _mod.compute_rei_rsi
