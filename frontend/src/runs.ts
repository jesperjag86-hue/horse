// Runs: the comparisons HORSE keeps (the service, backend/service/ in this project). Inside
// Horizon each card on the board links to /runs/<run id>. nginx sends /api/runs,
// /api/info and /api/accuracy to the run service (frontend/nginx.conf). No login.

import { ApiError, defaultApiOptions, errorDetail, type ApiOptions, type ComparisonResponse, type Value } from "./api";

export type RunStatus = "STAGED" | "RUNNING" | "READY" | "STORED";

export interface MailSource {
  mail_id: string;
  from?: string;
  subject?: string;
  url?: string; // the mail on Horizon's mail handler page
  received_at?: string;
}

/** What a read found (the result columns in HORSE's database). */
export interface RunResult {
  summary: string; // the one line on Horizon's card
  outcome?: string | null; // ok | partial | failed
  values?: Record<string, Value>; // the comparison: policyholder, premiums, changes, unclear
  problems?: string[];
  error?: string | null;
}

/** One time the run's pair was compared (Read again adds one); nothing is overwritten. */
export interface Read {
  number: number; // 1 = the first read
  started_at: string | null;
  finished_at: string | null; // null while it is being read
  outcome: string | null; // ok | partial | failed
  settings_hash: string | null; // the same hyperparams.py, the same hash
  result: RunResult | null;
  error: string | null;
}

/** A value an underwriter corrected (comparisons/corrections.py). */
export interface Correction {
  read_number: number;
  field: string;
  read_value: Value;
  new_value: Value;
  corrected_by: string | null;
  corrected_at: string;
}

export interface Corrected {
  values: Record<string, Value>;
  read_values: Record<string, Value>; // field -> what the pipeline read
  problems: string[]; // what the check finds in the corrected values
  summary: string; // the card's new line
}

export interface Run {
  id: string; // also the task id on Horizon's board
  task_short_id: string | null; // the card's number in Horizon (#by6f), once known
  title: string; // "<old> vs <new>"
  old_name: string;
  new_name: string;
  status: RunStatus;
  status_label: string;
  source: MailSource | null;
  answer: ComparisonResponse | null; // the latest read's whole answer (only when one run is fetched)
  result: RunResult | null; // the latest read's result; result.summary is the line on Horizon's card
  error: string | null; // why reading failed, if it did
  reads: number; // how often it was read (Read again)
  history: Read[]; // every read, oldest first
  settings_hash: string | null; // the settings of the latest read
  old_sha256: string; // the PDFs' fingerprints: the same PDF, the same value
  new_sha256: string;
  old_pdf_url: string;
  new_pdf_url: string;
  created_at: string;
  started_at: string | null;
  ready_at: string | null;
  stored_at: string | null;
  stored_by?: string | null;
  // Only when one run is fetched:
  corrections?: Correction[]; // of the latest read
  corrected?: Corrected | null; // the values with the corrections on top; null: none
  card_line?: string | null; // the line on Horizon's card now
}

export interface Accuracy {
  stored_runs: number;
  corrected_runs: number;
  fields: { field: string; corrected_runs: number; right_pct: number | null }[];
}

export interface Info {
  app: string;
  horizon_url: string | null; // Horizon's board, for "← Horizon"
}

/** The card in Horizon: its page /t/<number>, or null when the number or Horizon's address is unknown. */
export function cardUrl(run: Run, horizonUrl: string | null): string | null {
  return run.task_short_id && horizonUrl ? `${horizonUrl.replace(/\/$/, "")}/t/${run.task_short_id}` : null;
}

/** The page for one run: what each card on Horizon's board links to. */
export function runPath(id: string): string {
  return `/runs/${encodeURIComponent(id)}`;
}

async function call<T>(path: string, options: ApiOptions, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await options.fetchFn(`${options.base}${path}`, init);
  } catch {
    throw new ApiError("Could not reach HORSE. Check your connection and try again.");
  }
  if (!response.ok) throw new ApiError(await errorDetail(response), response.status);
  return (await response.json()) as T;
}

function send(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function getInfo(options: ApiOptions = defaultApiOptions()): Promise<Info> {
  return call<Info>("/info", options);
}

export function getAccuracy(options: ApiOptions = defaultApiOptions()): Promise<Accuracy> {
  return call<Accuracy>("/accuracy", options);
}

export function getRun(id: string, options: ApiOptions = defaultApiOptions()): Promise<Run> {
  return call<Run>(`/runs/${encodeURIComponent(id)}`, options);
}

/** The latest runs; only those from one mail, or of one pair (every time it arrived). */
export async function listRuns(
  filter: { mail?: string; pair?: string } = {},
  options: ApiOptions = defaultApiOptions(),
): Promise<Run[]> {
  const params = new URLSearchParams(Object.entries(filter).filter((e): e is [string, string] => Boolean(e[1])));
  const query = params.size ? `?${params}` : "";
  return (await call<{ runs: Run[] }>(`/runs${query}`, options)).runs;
}

/** Corrections of what the pipeline got wrong: field ("new_premium", "changes") and the new value. */
export function correctRun(
  id: string,
  changes: { field: string; value: Value }[],
  by: string,
  options: ApiOptions = defaultApiOptions(),
): Promise<Run> {
  return call<Run>(`/runs/${encodeURIComponent(id)}/corrections`, options, send("POST", { by, changes }));
}

/** The comparison is checked: HORSE stores it on the policy, Horizon moves the card to Completed. */
export function storeRun(id: string, options: ApiOptions = defaultApiOptions(), by = ""): Promise<Run> {
  return call<Run>(`/runs/${encodeURIComponent(id)}/store`, options, send("POST", { by }));
}

/** Compare the pair again with the settings in hyperparams.py now; the card goes back to Running. */
export function readAgain(id: string, options: ApiOptions = defaultApiOptions()): Promise<Run> {
  return call<Run>(`/runs/${encodeURIComponent(id)}/read-again`, options, { method: "POST" });
}
