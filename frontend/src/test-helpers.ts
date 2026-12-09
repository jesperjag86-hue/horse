import { vi } from "vitest";
import type { ApiOptions, ComparisonResponse } from "./api";

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export function pdfFile(name = "policy.pdf", bytes = 20): File {
  return new File([new Uint8Array(bytes)], name, { type: "application/pdf" });
}

export const CHANGES = [
  { area: "exclusion added", old: null, new: "Flood", importance: "high" },
  { area: "premium", old: "DKK 36.300,00", new: "DKK 38.450,00", importance: "medium" },
];

export function comparisonResponse(overrides: Partial<ComparisonResponse> = {}): ComparisonResponse {
  return {
    status: "ok",
    comparison: {
      company: "",
      pair_path: "policy_2026.pdf vs policy_2027.pdf",
      old_name: "policy_2026.pdf",
      new_name: "policy_2027.pdf",
      status: "ok",
      values: {
        insurer: "Tryg Forsikring A/S",
        policyholder: "Vesterhavets Byggeselskab A/S",
        policy_number: "40-118-0233",
        currency: "DKK",
        old_period: "2026-01-01 to 2026-12-31",
        new_period: "2027-01-01 to 2027-12-31",
        old_premium: 36300,
        new_premium: 38450,
        changes: CHANGES,
        unclear: [],
        complete: true,
      },
      warnings: [],
      nodes: {},
    },
    steps: {
      parse: { status: "ok", cache: "miss", seconds: 0.2, input_tokens: 0, output_tokens: 0 },
      compare: { status: "ok", cache: "miss", seconds: 3.1, input_tokens: 2500, output_tokens: 300 },
    },
    problems: [],
    ...overrides,
  };
}

/** API options whose fetch is a mock: /health answers ok, /comparisons answers with `comparisons`. */
export function mockApi(comparisons: (request: RequestInit | undefined) => Response | Promise<Response>): {
  api: ApiOptions;
  fetchFn: ReturnType<typeof vi.fn>;
} {
  const fetchFn = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    if (String(url).endsWith("/health")) return jsonResponse({ status: "ok" });
    return comparisons(init);
  });
  return { api: { base: "/api", fetchFn: fetchFn as unknown as typeof fetch }, fetchFn };
}
