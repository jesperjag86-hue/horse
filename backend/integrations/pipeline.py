"""Comparing one pair with the pipeline API (POST /comparisons), and the one line of text
Horizon shows on the card. How the pair is compared (parser, model, prompts) is set in
hyperparams.py, which the pipeline API uses."""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from service.settings import RunServiceSettings


class ReadFailed(Exception):
    """The pipeline refused the PDFs or answered nonsense. Shown to employees."""


class PipelineDown(ReadFailed):
    """The pipeline could not be reached (e.g. still starting): the run waits and is tried again."""


# ((old name, old PDF), (new name, new PDF)) -> the pipeline's answer (ComparisonResponse); raises ReadFailed
Read = Callable[[tuple[str, bytes], tuple[str, bytes]], dict[str, Any]]


def multipart(files: list[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    """A multipart/form-data body with (field, file name, PDF) parts."""
    boundary = f"----horse{secrets.token_hex(12)}"
    out = b""
    for field, name, data in files:
        safe = name.replace('"', "'").replace("\r", " ").replace("\n", " ")
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{safe}"\r\n'
                "Content-Type: application/pdf\r\n\r\n").encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


@dataclass(frozen=True)
class PipelineClient:
    settings: RunServiceSettings

    def __call__(self, old: tuple[str, bytes], new: tuple[str, bytes]) -> dict[str, Any]:
        body, content_type = multipart([("old", *old), ("new", *new)])
        request = urllib.request.Request(
            f"{self.settings.pipeline_url.rstrip('/')}/comparisons", data=body, method="POST",
            headers={"Content-Type": content_type},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.pipeline_timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise ReadFailed(f"the pipeline refused the PDFs ({_detail(e.read()) or f'HTTP {e.code}'})") from e
        except TimeoutError as e:  # reached, but no answer in time: retrying could cost again
            raise ReadFailed(f"the pipeline did not answer within {self.settings.pipeline_timeout:g} seconds") from e
        except (urllib.error.URLError, OSError) as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise ReadFailed(f"the pipeline did not answer within {self.settings.pipeline_timeout:g} seconds") from e
            raise PipelineDown("the pipeline could not be reached") from e
        try:
            answer = json.loads(raw)
        except ValueError as e:
            raise ReadFailed("the pipeline did not answer with JSON") from e
        if not isinstance(answer, dict) or "comparison" not in answer:
            raise ReadFailed("the pipeline did not return a comparison")
        return answer


def _detail(body: bytes) -> str | None:
    try:
        detail = json.loads(body).get("detail")
    except (ValueError, AttributeError):
        return None
    return detail if isinstance(detail, str) else None


def short(problem: str, limit: int = 160) -> str:
    """A problem as one short line: an API error's JSON details and later lines are left out
    (the whole answer is kept in the database)."""
    line = problem.strip().splitlines()[0] if problem.strip() else problem
    for cut in (" {'", ' {"'):
        line = line.split(cut, 1)[0]
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def failed_line(reason: str) -> str:
    return f"Could not compare the policies: {reason.rstrip('.')}. Needs a manual check."


def describe(change: dict[str, Any]) -> str:
    """'deductible 10,000 → 20,000', 'flood exclusion added', 'old wording removed'."""
    area, old, new = change.get("area") or "change", change.get("old"), change.get("new")
    if old and new:
        return f"{area} {old} → {new}"
    return f"{area} added" if new and "add" not in area.lower() else (area if new else f"{area} removed")


def comparison_line(values: dict[str, Any]) -> str:
    """'Hansen Byg A/S: 3 changes found: premium 36,300 → 38,450, deductible …, ….'"""
    who = values.get("policyholder") or "Policyholder unknown"
    changes = [c for c in values.get("changes") or [] if isinstance(c, dict)]
    if not changes:
        return f"{who}: no changes found."
    shown = ", ".join(describe(c) for c in changes[:3]) + (", …" if len(changes) > 3 else "")
    return f"{who}: {len(changes)} change{'s' if len(changes) != 1 else ''} found: {shown}."


def needs_check(line: str, problems: list[str]) -> str:
    shown = "; ".join(problems[:2]) + ("; …" if len(problems) > 2 else "")
    return f"{line} {shown.rstrip('.')}. Needs an underwriter's check."


def ready_line(line: str) -> str:
    return f"{line} Ready to store on the policy."


def result_line(answer: dict[str, Any]) -> tuple[str, str | None]:
    """(the one line for Horizon's card, the error if the pipeline could not compare them).
    No policyholder and no changes means the compare step did not run (e.g. the model's
    rate limit): that counts as not compared, and the page offers Read again."""
    problems = [short(p) for p in answer.get("problems") or [] if isinstance(p, str)]
    values = (answer.get("comparison") or {}).get("values") or {}
    compared = (answer.get("comparison") or {}).get("nodes", {}).get("compare", {}).get("status", "ok") == "ok"
    if answer.get("status") == "failed" or not compared:
        error = problems[0] if problems else "the pipeline could not compare them"
        return failed_line(error), error
    unclear = [u for u in values.get("unclear") or [] if isinstance(u, str)]
    line = comparison_line(values)
    if problems or unclear or answer.get("status") != "ok":
        return needs_check(line, [*unclear, *problems] or ["Some parts could not be compared"]), None
    return ready_line(line), None


def structured_result(answer: dict[str, Any] | None, summary: str, error: str | None) -> dict[str, Any]:
    """What a read found, as JSON (the result columns in HORSE's database):
    summary   the one line on Horizon's card
    outcome   ok | partial | failed
    values    the comparison: policyholder, policy, periods, premiums, changes, unclear
    problems  what the pipeline could not read or check
    error     why the read failed, if it did"""
    a = answer or {}
    return {
        "summary": summary,
        "outcome": "failed" if error else a.get("status"),
        "values": (a.get("comparison") or {}).get("values") or {},
        "problems": [short(p) for p in a.get("problems") or [] if isinstance(p, str)],
        "error": error,
    }
