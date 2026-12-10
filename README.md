# HORSE: compares an old and a new policy

An insurer sends a renewal: last year's policy and the new one. HORSE reads both PDFs and reports every material change (cover, sums insured, deductibles, premium, exclusions, special conditions), most important first, plus whatever an underwriter must look at. An underwriter checks the comparison, corrects it if needed, and stores it on the policy.

Inside Horizon (the AI task board) the mail handler hands every renewal mail's two PDFs to HORSE, old first, and the pair gets one card on the board that moves from Staging to Ready; the card links to its page here. Standalone, the page lets you compare pairs by hand.

The project has the same layout as the hiro, hippo and hare projects next to it.

## Layout

Like Horizon's: one folder per part, and only what you edit most in the root.

```
README.md  Makefile  CLAUDE.md
hyperparams.py      every setting of the pipeline (models, prompts, rules): edit here
backend/            the Python: main.py (the graph), pipeline/, dummy_data/, tests/,
                      service/ (the API and background loop), integrations/ (Horizon, the pipeline API),
                      comparisons/ (corrections, storing), database/ (tables, revisions, the documents, the run_results view, the queries),
                    pyproject.toml, Dockerfile (built from the root: docker build -f backend/Dockerfile .)
frontend/           the web page
deploy/docker/      compose.yaml, and .env with the keys (copy .env.example)

```

`make` runs everything from the right folder; Python runs in `backend/` with the root on its path,
so `import hyperparams` finds `hyperparams.py`. Data, runs and the cache are in `backend/.data`,
`backend/.run` and `backend/.cache`.

## Quick start

```bash
cp deploy/docker/.env.example deploy/docker/.env              # set GROQ_API_KEY (free key, no card: https://console.groq.com/keys)
make up                           # web page, pipeline API, run service and database -> http://localhost:8083
```

Without Docker:

```bash
make install
make samples       # 6 renewal pairs with answer files in .data/
make run             # compare them all; prints the accuracy against the answer files
make dev-api                      # the pipeline API on :8040
make dev-web                      # the web page on :5183
make test                         # Python and web page tests (no API calls)
```

`make` lists every command.

## How a pair is compared

The pipeline (`main.py`, steps in `pipeline/nodes/`, settings in `hyperparams.py`):

| Step | What it does | LLM |
|---|---|---|
| `parse` | both PDFs to text, with PyMuPDF on the PDFs' text layer: local and free (`engine="llamaparse"` for scanned policies, LLAMA_CLOUD_API_KEY) | no |
| `compare` | insurer, policyholder, policy number, both periods and premiums, every change (area, old, new, importance) and what is unclear, in one request with both policies | Groq `openai/gpt-oss-120b`; Gemini or Claude as options |
| `check` | every amount in a change is printed in the policy it is said to come from; both premiums are printed in their policies; a premium that changed is listed as a change | no |

Every step's result is cached by its settings and its input (`.cache/`), so changing the prompt compares again without parsing again. A CLI run writes each step's output per pair to `.run/<time>/` (`1_parse.md` holds both policies' text), with `summary.md` and the accuracy against the answer files.

**Groq free tier.** 30 requests and 8K tokens a minute per model, 1K requests a day. A pair is about 2.5K tokens, so `RunSettings.llm_requests_per_minute` allows 2 pairs a minute; Groq's `429` answers are retried after the wait it asks for. Groq keeps no inputs or outputs by default; check its terms and set Zero Data Retention (Data Controls) before sending real policies.

## The sample pairs

`dummy_data/renewals.py` makes six pairs from realistic policy documents (Tryg in Danish, Länsförsäkringar in Swedish, Aviva in English; the same policies as in the hippo project). Last year's version of each policy is made from the renewal with known differences: a lower premium, lower deductibles, a lower sum insured, one exclusion fewer. Each pair's folder holds the two PDFs and `answer.json` (insurer, policyholder, policy number, currency, both periods and premiums).

## The pieces

| Part | Where | Docker service |
|---|---|---|
| Pipeline API: `POST /comparisons` (multipart, files `old` and `new`), stateless and read-only | `pipeline/server.py` | `horse-pipeline` |
| Run service: the mail handler's `POST /inbox` (two PDFs, old first), the runs, Horizon's cards, the web page's API | `backend/service/` (with `integrations/`, `comparisons/`, `database/`); also serves the web page (`service/web.py`) | `horse-runs` |
| Database: every PDF, run (pair), comparison and correction (PostgreSQL; SQLite locally) | `database/` (revisions: `database/alembic/`; the PDFs: the volume `horse-documents`) | `horse-db`, before the service `horse-migrate` |
| Web page: compare a pair (`/`), the runs (`/runs`), one run (`/runs/<id>`) | `frontend/` | served by `horse-runs` |

On a run's page the underwriter sees both PDFs, the facts, the changes table and what is unclear. **Correct values** fixes what the pipeline got wrong: the premiums, periods, policyholder, and the changes as lines `area | old | new | importance`; the comparison is checked again. **Store the comparison on the policy** stores it and Horizon moves the card to Completed. Every correction is kept with who made it; `/runs` shows per field how often underwriters corrected what HORSE found.

**Changing the tables: Alembic.** Every change is a revision in `backend/database/alembic/versions/` (`0001_baseline`: the tables as they were in December 2026; `0002`: documents outside the database). `python -m database upgrade` brings a database to the latest revision and rebuilds the `run_results` view; in Docker the one-shot `horse-migrate` runs it before the service, which then refuses an older database (`MIGRATE_ON_START=false`); locally and in the tests the service upgrades on start. **The documents are not in the database** when `DOCUMENTS_URL` is set (Docker: the volume `horse-documents`; Azure: Blob Storage); `DOCUMENT_RETENTION_DAYS` removes a stored run's document that many days after it was stored, keeping the run and its reads (0: kept).

## Inside Horizon

Horizon builds and starts the four containers from this folder (`HORSE_PROJECT_DIR`, default `../horse` next to horizon), with the same names as in `compose.yaml`. The page is at http://localhost:8003. The mail handler hands pairs to `http://horse-runs:8003/inbox` with `INBOX_TOKEN`; the run service reports to Horizon with HORSE's API key. The pipeline's keys come from this project's `.env`.

**Inside Horizon, the tables are in Horizon's one database**: database `horizon`, schema `horse`, with the login `horse` (password `HORSE_DB_PASSWORD` in this project's `deploy/docker/.env`), which owns only that schema and starts there. Look them up with `make horse-db` in horizon, or `make db` there for every app's schema; Horizon's README, "The database", has the picture. Run on its own (`make up` here), the app keeps its own small database.
