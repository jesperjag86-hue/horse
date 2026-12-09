"""Corrections: an underwriter fixes what the pipeline got wrong, before storing the comparison.

A correction never changes a read (the reads are kept as they were); it is its own row in
HORSE's database (runs/store.py, table corrections) for one run and one read, and the
values shown and stored are the read's values with the corrections on top. Read again
starts from a new read, so earlier corrections no longer apply to it. Every correction is
kept, with who made it and when, which gives accuracy numbers per field.

`changes` is corrected as a list: one change per line, "area | old | new | importance"
(old or new may be "-" or empty; importance high, medium or low, medium if left out).
After corrections the comparison is checked again with the pipeline's own check step
(pipeline/nodes/check.py), which without the policies' text checks only the premium rule.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from hyperparams import CheckParams
from pipeline.nodes.check import check_comparison


@dataclass(frozen=True)
class CorrectionRules:
    """Which values can be corrected, and of what kind."""

    fields: tuple[str, ...] = ("policyholder", "policy_number", "currency", "old_period", "new_period",
                               "old_premium", "new_premium", "changes", "unclear")
    numbers: tuple[str, ...] = ("old_premium", "new_premium")
    lists: tuple[str, ...] = ("unclear",)  # one entry per line
    upper: tuple[str, ...] = ("currency",)
    importance: tuple[str, ...] = ("high", "medium", "low")


class CorrectionError(ValueError):
    """A correction that cannot be made; the message is shown to the employee."""


def check_field(field: str, rules: CorrectionRules) -> str:
    if field not in rules.fields:
        raise CorrectionError(f"{field} cannot be corrected")
    return field


def parse_amount(field: str, raw: Any) -> float:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return round(float(raw), 2)
    text = str(raw).strip().replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", text) or re.fullmatch(r"-?\d+,\d+", text):
        text = text.replace(".", "").replace(",", ".")  # 1.234,56 -> 1234.56
    text = text.replace(",", "")  # 1,234.56 -> 1234.56
    try:
        return round(float(text), 2)
    except ValueError:
        raise CorrectionError(f"{field}: '{raw}' is not an amount") from None


def parse_changes(raw: Any, rules: CorrectionRules) -> list[dict[str, Any]]:
    """A list of changes from a list of objects, or from text with one change per line."""
    if isinstance(raw, list) and all(isinstance(c, dict) for c in raw):
        lines = [" | ".join(str(c.get(k) or "-") for k in ("area", "old", "new", "importance")) for c in raw]
    else:
        lines = str(raw or "").splitlines()
    changes = []
    for n, line in enumerate((l for l in lines if l.strip()), start=1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3 or len(parts) > 4 or not parts[0]:
            raise CorrectionError(f"changes, line {n}: write it as 'area | old | new | importance'")
        importance = (parts[3] if len(parts) == 4 and parts[3] else "medium").lower()
        if importance not in rules.importance:
            raise CorrectionError(f"changes, line {n}: importance is high, medium or low")
        old, new = (None if p in ("", "-") else p for p in parts[1:3])
        changes.append({"area": parts[0], "old": old, "new": new, "importance": importance})
    return changes


def parse_value(field: str, raw: Any, rules: CorrectionRules) -> Any:
    """The typed value of a correction: a number, a list of changes, a list of texts, text,
    or None (empty)."""
    name = check_field(field, rules)
    if name == "changes":
        return parse_changes(raw, rules)
    if name in rules.lists:
        items = raw if isinstance(raw, list) else str(raw or "").splitlines()
        return list(dict.fromkeys(str(i).strip() for i in items if str(i).strip()))
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None
    if name in rules.numbers:
        return parse_amount(field, raw)
    if name in rules.upper:
        return str(raw).strip().upper()
    return str(raw).strip()


def recheck(values: dict[str, Any], check: CheckParams) -> tuple[dict[str, Any], list[str]]:
    """The values with `complete` worked out again, and the check's warnings."""
    out = check_comparison(values, check, None).result
    return {**values, "complete": out["complete"]}, out["warnings"]


def apply_corrections(
    values: dict[str, Any], corrections: list[dict[str, Any]], rules: CorrectionRules,
    check: CheckParams | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """(the values with the corrections on top, field -> the value the pipeline read, the
    check's warnings for the corrected values). Later corrections of the same field win."""
    out = copy.deepcopy(values)
    original: dict[str, Any] = {}
    for correction in corrections:
        field = correction["field"]
        if field not in rules.fields:
            continue  # a field this version no longer corrects
        original.setdefault(field, values.get(field))
        out[field] = correction["new_value"]
    out, warnings = recheck(out, check or CheckParams())
    return out, original, warnings
