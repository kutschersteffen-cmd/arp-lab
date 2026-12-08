// The Review screen (spec app-layout-linear, slice 8): AC-72 to AC-80.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { ArgusReview } from "../src/pages/ArgusReview";
import { createQueryClient } from "../src/lib/queryClient";
import { passageLines, reviewRow } from "../src/lib/reviewRows";
import type { ItemContext, ReviewItem } from "../src/types";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "Climate", schema_version: "s:v3" },
  company_count: 2, completed_count: 2, failed_count: 0, review_count: 4, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 };

const value = (key: string, codes: string[], runId = "R", runType = "extraction"): ReviewItem => ({
  run_id: runId, run_type: runType as ReviewItem["run_type"], kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: `Co ${key}`, field_id: `f_${key}`, period_end: "2025-12-31", reason_codes: codes, field: { field_name: `Field ${key}`, value: 61.4, value_state: "found", unit: "Mt", confidence: 0.71, verifier_confidence: 0.8 } },
});
const ITEMS = [value("a", ["verifier_disagrees"]), value("b", ["verifier_disagrees"]), value("c", ["extraction_failed"]), value("d", ["low_confidence"])];
const context = (item: ReviewItem) => ({
  item, etag: `etag-${item.item_key}`, value: { value: 61.4, citations: [{ doc_id: "d1", page: 73, passage_id: "412", match_score: 0.92 }] },
  evidence: [{ doc_id: "d1", doc_type: "annual_report", title: "Annual report 2025", source_filename: null, company_id: null, page: 73, quote: `Scope 1 was 61.4 (${item.item_key})`, char_start: 10, char_end: 40, page_start: 73, page_text: `Before. Scope 1 was 61.4 (${item.item_key}) After.` }],
  field_definition: { field_id: `f_${item.item_key}`, name: "Scope 1 emissions", description: "Direct GHG emissions", extraction_instructions: "Take the group total", unit: "tCO2e", rules: [] },
}) as unknown as ItemContext;

function stub(items: ReviewItem[] = ITEMS, contextOf: (i: ReviewItem) => unknown = context) {
  const decisions: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const path = url.pathname;
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/runs") return json({ runs: [run] });
    if (path === "/api/review/items") return json({ items });
    const m = /^\/api\/review\/runs\/[^/]+\/items\/([^/]+)\/(context|decision)$/.exec(path);
    if (m && m[2] === "context") return json(contextOf(items.find((i) => i.item_key === m[1])!));
    if (m && m[2] === "decision") {
      decisions.push(JSON.parse(String(init?.body)));
      return json({ state: "first_done", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
  return decisions;
}
const mount = (runId: string | null = "R") => render(<QueryClientProvider client={createQueryClient()}><ArgusReview runId={runId} itemKey={null} /></QueryClientProvider>);
const rows = () => screen.getAllByRole("button").filter((b) => b.classList.contains("rv-row"));
const chosen = () => rows().find((r) => r.getAttribute("aria-current") === "true")!;
const ready = async () => await screen.findByRole("button", { name: "Approve" }).then((b) => waitFor(() => expect((b as HTMLButtonElement).disabled).toBe(false)));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Review pills and rows", () => {
  it("AC-72: the pills count the run's open items, the head names the run", async () => {
    stub();
    mount();
    expect(await screen.findByRole("button", { name: "Needs you · 4" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Verifier disagrees · 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Failed · 1" })).toBeTruthy();
    expect(await screen.findByText(/Climate v3/)).toBeTruthy();
    expect(screen.getByText("4 need you")).toBeTruthy();
  });

  it("AC-73: a pill filters the table and is pressed", async () => {
    stub();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Verifier disagrees · 2" }));
    expect(screen.getByRole("button", { name: "Verifier disagrees · 2" }).getAttribute("aria-pressed")).toBe("true");
    expect(rows()).toHaveLength(2);
  });

  it("AC-74: the first row is chosen on load and arrow keys move the choice", async () => {
    stub();
    mount();
    await ready();
    expect(within(chosen()).getByText("Co a")).toBeTruthy();
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(within(chosen()).getByText("Co b")).toBeTruthy();
    fireEvent.keyDown(document, { key: "ArrowUp" });
    expect(within(chosen()).getByText("Co a")).toBeTruthy();
  });

  it("AC-80: without a run id the rows are the items of Argus runs", async () => {
    stub([value("a", []), value("t", [], "T", "theme"), value("x", [], "X", "transition_plan")]);
    mount(null);
    await waitFor(() => expect(rows()).toHaveLength(2));
  });
});

describe("Review decisions", () => {
  it("AC-75: A approves with the confirmed reason code and the context etag", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "etag-a" });
    await waitFor(() => expect(within(chosen()).getByText("Co b")).toBeTruthy()); // the next row is chosen
  });

  it("AC-76: R rejects", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "reject", reason_code: "other" });
  });

  it("AC-77 and AC-78: O opens Override; typing a letter in it decides nothing; confirm sends the correction with its citation", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(document, { key: "o" });
    const input = await screen.findByLabelText("Corrected value");
    fireEvent.keyDown(input, { key: "a" });
    fireEvent.change(input, { target: { value: "61.0" } });
    expect(sent).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "correct", corrected_value: { value: "61.0" }, correction_citation: { doc_id: "d1", doc_type: "annual_report" } });
  });

  it("AC-79: the quoted passage sits in a marked element", async () => {
    stub();
    mount();
    const mark = await screen.findByText(/Scope 1 was 61.4 \(a\)/, { selector: "mark" });
    expect(mark.className).toBe("rv-mark");
    expect(screen.getByRole("region", { name: "Source" }).textContent).toContain("Before.");
  });
});

describe("Review with a thin context answer", () => {
  it("keeps the table when the answer has no evidence, no value and no field definition", async () => {
    stub(ITEMS, (item) => ({ item, etag: "e" }));
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    await waitFor(() => expect(screen.getByRole("region", { name: "Source" })).toBeTruthy());
    expect(rows()).toHaveLength(4);
  });
});

describe("Review rows", () => {
  it("a row reads company, field, period, value, confidence, verifier and the first reason", () => {
    expect(reviewRow(value("a", ["verifier_disagrees", "low_confidence"]))).toMatchObject({ company: "Co a", field: "Field a", period: "FY25", value: "61.4 Mt", confidence: "0.71", verifier: "disagrees", reason: "The verifier disagrees with the extracted value" });
  });

  it("passages take chunk and score from the value's citation on the same page", () => {
    expect(passageLines(context(value("a", [])))[0]).toMatchObject({ page: 73, chunk: "412", score: 0.92 });
  });
});
