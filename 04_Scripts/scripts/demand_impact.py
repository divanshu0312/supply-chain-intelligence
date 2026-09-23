import importlib.util, sys, os
_f = os.path.join(os.path.dirname(__file__), "28_demand_impact.py")
_spec = importlib.util.spec_from_file_location("demand_impact_impl", _f)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["demand_impact_impl"] = _mod
_spec.loader.exec_module(_mod)
compute_demand_impact      = _mod.compute_demand_impact
detect_policy_sentiment    = _mod.detect_policy_sentiment
detect_agri_sentiment      = _mod.detect_agri_sentiment
detect_social_sentiment    = _mod.detect_social_sentiment
detect_competitor_sentiment= _mod.detect_competitor_sentiment
_is_price_crash            = _mod._is_price_crash
DEMAND_EVENT_TYPES         = _mod.DEMAND_EVENT_TYPES
RURAL_EXPOSURE             = _mod.RURAL_EXPOSURE
LOAN_PENETRATION           = _mod.LOAN_PENETRATION
