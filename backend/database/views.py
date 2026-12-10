"""The view run_results: one row per finished read, the values as columns, for queries and exports (and dbt later). Rebuilt by every upgrade (upgrade.py)."""

from __future__ import annotations




def results_view(dialect: str) -> list[str]:
    """run_results: one row per finished read, the comparison as columns."""
    create = ["DROP VIEW IF EXISTS run_results", "CREATE VIEW run_results AS"]  # recreated by every upgrade (upgrade.py)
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
