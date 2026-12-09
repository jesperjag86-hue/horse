"""Compare node: the text of the old and the new policy -> who and which policy, both
periods and premiums, and every material difference, via an LLM."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from ..params import render_prompt, require_llm_settings
from . import NodeOutput

if TYPE_CHECKING:
    from hyperparams import CompareParams


class PolicyChange(BaseModel):
    area: str = Field(description="What changed, in English, e.g. 'deductible', 'premium', 'flood exclusion'")
    old: str | None = Field(default=None, description="Value or wording in the old policy, short; null if it was added")
    new: str | None = Field(default=None, description="Value or wording in the new policy, short; null if it was removed")
    importance: Literal["high", "medium", "low"] = Field(
        description="high: cover, limits or exclusions; medium: price or deductible; low: wording only")


class PolicyComparison(BaseModel):
    insurer: str | None = Field(default=None, description="Who issues the policy, or null")
    policyholder: str | None = Field(default=None, description="Who is insured, or null")
    policy_number: str | None = Field(default=None, description="The new policy's number as printed, or null")
    currency: str | None = Field(default=None, description="ISO 4217 code, e.g. DKK, or null")
    old_period: str | None = Field(default=None, description="The old policy's period, 'YYYY-MM-DD to YYYY-MM-DD', or null")
    new_period: str | None = Field(default=None, description="The new policy's period, 'YYYY-MM-DD to YYYY-MM-DD', or null")
    old_premium: float | None = Field(default=None, description="The old annual premium before tax, or null")
    new_premium: float | None = Field(default=None, description="The new annual premium before tax, or null")
    changes: list[PolicyChange] = Field(default_factory=list, description="Every material difference, most important first")
    unclear: list[str] = Field(
        default_factory=list,
        description="Differences an underwriter must check: a clause with no match in the other policy, or "
        "wording whose effect is unclear. Empty if there is nothing.")


def iso_period(value: str | None) -> str | None:
    """'2027-01-01 to 2027-12-31' when both dates are real dates, else the value as given."""
    if not value:
        return None
    parts = [p.strip() for p in value.replace("–", " to ").split(" to ")]
    try:
        return " to ".join(date.fromisoformat(p).isoformat() for p in parts) if len(parts) == 2 else value.strip()
    except ValueError:
        return value.strip()


def compare_policies(parsed: dict, params: CompareParams, rt) -> NodeOutput:
    require_llm_settings(params)
    res = rt.call_llm(
        provider=params.provider,
        model=params.model,
        system=params.system_prompt,
        prompt=render_prompt(params.prompt, old=parsed["old"]["text"], new=parsed["new"]["text"]),
        schema=PolicyComparison,
    )
    out = res.output.model_dump()
    order = {"high": 0, "medium": 1, "low": 2}
    out["changes"] = sorted((c for c in out["changes"] if (c["area"] or "").strip()), key=lambda c: order[c["importance"]])
    out["unclear"] = list(dict.fromkeys(u.strip() for u in out["unclear"] if u and u.strip()))
    out["old_period"], out["new_period"] = iso_period(out["old_period"]), iso_period(out["new_period"])
    code = (out["currency"] or "").strip().upper()
    out["currency"] = code if len(code) == 3 and code.isalpha() else None
    # Passed on for the check step: the text each value must be found in.
    out["old_text"], out["new_text"] = parsed["old"]["text"], parsed["new"]["text"]
    return NodeOutput(result=out, input_tokens=res.input_tokens, output_tokens=res.output_tokens)
