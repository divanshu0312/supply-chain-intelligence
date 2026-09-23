"""Load local .env values without requiring an extra dependency."""

import os
from pathlib import Path


def load_project_env(root: str) -> None:
    env_path = Path(root) / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and "paste_your_" not in value:
            os.environ.setdefault(key, value)
