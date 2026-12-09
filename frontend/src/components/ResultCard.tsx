import { useEffect, useState } from "react";
import type { ComparisonResponse, StepReport, Value } from "../api";
import { formatSeconds, formatValue, label } from "../format";

export type ItemState = "waiting" | "running" | "done" | "error";

export interface QueueItem {
  id: string;
  old: File;
  next: File;
  state: ItemState;
  startedAt?: number;
  finishedAt?: number;
  result?: ComparisonResponse;
  error?: string;
}

/** The facts above the changes table, in this order. */
const FACTS = ["policyholder", "insurer", "policy_number", "currency", "old_period", "new_period", "old_premium", "new_premium"];

export interface Change {
  area: string;
  old: string | null;
  new: string | null;
  importance: "high" | "medium" | "low";
}

export function asChanges(value: Value | undefined): Change[] {
  return Array.isArray(value) ? (value.filter((c) => c && typeof c === "object" && !Array.isArray(c)) as unknown as Change[]) : [];
}

function useElapsed(item: QueueItem): number | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (item.state !== "running") return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [item.state]);
  if (!item.startedAt) return null;
  return ((item.finishedAt ?? now) - item.startedAt) / 1000;
}

export function StatusBadge({ text }: { text: string }) {
  return <span className={`badge badge-${text}`}>{text}</span>;
}

/** Green: every amount in the changes is printed in its policy (the check step); red: something to check. */
export function CompleteLamp({ complete }: { complete: Value | undefined }) {
  if (complete !== true && complete !== false) return null;
  const text = complete ? "Every amount found in its policy" : "Check the comparison before storing";
  return (
    <p className={`lamp-row ${complete ? "lamp-ok" : "lamp-bad"}`} role="status" aria-label={text}>
      <span className={`lamp ${complete ? "lamp-on-green" : "lamp-on-red"}`} aria-hidden="true" />
      {text}
    </p>
  );
}

/** A small lamp for lists (the runs page). */
export function SmallLamp({ complete }: { complete: Value | undefined }) {
  if (complete !== true && complete !== false) return <span className="muted">—</span>;
  return (
    <span
      className={`lamp lamp-small ${complete ? "lamp-on-green" : "lamp-on-red"}`}
      role="img"
      aria-label={complete ? "Clear" : "Check"}
      title={complete ? "Every amount found in its policy" : "Check the comparison before storing"}
    />
  );
}

export function StepsTable({ steps }: { steps: Record<string, StepReport> }) {
  const names = Object.keys(steps);
  return (
    <details className="steps">
      <summary>Steps ({names.length})</summary>
      <table>
        <thead>
          <tr>
            <th>Step</th>
            <th>Status</th>
            <th>Cache</th>
            <th>Time</th>
            <th>Tokens in / out</th>
            <th>Error</th>
          </tr>
        </thead>
        <tbody>
          {names.map((name) => {
            const step = steps[name];
            return (
              <tr key={name}>
                <td>{label(name)}</td>
                <td>
                  <StatusBadge text={step.status} />
                </td>
                <td>{step.cache ?? "—"}</td>
                <td>{formatSeconds(step.seconds)}</td>
                <td>
                  {step.input_tokens ?? 0} / {step.output_tokens ?? 0}
                </td>
                <td className="error-text">{step.error ?? ""}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </details>
  );
}

/** Every change, most important first: what it was, what it is now. */
export function ChangesTable({ changes, corrected }: { changes: Change[]; corrected?: boolean }) {
  if (changes.length === 0) return <p className="muted">No changes found.</p>;
  return (
    <table className={`values changes${corrected ? " corrected-table" : ""}`} aria-label="Changes">
      <thead>
        <tr>
          <th>Change</th>
          <th>Old policy</th>
          <th>New policy</th>
          <th>Importance</th>
        </tr>
      </thead>
      <tbody>
        {changes.map((c, i) => (
          <tr key={i}>
            <td>{c.area}</td>
            <td>{c.old ?? "—"}</td>
            <td>{c.new ?? "—"}</td>
            <td>
              <span className={`badge importance-${c.importance}`}>{c.importance}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** What the pipeline found: the facts, the changes, what is unclear, the steps. Shared by
 * the try-it page and the run page (/runs/<id>). */
export function ComparisonDetails({
  result,
  readValues,
  problems,
}: {
  result: ComparisonResponse;
  readValues?: Record<string, Value> | null; // corrected fields -> what the pipeline read
  problems?: string[]; // instead of the read's problems (corrected values are checked again)
}) {
  const values = result.comparison.values;
  const shownProblems = problems ?? result.problems;
  const unclear = Array.isArray(values.unclear) ? values.unclear : [];
  return (
    <>
      <CompleteLamp complete={values.complete} />
      <table className="values">
        <tbody>
          {FACTS.filter((key) => key in values).map((key) => (
            <tr key={key} className={readValues && key in readValues ? "corrected" : undefined}>
              <th scope="row">{label(key)}</th>
              <td>
                {formatValue(values[key])}
                {readValues && key in readValues && (
                  <span className="corrected-note"> corrected · read: {formatValue(readValues[key])}</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3 className="small">
        Changes{readValues && "changes" in readValues && <span className="corrected-note"> corrected</span>}
      </h3>
      <ChangesTable changes={asChanges(values.changes)} corrected={Boolean(readValues && "changes" in readValues)} />

      {unclear.length > 0 && (
        <section aria-label="Unclear">
          <h3 className="small">For the underwriter to check</h3>
          <ul className="problems" aria-label="Unclear">
            {unclear.map((item, i) => (
              <li key={i}>{formatValue(item)}</li>
            ))}
          </ul>
        </section>
      )}

      {shownProblems.length > 0 && (
        <ul className="problems" aria-label="Problems">
          {shownProblems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}

      <StepsTable steps={result.steps} />
    </>
  );
}

/** One pair from the try-it page: waiting, running (with elapsed time), its result, or its error. */
export function ResultCard({ item }: { item: QueueItem }) {
  const elapsed = useElapsed(item);
  const result = item.result;
  const title = `${item.old.name} vs ${item.next.name}`;

  return (
    <article className="card" aria-label={`Result for ${title}`}>
      <header className="card-header">
        <h2>{title}</h2>
        {item.state === "waiting" && <span className="muted">Waiting…</span>}
        {item.state === "running" && (
          <span className="muted">
            <span className="spinner" aria-hidden="true" /> Comparing… {elapsed !== null ? formatSeconds(elapsed) : ""}
          </span>
        )}
        {item.state === "done" && result && <StatusBadge text={result.status} />}
        {item.state === "error" && <StatusBadge text="error" />}
      </header>

      {item.state === "error" && <p className="error-text" role="alert">{item.error}</p>}

      {result && (
        <>
          <ComparisonDetails result={result} />
          {elapsed !== null && <p className="muted small">Done in {formatSeconds(elapsed)}</p>}
        </>
      )}
    </article>
  );
}
