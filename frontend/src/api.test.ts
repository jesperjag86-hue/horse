import { describe, expect, it, vi } from "vitest";
import { ApiError, comparePolicies, isHealthy } from "./api";
import { comparisonResponse, jsonResponse, mockApi, pdfFile } from "./test-helpers";

describe("comparePolicies", () => {
  it("posts both PDFs as old and new", async () => {
    const { api, fetchFn } = mockApi(() => jsonResponse(comparisonResponse()));
    const result = await comparePolicies(pdfFile("a_2026.pdf"), pdfFile("a_2027.pdf"), api);
    expect(result.comparison.values.policy_number).toBe("40-118-0233");
    const [url, init] = fetchFn.mock.calls[0];
    expect(url).toBe("/api/comparisons");
    const form = init.body as FormData;
    expect((form.get("old") as File).name).toBe("a_2026.pdf");
    expect((form.get("new") as File).name).toBe("a_2027.pdf");
  });

  it("shows the API's message", async () => {
    const { api } = mockApi(() => jsonResponse({ detail: "a.pdf is not a PDF" }, 400));
    await expect(comparePolicies(pdfFile(), pdfFile(), api)).rejects.toEqual(new ApiError("a.pdf is not a PDF", 400));
  });

  it("reports an unreachable server", async () => {
    const fetchFn = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(comparePolicies(pdfFile(), pdfFile(), { base: "/api", fetchFn })).rejects.toThrow("Could not reach the server");
  });
});

describe("isHealthy", () => {
  it("is true only for status ok", async () => {
    expect(await isHealthy(mockApi(() => jsonResponse({})).api)).toBe(true);
    const down = vi.fn().mockRejectedValue(new TypeError("down"));
    expect(await isHealthy({ base: "/api", fetchFn: down })).toBe(false);
  });
});
