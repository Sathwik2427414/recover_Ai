"""
Eval scenarios — SPEC.md section 18.
seed/scenarios.yaml is the ground truth; this module loads it.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import yaml
    def load_scenarios(path: str | Path | None = None) -> list[dict[str, Any]]:
        """Load scenarios from YAML file. Returns list of scenario dicts."""
        if path is None:
            path = Path(__file__).parent.parent.parent / "seed" / "scenarios.yaml"
        path = Path(path)
        if not path.exists():
            return []
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return data.get("scenarios", [])
except ImportError:
    def load_scenarios(path=None) -> list[dict]:  # type: ignore[misc]
        return []
