"""Development-only evaluation: compare each pair's result with its answer
file and score the run. The keys compared are the answer file's keys; values
are compared by type (numbers within a tolerance, text ignoring case). Added to the graph by main.build_graph(evaluate=True)
(CLI runs); the Docker server builds the graph without these nodes.

    evaluate (per pair, after handoff): reads answer.json in the pair's folder,
        compares every key, writes eval.json into the pair's run folder.
    score (once per run, after all pairs): accuracy per key and the share
        of pairs with every key right.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig

from .cache import atomic_write_json
from .cached import pair_dir
from .runtime import get_runtime


@dataclass(frozen=True)
class EvalSettings:
    number_tolerance: float = 0.01  # 1543.2 and 1543.20 are the same number


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_correct(expected: Any, got: Any, settings: EvalSettings) -> bool:
    """By the type of the expected value: numbers within the tolerance, text
    ignoring surrounding spaces and upper/lower case, empty only equals empty,
    true/false exactly, objects key by key (the expected keys) and lists item by item."""
    if expected is None or got is None:
        return expected is None and got is None
    if isinstance(expected, bool) or isinstance(got, bool):
        return expected is got
    if isinstance(expected, dict):  # every key of the expected object (more keys in the result are fine)
        return isinstance(got, dict) and all(is_correct(v, got.get(k), settings) for k, v in expected.items())
    if isinstance(expected, list):  # the same number of items, each right, in order
        return (isinstance(got, list) and len(got) == len(expected)
                and all(is_correct(e, g, settings) for e, g in zip(expected, got)))
    if is_number(expected):
        try:
            return abs(float(expected) - float(got)) <= settings.number_tolerance
        except (TypeError, ValueError):
            return False
    return str(expected).strip().casefold() == str(got).strip().casefold()


def compare(expected: dict[str, Any], got: dict[str, Any], settings: EvalSettings) -> dict[str, Any]:
    """Every key of the answer file, compared with the same key in the result.
    Result keys the answer file does not have are listed as not checked."""
    per_key = {
        k: {"expected": v, "got": got.get(k), "correct": k in got and is_correct(v, got.get(k), settings)}
        for k, v in expected.items()
    }
    return {
        "keys": per_key,
        "correct": sum(v["correct"] for v in per_key.values()),
        "total": len(per_key),
        "not_checked": [k for k in got if k not in expected],
    }


def evaluate_pair(state: dict[str, Any], config: RunnableConfig) -> dict[str, Any]:
    """Graph node: compare this pair's result with answer.json in its folder, if present."""
    settings = EvalSettings()
    rt = get_runtime(config)
    answer_file = Path(state["pair_path"]) / "answer.json"
    result = (state.get("results") or [{}])[-1].get("values") or {}
    entry: dict[str, Any] = {"pair_path": state["pair_path"], "answer_file": None}
    if answer_file.is_file():
        expected = json.loads(answer_file.read_text(encoding="utf-8"))
        entry.update(answer_file=str(answer_file), **compare(expected, result, settings))
        if rt.persist:
            atomic_write_json(pair_dir(state) / "eval.json", entry)
    return {"evaluations": [entry]}


def score_run(state: dict[str, Any]) -> dict[str, Any]:
    """Graph node: accuracy per key over all pairs that have an answer file."""
    evaluated = [e for e in state.get("evaluations", []) if e.get("answer_file")]
    keys = list(dict.fromkeys(k for e in evaluated for k in e["keys"]))  # from the answer files
    per_key = {}
    for key in keys:
        marks = [e["keys"][key]["correct"] for e in evaluated if key in e["keys"]]
        if marks:
            per_key[key] = {"correct": sum(marks), "total": len(marks), "accuracy": round(sum(marks) / len(marks), 4)}
    all_right = sum(1 for e in evaluated if e["correct"] == e["total"])
    return {"score": {
        "pairs": len(state.get("evaluations", [])),
        "with_answer_file": len(evaluated),
        "all_keys_correct": all_right,
        "all_keys_correct_rate": round(all_right / len(evaluated), 4) if evaluated else None,
        "per_key": per_key,
    }}
