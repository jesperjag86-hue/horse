// The only place that knows the pipeline API. Types mirror `ComparisonResponse` in
// pipeline/server.py (documented at /api/openapi.json).

export type Status = "ok" | "partial" | "failed";

// A value the pipeline found: mostly text and numbers; changes is a list of objects,
// unclear a list of text, complete is true/false.
export type Value = string | number | boolean | null | Value[] | { [key: string]: Value };

export interface StepReport {
  status: string;
  cache?: string | null;
  key?: string | null;
  seconds?: number | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  used_params?: string[] | null;
  error?: string | null;
}

export interface ComparisonPayload {
  company: string;
  pair_path: string;
  old_name: string;
  new_name: string;
  status: Status;
  values: Record<string, Value>;
  warnings: string[];
  nodes: Record<string, { status: string; key: string | null; cache: string | null; error?: string | null }>;
}

export interface ComparisonResponse {
  status: Status;
  comparison: ComparisonPayload;
  steps: Record<string, StepReport>;
  problems: string[];
}

export class ApiError extends Error {
  readonly httpStatus?: number;

  constructor(message: string, httpStatus?: number) {
    super(message);
    this.name = "ApiError";
    this.httpStatus = httpStatus;
  }
}

export interface ApiOptions {
  base: string; // e.g. "/api"
  fetchFn: typeof fetch;
}

export function defaultApiOptions(): ApiOptions {
  return { base: import.meta.env.VITE_API_BASE ?? "/api", fetchFn: (...args) => fetch(...args) };
}

export async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    // not JSON: fall through
  }
  return `The server answered with HTTP ${response.status}`;
}

/** Send the old and the new policy PDF to the pipeline and return what changed. */
export async function comparePolicies(
  old: File,
  next: File,
  options: ApiOptions = defaultApiOptions(),
): Promise<ComparisonResponse> {
  const form = new FormData();
  form.append("old", old, old.name);
  form.append("new", next, next.name);
  let response: Response;
  try {
    response = await options.fetchFn(`${options.base}/comparisons`, { method: "POST", body: form });
  } catch {
    throw new ApiError("Could not reach the server. Check your connection and try again.");
  }
  if (!response.ok) throw new ApiError(await errorDetail(response), response.status);
  return (await response.json()) as ComparisonResponse;
}

/** True when the API answers its health check. */
export async function isHealthy(options: ApiOptions = defaultApiOptions()): Promise<boolean> {
  try {
    const response = await options.fetchFn(`${options.base}/health`);
    return response.ok && (await response.json())?.status === "ok";
  } catch {
    return false;
  }
}
