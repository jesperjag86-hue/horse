"""Check node: is the comparison grounded in the two policies? No LLM: rules on what the
compare step wrote and the policies' text.

    values    every amount in a change is printed in the policy it is said to come from
              (the old value in the old policy, the new value in the new one)
    premium   the old and the new premium are printed in their policies, and a premium
              that changed is listed as a change

complete is True (all right) or False (a warning says what to check). Without the policies'
text (an underwriter's corrections, comparisons/corrections.py) only the premium rule is checked.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from . import NodeOutput

if TYPE_CHECKING:
    from hyperparams import CheckParams


def readings(token: str) -> set[float]:
    """Every way a printed number can be read: 1.234,56 (Danish), 1,234.56 (English),
    12 500,00 (Swedish)."""
    t = token.replace(" ", "").replace(" ", "")
    found = set()
    for thousands, decimal in ((".", ","), (",", ".")):
        candidate = t.replace(thousands, "").replace(decimal, ".")
        try:
            found.add(round(float(candidate), 2))
        except ValueError:
            pass
    return found


def numbers(text: str, min_digits: int) -> set[float]:
    """The numbers printed in a text with at least min_digits digits, in every reading."""
    out: set[float] = set()
    for token in re.findall(r"\d[\d.,  ]*\d|\d", text or ""):
        token = token.strip(" .,")
        if sum(ch.isdigit() for ch in token) >= min_digits:
            out |= readings(token)
    return out


def check_comparison(found: dict[str, Any], params: CheckParams, rt=None) -> NodeOutput:
    old_numbers = numbers(found.get("old_text") or "", params.min_digits)
    new_numbers = numbers(found.get("new_text") or "", params.min_digits)
    grounded = bool(found.get("old_text") and found.get("new_text"))  # corrections: no texts, no grounding
    warnings = []
    for change in found.get("changes") if grounded else []:
        for side, printed in (("old", old_numbers), ("new", new_numbers)):
            value = change.get(side)
            wanted = numbers(value or "", params.min_digits)
            if wanted and not wanted & printed:
                warnings.append(f"check: {change['area']}: '{value}' is not in the {side} policy")
    for side, printed in (("old", old_numbers), ("new", new_numbers)) if grounded else ():
        premium = found.get(f"{side}_premium")
        if premium is not None and round(float(premium), 2) not in printed:
            warnings.append(f"check: the {side} premium {premium:,.2f} is not in the {side} policy")
    old, new = found.get("old_premium"), found.get("new_premium")
    listed = any(any(w in (c.get("area") or "").lower() for w in params.premium_words) for c in found.get("changes") or [])
    if old is not None and new is not None and abs(old - new) > 0.005 and not listed:
        warnings.append(f"check: the premium changed ({old:,.2f} to {new:,.2f}) but is not listed as a change")
    return NodeOutput(result={"complete": not warnings, "warnings": warnings})
