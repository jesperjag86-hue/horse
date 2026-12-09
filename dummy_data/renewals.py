"""Renewal pairs: last year's policy (2026) and the renewal (2027), with known differences.

The renewal is a sample policy as it is (dummy_data/policies.py, period 2027). Last year's
version is the same policy with the period and date of issue a year earlier, and some
things as they were before:

    premium      lower last year (every pair): the renewal raises it
    deductible   lower last year: the renewal doubles the deductibles
    sum insured  lower last year: the renewal raises the first sum insured in the cover table
    exclusion    one exclusion fewer last year: the renewal adds it

Each pair's folder .data/<insurer>/<policy number>/ holds policy_<number>_2026.pdf (old),
policy_<number>_2027.pdf (new) and answer.json: what a right comparison says (scalars only;
the wording of the changes varies). `changes` in the spec is the full truth, for tests.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from .policies import Insurer, Policy, amount, insurers, render_policy


@dataclass(frozen=True)
class RenewalSpec:
    folder: str  # .data/<folder>/<pair>/
    pair: str  # the policy number
    old_name: str
    new_name: str
    old_insurer: Insurer
    old_policy: Policy
    new_insurer: Insurer
    new_policy: Policy
    expected: dict[str, Any]  # answer.json
    changes: list[dict[str, Any]]  # every difference: area, old, new, importance (as printed)

    def old_pdf(self) -> bytes:
        return render_policy(self.old_insurer, self.old_policy)

    def new_pdf(self) -> bytes:
        return render_policy(self.new_insurer, self.new_policy)


def last_year(ins: Insurer) -> Insurer:
    start, end = ins.period
    return replace(ins, period=(start.replace(year=start.year - 1), end.replace(year=end.year - 1)),
                   issued=ins.issued.replace(year=ins.issued.year - 1))


def period(ins: Insurer) -> str:
    return f"{ins.period[0].isoformat()} to {ins.period[1].isoformat()}"


def renewal(ins: Insurer, new: Policy, kinds: tuple[str, ...]) -> RenewalSpec:
    """Last year's version of `new` with the differences in `kinds`, and the pair."""
    old_ins, lang = last_year(ins), ins.language
    old, changes = new, []
    old_premium = round(new.premium / 1.06, -2) or new.premium - 100
    old = replace(old, premium=old_premium)
    changes.append({"area": "premium", "old": amount(lang, old_premium), "new": amount(lang, new.premium),
                    "importance": "medium"})
    if "deductible" in kinds:
        rows = [(name, s, d / 2 if isinstance(d, float) and d > 0 else d) for name, s, d in new.rows]
        if rows != new.rows:
            old = replace(old, rows=rows, deductible=new.deductible / 2 if new.deductible else new.deductible)
            for (name, _, d_old), (_, _, d_new) in zip(rows, new.rows):
                if d_old != d_new:
                    changes.append({"area": f"deductible: {name}", "old": amount(lang, d_old),
                                    "new": amount(lang, d_new), "importance": "medium"})
    if "sum_insured" in kinds:
        first = next((i for i, (_, s, _) in enumerate(old.rows) if isinstance(s, float)), None)
        if first is not None:
            name, s, d = old.rows[first]
            lower = round(s * 0.8, -3)
            rows = list(old.rows)
            rows[first] = (name, lower, d)
            old = replace(old, rows=rows)
            changes.append({"area": f"sum insured: {name}", "old": amount(lang, lower), "new": amount(lang, s),
                            "importance": "high"})
    if "exclusion" in kinds and new.exclusions:
        old = replace(old, exclusions=new.exclusions[:-1])
        changes.append({"area": "exclusion added", "old": None, "new": new.exclusions[-1], "importance": "high"})
    return RenewalSpec(
        folder=ins.folder, pair=new.number,
        old_name=f"policy_{new.number}_{old_ins.period[0].year}.pdf",
        new_name=f"policy_{new.number}_{ins.period[0].year}.pdf",
        old_insurer=old_ins, old_policy=old, new_insurer=ins, new_policy=new,
        expected={"insurer": ins.name, "policyholder": ins.holder[0], "policy_number": new.number,
                  "currency": ins.currency, "old_period": period(old_ins), "new_period": period(ins),
                  "old_premium": old_premium, "new_premium": new.premium},
        changes=changes,
    )


def renewal_specs() -> list[RenewalSpec]:
    """Two pairs per insurer: one with a higher deductible and a new exclusion, one with a
    higher sum insured."""
    kinds = (("deductible", "exclusion"), ("sum_insured",))
    return [renewal(ins, p, kinds[i]) for ins in insurers() for i, p in enumerate(ins.policies[:2])]


def make_renewals(data_dir: Path, specs: list[RenewalSpec] | None = None) -> list[Path]:
    written = []
    for s in specs or renewal_specs():
        folder = data_dir / s.folder / s.pair
        folder.mkdir(parents=True, exist_ok=True)
        (folder / s.old_name).write_bytes(s.old_pdf())
        (folder / s.new_name).write_bytes(s.new_pdf())
        answer = folder / "answer.json"
        answer.write_text(json.dumps(s.expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written += [folder / s.old_name, folder / s.new_name, answer]
    return written
