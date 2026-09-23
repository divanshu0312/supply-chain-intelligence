"""Shared project paths for MSIL supply chain intelligence scripts."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "05_Knowledge_Graph"
RAW_DATA_DIR = DATA_ROOT / "raw_data"
PROCESSED_DATA_DIR = DATA_ROOT / "processed"

RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

