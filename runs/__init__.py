"""The run service: HORSE inside Horizon.

The pipeline (``pipeline/``) compares one pair of policy PDFs and stores nothing. This
service keeps the *runs*: every pair it receives (the old and the new policy), the
pipeline's comparison, and whether an underwriter stored it on the policy. It

- takes pairs from Horizon's mail handler (POST /inbox: two PDFs, old first),
- compares each with the pipeline API (POST /comparisons), with this project's own
  settings (hyperparams.py),
- keeps the run in its own database (``RunStore``: PostgreSQL, or SQLite locally),
- reports each run to Horizon's board, with a link to its page: /runs/<id>,
- serves the runs to the web page (/api/runs/...), where an underwriter corrects and
  stores the comparison or compares the pair again.

Horizon keeps only the card: status, one line of text and the link.

    python -m runs        # settings from environment variables (runs/settings.py)
"""
