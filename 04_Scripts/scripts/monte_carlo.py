import importlib.util, sys, os
_f = os.path.join(os.path.dirname(__file__), "25_monte_carlo.py")
_spec = importlib.util.spec_from_file_location("monte_carlo_impl", _f)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["monte_carlo_impl"] = _mod
_spec.loader.exec_module(_mod)
run_monte_carlo = _mod.run_monte_carlo
AVG_REVENUE_PER_VEHICLE = _mod.AVG_REVENUE_PER_VEHICLE
