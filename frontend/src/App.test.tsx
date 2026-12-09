import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { comparisonResponse, jsonResponse, mockApi, pdfFile } from "./test-helpers";

async function upload(files: File[]) {
  const user = userEvent.setup({ applyAccept: false });
  await user.upload(screen.getByTestId("file-input"), files);
}

describe("App", () => {
  it("shows the Howden name and the app", async () => {
    render(<App api={mockApi(() => jsonResponse(comparisonResponse())).api} />);
    expect(screen.getByRole("banner")).toHaveTextContent("Howden");
    expect(screen.getByRole("heading", { name: "Policy comparison" })).toBeInTheDocument();
    expect(await screen.findByText("Server ready")).toBeInTheDocument();
  });

  it("compares two PDFs, old first by name, and shows the changes", async () => {
    const { api, fetchFn } = mockApi(() => jsonResponse(comparisonResponse()));
    render(<App api={api} />);
    await upload([pdfFile("x_2027.pdf"), pdfFile("x_2026.pdf")]);
    const card = await screen.findByRole("article", { name: "Result for x_2026.pdf vs x_2027.pdf" });
    const table = await within(card).findByRole("table", { name: "Changes" });
    expect(within(table).getByText("exclusion added")).toBeInTheDocument();
    expect(within(table).getByText("high")).toHaveClass("importance-high");
    expect(within(card).getByRole("status", { name: "Every amount found in its policy" })).toBeInTheDocument();
    const form = fetchFn.mock.calls.find(([url]) => String(url).endsWith("/comparisons"))![1].body as FormData;
    expect((form.get("old") as File).name).toBe("x_2026.pdf");
  });

  it("shows what is unclear", async () => {
    const base = comparisonResponse();
    const unclear = comparisonResponse({
      comparison: { ...base.comparison, values: { ...base.comparison.values, unclear: ["Clause 14 has no match"] } },
    });
    render(<App api={mockApi(() => jsonResponse(unclear)).api} />);
    await upload([pdfFile("a.pdf"), pdfFile("b.pdf")]);
    expect(await screen.findByRole("list", { name: "Unclear" })).toHaveTextContent("Clause 14 has no match");
  });

  it("asks for exactly two PDFs", async () => {
    const { api, fetchFn } = mockApi(() => jsonResponse(comparisonResponse()));
    render(<App api={api} />);
    await upload([pdfFile("only.pdf")]);
    expect(await screen.findByRole("alert", { name: "Rejected files" })).toHaveTextContent("Choose two PDFs");
    await upload([pdfFile("a.pdf"), new File(["hi"], "notes.txt", { type: "text/plain" })]);
    expect(await screen.findByRole("alert", { name: "Rejected files" })).toHaveTextContent("notes.txt: not a PDF");
    expect(fetchFn.mock.calls.filter(([url]) => String(url).endsWith("/comparisons"))).toHaveLength(0);
  });
});
