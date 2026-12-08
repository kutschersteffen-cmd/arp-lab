// Argus step 5 as a list grouped per company, with the checks list in the review (Argus results/detail, PR 1).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusResults } from "../src/pages/ArgusResults";
import { CheckList } from "../src/components/CheckList";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const field = (id: string, period: string, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id: id, field_name: id, value: 1, citations: [], confidence: 0.9, grounded: true, conflicting_sources: false, value_state: "found",
  period_end: period, ...over,
});
const cite = { doc_id: "d", doc_type: "10-K", quote: "the quote", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf" };
const record = (cid: string, name: string, ticker: string | null, fields: ExtractedField[]): ExtractionRecord =>
  ({ company_id: cid, issuer_key: `k${cid}`, ticker, name, schema_id: "s", run_id: "run1", fields, overall_confidence: 0.9, needs_review: false, generated_at: "" }) as ExtractionRecord;

const RECORDS = [
  record("c1", "Alpha AG", "ALP", [field("capex", "2025-12-31", { citations: [cite as never] }), field("rev", "2025-12-31")]),
  record("c2", "Beta plc", null, [field("capex", "2025-12-31")]),
];
const item = (key: string) => ({ item_key: key, kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });

function setup(items = ["kc2:capex:2025-12-31"], decisions: Record<string, unknown> = {}) {
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: RECORDS } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: items.map(item) } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions } as never);
  const flow = { run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }, { company_id: "c2", name: "Beta plc" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;
  render(<ArgusResults flow={flow} />);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Argus step 5 list", () => {
  it("groups the rows per company, the company that waits on a person first, with its counts", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    const groups = document.querySelectorAll(".argus-group");
    expect([...groups].map((g) => g.querySelector(".argus-group-name")?.textContent)).toEqual(["Beta plc", "Alpha AG"]);
    expect(groups[0].querySelector(".argus-group-count")?.textContent).toBe("1 open · 0 approved");
    expect(groups[1].querySelector(".argus-group-ticker")?.textContent).toBe("ALP");
    expect(groups[1].querySelector(".argus-group-count")?.textContent).toBe("2 approved");
    expect(screen.getAllByText("No review needed")).toHaveLength(2);
  });

  it("marks the row whose source is open and opens the source beside the list", async () => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "p. 7" }));
    const row = screen.getByRole("button", { name: "p. 7" }).closest("tr")!;
    expect(row.getAttribute("aria-current")).toBe("true");
    expect(document.querySelector(".argus-results-split > .source-panel")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(row.getAttribute("aria-current")).toBeNull());
  });

  it("filters to what needs the person", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    fireEvent.click(screen.getByLabelText("Only what needs me"));
    expect(document.querySelectorAll(".argus-group")).toHaveLength(1);
  });

  it("keeps a company's counts with the filter on, and marks a rejected value", async () => {
    setup(["kc1:capex:2025-12-31"], { "kc1:rev:2025-12-31": { item_key: "kc1:rev:2025-12-31", decision: "reject", decided_at: "" } });
    await screen.findByRole("table", { name: "Extracted values" });
    expect(document.querySelectorAll(".argus-mark-rejected")).toHaveLength(1);
    fireEvent.click(screen.getByLabelText("Only what needs me"));
    expect(document.querySelector(".argus-group-count")?.textContent).toBe("1 open · 0 approved · 1 rejected");
    expect(document.querySelectorAll(".argus-group tr:not(.argus-group-head)")).toHaveLength(1);
  });
});

describe("Argus step 5, transition plan", () => {
  it("captions the indicators per company and gives each company its own line", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
    const yes = [record("c1", "Alpha AG", null, [field("capex", "2025-12-31", { value: true }), field("rev", "2025-12-31", { value: true })]), record("c2", "Beta plc", null, [field("capex", "2025-12-31", { value: true })])];
    vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: yes } as never);
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "transition_plan_indicators", version: 1, name: "T", description: "", release_flag: true, fields: [] } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([
      { number: 1, identifier: "capex", category: "target", walk_or_talk: "walk", question: "Q?", guideline: "", options: ["Yes", "No"] },
      { number: 2, identifier: "rev", category: "target", walk_or_talk: "talk", question: "Q?", guideline: "", options: ["Yes", "No"] },
    ] as never);
    const flow = { run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }, { company_id: "c2", name: "Beta plc" }], repeat: {}, repeat_rows: [], schema_choice: { kind: "schema", schema_id: "transition_plan_indicators", version: 1, profile: null } } as unknown as ArgusFlow;
    render(<ArgusResults flow={flow} />);
    await screen.findByText("Disclosure per company (of 2 indicators)");
    const lines = within(screen.getByRole("list", { name: "Indicators by company" })).getAllByRole("listitem");
    expect(lines.map((l) => l.textContent)).toEqual(["Alpha AGDisclosed 2 of 2 · Walk 1 of 1 · Talk 1 of 1", "Beta plcDisclosed 1 of 2 · Walk 1 of 1 · Talk 0 of 1"]);
  });
});

describe("Argus step 5 list, final layout", () => {
  it("shows the confidence, and an ungrounded citation as not grounded", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const bad = { ...cite, grounded: false };
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
    vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 1, results: [record("c1", "Alpha AG", "ALP", [field("capex", "2025-12-31", { citations: [bad as never], confidence: 0.6 })])] } as never);
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item("kc1:capex:2025-12-31")] } as never);
    vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
    render(<ArgusResults flow={{ run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow} />);
    await screen.findByText("— not grounded");
    expect(screen.getByText("0.60")).toBeTruthy();
    expect(screen.getByText("awaiting review")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "p. 7" })).toBeNull();
  });

  it("approves a waiting value in one click, as the first review, and reloads the list", async () => {
    setup();
    const context = vi.spyOn(api, "getItemContext").mockResolvedValue({ etag: "e1" } as never);
    const decide = vi.spyOn(api, "decideItem").mockResolvedValue({ state: "final" } as never);
    fireEvent.click(await screen.findByRole("button", { name: "✓ Approve" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("run1", "kc2:capex:2025-12-31", expect.objectContaining({ decision: "approve", reason_code: "confirmed", context_etag: "e1" })));
    expect(context).toHaveBeenCalledWith("run1", "kc2:capex:2025-12-31");
    await waitFor(() => expect(vi.mocked(api.listReviewItems).mock.calls.length).toBeGreaterThan(1));
  });

  it("opens the full controls under the row with ⋯ and starts a correction with the E key", async () => {
    setup();
    vi.spyOn(api, "getItemContext").mockResolvedValue({ etag: "e1", documents: [], evidence: [], decisions: [], item: { payload: {} } } as never);
    fireEvent.click(await screen.findByRole("button", { name: "More" }));
    const more = document.querySelector(".argus-row-more")!;
    expect(within(more as HTMLElement).getByRole("button", { name: "Reject" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "More" })); // closes
    expect(document.querySelector(".argus-row-more")).toBeNull();
    // the first row that waits on a person is the highlighted one before any key is pressed
    expect(document.querySelectorAll("tr[data-cursor]")).toHaveLength(1);
    fireEvent.keyDown(document, { key: "e" });
    await waitFor(() => expect(within(document.querySelector(".argus-row-more") as HTMLElement).getByRole("button", { name: "Edit" }).getAttribute("aria-pressed")).toBe("true"));
  });

  it("moves the highlighted row with J and K", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    const cur = () => document.querySelector("tr[data-cursor]")?.getAttribute("data-row");
    // the default highlight moves to the first row that waits on a person once the open items have loaded: read it after that
    await waitFor(() => expect(document.querySelector("tr[data-cursor]")?.classList.contains("argus-row-await")).toBe(true));
    const first = cur();
    fireEvent.keyDown(document, { key: "j" });
    const second = cur();
    expect(second).not.toBe(first);
    fireEvent.keyDown(document, { key: "k" });
    expect(cur()).toBe(first);
  });

  it("filters by company chip and field text, folds a company and keeps the keyboard hint", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    fireEvent.click(within(screen.getByRole("group", { name: "Company" })).getByRole("button", { name: /^Alpha/ }));
    expect(document.querySelectorAll(".argus-group")).toHaveLength(1);
    fireEvent.click(within(screen.getByRole("group", { name: "Company" })).getByRole("button", { name: /^Alpha/ }));
    fireEvent.change(screen.getByLabelText("Filter fields"), { target: { value: "rev" } });
    expect(document.querySelectorAll(".argus-group tr:not(.argus-group-head)")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Filter fields"), { target: { value: "zzz" } });
    expect(screen.getByText("No value matches.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter fields"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Beta plc, collapse" }));
    expect(document.querySelectorAll(".argus-group")[0].querySelectorAll("tr:not(.argus-group-head)")).toHaveLength(0);
    expect(document.querySelector(".argus-keys")?.textContent).toContain("J/K move");
  });
});

describe("CheckList", () => {
  const steps = [
    { id: "extract", category: "EXTRACT", state: "pass", text: "The extractor read 8.7.", citation: { ...cite } },
    { id: "range", category: "RULE", state: "warn", text: "Outside the range." },
    { id: "you", category: "YOU", state: "open", text: "Waiting for your decision." },
  ] as never;

  it("counts the steps and names each state for a screen reader", () => {
    render(<CheckList steps={steps} />);
    expect(screen.getByText("1 ✓")).toBeTruthy();
    expect(screen.getByText("1 ⚠")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Checks applied to this value" }).textContent).toContain("warning: ");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("makes a step with a quote a button that reports the step", () => {
    const onSelect = vi.fn();
    render(<CheckList steps={steps} onSelect={onSelect} selectedId="extract" />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(1);
    expect(within(buttons[0]).getByText("EXTRACT")).toBeTruthy();
    fireEvent.click(buttons[0]);
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "extract" }));
    expect(buttons[0].closest("li")!.getAttribute("aria-current")).toBe("true");
  });

  it("renders nothing without steps", () => {
    const { container } = render(<CheckList steps={[]} />);
    expect(container.innerHTML).toBe("");
  });
});
