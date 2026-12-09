"""Dummy (synthetic, fictional) renewal pairs for development, tests and demos.

    uv run python -m dummy_data [folder]     (default folder: .data)

policies.py   realistic policy documents (the hippo project's samples)
renewals.py   pairs of last year's policy and the renewal, with known differences, and
              answer.json in each pair's folder: what a right comparison says
"""

from __future__ import annotations

from pathlib import Path


def make_all(data_dir: Path) -> list[Path]:
    from .renewals import make_renewals

    return make_renewals(data_dir)
