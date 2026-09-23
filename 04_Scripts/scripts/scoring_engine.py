import importlib.util, sys, os
_f = os.path.join(os.path.dirname(__file__), "26_scoring_engine.py")
_spec = importlib.util.spec_from_file_location("scoring_engine_impl", _f)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["scoring_engine_impl"] = _mod
_spec.loader.exec_module(_mod)
score_event = _mod.score_event
format_report = _mod.format_report
get_commodity_shock_params = _mod.get_commodity_shock_params
get_forecasted_commodity_params = _mod.get_forecasted_commodity_params
score_event_with_forecast = _mod.score_event_with_forecast
