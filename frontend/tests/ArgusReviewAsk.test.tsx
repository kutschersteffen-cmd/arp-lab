// Argus target state, slice 4 (spec argus-target-state): the Review bar on Results and the Ask ARP card on Detail.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusDetail } from "../src/pages/ArgusDetail";
import { ArgusResults } from "../src/pages/ArgusResults";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const cite = { doc_id: "d", doc_type: "10-K", quote: "Capex was 12 EUR m", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf" };
const field = (id: string): ExtractedField => ({ field_id: id, field_name: id, value: 12, citations: [cite as never], confidence: 0.9, grounded: true, conflicting_sources: false,
  value_state: "found", period_end: "2025-12-31", route: "review", route_reasons: ["first_audit_pending"], checks: [] }) as ExtractedField;
const rec = (cid: string, name: string, fields: ExtractedField[]): ExtractionRecord =>
  ({ company_id: cid, issuer_key: `k${cid}`, ticker: null, name, schema_id: "s", run_id: "run1", fields, overall_confidence: 0.9, needs_review: false, generated_at: "" }) as ExtractionRecord;
const RECORDS = [rec("c1", "Alpha AG", [field("capex"), field("rev")]), rec("c2", "Beta plc", [field("capex")])];
const KEYS = ["kc1:capex:2025-12-31", "kc1:rev:2025-12-31", "kc2:capex:2025-12-31"];
const item = (key: string) => ({ item_key: key, kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });
const flow = { flow_id: "f1", run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }, { company_id: "c2", name: "Beta plc" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "";
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: RECORDS } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: KEYS.map(item) } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
  vi.spyOn(api, "getItemContext").mockResolvedValue({ item: item(KEYS[0]), value: RECORDS[0].fields[0], failed_checks: [], route_reasons: [], corrections: [], conflict: null,
    confidence: null, state: "pending", decisions: [], etag: "e", evidence: [], documents: [], field_definition: null, prior_period: null, published: null, blind: false } as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const bar = (issues: number, keys: string[]) => ({ message: `${issues} of the 3 open values only need a yes: high score, one passage, second model agrees. Want to go through those first?`,
  template: "t", issues, actions: [], quick_keys: keys });

describe("Review bar on Results", () => {
  it("shows the server's sentence and narrows the list to the quick values", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(bar(2, [KEYS[0], KEYS[2]]));
    render(<ArgusResults flow={flow} title="Capex facts" />);
    const card = await screen.findByRole("region", { name: "Ask ARP" });
    expect(card.textContent).toContain("2 of the 3 open values only need a yes");
    expect(document.querySelectorAll("tr[data-row]")).toHaveLength(3);
    fireEvent.click(within(card).getByRole("button", { name: "Show the 2" }));
    expect(screen.getByRole("button", { name: "2 shown" })).toBeTruthy();
    expect([...document.querySelectorAll("tr[data-row]")].map((r) => r.getAttribute("data-row"))).toEqual(["run1/kc1:capex:2025-12-31", "run1/kc2:capex:2025-12-31"]);
    fireEvent.click(screen.getByRole("button", { name: "2 shown" }));
    expect(document.querySelectorAll("tr[data-row]")).toHaveLength(3);
  });

  it("opens the pinned panel with the question started", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(bar(2, [KEYS[0], KEYS[2]]));
    render(<ArgusResults flow={flow} title="Capex facts" />);
    fireEvent.click(await screen.findByRole("button", { name: "Ask about these results" }));
    const input = await screen.findByLabelText("Ask about these results");
    expect((input as HTMLInputElement).value).toBe("About these 3 open values of Capex facts: ");
  });

  it("shows no bar when no value only needs a yes", async () => {
    const spy = vi.spyOn(api, "flowAssist").mockResolvedValue(bar(0, []));
    render(<ArgusResults flow={flow} />);
    await screen.findByRole("table", { name: "Extracted values" });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
  });
});

describe("Detail and the source page", () => {
  it("links the source panel's full document to the item's source page", async () => {
    vi.spyOn(api, "itemAssist").mockRejectedValue(new Error("no card"));
    render(<ArgusDetail flow={flow} itemKey={KEYS[0]} title="Capex facts" />);
    const link = await screen.findByRole("link", { name: "Open full document ↗" });
    expect(link.getAttribute("href")).toBe(`#/argus/f1/5/${encodeURIComponent(KEYS[0])}/source`);
  });

  it("opens a correction with the passage picked on the source page as its source", async () => {
    vi.spyOn(api, "itemAssist").mockRejectedValue(new Error("no card"));
    sessionStorage.setItem("arp.argus.pick", JSON.stringify({ item_key: KEYS[0], doc_id: "d1", doc_type: "10-K", page: 101, quote: "Capex of 11" }));
    render(<ArgusDetail flow={flow} itemKey={KEYS[0]} title="Capex facts" />);
    expect(await screen.findByText('Source: "Capex of 11" · p. 101')).toBeTruthy();
  });
});

describe("Ask ARP card on Detail", () => {
  const answer = { definition: "taxonomy-aligned capex / total capex, CCM objective", suggestion: "Approve", message: "High score, one passage, second model agrees.", template: "t" } as const;

  it("shows the definition, the sentence and the note field", async () => {
    vi.spyOn(api, "itemAssist").mockResolvedValue(answer);
    render(<ArgusDetail flow={flow} itemKey={KEYS[0]} title="Capex facts" />);
    const card = await screen.findByRole("region", { name: "Ask ARP" });
    expect(card.textContent).toContain("FIELD DEFINITION · capex = taxonomy-aligned capex / total capex, CCM objective");
    expect(card.textContent).toContain("High score, one passage, second model agrees.");
    expect(within(card).getByRole("button", { name: "Use another passage" })).toBeTruthy();
    expect(within(card).getByRole("button", { name: "Ask about this value" })).toBeTruthy();
    expect(within(card).getByPlaceholderText('Note for your decision, e.g. "CCM only, adaptation not shown"')).toBeTruthy();
  });

  it("sends the note with the decision", async () => {
    vi.spyOn(api, "itemAssist").mockResolvedValue(answer);
    const decide = vi.spyOn(api, "decideItem").mockResolvedValue({ state: "final" } as never);
    render(<ArgusDetail flow={flow} itemKey={KEYS[0]} title="Capex facts" />);
    fireEvent.change(await screen.findByLabelText("Note for your decision"), { target: { value: "CCM only" } });
    const approve = await waitFor(() => {
      const b = document.querySelector<HTMLButtonElement>('.review-dock [data-decision="approve"]');
      if (!b || b.disabled) throw new Error("not ready");
      return b;
    });
    fireEvent.click(approve); // Approve chooses, Submit sends: the detail page's dock works that way already
    fireEvent.click(await screen.findByRole("button", { name: "Submit" }));
    await waitFor(() => expect(decide).toHaveBeenCalled());
    expect(decide.mock.calls[0][2]).toMatchObject({ decision: "approve", reason_code: "confirmed", comment: "CCM only" });
  });

  it("opens the pinned panel with the value named", async () => {
    vi.spyOn(api, "itemAssist").mockResolvedValue(answer);
    render(<ArgusDetail flow={flow} itemKey={KEYS[0]} title="Capex facts" />);
    fireEvent.click(await screen.findByRole("button", { name: "Ask about this value" }));
    expect(((await screen.findByLabelText("Ask about Alpha AG, capex")) as HTMLInputElement).value).toBe("About Alpha AG, capex, 2025-12-31: ");
  });
});
