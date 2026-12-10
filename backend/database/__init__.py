"""HORSE's database: every table and query, in one place.

    connection.py   connecting (DATABASE_URL), time helpers
    tables.py       the table definitions: what is stored
    upgrade.py      to the latest revision: python -m database upgrade
    alembic/        the revisions: every change to the tables, in order (versions/)
    legacy.py       databases from before Alembic, once
    documents.py    the documents' bytes: in the document store (DOCUMENTS_URL) or here
    views.py        the view run_results (one row per read)
    runs.py         queries: runs, reads, documents
    review.py       queries: what employees add before storing
    outbox.py       queries: the outbox

RunStore puts the query files together, so the rest of the app uses one object.

About the tables (from the time they were one file):
HORSE's database: every policy PDF, every comparison run and every read of it, in one place.

PostgreSQL in Docker and on Azure (Azure Database for PostgreSQL), SQLite for
tests and local development; the same code for both (SQLAlchemy Core).

    documents  one row per distinct PDF (its SHA-256), with the PDF itself, or where
               it is in the document store (location); removed_at once retention removed it
    runs       one row per pair (the old and the new policy) received from the mailbox;
               its id is also the task id on Horizon's board, so the card's link
               (/runs/<id>) finds it here, and task_short_id is the number on the card
               (#by6f; Horizon: /t/by6f). Status: STAGED (waiting) -> RUNNING -> READY -> STORED
    reads      one row per time a run's pair was compared (Read again adds one): when,
               with which settings (hyperparams.py), the pipeline's whole answer,
               the one line for the board, or why it failed. Nothing is overwritten.
    outbox     the updates for Horizon, sent in order (integrations/horizon.py)
    corrections  values an employee corrected before storing (comparisons/corrections.py): per
               run and read, the field, the value read and the value corrected, who, when
    alembic_version  the revision this database is at (upgrade.py)
    run_results  a view: one row per finished read, with the comparison as columns
               (policyholder, policy number, currency, both periods and premiums, the
               number of changes) - for queries and exports

A stored run is a comparison an underwriter checked and stored on the policy.
"""

from __future__ import annotations

from typing import Any

from .connection import engine_for, iso, iso_ms, now
from .documents import DocumentQueries
from .outbox import OutboxQueries
from .review import ReviewQueries
from .runs import Read, Run, RunQueries, new_run_id
from .tables import Schema, schema
from .upgrade import current, head, is_latest, upgrade
from .views import results_view

__all__ = [
    "Read", "Run", "RunStore", "Schema", "current", "engine_for", "head", "is_latest", "iso", "iso_ms", "new_run_id", "now",
    "results_view", "schema", "upgrade",
]


class RunStore(RunQueries, DocumentQueries, OutboxQueries, ReviewQueries):
    """HORSE's database: one object for every query (each file here adds its part)."""

    def __init__(self, database_url: str, *, documents: Any = None, migrate: bool = True):
        """documents: where the documents' bytes go (integrations/documents.py); None: in the
        database. migrate: bring the database to the latest revision first (tests, local
        development); False: refuse to start on an older database (Docker and Azure, where
        the migrate step runs first: python -m database upgrade)."""
        self.engine = engine_for(database_url)
        self.t = schema()
        self.documents = documents
        self.migrated: dict[str, list] = {"legacy": [], "revisions": []}
        if not is_latest(self.engine):
            if not migrate:
                raise RuntimeError("The database is not at the latest revision: run `python -m database upgrade` first")
            self.migrated = upgrade(self.engine)
