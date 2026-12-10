"""Runs, reads and documents: one run per received document, every read of it."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any
import secrets

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine

from .connection import iso, iso_ms, now
from .tables import Schema


def new_run_id() -> str:
    return f"horse-{now():%Y%m%d}-{secrets.token_hex(4)}"


@dataclass(frozen=True)
class Read:
    number: int
    started_at: str | None
    finished_at: str | None
    outcome: str | None
    settings_hash: str | None
    result: dict[str, Any] | None  # summary, outcome, values, problems, error
    error: str | None


@dataclass(frozen=True)
class Run:
    id: str
    title: str
    status: str
    source: dict[str, Any] | None
    result: dict[str, Any] | None  # the latest read's result: summary, outcome, values, problems, error
    error: str | None
    created_at: str | None
    stored_at: str | None
    old_sha256: str
    new_sha256: str
    old_name: str
    new_name: str
    task_short_id: str | None = None  # the card's number in Horizon (#by6f)
    history: list[Read] = field(default_factory=list)  # every read, oldest first
    answer: dict[str, Any] | None = None  # the latest finished read's answer (only for one run)
    stored_by: str | None = None  # who pressed Store

    @property
    def mail_id(self) -> str | None:
        return (self.source or {}).get("mail_id")

    @property
    def finished(self) -> list[Read]:
        return [r for r in self.history if r.finished_at]

    def to_json(self) -> dict[str, Any]:
        labels = {"STAGED": "Waiting", "RUNNING": "Reading", "READY": "Ready to store", "STORED": "Stored"}
        latest = self.history[-1] if self.history else None
        done = self.finished[-1] if self.finished else None
        return {
            "id": self.id,
            "task_short_id": self.task_short_id,
            "title": self.title,
            "status": self.status,
            "status_label": labels.get(self.status, self.status),
            "source": self.source,
            "answer": self.answer,
            "result": self.result,
            "error": self.error,
            "reads": len(self.finished),
            "history": [r.__dict__ for r in self.history],
            "settings_hash": done.settings_hash if done else None,
            "old_sha256": self.old_sha256,
            "new_sha256": self.new_sha256,
            "old_name": self.old_name,
            "new_name": self.new_name,
            "old_pdf_url": f"/api/runs/{self.id}/pdf/old",
            "new_pdf_url": f"/api/runs/{self.id}/pdf/new",
            "created_at": self.created_at,
            "started_at": latest.started_at if latest else None,
            "ready_at": done.finished_at if done else None,
            "stored_at": self.stored_at,
            "stored_by": self.stored_by,
        }


class RunQueries:
    """Runs, reads and documents: what arrives, its reads, and its way to stored."""

    engine: Engine
    t: Schema

    # ---- runs ----
    def add(self, old: tuple[str, bytes], new: tuple[str, bytes], source: dict[str, Any] | None) -> Run:
        """A pair from the mailbox, (file name, PDF) each, old first: each PDF stored once per
        distinct PDF, and a new run (STAGED)."""
        run_id, t = new_run_id(), self.t
        digests = {}
        with self.engine.begin() as c:
            for key, (name, pdf) in (("old", old), ("new", new)):
                digest = digests[key] = sha256(pdf).hexdigest()
                if not c.execute(select(t.documents.c.sha256).where(t.documents.c.sha256 == digest)).first():
                    c.execute(insert(t.documents).values(
                        sha256=digest, file_name=name, size_bytes=len(pdf), created_at=now(),
                    **self.document_values(digest, pdf)))
                self.restore_document(c, digest, pdf)  # retention had removed it
            c.execute(insert(t.runs).values(
                id=run_id, old_sha256=digests["old"], new_sha256=digests["new"], old_name=old[0], new_name=new[0],
                title=f"{old[0]} vs {new[0]}", status="STAGED",
                mail_id=(source or {}).get("mail_id"), source=source, created_at=now()))
        return self.get(run_id)  # type: ignore[return-value]

    def pdf(self, run_id: str, which: str) -> bytes | None:
        """The old or the new policy of a run."""
        t = self.t
        column = t.runs.c.old_sha256 if which == "old" else t.runs.c.new_sha256
        with self.engine.connect() as c:
            row = c.execute(
                select(t.documents.c.content, t.documents.c.location).join(t.runs, column == t.documents.c.sha256).where(t.runs.c.id == run_id)
            ).first()
        return self.document_bytes(row[0], row[1]) if row else None  # None: removed (retention)

    def _runs(self, c: Any, where: Any = None, limit: int | None = None, oldest_first: bool = False) -> list[Run]:
        t = self.t
        q = select(t.runs).order_by(t.runs.c.n if oldest_first else t.runs.c.n.desc())
        if where is not None:
            q = q.where(where)
        if limit:
            q = q.limit(limit)
        rows = c.execute(q).mappings().all()
        history: dict[str, list[Read]] = {r["id"]: [] for r in rows}
        if rows:
            reads = c.execute(
                select(t.reads.c.run_id, t.reads.c.number, t.reads.c.started_at, t.reads.c.finished_at,
                       t.reads.c.outcome, t.reads.c.settings_hash, t.reads.c.result, t.reads.c.error)
                .where(t.reads.c.run_id.in_(list(history))).order_by(t.reads.c.run_id, t.reads.c.number)
            ).mappings().all()
            for x in reads:
                history[x["run_id"]].append(Read(
                    x["number"], iso(x["started_at"]), iso(x["finished_at"]), x["outcome"],
                    x["settings_hash"], x["result"], x["error"]))
        return [
            Run(id=r["id"], title=r["title"], status=r["status"], source=r["source"], result=r["result"],
                error=r["error"], created_at=iso(r["created_at"]), stored_at=iso(r["stored_at"]),
                old_sha256=r["old_sha256"], new_sha256=r["new_sha256"], old_name=r["old_name"],
                new_name=r["new_name"], task_short_id=r["task_short_id"], history=history[r["id"]],
                stored_by=r["stored_by"])
            for r in rows
        ]

    def get(self, run_id: str) -> Run | None:
        """One run, with its history and the latest finished read's whole answer."""
        t = self.t
        with self.engine.connect() as c:
            found = self._runs(c, t.runs.c.id == run_id)
            if not found:
                return None
            answer = c.execute(
                select(t.reads.c.answer).where(t.reads.c.run_id == run_id, t.reads.c.finished_at.is_not(None))
                .order_by(t.reads.c.number.desc()).limit(1)
            ).scalar()
        run = found[0]
        return Run(**{**run.__dict__, "answer": answer})

    def reads_for_flow(self, run_id: str) -> list[dict[str, Any]]:
        """Every read of a run, oldest first, with its settings and the pipeline's whole answer
        (each step's start, time, cache and tokens): the run's flow (service/flow.py)."""
        t = self.t
        with self.engine.connect() as c:
            rows = c.execute(
                select(t.reads.c.number, t.reads.c.started_at, t.reads.c.finished_at, t.reads.c.outcome,
                       t.reads.c.settings_hash, t.reads.c.settings, t.reads.c.answer, t.reads.c.result, t.reads.c.error)
                .where(t.reads.c.run_id == run_id).order_by(t.reads.c.number)
            ).mappings().all()
        return [{**r, "started_at": iso_ms(r["started_at"]), "finished_at": iso_ms(r["finished_at"])} for r in rows]

    def flow_times(self, run_id: str) -> dict[str, Any]:
        """When the run arrived and was stored, and its corrections, to the millisecond (the
        flow puts them in order with the pipeline's steps; the rest of the API uses seconds)."""
        t = self.t
        with self.engine.connect() as c:
            run = c.execute(select(t.runs.c.created_at, t.runs.c.stored_at).where(t.runs.c.id == run_id)).first()
            rows = c.execute(select(t.corrections).where(t.corrections.c.run_id == run_id)
                             .order_by(t.corrections.c.n)).mappings().all()
        return {
            "created_at": iso_ms(run[0]) if run else None,
            "stored_at": iso_ms(run[1]) if run else None,
            "corrections": [{"field": r["field"], "read_value": r["read_value"], "new_value": r["new_value"],
                             "corrected_by": r["corrected_by"], "corrected_at": iso_ms(r["corrected_at"])} for r in rows],
        }

    def latest(self, limit: int = 100, mail_id: str | None = None, pair: tuple[str, str] | None = None) -> list[Run]:
        """The latest runs; only those from one mail, or of one pair (old, new SHA-256: every
        time it was received)."""
        t = self.t
        where = None
        if mail_id:
            where = t.runs.c.mail_id == mail_id
        if pair:
            where = (t.runs.c.old_sha256 == pair[0]) & (t.runs.c.new_sha256 == pair[1])
        with self.engine.connect() as c:
            return self._runs(c, where, limit)

    def waiting(self) -> list[Run]:
        """Runs to read, oldest first."""
        with self.engine.connect() as c:
            return self._runs(c, self.t.runs.c.status == "STAGED", oldest_first=True)

    def _move(self, run_id: str, frm: str, to: str, **values: Any) -> bool:
        t = self.t
        with self.engine.begin() as c:
            return c.execute(
                update(t.runs).where(t.runs.c.id == run_id, t.runs.c.status == frm).values(status=to, **values)
            ).rowcount > 0

    def start(self, run_id: str) -> bool:
        """STAGED -> RUNNING, and a new read. False if it is not waiting (taken, or deleted)."""
        t = self.t
        with self.engine.begin() as c:
            moved = c.execute(
                update(t.runs).where(t.runs.c.id == run_id, t.runs.c.status == "STAGED").values(status="RUNNING")
            ).rowcount
            if not moved:
                return False
            number = c.execute(select(func.count()).select_from(t.reads).where(t.reads.c.run_id == run_id)).scalar()
            c.execute(insert(t.reads).values(run_id=run_id, number=(number or 0) + 1, started_at=now()))
        return True

    def finish(self, run_id: str, answer: dict[str, Any] | None, result: dict[str, Any], error: str | None) -> bool:
        """RUNNING -> READY; the read gets its answer, settings and result. False if the run
        is gone (demo reset) or not running."""
        t = self.t
        settings = (answer or {}).get("settings") or {}
        kept = {k: v for k, v in answer.items() if k != "settings"} if answer is not None else None
        with self.engine.begin() as c:
            moved = c.execute(
                update(t.runs).where(t.runs.c.id == run_id, t.runs.c.status == "RUNNING")
                .values(status="READY", result=result, error=error)
            ).rowcount
            if not moved:
                return False
            c.execute(
                update(t.reads).where(t.reads.c.run_id == run_id, t.reads.c.finished_at.is_(None)).values(
                    finished_at=now(), outcome="failed" if error else (answer or {}).get("status"),
                    settings_hash=settings.get("hash"), settings=settings.get("params"),
                    answer=kept, result=result, error=error)
            )
        return True

    def read_again(self, run_id: str) -> bool:
        """READY -> STAGED: the pair is compared again (with the settings in hyperparams.py now);
        the earlier reads are kept."""
        return self._move(run_id, "READY", "STAGED")

    def store(self, run_id: str, by: str | None = None) -> bool:
        """READY -> STORED: an underwriter checked the comparison. False if it was not READY."""
        return self._move(run_id, "READY", "STORED", stored_at=now(), stored_by=by)

    def back_to_waiting(self, run_id: str | None = None) -> int:
        """RUNNING -> STAGED, dropping the unfinished read: one run (the pipeline could not be
        reached), or all of them (after a restart: they are read again)."""
        t = self.t
        running = select(t.runs.c.id).where(t.runs.c.status == "RUNNING")
        if run_id:
            running = running.where(t.runs.c.id == run_id)
        with self.engine.begin() as c:
            ids = list(c.execute(running).scalars())
            if not ids:
                return 0
            c.execute(delete(t.reads).where(t.reads.c.run_id.in_(ids), t.reads.c.finished_at.is_(None)))
            c.execute(update(t.runs).where(t.runs.c.id.in_(ids)).values(status="STAGED"))
        return len(ids)

    def set_task_short_id(self, run_id: str, short_id: str) -> None:
        """The card's number in Horizon, from Horizon's answer when the card was made or updated."""
        t = self.t
        with self.engine.begin() as c:
            c.execute(update(t.runs).where(t.runs.c.id == run_id, t.runs.c.task_short_id.is_distinct_from(short_id))
                      .values(task_short_id=short_id))

    def without_task_short_id(self) -> list[str]:
        """Runs whose card number is not known yet (made before HORSE stored it)."""
        t = self.t
        with self.engine.connect() as c:
            return list(c.execute(select(t.runs.c.id).where(t.runs.c.task_short_id.is_(None))).scalars())

    def open_count(self) -> int:
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(self.t.runs).where(self.t.runs.c.status != "STORED")).scalar() or 0

    def reset(self) -> None:
        """Demo reset: forgets every run, read, PDF, correction and pending Horizon update."""
        self.forget_document_files()  # the document store's copies (DOCUMENTS_URL), before the rows
        t = self.t
        with self.engine.begin() as c:
            for table in (t.corrections, t.reads, t.outbox, t.runs, t.documents):
                c.execute(delete(table))

    def stored(self) -> list[Run]:
        """Every stored run, newest first: the comparisons stored on the policies."""
        with self.engine.connect() as c:
            return self._runs(c, self.t.runs.c.status == "STORED")
