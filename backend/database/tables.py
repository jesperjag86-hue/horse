"""HORSE's tables: what it stores. Every change is also a revision in alembic/versions/ (upgrade.py)."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, LargeBinary, MetaData, String, Table, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB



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
        Column("content", LargeBinary),  # the PDF itself, unless it is in the document store
        Column("location", Text),  # where it is in the document store (DOCUMENTS_URL; database/documents.py)
        Column("created_at", when, nullable=False),
        Column("removed_at", when),  # retention removed the bytes (DOCUMENT_RETENTION_DAYS); the row stays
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
    return Schema(md, documents, runs, reads, outbox, corrections)
