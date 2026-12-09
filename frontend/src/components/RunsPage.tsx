import { useEffect, useState } from "react";
import { ApiError, defaultApiOptions, type ApiOptions } from "../api";
import { formatValue, formatWhen, label } from "../format";
import { cardUrl, getAccuracy, getInfo, listRuns, runPath, type Accuracy, type Run } from "../runs";
import { BrandBar } from "./BrandBar";
import { asChanges, SmallLamp } from "./ResultCard";
import { RunStatusBadge } from "./RunPage";

/** The latest runs (/runs): every pair HORSE got from Horizon's mailbox. */
export function RunsPage({ api: apiProp, brand = "Howden" }: { api?: ApiOptions; brand?: string }) {
  const [api] = useState<ApiOptions>(() => apiProp ?? defaultApiOptions());
  const [horizonUrl, setHorizonUrl] = useState<string | null>(null);
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accuracy, setAccuracy] = useState<Accuracy | null>(null);

  useEffect(() => {
    let active = true;
    listRuns({}, api).then(
      (found) => active && setRuns(found),
      (e: unknown) => active && setError(e instanceof ApiError ? e.message : "Something went wrong."),
    );
    getInfo(api).then((info) => active && setHorizonUrl(info.horizon_url), () => undefined);
    getAccuracy(api).then((found) => active && setAccuracy(found), () => undefined);
    return () => {
      active = false;
    };
  }, [api]);

  return (
    <>
      <BrandBar brand={brand} horizonUrl={horizonUrl} />
      <main className="page">
        <div className="page-header">
          <h1>Runs</h1>
          <span className="page-links">
            <a href="/">Compare a pair by hand →</a>
          </span>
        </div>
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        {!runs && !error && <p className="muted">Loading…</p>}
        {runs && runs.length === 0 && (
          <p className="muted">No runs yet. Inside Horizon, renewals arrive through the mailbox.</p>
        )}
        {runs && runs.length > 0 && (
          <table className="values runs" aria-label="Runs">
            <thead>
              <tr>
                <th>Card</th>
                <th>Pair</th>
                <th>Status</th>
                <th>Clear</th>
                <th>Policyholder</th>
                <th className="num">Changes</th>
                <th>Received</th>
                <th>Mail</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => {
                const values = run.result?.values ?? {};
                const card = cardUrl(run, horizonUrl);
                return (
                  <tr key={run.id}>
                    <td>{run.task_short_id ? card ? <a href={card}>#{run.task_short_id}</a> : `#${run.task_short_id}` : "—"}</td>
                    <td>
                      <a href={runPath(run.id)}>{run.title}</a>
                    </td>
                    <td>
                      <RunStatusBadge run={run} />
                    </td>
                    <td>
                      <SmallLamp complete={values.complete} />
                    </td>
                    <td>{formatValue(values.policyholder)}</td>
                    <td className="num">{run.result && !run.error ? asChanges(values.changes).length : "—"}</td>
                    <td>{formatWhen(run.created_at)}</td>
                    <td className="muted">{run.source?.subject ?? "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {accuracy && accuracy.stored_runs > 0 && (
          <section className="card same-mail" aria-label="Accuracy">
            <h2>Accuracy: what underwriters corrected</h2>
            <p className="muted small">
              Of {accuracy.stored_runs} stored {accuracy.stored_runs === 1 ? "comparison" : "comparisons"},{" "}
              {accuracy.corrected_runs} needed a correction before storing.
            </p>
            {accuracy.fields.length > 0 && (
              <table className="values" aria-label="Accuracy per field">
                <thead>
                  <tr>
                    <th>Value</th>
                    <th className="num">Corrected</th>
                    <th className="num">Read right</th>
                  </tr>
                </thead>
                <tbody>
                  {accuracy.fields.map((f) => (
                    <tr key={f.field}>
                      <td>{label(f.field)}</td>
                      <td className="num">{f.corrected_runs}</td>
                      <td className="num">{f.right_pct === null ? "—" : `${f.right_pct} %`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}
      </main>
    </>
  );
}
