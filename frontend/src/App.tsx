import { useCallback, useEffect, useState } from "react";
import { ApiError, comparePolicies, defaultApiOptions, isHealthy, type ApiOptions } from "./api";
import { DropZone } from "./components/DropZone";
import { ResultCard, type QueueItem } from "./components/ResultCard";

export interface AppProps {
  api?: ApiOptions;
  brand?: string; // shown in the header bar
  maxUploadMb?: number; // the API refuses bodies above 25 MB
}

type Health = "checking" | "ok" | "down";

/** Compare pairs of policy PDFs one after another and show what changed. */
export function App({ api: apiProp, brand = "Howden", maxUploadMb = 25 }: AppProps) {
  const [api] = useState<ApiOptions>(() => apiProp ?? defaultApiOptions()); // created once
  const [items, setItems] = useState<QueueItem[]>([]);
  const [rejected, setRejected] = useState<string[]>([]);
  const [health, setHealth] = useState<Health>("checking");

  useEffect(() => {
    let active = true;
    isHealthy(api).then((ok) => active && setHealth(ok ? "ok" : "down"));
    return () => {
      active = false;
    };
  }, [api]);

  const update = useCallback((id: string, patch: Partial<QueueItem>) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  }, []);

  // One request at a time: the LLM rate limits are shared anyway.
  const running = items.some((item) => item.state === "running");
  const next = items.find((item) => item.state === "waiting");
  useEffect(() => {
    if (running || !next) return;
    update(next.id, { state: "running", startedAt: Date.now() });
    comparePolicies(next.old, next.next, api)
      .then((result) => update(next.id, { state: "done", result, finishedAt: Date.now() }))
      .catch((error: unknown) =>
        update(next.id, {
          state: "error",
          finishedAt: Date.now(),
          error: error instanceof ApiError ? error.message : "Something went wrong.",
        }),
      );
  }, [running, next, api, update]);

  function addPair(old: File, newer: File) {
    setRejected([]);
    setItems((current) => [{ id: crypto.randomUUID(), old, next: newer, state: "waiting" as const }, ...current]);
  }

  return (
    <>
      <header className="brand-bar">
        <div className="brand-inner">
          <span className="brand-name">{brand}</span>
          <span className="brand-divider" aria-hidden="true" />
          <h1 className="brand-app">Policy comparison</h1>
          <span className={`health health-${health}`}>
            {health === "checking" ? "Checking server…" : health === "ok" ? "Server ready" : "Server unreachable"}
          </span>
        </div>
      </header>

      <main className="page">
        <p className="intro">
          Compare an old and a new version of a policy (last year's and the renewal): every change in cover, sums insured,
          deductibles, premium and exclusions, most important first. Nothing is stored.{" "}
          <a href="/runs">Comparisons from the mailbox →</a>
        </p>

        <DropZone maxBytes={maxUploadMb * 1024 * 1024} onPair={addPair} onRejected={setRejected} />

        {rejected.length > 0 && (
          <ul className="rejected" role="alert" aria-label="Rejected files">
            {rejected.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        )}

        <section className="results" aria-label="Results">
          {items.map((item) => (
            <ResultCard key={item.id} item={item} />
          ))}
        </section>
      </main>
    </>
  );
}
