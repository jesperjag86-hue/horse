"""The service (service/, with database/ and integrations/): HORSE inside Horizon. A fake pipeline and a fake Horizon:
no API is called, nothing leaves the test."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from integrations.horizon import HttpAnswer
from integrations.pipeline import PipelineDown, ReadFailed, result_line
from service.api import create_service
from service.settings import RunServiceSettings

OLD, NEW = b"%PDF-1.4 old policy", b"%PDF-1.4 new policy"
CHANGES = [{"area": "exclusion added", "old": None, "new": "Flood", "importance": "high"},
           {"area": "premium", "old": "DKK 36.300,00", "new": "DKK 38.450,00", "importance": "medium"}]


def answer(status="ok", problems=(), compared=True, **values):
    vals = dict(insurer="Tryg Forsikring A/S", policyholder="Vesterhavets Byggeselskab A/S",
                policy_number="40-118-0233", currency="DKK", old_period="2026-01-01 to 2026-12-31",
                new_period="2027-01-01 to 2027-12-31", old_premium=36300.0, new_premium=38450.0,
                changes=CHANGES, unclear=[], complete=True)
    vals.update(values)
    return {
        "status": status,
        "comparison": {"company": "", "pair_path": "a vs b", "old_name": "a.pdf", "new_name": "b.pdf",
                       "status": status, "values": vals, "warnings": [],
                       "nodes": {"parse": {"status": "ok"}, "compare": {"status": "ok" if compared else "error"}}},
        "steps": {"parse": {"status": "ok"}, "compare": {"status": "ok"}, "check": {"status": "ok"}},
        "problems": list(problems),
        "settings": {"hash": "1a2b3c4d5e6f7a8b", "params": {}},
    }


LINE = ("Vesterhavets Byggeselskab A/S: 2 changes found: exclusion added, premium DKK 36.300,00 → "
        "DKK 38.450,00. Ready to store on the policy.")


class FakePipeline:
    def __init__(self, *answers):
        self.answers = list(answers) or [answer()]
        self.pairs: list[tuple[str, str]] = []

    def __call__(self, old, new):
        self.pairs.append((old[0], new[0]))
        assert old[1] == OLD and new[1] == NEW
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


class FakeHorizon:
    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []
        self.cards: dict[str, str] = {}

    def __call__(self, method, url, body, api_key):
        assert api_key == "hz_horse"
        self.calls.append((method, url, body))
        external_id = body.get("externalId") or url.rsplit("/", 1)[-1]
        if method == "GET" and external_id not in self.cards:
            return HttpAnswer(404, '{"error": "Task not found"}')
        short = self.cards.setdefault(external_id, f"c{len(self.cards) + 1:03d}")
        return HttpAnswer(201 if method == "POST" else 200, json.dumps({"externalId": external_id, "shortId": short}))

    def updates(self, run_id):
        return [c[2] for c in self.calls if c[1].endswith(f"/api/v1/tasks/{run_id}")]


def settings(tmp_path: Path, **kw) -> RunServiceSettings:
    values = dict(database_url=f"sqlite:///{tmp_path}/data/runs.db", public_url="http://horse.test",
                  horizon_url="http://horizon.test", horizon_api_key="hz_horse", horizon_public_url="http://board.test",
                  inbox_token="secret", demo_mode=True, demo_control_token="demo", retry_seconds=(0,))
    return RunServiceSettings(**{**values, **kw})


def deliver(client, files, note=None, token="secret"):
    """How Horizon's mail handler hands over: one POST with the two PDFs, old first."""
    boundary = f"----horizon{secrets.token_hex(12)}"
    body = b""
    for name, data in files:
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{name}\"\r\n"
                 f"Content-Type: application/pdf\r\n\r\n").encode() + data + b"\r\n"
    note = note or {"mail_id": "m7", "from": "Tryg <fornyelse@tryg.example>", "subject": "Renewal 40-118-0233"}
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"note\"\r\n\r\n").encode() + json.dumps(note).encode()
    body += f"\r\n--{boundary}--\r\n".encode()
    return client.post("/inbox", content=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                                        "Authorization": f"Bearer {token}"})


@pytest.fixture
def horse(tmp_path):
    horizon, pipeline = FakeHorizon(), FakePipeline()
    api = create_service(settings(tmp_path), read=pipeline, send=horizon, start_worker=False)
    with TestClient(api) as client:
        yield client, api.state, horizon, pipeline


def only_run(client) -> dict:
    (run,) = client.get("/api/runs").json()["runs"]
    return client.get(f"/api/runs/{run['id']}").json()


def test_a_pair_is_one_run_with_one_card_and_moves_to_ready(horse):
    client, state, horizon, pipeline = horse
    r = deliver(client, [("policy_2026.pdf", OLD), ("policy_2027.pdf", NEW)])
    assert r.json() == {"ok": True, "placed": ["policy_2026.pdf", "policy_2027.pdf"]}
    state.worker.run_once(wait=True)
    run = only_run(client)
    assert run["title"] == "policy_2026.pdf vs policy_2027.pdf" and pipeline.pairs == [("policy_2026.pdf", "policy_2027.pdf")]
    assert run["status"] == "READY" and run["card_line"] == LINE and run["task_short_id"] == "c001"
    post, running, ready = horizon.calls[0][2], *horizon.updates(run["id"])
    assert post["status"] == "STAGED" and post["mailTask"] == "mail-m7" and post["title"] == run["title"]
    assert post["description"].startswith("Compare the old policy (policy_2026.pdf) with the new one (policy_2027.pdf).")
    assert running == {"status": "RUNNING"} and ready["result"] == LINE
    assert client.get(f"/api/runs/{run['id']}/pdf/old").content == OLD
    assert client.get(f"/api/runs/{run['id']}/pdf/new").content == NEW
    pair = f"{run['old_sha256']}:{run['new_sha256']}"
    assert [x["id"] for x in client.get(f"/api/runs?pair={pair}").json()["runs"]] == [run["id"]]


def test_the_inbox_takes_exactly_two_pdfs(horse):
    client, *_ = horse
    assert deliver(client, [("a.pdf", OLD)]).status_code == 400
    assert deliver(client, [("a.pdf", OLD), ("b.txt", b"hello")]).status_code == 400
    assert deliver(client, [("a.pdf", OLD), ("b.pdf", NEW)], token="wrong").status_code == 401
    assert client.get("/api/runs").json()["runs"] == []


def test_the_underwriter_corrects_the_changes_then_stores(horse):
    client, state, horizon, _ = horse
    deliver(client, [("a.pdf", OLD), ("b.pdf", NEW)])
    state.worker.run_once(wait=True)
    run_id = only_run(client)["id"]
    lines = "premium | DKK 36.300,00 | DKK 38.450,00 | medium\nflood exclusion | - | Flood | high"
    r = client.post(f"/api/runs/{run_id}/corrections", json={"by": "Anna", "changes": [{"field": "changes", "value": lines}]})
    assert r.status_code == 200, r.text
    changes = r.json()["corrected"]["values"]["changes"]
    assert changes[1] == {"area": "flood exclusion", "old": None, "new": "Flood", "importance": "high"}
    bad = client.post(f"/api/runs/{run_id}/corrections", json={"by": "Anna", "changes": [{"field": "changes", "value": "premium"}]})
    assert bad.status_code == 400 and "area | old | new | importance" in bad.json()["detail"]
    stored = client.post(f"/api/runs/{run_id}/store", json={"by": "Anna"}).json()
    state.worker.run_once(wait=True)
    assert stored["status"] == "STORED" and stored["stored_by"] == "Anna"
    assert horizon.updates(run_id)[-1] == {"status": "DONE", "completedBy": "Anna"}
    assert client.get("/api/accuracy").json()["fields"] == [{"field": "changes", "corrected_runs": 1, "right_pct": 0.0}]


def test_correcting_a_premium_without_listing_it_is_checked(horse):
    client, state, *_ = horse
    deliver(client, [("a.pdf", OLD), ("b.pdf", NEW)])
    state.worker.run_once(wait=True)
    run_id = only_run(client)["id"]
    r = client.post(f"/api/runs/{run_id}/corrections", json={"by": "Anna", "changes": [
        {"field": "changes", "value": "flood exclusion | - | Flood | high"}]}).json()
    assert r["corrected"]["problems"] == ["check: the premium changed (36,300.00 to 38,450.00) but is not listed as a change"]
    assert r["card_line"].endswith("Needs an underwriter's check.")


def test_read_again_and_a_pipeline_that_is_down_or_fails(tmp_path):
    quota = "compare: LLMError: Groq answered HTTP 429 6 times: {'error': 'rate limit'}"
    pipeline = FakePipeline(PipelineDown("down"), answer(status="partial", problems=[quota], compared=False), answer())
    api = create_service(settings(tmp_path), read=pipeline, send=FakeHorizon(), start_worker=False)
    with TestClient(api) as client:
        deliver(client, [("a.pdf", OLD), ("b.pdf", NEW)])
        api.state.worker.run_once(wait=True)
        assert only_run(client)["status"] == "STAGED"  # the pipeline was down: it waits
        api.state.worker.run_once(wait=True)
        run = only_run(client)
        assert run["error"] == "compare: LLMError: Groq answered HTTP 429 6 times:"
        assert run["card_line"].startswith("Could not compare the policies:")
        client.post(f"/api/runs/{run['id']}/read-again")
        api.state.worker.run_once(wait=True)
        run = only_run(client)
        assert run["reads"] == 2 and run["error"] is None and run["card_line"] == LINE


def test_result_line_with_something_unclear():
    line, error = result_line(answer(unclear=["Clause 14 has no match in the old policy"]))
    assert error is None and line.endswith("Clause 14 has no match in the old policy. Needs an underwriter's check.")
    assert result_line(answer(changes=[]))[0] == "Vesterhavets Byggeselskab A/S: no changes found. Ready to store on the policy."


def test_demo_controls(horse):
    client, state, *_ = horse
    deliver(client, [("a.pdf", OLD), ("b.pdf", NEW)])
    headers = {"x-demo-token": "demo"}
    assert client.post("/demo/pause", headers=headers).json()["paused"] is True
    state.worker.run_once(wait=True)
    assert only_run(client)["status"] == "STAGED"
    assert client.post("/demo/reset", headers=headers).json()["open"] == 0
