import importlib.util, sys, os
_f = os.path.join(os.path.dirname(__file__), "23_event_parser.py")
_spec = importlib.util.spec_from_file_location("event_parser_impl", _f)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["event_parser_impl"] = _mod
_spec.loader.exec_module(_mod)
EventObject = _mod.EventObject
parse_event = _mod.parse_event
SEVERITY_SCORES = _mod.SEVERITY_SCORES
