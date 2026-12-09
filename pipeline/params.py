"""Helpers around the hyperparameter classes in hyperparams.py.

- A config's fields (except ``run``) are its step sections; each must match a
  step of the same name in the graph (checked by ``pipeline.graph.compile_graph``).
- Every field takes part in the step's cache key, together with the step's input.
- After a run, any field that is set (not None) but was never read by its node
  is reported as unused; ``--strict`` makes that an error.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any


def node_params(cfg: Any) -> dict[str, Any]:
    """Params per node section: every field of the config except ``run``."""
    return {f.name: getattr(cfg, f.name) for f in fields(cfg) if f.name != "run"}


def trackable_fields(params: Any) -> list[str]:
    """Fields the node must read: every field that is set (not None)."""
    return [f.name for f in fields(params) if getattr(params, f.name) is not None]


def require_llm_settings(params: Any, placeholders: tuple[str, ...] = ("{old}", "{new}")) -> None:
    missing = [f for f in ("provider", "model", "system_prompt", "prompt") if not getattr(params, f)]
    if missing:
        raise ValueError(f"{type(params).__name__}: needs {', '.join(missing)}")
    absent = [p for p in placeholders if p not in params.prompt]
    if absent:
        raise ValueError(f"{type(params).__name__}: prompt must contain {', '.join(absent)}")


def render_prompt(template: str, **parts: str) -> str:
    """Insert each part at its {name}, e.g. render_prompt(t, old=..., new=...).
    Other braces are left as written."""
    out = template
    for name, text in parts.items():
        out = out.replace("{" + name + "}", text)
    return out
