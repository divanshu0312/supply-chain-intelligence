"""Importable wrapper for 38_board_pdf.py."""
import importlib.util, os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "_bp38", f"{ROOT}/04_Scripts/scripts/38_board_pdf.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

generate_full_report = _mod.generate_full_report
build_pdf            = _mod.build_pdf
