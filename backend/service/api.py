"""The run service's HTTP API.

For the web page (through its nginx, at /api/...; no login):
    GET  /api/info                      the app name and Horizon's address (for "← Horizon")
    GET  /api/runs[?mail=<mail id>|?pair=<old SHA-256>:<new SHA-256>]   the latest runs;
                                        from one mail; of one pair
    GET  /api/runs/<id>                 one run (what a card on Horizon's board links to)
    GET  /api/runs/<id>/flow            its way through the system, for Horizon's "Show the flow"
    GET  /api/runs/<id>/pdf/old|new     its old or new policy
    POST /api/runs/<id>/store           the comparison is checked: stored on the policy, Horizon
                                        moves the card to Completed
    POST /api/runs/<id>/read-again      compare the pair again with the settings in hyperparams.py now
    POST /api/runs/<id>/corrections     correct what the pipeline got wrong (before storing)
    GET  /api/accuracy                  per field: how many stored comparisons needed a correction
The page sends who did it as "by" (HORSE has no login: the name typed on the page).

For Horizon (container to container, not through the web page):
    POST /inbox                         the mail handler hands over two PDFs (old first) with the mail note
    GET  /demo/status, POST /demo/pause|resume|reset   Horizon's demo controls (demo mode only)
    GET  /health
"""

from __future__ import annotations

import hmac
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import Response

from service.flow import build_flow
from integrations.horizon import Horizon, Send, urllib_send
from service.multipart import parse_form
from integrations.pipeline import PipelineClient, Read
from comparisons.review import CorrectionError, Review
from service.settings import RunServiceSettings
from service.web import add_web
from database import RunStore
from integrations.documents import document_store
from service.worker import Worker


def create_service(
    settings: RunServiceSettings,
    *,
    read: Read | None = None,  # tests: a fake pipeline
    send: Send = urllib_send,  # tests: a fake Horizon
    start_worker: bool = True,
) -> FastAPI:
    log = logging.getLogger("horse.runs")
    store = RunStore(settings.database(), documents=document_store(settings.documents_url),
                     migrate=settings.migrate_on_start)
    review = Review(store)
    horizon = Horizon(store, settings, send)
    worker = Worker(settings, store, horizon, read or PipelineClient(settings))
    max_bytes = int(settings.max_pdf_mb * 1024 * 1024)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log.info("HORSE runs: database %s, pipeline %s, Horizon %s",
                 store.engine.url.render_as_string(hide_password=True), settings.pipeline_url,
                 settings.horizon_url or "not configured")
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    api = FastAPI(title="HORSE runs", lifespan=lifespan)
    api.state.store, api.state.worker, api.state.horizon, api.state.review = store, worker, horizon, review

    def found(run_id: str):
        run = store.get(run_id)
        if not run:
            raise HTTPException(404, "HORSE has no run with this id")
        return run

    def who(body: dict[str, Any] | None, required: bool = True) -> str | None:
        name = str((body or {}).get("by") or "").strip()[:100] or None
        if required and not name:
            raise HTTPException(400, "Type your name at the top of the page first")
        return name

    def token_ok(request: Request) -> bool:
        return bool(settings.inbox_token) and hmac.compare_digest(
            request.headers.get("authorization", ""), f"Bearer {settings.inbox_token}")

    # ---- the web page ----
    @api.get("/api/info")
    def info() -> dict[str, Any]:
        return {"app": "HORSE", "horizon_url": settings.horizon_public_url or None}

    @api.get("/api/accuracy")
    def accuracy() -> dict[str, Any]:
        return review.accuracy()

    @api.get("/api/runs")
    def runs(mail: str | None = None, pair: str | None = None) -> dict[str, Any]:
        """?mail=<mail id>: the runs from one mail. ?pair=<old SHA-256>:<new SHA-256>: every run of one pair."""
        shas = tuple(pair.split(":", 1)) if pair and ":" in pair else None
        return {"runs": [r.to_json() for r in store.latest(mail_id=mail, pair=shas)]}  # type: ignore[arg-type]

    @api.get("/api/runs/{run_id}/flow")
    def run_flow(run_id: str) -> dict[str, Any]:
        """The run's way through the system, oldest first: received, each read and step (which LLM,
        how long, tokens), corrections, stored. Horizon's "Show the flow" asks for it."""
        r = found(run_id)
        return build_flow("HORSE", r, store.reads_for_flow(r.id), store.flow_times(r.id), "Stored on the policy")

    @api.get("/api/runs/{run_id}")
    def run(run_id: str) -> dict[str, Any]:
        return review.view(found(run_id))

    @api.get("/api/runs/{run_id}/pdf/{which}")
    def pdf(run_id: str, which: str) -> Response:
        r = found(run_id)
        if which not in ("old", "new"):
            raise HTTPException(404, "A run has an old and a new PDF")
        content = store.pdf(r.id, which)
        if content is None:
            raise HTTPException(404, "The PDF is gone")
        name = r.old_name if which == "old" else r.new_name
        return Response(content, media_type="application/pdf",
                        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}"})

    @api.post("/api/runs/{run_id}/store")
    def store_result(run_id: str, body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        r = found(run_id)
        by = who(body, required=False)
        if store.store(r.id, by):  # only from READY: pressing twice is harmless
            horizon.stored(r, by)
            worker.wake()  # send it to Horizon now
            log.info("Stored %s", r.id)
        return review.view(found(run_id))

    @api.post("/api/runs/{run_id}/corrections")
    def correct(run_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        r = found(run_id)
        by = who(body)
        changes = body.get("changes")
        if not isinstance(changes, list) or not changes:
            raise HTTPException(400, "No corrections given")
        try:
            summary = review.correct(r, changes, by)
        except CorrectionError as e:
            raise HTTPException(409 if r.status != "READY" else 400, str(e)) from None
        horizon.read(r, summary)  # the card shows the corrected line
        worker.wake()
        return review.view(found(run_id))

    @api.post("/api/runs/{run_id}/read-again")
    def read_again(run_id: str) -> dict[str, Any]:
        r = found(run_id)
        if r.status == "STORED":
            raise HTTPException(409, "This comparison is stored; its card in Horizon is completed")
        if store.read_again(r.id):  # READY -> waiting; the worker compares it and updates the card
            worker.wake()
        return review.view(found(run_id))

    # ---- Horizon's mail handler ----
    @api.post("/inbox")
    async def inbox(request: Request) -> dict[str, Any]:
        """Same hand over as Horizon's other AI apps: multipart `files` (exactly two PDFs: the
        old policy first, then the new one) and `note` (the mail as JSON, with mail_id), header
        Authorization: Bearer <INBOX_TOKEN>. The pair becomes one run, with one card in Horizon."""
        if not settings.inbox_token:
            raise HTTPException(404, "POST /inbox is off (INBOX_TOKEN not set)")
        if not token_ok(request):
            raise HTTPException(401, "Wrong inbox token")
        chunks, size = [], 0
        async for chunk in request.stream():  # in memory, never spooled to disk
            size += len(chunk)
            if size > max_bytes * 4:
                raise HTTPException(413, "Too large")
            chunks.append(chunk)
        try:
            form = parse_form(b"".join(chunks), request.headers.get("content-type", ""))
            source = json.loads(form.fields.get("note", ""))
        except ValueError:
            raise HTTPException(400, "Send multipart/form-data with `files` and a JSON `note`")
        if not isinstance(source, dict) or not source.get("mail_id"):
            raise HTTPException(400, "The note must say which mail the PDFs came from (mail_id)")
        if len(form.files) != 2:
            raise HTTPException(400, "HORSE takes exactly two PDFs: the old policy first, then the new one")
        for name, data in form.files:
            if not data.startswith(b"%PDF"):
                raise HTTPException(400, f"{name} is not a PDF")
            if len(data) > max_bytes:
                raise HTTPException(413, f"{name} is larger than {settings.max_pdf_mb:g} MB")
        (old_name, old), (new_name, new) = [(Path(n).name or f"{k}.pdf", d) for (n, d), k in zip(form.files, ("old", "new"))]
        r = store.add((old_name, old), (new_name, new), source)
        horizon.received(r)
        log.info("Received %s and %s as %s", old_name, new_name, r.id)
        worker.wake()
        return {"ok": True, "placed": [old_name, new_name]}

    # ---- Horizon's demo controls ----
    def demo(request: Request) -> None:
        if not settings.demo_mode:
            raise HTTPException(404, "Demo mode is off")
        token = request.headers.get("x-demo-token", "")
        if not settings.demo_control_token or not hmac.compare_digest(token, settings.demo_control_token):
            raise HTTPException(403, "Wrong demo control token")

    def demo_status() -> dict[str, Any]:
        store.retry_now()  # Horizon is calling: it is reachable, send what is waiting
        worker.wake()
        return {"app": "HORSE", "paused": worker.paused, "open": store.open_count()}

    @api.get("/demo/status")
    def demo_status_endpoint(request: Request) -> dict[str, Any]:
        demo(request)
        return demo_status()

    @api.post("/demo/pause")
    def demo_pause(request: Request) -> dict[str, Any]:
        demo(request)
        worker.paused = True
        return demo_status()

    @api.post("/demo/resume")
    def demo_resume(request: Request) -> dict[str, Any]:
        demo(request)
        worker.paused = False
        return demo_status()

    @api.post("/demo/reset")
    def demo_reset(request: Request) -> dict[str, Any]:
        demo(request)
        worker.paused = False
        store.reset()
        return {**demo_status(), "started": []}

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "HORSE",
            "horizon": "configured" if settings.horizon_configured else "not configured",
            "outbox_pending": len(store.pending()),
            "paused": worker.paused,
        }

    # Last: the web page and the pipeline's API catch whatever no route above answered.
    add_web(api, web_dir=settings.web_dir, pipeline_url=settings.pipeline_url,
            timeout=settings.pipeline_timeout, max_body_mb=52)  # two PDFs of up to max_pdf_mb each
    return api
