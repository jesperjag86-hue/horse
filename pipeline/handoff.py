"""Handoff to the downstream LLM agent.

Each branch builds one ``HandoffPayload``, validates it, writes it to
``handoff.json`` in the run folder and passes it to ``Runtime.downstream``
(if set). ``HandoffPayload`` is the contract: every payload is validated against it.
"""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, ConfigDict, Field

from .cache import atomic_write_json
from .cached import pair_dir
from .runtime import get_runtime

class NodeStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok", "error", "skipped"]
    key: str | None
    cache: Literal["hit", "miss"] | None
    error: str | None = None


class Change(BaseModel):
    """One difference between the old and the new policy."""

    model_config = ConfigDict(extra="forbid")
    area: str  # what changed, e.g. "deductible", "premium", "flood exclusion"
    old: str | None = None  # as in the old policy; None: it was added
    new: str | None = None  # as in the new policy; None: it was removed
    importance: Literal["high", "medium", "low"] = "medium"


class ComparisonValues(BaseModel):
    """What the pipeline finds when it compares the old and the new policy. Filled from the
    step results by field name; answer files (answer.json in a pair's folder) use the same
    names, and so do HORSE's database and web page, so keep them stable."""

    model_config = ConfigDict(extra="forbid")
    # The compare step
    insurer: str | None = None
    policyholder: str | None = None
    policy_number: str | None = None  # of the new policy
    currency: str | None = None
    old_period: str | None = None  # "2026-01-01 to 2026-12-31"
    new_period: str | None = None
    old_premium: float | None = None  # the annual premium before tax
    new_premium: float | None = None
    changes: list[Change] = Field(default_factory=list)  # every material difference, most important first
    unclear: list[str] = Field(default_factory=list)  # what an underwriter must check
    # The check step: True when every value in the changes is found in the policy it is said to be from
    complete: bool | None = None


class HandoffPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str
    pair_path: str
    old_name: str
    new_name: str
    status: Literal["ok", "partial", "failed"]
    values: ComparisonValues
    warnings: list[str]
    nodes: dict[str, NodeStatus]


def step_envelopes(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each step's envelope, in pipeline order (step number)."""
    steps = state.get("steps") or {}
    return dict(sorted(steps.items(), key=lambda item: item[1].get("step", 0)))


def build_payload(state: dict[str, Any]) -> HandoffPayload:
    """One payload from all step results: every result field that ComparisonValues
    defines is taken over by name; warnings from all steps are collected."""
    envelopes = step_envelopes(state)
    results = [e.get("result") or {} for e in envelopes.values()]
    fields = ComparisonValues.model_fields
    values = {k: v for r in results for k, v in r.items() if k in fields}
    warnings = [w for r in results for w in (r.get("warnings") or [])]

    statuses = [e.get("status") for e in envelopes.values()]
    if statuses and all(s == "ok" for s in statuses):
        status = "ok"
    elif not statuses or statuses[0] != "ok":  # the first step (reading the PDFs) failed
        status = "failed"
    else:
        status = "partial"

    return HandoffPayload(
        company=state["company"],
        pair_path=state["pair_path"],
        old_name=state.get("old_name") or "old.pdf",
        new_name=state.get("new_name") or "new.pdf",
        status=status,
        values=ComparisonValues(**values),
        warnings=warnings,
        nodes={
            name: NodeStatus(status=e.get("status", "skipped"), key=e.get("key"),
                             cache=e.get("cache"), error=e.get("error"))
            for name, e in envelopes.items()
        },
    )


def handoff(state: dict[str, Any], config: RunnableConfig) -> dict[str, Any]:
    """Graph node: one validated payload per pair, written to handoff.json,
    passed to the downstream agent, and summarised in ``results``."""
    rt = get_runtime(config)
    payload = HandoffPayload.model_validate(build_payload(state).model_dump())
    data = payload.model_dump(mode="json")
    if rt.persist:
        atomic_write_json(pair_dir(state) / "handoff.json", data)

    downstream_error = None
    if rt.downstream is not None:
        try:
            rt.downstream(data)
        except Exception as exc:  # noqa: BLE001 - keep the failure local to this pair
            downstream_error = f"{type(exc).__name__}: {exc}"

    envelopes = step_envelopes(state)
    steps = node_report(envelopes)
    if rt.persist:
        atomic_write_json(pair_dir(state) / "nodes.json", steps)
    entry = {
        "values": data["values"],
        "warnings": data["warnings"],
        "cache": {name: e.get("cache") for name, e in envelopes.items()},
        "used_params": {
            name: e.get("used_params") if e.get("status") == "ok" else None
            for name, e in envelopes.items()
        },
        "company": state["company"],
        "pair_path": state["pair_path"],
        "status": payload.status if downstream_error is None else "failed",
        "hits": sum(1 for e in envelopes.values() if e.get("cache") == "hit"),
        "misses": sum(1 for e in envelopes.values() if e.get("cache") == "miss"),
        "input_tokens": sum(e.get("input_tokens", 0) for e in envelopes.values()),
        "output_tokens": sum(e.get("output_tokens", 0) for e in envelopes.values()),
        "errors": [f"{name}: {e['error']}" for name, e in envelopes.items() if e.get("status") == "error"]
        + ([f"downstream: {downstream_error}"] if downstream_error else []),
    }
    entry["comparison"] = data
    if not rt.persist:  # nothing on disk: the caller gets everything in the result
        entry["steps"] = steps
    return {"results": [entry]}


def node_report(envelopes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Per step: status, when it started, cache hit/miss, key, timing, tokens, params read, error."""
    keep = ("status", "started_at", "cache", "key", "seconds", "input_tokens", "output_tokens",
            "used_params", "error", "cache_path")
    return {name: {k: e[k] for k in keep if e.get(k) is not None} for name, e in envelopes.items()}
