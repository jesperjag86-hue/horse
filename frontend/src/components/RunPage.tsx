import { useCallback, useEffect, useState } from "react";
import { ApiError, defaultApiOptions, type ApiOptions } from "../api";
import { editorName } from "../editor";
import { formatWhen } from "../format";
import { cardUrl, getInfo, getRun, listRuns, readAgain, runPath, storeRun, type Run } from "../runs";
import { BrandBar } from "./BrandBar";
import { ComparisonDetails } from "./ResultCard";
import { CorrectionForm, CorrectionsList } from "./Review";

export interface RunPageProps {
  id: string; // the run id from the URL: /runs/<id>
  api?: ApiOptions;
  brand?: string;
  pollMs?: number; // how often a run still being compared is checked
}

export function RunStatusBadge({ run }: { run: Run }) {
  return <span className={`badge badge-run-${run.status.toLowerCase()}`}>{run.status_label}</span>;
}

/** One run: the pair (old and new policy) one card on Horizon's board stands for. */
export function RunPage({ id, api: apiProp, brand = "Howden", pollMs = 3000 }: RunPageProps) {
  const [api] = useState<ApiOptions>(() => apiProp ?? defaultApiOptions());
  const [horizonUrl, setHorizonUrl] = useState<string | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [sameMail, setSameMail] = useState<Run[]>([]);
  const [samePair, setSamePair] = useState<Run[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = useCallback((e: unknown) => {
    setError(e instanceof ApiError ? e.message : "Something went wrong.");
  }, []);

  useEffect(() => {
    let active = true;
    getRun(id, api).then((found) => active && setRun(found), (e) => active && fail(e));
    getInfo(api).then((info) => active && setHorizonUrl(info.horizon_url), () => undefined);
    return () => {
      active = false;
    };
  }, [api, id, fail]);

  // Waiting or being read: check again until the result is there.
  useEffect(() => {
    if (run?.status !== "RUNNING" && run?.status !== "STAGED") return;
    const timer = setTimeout(() => getRun(id, api).then(setRun, fail), pollMs);
    return () => clearTimeout(timer);
  }, [run, id, api, pollMs, fail]);

  // One mail can bring several pairs: each has its own run (and card); link the others.
  const mailId = run?.source?.mail_id;
  useEffect(() => {
    if (!mailId) return;
    let active = true;
    listRuns({ mail: mailId }, api).then(
      (runs) => active && setSameMail(runs.filter((r) => r.id !== id)),
      () => undefined, // only a convenience
    );
    return () => {
      active = false;
    };
  }, [mailId, id, api]);

  // The same pair can arrive again (another mail): its other runs.
  const pairSha = run ? `${run.old_sha256}:${run.new_sha256}` : null;
  useEffect(() => {
    if (!pairSha) return;
    let active = true;
    listRuns({ pair: pairSha }, api).then(
      (runs) => active && setSamePair(runs.filter((r) => r.id !== id)),
      () => undefined,
    );
    return () => {
      active = false;
    };
  }, [pairSha, id, api]);

  async function act(action: (id: string, api: ApiOptions) => Promise<Run>) {
    if (!run) return;
    setBusy(true);
    setError(null);
    try {
      setRun(await action(run.id, api));
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  const reading = run?.status === "RUNNING" || run?.status === "STAGED";
  // What the underwriter sees: the read's values, or with their corrections on top.
  const shown =
    run?.answer && run.corrected
      ? { ...run.answer, comparison: { ...run.answer.comparison, values: run.corrected.values } }
      : run?.answer;

  return (
    <>
      <BrandBar brand={brand} horizonUrl={horizonUrl} />
      <main className="page">
        <p className="small">
          <a href="/runs">← All runs</a>
        </p>

        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        {!run && !error && <p className="muted">Loading…</p>}

        {run && (
          <article className="card" aria-label={`Run ${run.title}`}>
            <header className="card-header">
              <h1 className="run-title">{run.title}</h1>
              <RunStatusBadge run={run} />
            </header>
            <p className="muted small">
              {run.task_short_id && (
                <>
                  {cardUrl(run, horizonUrl) ? (
                    <a href={cardUrl(run, horizonUrl)!}>Card #{run.task_short_id} ↗</a>
                  ) : (
                    <>Card #{run.task_short_id}</>
                  )}
                  {" · "}
                </>
              )}
              Run <code>{run.id}</code> · received {formatWhen(run.created_at)}
              {run.reads > 1 && <> · compared {run.reads} times</>} ·{" "}
              <a href={run.old_pdf_url} target="_blank" rel="noreferrer">
                Old policy
              </a>{" "}
              ·{" "}
              <a href={run.new_pdf_url} target="_blank" rel="noreferrer">
                New policy
              </a>
            </p>
            {run.source && (
              <p className="small">
                ✉ Received by mail from {run.source.from ?? "an unknown sender"}
                {run.source.subject && <>: “{run.source.subject}”</>}
                {run.source.url && (
                  <>
                    {" · "}
                    <a href={run.source.url} target="_blank" rel="noreferrer">
                      open the mail
                    </a>
                  </>
                )}
              </p>
            )}

            {reading && (
              <p className="muted">
                <span className="spinner" aria-hidden="true" />{" "}
                {run.status === "STAGED" ? "Waiting to be compared…" : "Comparing the policies…"} This page updates by
                itself.
              </p>
            )}
            {!reading && run.error && (
              <p className="error-text" role="alert">
                Could not compare the policies: {run.error}. Needs a manual check.
              </p>
            )}
            {!reading && !run.error && run.result && <p className="run-result">{run.card_line ?? run.result.summary}</p>}

            {!reading && shown && (
              <ComparisonDetails
                result={shown}
                readValues={run.corrected?.read_values}
                problems={run.corrected ? run.corrected.problems : undefined}
              />
            )}

            <div className="run-actions">
              {run.status === "READY" && (
                <>
                  <button
                    type="button"
                    className="primary"
                    onClick={() => act((runId, options) => storeRun(runId, options, editorName()))}
                    disabled={busy}
                  >
                    {run.error ? "Mark as handled" : "Store the comparison on the policy"}
                  </button>
                  <button type="button" className="secondary" onClick={() => act(readAgain)} disabled={busy}>
                    Read again
                  </button>
                </>
              )}
              {run.status === "STORED" && (
                <p className="stored" role="status">
                  ✓ {run.error ? "Marked as handled" : "The comparison is stored on the policy"}
                  {run.stored_by ? ` by ${run.stored_by}` : ""}, {formatWhen(run.stored_at)}. The card in Horizon is
                  completed.
                </p>
              )}
            </div>
            {run.status === "READY" && !run.error && shown && (
              <CorrectionForm run={run} values={shown.comparison.values} api={api} onSaved={setRun} />
            )}
          </article>
        )}

        {run && run.corrections && <CorrectionsList corrections={run.corrections} />}

        {run && run.history.length > 0 && (
          <section className="card same-mail" aria-label="Reads">
            <h2>Reads ({run.history.length})</h2>
            <table className="values reads">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Read</th>
                  <th>Settings</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {[...run.history].reverse().map((read) => (
                  <tr key={read.number}>
                    <td>{read.number}</td>
                    <td>{read.finished_at ? formatWhen(read.finished_at) : "comparing…"}</td>
                    <td>
                      <code>{read.settings_hash ?? "—"}</code>
                    </td>
                    <td className={read.error ? "error-text" : undefined}>{read.error ?? read.result?.summary ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">
              PDF fingerprints (SHA-256) <code>{run.old_sha256.slice(0, 12)}…</code> and{" "}
              <code>{run.new_sha256.slice(0, 12)}…</code> · settings: a hash of
              hyperparams.py, the same settings give the same hash.
            </p>
          </section>
        )}

        {samePair.length > 0 && (
          <section className="card same-mail" aria-label="The same pair in other runs">
            <h2>The same pair in other runs ({samePair.length})</h2>
            <ul>
              {samePair.map((other) => (
                <li key={other.id}>
                  <a href={runPath(other.id)}>{other.title}</a> · {formatWhen(other.created_at)}{" "}
                  <RunStatusBadge run={other} />
                </li>
              ))}
            </ul>
          </section>
        )}

        {sameMail.length > 0 && (
          <section className="card same-mail" aria-label="Also from this mail">
            <h2>Also from this mail ({sameMail.length})</h2>
            <ul>
              {sameMail.map((other) => (
                <li key={other.id}>
                  <a href={runPath(other.id)}>{other.title}</a> <RunStatusBadge run={other} />
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>
    </>
  );
}
