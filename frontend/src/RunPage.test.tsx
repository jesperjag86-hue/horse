import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiOptions } from "./api";
import { RunPage } from "./components/RunPage";
import { RunsPage } from "./components/RunsPage";
import { setEditorName } from "./editor";
import { pageFor } from "./routes";
import type { Run } from "./runs";
import { comparisonResponse, jsonResponse } from "./test-helpers";

const ID = "horse-20261209-aaaa";
const INFO = { app: "HORSE", horizon_url: "http://localhost:3000" };
const SUMMARY = "Vesterhavets Byggeselskab A/S: 2 changes found: exclusion added, premium DKK 36.300,00 → DKK 38.450,00. Ready to store on the policy.";
const OLD_SHA = "aa".repeat(32);
const NEW_SHA = "bb".repeat(32);

function run(overrides: Partial<Run> = {}): Run {
  return {
    id: ID,
    task_short_id: "by6f",
    title: "policy_2026.pdf vs policy_2027.pdf",
    old_name: "policy_2026.pdf",
    new_name: "policy_2027.pdf",
    status: "READY",
    status_label: "Ready to store",
    source: { mail_id: "m7", from: "Tryg <fornyelse@tryg.example>", subject: "Renewal 40-118-0233" },
    answer: comparisonResponse(),
    result: { summary: SUMMARY, values: comparisonResponse().comparison.values },
    error: null,
    reads: 1,
    history: [
      { number: 1, started_at: "2026-12-09T09:00:02+00:00", finished_at: "2026-12-09T09:00:20+00:00", outcome: "ok",
        settings_hash: "1a2b3c4d5e6f7a8b", result: { summary: SUMMARY }, error: null },
    ],
    settings_hash: "1a2b3c4d5e6f7a8b",
    old_sha256: OLD_SHA,
    new_sha256: NEW_SHA,
    old_pdf_url: `/api/runs/${ID}/pdf/old`,
    new_pdf_url: `/api/runs/${ID}/pdf/new`,
    created_at: "2026-12-09T09:00:00+00:00",
    started_at: "2026-12-09T09:00:02+00:00",
    ready_at: "2026-12-09T09:00:20+00:00",
    stored_at: null,
    ...overrides,
  };
}

function fakeService(routes: Record<string, unknown>) {
  const fetchFn = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    const answer = routes[`${init?.method ?? "GET"} ${String(url)}`];
    if (answer === undefined) return jsonResponse({ detail: "HORSE has no run with this id" }, 404);
    return jsonResponse(answer);
  });
  const api: ApiOptions = { base: "/api", fetchFn: fetchFn as unknown as typeof fetch };
  return { api, fetchFn };
}

const BASE = { "GET /api/info": INFO, [`GET /api/runs?pair=${OLD_SHA}%3A${NEW_SHA}`]: { runs: [] }, "GET /api/runs?mail=m7": { runs: [] } };

beforeEach(() => setEditorName(""));

describe("RunPage", () => {
  it("shows the pair a Horizon card links to: both PDFs, the changes and Store", async () => {
    const { api } = fakeService({ ...BASE, [`GET /api/runs/${ID}`]: run() });
    render(<RunPage id={ID} api={api} />);
    const card = await screen.findByRole("article", { name: "Run policy_2026.pdf vs policy_2027.pdf" });
    expect(within(card).getByText(SUMMARY)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Old policy" })).toHaveAttribute("href", `/api/runs/${ID}/pdf/old`);
    expect(within(card).getByRole("link", { name: "New policy" })).toHaveAttribute("href", `/api/runs/${ID}/pdf/new`);
    expect(within(card).getByRole("table", { name: "Changes" })).toHaveTextContent("exclusion added");
    expect(within(card).getByRole("button", { name: "Store the comparison on the policy" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Card #by6f ↗" })).toHaveAttribute("href", "http://localhost:3000/t/by6f");
  });

  it("corrects the changes as lines, with the underwriter's name", async () => {
    const { api, fetchFn } = fakeService({ ...BASE, [`GET /api/runs/${ID}`]: run(), [`POST /api/runs/${ID}/corrections`]: run() });
    setEditorName("Anna");
    render(<RunPage id={ID} api={api} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Correct values" }));
    const box = screen.getByRole("textbox", { name: "Changes" });
    expect(box).toHaveValue("exclusion added | - | Flood | high\npremium | DKK 36.300,00 | DKK 38.450,00 | medium");
    await user.clear(box);
    await user.type(box, "premium | DKK 36.300,00 | DKK 38.450,00 | medium");
    await user.click(screen.getByRole("button", { name: "Save corrections" }));
    const post = fetchFn.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(JSON.parse(String(post[1]?.body))).toEqual({
      by: "Anna", changes: [{ field: "changes", value: "premium | DKK 36.300,00 | DKK 38.450,00 | medium" }] });
  });

  it("shows a pair still being compared", async () => {
    const { api } = fakeService({ ...BASE, [`GET /api/runs/${ID}`]: run({ status: "RUNNING", status_label: "Reading", answer: null }) });
    render(<RunPage id={ID} api={api} pollMs={60000} />);
    expect(await screen.findByText(/Comparing the policies/)).toBeInTheDocument();
  });
});

describe("RunsPage", () => {
  it("lists the pairs with the number of changes", async () => {
    const { api } = fakeService({ "GET /api/info": INFO, "GET /api/runs": { runs: [run()] },
      "GET /api/accuracy": { stored_runs: 0, corrected_runs: 0, fields: [] } });
    render(<RunsPage api={api} />);
    const table = await screen.findByRole("table", { name: "Runs" });
    expect(within(table).getByRole("link", { name: "policy_2026.pdf vs policy_2027.pdf" })).toHaveAttribute("href", `/runs/${ID}`);
    expect(within(table).getByText("Vesterhavets Byggeselskab A/S")).toBeInTheDocument();
    expect(within(table).getAllByRole("row")[1]).toHaveTextContent("2");
  });
});

describe("routes", () => {
  it("maps paths to pages", () => {
    expect(pageFor(`/runs/${ID}`).type).toBe(RunPage);
    expect(pageFor("/runs").type).toBe(RunsPage);
  });
});
