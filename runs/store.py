"""HORSE's database: every policy PDF, every comparison run and every read of it, in one place.

PostgreSQL in Docker and on Azure (Azure Database for PostgreSQL), SQLite for
tests and local development; the same code for both (SQLAlchemy Core).

    documents  one row per distinct PDF (its SHA-256), with the PDF itself
    runs       one row per pair (the old and the new policy) received from the mailbox;
               its id is also the task id on Horizon's board, so the card's link
               (/runs/<id>) finds it here, and task_short_id is the number on the card
               (#by6f; Horizon: /t/by6f). Status: STAGED (waiting) -> RUNNING -> READY -> STORED
    reads      one row per time a run's pair was compared (Read again adds one): when,
               with which settings (hyperparams.py), the pipeline's whole answer,
               the one line for the board, or why it failed. Nothing is overwritten.
    outbox     the updates for Horizon, sent in order (runs/horizon.py)
    corrections  values an employee corrected before storing (runs/corrections.py): per
               run and read, the field, the value read and the value corrected, who, when
    schema_version  which of the migrations below this database has had
    run_results  a view: one row per finished read, with the comparison as columns
               (policyholder, policy number, currency, both periods and premiums, the
               number of changes) - for queries and exports

A stored run is a comparison an underwriter checked and stored on the policy.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine, make_url


def now() -> datetime:
    return datetime.now(UTC)


def iso_ms(value: datetime | None) -> str | None:
    """Like iso(), to the millisecond."""
    if value is None:
        return None
    if value.tzinfo is None:  # SQLite returns naive datetimes: they are UTC
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="milliseconds")


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:  # SQLite returns naive datetimes: they are UTC
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="seconds")


def new_run_id() -> str:
    return f"horse-{now():%Y%m%d}-{secrets.token_hex(4)}"


def engine_for(database_url: str) -> Engine:
    """postgresql://... (psycopg driver) or sqlite:///path. A SQLite file's folder is created."""
    url = make_url(database_url)
    if url.drivername in ("postgresql", "postgres"):
        url = url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, pool_pre_ping=True)


@dataclass(frozen=True)
class Schema:
    metadata: MetaData
    documents: Table
    runs: Table
    reads: Table
    outbox: Table
    corrections: Table


def schema() -> Schema:
    md = MetaData()
    as_json = JSON().with_variant(JSONB(), "postgresql")  # JSONB: queryable in PostgreSQL
    when = DateTime(timezone=True)
    documents = Table(
        "documents", md,
        Column("sha256", String(64), primary_key=True),  # the PDF's fingerprint: the same PDF, the same row
        Column("file_name", Text, nullable=False),  # as first received
        Column("size_bytes", Integer, nullable=False),
        Column("content", LargeBinary, nullable=False),  # the PDF itself
        Column("created_at", when, nullable=False),
    )
    runs = Table(
        "runs", md,
        Column("n", Integer, primary_key=True, autoincrement=True),  # order of arrival
        Column("id", String(40), nullable=False, unique=True),  # also the task id in Horizon
        Column("task_short_id", String(8), index=True),  # the card's number in Horizon (#by6f), once known
        Column("old_sha256", String(64), ForeignKey("documents.sha256"), nullable=False, index=True),  # old policy
        Column("new_sha256", String(64), ForeignKey("documents.sha256"), nullable=False, index=True),  # new policy
        Column("old_name", Text, nullable=False),  # the PDFs' file names in the mail
        Column("new_name", Text, nullable=False),
        Column("title", Text, nullable=False),  # "<old> vs <new>": the card's title
        Column("status", String(10), nullable=False, index=True),  # STAGED | RUNNING | READY | STORED
        Column("mail_id", String(100), index=True),
        Column("source", as_json),  # the mail it came from: mail_id, from, subject, url
        Column("result", as_json),  # the latest read's result: summary (the card's line), outcome, values, problems, error
        Column("error", Text),  # the latest read's error, if it failed
        Column("created_at", when, nullable=False),
        Column("stored_at", when),  # when an underwriter pressed Store
        Column("stored_by", Text),  # who pressed it (the name on the page)
    )
    reads = Table(
        "reads", md,
        Column("n", Integer, primary_key=True, autoincrement=True),
        Column("run_id", String(40), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True),
        Column("number", Integer, nullable=False),  # 1 = the first read, 2 = Read again, ...
        Column("started_at", when, nullable=False),
        Column("finished_at", when),  # empty while it is being read
        Column("outcome", String(10)),  # ok | partial | failed
        Column("settings_hash", String(16), index=True),  # the same hyperparams.py, the same hash
        Column("settings", as_json),  # hyperparams.py as used for this read
        Column("answer", as_json),  # the pipeline's answer: policy values, problems, steps
        Column("result", as_json),  # summary (the card's line), outcome, values, problems, error
        Column("error", Text),
        UniqueConstraint("run_id", "number"),
    )
    outbox = Table(
        "outbox", md,
        Column("n", Integer, primary_key=True, autoincrement=True),
        Column("method", String(8), nullable=False),
        Column("path", Text, nullable=False),
        Column("body", as_json, nullable=False),
        Column("created_at", when, nullable=False),
        Column("attempts", Integer, nullable=False, default=0),
        Column("next_attempt_at", when),
        Column("last_error", Text),
        Column("state", String(10), nullable=False, default="pending"),  # pending | sent | failed
    )
    corrections = Table(
        "corrections", md,
        Column("n", Integer, primary_key=True, autoincrement=True),
        Column("run_id", String(40), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True),
        Column("read_number", Integer, nullable=False),  # the read it corrects
        Column("field", String(60), nullable=False),  # premium, period_end, coverage_lines
        Column("read_value", as_json),  # what the pipeline read
        Column("new_value", as_json),
        Column("corrected_by", Text),
        Column("corrected_at", when, nullable=False),
    )
    Table("schema_version", md, Column("version", Integer, nullable=False))
    return Schema(md, documents, runs, reads, outbox, corrections)


def migrations(dialect: str) -> list[list[str]]:
    """Changes to existing tables, in order; migration n brings a database to version n.
    Runs once per database (schema_version). A new database starts at the latest
    version. Append new steps; never edit one that has run. ``dialect`` is
    "postgresql" or "sqlite": a step can need different SQL for each."""
    return []


def migrate(engine: Engine, new_database: bool) -> list[int]:
    """Brings the database to the latest version; returns the migrations that ran."""
    steps = migrations(engine.dialect.name)
    ran = []
    with engine.begin() as c:
        version = c.execute(text("SELECT MAX(version) FROM schema_version")).scalar()
        if version is None:
            version = len(steps) if new_database else 0
            c.execute(text("INSERT INTO schema_version (version) VALUES (:v)"), {"v": version})
        for number, statements in enumerate(steps, start=1):
            if number > version:
                for statement in statements:
                    c.execute(text(statement))
                c.execute(text("UPDATE schema_version SET version = :v"), {"v": number})
                ran.append(number)
    return ran


def results_view(dialect: str) -> list[str]:
    """run_results: one row per finished read, the comparison as columns."""
    create = ["DROP VIEW IF EXISTS run_results", "CREATE VIEW run_results AS"]  # recreated on every start
    if dialect == "postgresql":
        value = "x.answer->'comparison'->'values'->>'{}'"
        number = "(" + value + ")::numeric"
        source = "r.source->>'{}'"
    else:
        value = "json_extract(x.answer, '$.comparison.values.{}')"
        number = value
        source = "json_extract(r.source, '$.{}')"
    columns = ",\n  ".join([
        "r.id AS run_id", "r.task_short_id", "r.title", "r.old_name", "r.new_name", "r.old_sha256", "r.new_sha256",
        "r.mail_id",
        source.format("from") + " AS mail_from", source.format("subject") + " AS mail_subject",
        "x.number AS read_number", "x.started_at", "x.finished_at", "x.outcome", "x.settings_hash",
        *(value.format(k) + f" AS {k}" for k in (
            "insurer", "policyholder", "policy_number", "currency", "old_period", "new_period")),
        *(number.format(k) + f" AS {k}" for k in ("old_premium", "new_premium")),
        ("jsonb_array_length(x.answer->'comparison'->'values'->'changes')" if dialect == "postgresql"
         else "json_array_length(x.answer, '$.comparison.values.changes')") + " AS changes",
        (("x.result->>'summary'" if dialect == "postgresql" else "json_extract(x.result, '$.summary')") + " AS summary"),
        "x.result", "x.error", "r.status AS run_status", "r.stored_at", "r.stored_by",
        "x.number = (SELECT MAX(y.number) FROM reads y WHERE y.run_id = r.id AND y.finished_at IS NOT NULL) AS latest",
    ])
    body = f"SELECT\n  {columns}\nFROM runs r JOIN reads x ON x.run_id = r.id\nWHERE x.finished_at IS NOT NULL"
    return create[:-1] + [f"{create[-1]}\n{body}"]


def add_missing_columns(engine: Engine, md: MetaData) -> list[str]:
    """Adds columns that exist in the code but not yet in the database (a newer version
    of HORSE on an older database). Only new, nullable columns: nothing is changed or
    dropped. Returns what was added, as table.column."""
    existing = inspect(engine)
    added = []
    with engine.begin() as c:
        for table in md.sorted_tables:
            have = {col["name"] for col in existing.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    kind = col.type.compile(dialect=engine.dialect)
                    c.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {kind}'))
                    if col.index:
                        c.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table.name}_{col.name} ON {table.name} ({col.name})"))
                    added.append(f"{table.name}.{col.name}")
    return added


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


class RunStore:
    def __init__(self, database_url: str):
        self.engine = engine_for(database_url)
        self.t = schema()
        new_database = not inspect(self.engine).has_table("runs")
        with self.engine.begin() as c:  # the view depends on the tables: rebuilt below
            c.execute(text("DROP VIEW IF EXISTS run_results"))
        self.t.metadata.create_all(self.engine)  # creates missing tables; never drops anything
        add_missing_columns(self.engine, self.t.metadata)  # columns added in later versions
        self.migrated = migrate(self.engine, new_database)  # changes to existing columns
        with self.engine.begin() as c:
            for statement in results_view(self.engine.dialect.name):
                c.execute(text(statement))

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
                        sha256=digest, file_name=name, size_bytes=len(pdf), content=pdf, created_at=now()))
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
                select(t.documents.c.content).join(t.runs, column == t.documents.c.sha256).where(t.runs.c.id == run_id)
            ).first()
        return bytes(row[0]) if row else None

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
        (each step's start, time, cache and tokens): the run's flow (runs/flow.py)."""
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
        t = self.t
        with self.engine.begin() as c:
            for table in (t.corrections, t.reads, t.outbox, t.runs, t.documents):
                c.execute(delete(table))

    def stored(self) -> list[Run]:
        """Every stored run, newest first: the comparisons stored on the policies."""
        with self.engine.connect() as c:
            return self._runs(c, self.t.runs.c.status == "STORED")

    # ---- corrections (runs/corrections.py) ----
    def add_corrections(self, run_id: str, read_number: int, rows: list[dict[str, Any]], by: str | None) -> None:
        with self.engine.begin() as c:
            for row in rows:
                c.execute(insert(self.t.corrections).values(
                    run_id=run_id, read_number=read_number, field=row["field"], read_value=row.get("read_value"),
                    new_value=row["new_value"], corrected_by=by, corrected_at=now()))

    def corrections(self, run_id: str, read_number: int | None = None) -> list[dict[str, Any]]:
        t = self.t
        query = select(t.corrections).where(t.corrections.c.run_id == run_id)
        if read_number is not None:
            query = query.where(t.corrections.c.read_number == read_number)
        with self.engine.connect() as c:
            rows = c.execute(query.order_by(t.corrections.c.n)).mappings().all()
        return [{"read_number": r["read_number"], "field": r["field"], "read_value": r["read_value"],
                 "new_value": r["new_value"], "corrected_by": r["corrected_by"],
                 "corrected_at": iso(r["corrected_at"])} for r in rows]

    def correction_counts(self) -> dict[str, Any]:
        """For the accuracy per field: the runs read and stored, and per field how many of
        them an employee corrected."""
        t = self.t
        with self.engine.connect() as c:
            stored = c.execute(select(func.count()).select_from(t.runs).where(t.runs.c.status == "STORED")).scalar() or 0
            rows = c.execute(select(t.corrections.c.run_id, t.corrections.c.field)
                             .join(t.runs, t.runs.c.id == t.corrections.c.run_id)
                             .where(t.runs.c.status == "STORED")).all()
        return {"stored_runs": stored, "corrected": [(run_id, field) for run_id, field in rows]}

    # ---- outbox (updates for Horizon) ----
    def enqueue(self, method: str, path: str, body: dict[str, Any]) -> None:
        with self.engine.begin() as c:
            c.execute(insert(self.t.outbox).values(method=method, path=path, body=body, created_at=now(),
                                                   attempts=0, state="pending"))

    def pending(self) -> list[dict[str, Any]]:
        t = self.t
        with self.engine.connect() as c:
            rows = c.execute(select(t.outbox).where(t.outbox.c.state == "pending").order_by(t.outbox.c.n)).mappings().all()
        return [{**r, "next_attempt_at": iso(r["next_attempt_at"])} for r in rows]

    def outbox_result(self, n: int, state: str, attempts: int, error: str | None, next_attempt_at: str | None) -> None:
        t = self.t
        with self.engine.begin() as c:
            c.execute(update(t.outbox).where(t.outbox.c.n == n).values(
                state=state, attempts=attempts, last_error=error,
                next_attempt_at=datetime.fromisoformat(next_attempt_at) if next_attempt_at else None))

    def retry_now(self) -> None:
        t = self.t
        with self.engine.begin() as c:
            c.execute(update(t.outbox).where(t.outbox.c.state == "pending").values(next_attempt_at=None))
