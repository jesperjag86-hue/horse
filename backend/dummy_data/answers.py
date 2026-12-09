"""Answer files: <name>.json next to each <name>.pdf with the correct extraction."""

from __future__ import annotations

import json
from pathlib import Path


def write_expected(pdf_path: Path, values: dict) -> Path:
    """The correct answer for a policy, next to it: <name>.pdf -> <name>.json."""
    path = pdf_path.with_suffix(".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
