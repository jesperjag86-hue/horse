"""What HORSE and the underwriter do with a compared pair, before and when storing it:

- corrections (comparisons/corrections.py): the underwriter fixes what the pipeline got wrong (the
  changes, the premiums, ...); the page, the card's line on Horizon's board and the stored
  comparison then use the corrected values;
- storing: the comparison as corrected is stored on the policy, with who and when, and
  Horizon moves the card to Completed;
- accuracy: per field, how many stored comparisons needed a correction.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from comparisons.corrections import CorrectionError, CorrectionRules, apply_corrections, check_field, parse_value
from integrations.pipeline import comparison_line, needs_check, ready_line
from database import Run, RunStore


@dataclass(frozen=True)
class Review:
    store: RunStore
    corrections_rules: CorrectionRules = field(default_factory=CorrectionRules)

    # ---- the values as the employee sees them ----
    def _latest_read(self, run: Run) -> int | None:
        return run.finished[-1].number if run.finished else None

    def effective(self, run: Run) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], list[str] | None]:
        """(values, corrections of the latest read, field -> value read by the pipeline, the
        check's warnings for the corrected values; None without corrections)."""
        values = (run.result or {}).get("values") or {}
        number = self._latest_read(run)
        corrections = self.store.corrections(run.id, number) if number is not None else []
        if not corrections:
            return values, [], {}, None
        values, read_values, warnings = apply_corrections(values, corrections, self.corrections_rules)
        return values, corrections, read_values, warnings

    def summary(self, values: dict[str, Any], warnings: list[str]) -> str:
        """The card's line for corrected values: the underwriter has seen what was unclear,
        so only what the check finds now still needs a check."""
        line = comparison_line(values)
        return needs_check(line, warnings) if warnings else ready_line(line)

    def view(self, run: Run) -> dict[str, Any]:
        """The run as the page shows it: as compared, plus the corrections and the card's line now."""
        data = run.to_json()
        values, corrections, read_values, warnings = (
            self.effective(run) if run.result and not run.error else ({}, [], {}, None))
        data["corrections"] = corrections
        data["corrected"] = {
            "values": values, "read_values": read_values, "problems": warnings or [],
            "summary": self.summary(values, warnings or []),
        } if corrections else None
        data["card_line"] = data["corrected"]["summary"] if corrections else (run.result or {}).get("summary")
        return data

    # ---- corrections ----
    def correct(self, run: Run, changes: list[dict[str, Any]], by: str | None) -> str:
        """Saves the corrections (field, value) that change something; returns the card's new
        line. Raises CorrectionError (shown to the employee)."""
        if run.status != "READY" or run.error:
            raise CorrectionError("Only a comparison that is ready to store can be corrected")
        number = self._latest_read(run)
        read = (run.result or {}).get("values") or {}
        current, _, _, _ = self.effective(run)
        rows = []
        for change in changes:
            name = check_field(str(change.get("field") or ""), self.corrections_rules)
            value = parse_value(name, change.get("value"), self.corrections_rules)
            if value != current.get(name):
                rows.append({"field": name, "read_value": read.get(name), "new_value": value})
        if rows:
            self.store.add_corrections(run.id, number, rows, by)
        updated = self.view(self.store.get(run.id) or run)
        return updated["card_line"] or ""

    def accuracy(self) -> dict[str, Any]:
        """Per field: of the stored comparisons, how many needed a correction."""
        counts = self.store.correction_counts()
        runs_per_field: dict[str, set[str]] = defaultdict(set)
        for run_id, name in counts["corrected"]:
            runs_per_field[name].add(run_id)
        stored = counts["stored_runs"]
        fields = [{"field": name, "corrected_runs": len(ids),
                   "right_pct": round(100 * (1 - len(ids) / stored), 1) if stored else None}
                  for name, ids in sorted(runs_per_field.items(), key=lambda x: -len(x[1]))]
        return {"stored_runs": stored, "corrected_runs": len({r for r, _ in counts["corrected"]}), "fields": fields}


__all__ = ["CorrectionError", "Review"]
