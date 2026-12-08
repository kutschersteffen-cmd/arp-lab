// Argus result detail page (Argus results/detail, PR 2): the company's flow, the dock with its checks, the source panel, the keys.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { SourcePanel } from "../src/components/SourcePanel";
import { ArgusDetail } from "../src/pages/ArgusDetail";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const cite = { doc_id: "d", doc_type: "10-K", quote: "Capex was 12 EUR m", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf", match_method: "exact", match_score: 1 };
const field = (id: string, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id: id, field_name: id, value: 12, citations: [cite as never], confidence: 0.7, grounded: true, conflicting_sources: false, value_state: "found", period_end: "2025-12-31",
  extractor_confidence: 0.8, verifier_confidence: 0.9, checks: [{ check_id: "plausibility.range", layer: 3, outcome: "pass", severity: "warn", detail: "" },
    { check_id: "prior.comparative_jump", layer: 4, outcome: "not_applicable", severity: "warn", detail: "" }], route: "review", route_reasons: ["first_audit_pending"], ...over,
});
const rec = (cid: string, name: string, fields: ExtractedField[]): ExtractionRecord =>
  ({ company_id: cid, issuer_key: `k${cid}`, ticker: cid === "c1" ? "ALP" : null, name, schema_id: "s", run_id: "run1", fields, overall_confidence: 0.9, needs_review: false, generated_at: "" }) as ExtractionRecord;
const RECORDS = [rec("c1", "Alpha AG", [field("capex"), field("rev", { citations: [], value: 5 })]), rec("c2", "Beta plc", [field("capex")])];
const item = (key: string) => ({ item_key: key, kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });
const flow = { flow_id: "f1", run_id: "run1", companies: [], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "";
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: RECORDS } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item("kc1:capex:2025-12-31"), item("kc2:capex:2025-12-31")] } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
  vi.spyOn(api, "getItemContext").mockImplementation(async (_r: string, key: string) => ({
    item: item(key), value: RECORDS[0].fields[0], failed_checks: [], route_reasons: ["first_audit_pending"], corrections: [], conflict: null, confidence: null,
    state: "pending", decisions: [], etag: "e", evidence: [], documents: [], field_definition: null, prior_period: null, published: null, blind: false,
  }) as never);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const setup = (key = "kc1:capex:2025-12-31") => render(<ArgusDetail flow={flow} itemKey={key} title="Capex facts" />);

describe("Argus result detail", () => {
  it("shows the company's values and their passages, the dock's question and the open count", async () => {
    setup();
    expect(await screen.findByRole("list", { name: "Values of Alpha AG" })).toBeTruthy();
    expect(screen.getByText("Is 12 the capex for 2025-12-31?")).toBeTruthy();
    expect(screen.getByText("2 of 3 open")).toBeTruthy();
    const shows = screen.getAllByRole("button", { name: "Show in source" }) as HTMLButtonElement[];
    expect(shows.map((b) => b.disabled)).toEqual([false, true]); // the second value has no passage
    expect(screen.getByRole("link", { name: "← Results" }).getAttribute("href")).toBe("#/argus/f1/5");
  });

  it("opens the value's source in the panel and lists only the applied checks when the dock is opened", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    await waitFor(() => expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7"));
    fireEvent.click(screen.getByRole("button", { name: "Show the checks" }));
    const list = await screen.findByRole("list", { name: "Checks applied to this value" });
    expect(list.textContent).toContain("The value is inside the field's allowed range.");
    expect(list.textContent).not.toContain("previous period");
    expect(localStorage.getItem("arp.argus.dock")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(document.querySelector(".source-panel")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /GROUNDING/ })[0]);
    expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7");
  });

  it("goes to the next open value with J and back with K, and closes the panel with Escape", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    await waitFor(() => expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7"));
    fireEvent.keyDown(document, { key: "j" });
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(document.querySelector(".source-panel")).toBeNull());
    fireEvent.keyDown(document, { key: "r", ctrlKey: true });
    fireEvent.click(screen.getByRole("button", { name: "Next value" }));
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
  });

  it("selects a decision with A and R, but not while typing in a field or inside a dialog", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    const pressed = (d: string) => document.querySelector(`.review-dock [data-decision="${d}"]`)?.getAttribute("aria-pressed");
    await waitFor(() => expect(document.querySelector('.review-dock [data-decision="approve"]')).not.toBeNull());
    const box = document.createElement("textarea");
    document.body.append(box);
    fireEvent.keyDown(box, { key: "a" });
    expect(pressed("approve")).toBe("false");
    box.remove();
    const dlg = document.createElement("dialog");
    const inner = document.createElement("button");
    dlg.append(inner);
    document.body.append(dlg);
    fireEvent.keyDown(inner, { key: "a" });
    expect(pressed("approve")).toBe("false");
    dlg.remove();
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(pressed("approve")).toBe("true"));
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(pressed("reject")).toBe("true"));
  });

  it("names the flow, company and field in the compact bar, and says in the open drawer why the value needs a person", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    expect(document.querySelector(".argus-detail-crumb")?.textContent).toBe("Capex facts / Alpha AG / capex · 2025-12-31");
    // closed, the dock is only the bar; the reason sits at the top of the open drawer, above the checks
    expect(document.querySelector(".review-dock-why")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show the checks" }));
    const why = await waitFor(() => {
      const el = document.querySelector(".review-dock-body .review-dock-why");
      if (!el) throw new Error("no why line yet");
      return el;
    });
    expect(why.textContent).toContain("Why it needs you");
    // the dock carries only the decision buttons, with no key hints: no status tag and no Review/History row
    expect(document.querySelector(".review-dock .proposed-tag")).toBeNull();
    expect(document.querySelector(".review-dock [data-key]")).toBeNull();
    expect(document.body.textContent).not.toContain("J / K next");
    expect((document.querySelector(".review-dock .review-quiet") as HTMLElement).hidden).toBe(true);
  });

  it("lets Edit in the compact dock open a source to quote, so the correction can be submitted", async () => {
    vi.spyOn(api, "getItemContext").mockImplementation((async (_r: string, key: string) => ({
      item: item(key), value: RECORDS[0].fields[0], failed_checks: [], route_reasons: [], corrections: [], conflict: null, confidence: null,
      state: "pending", decisions: [], etag: "e", field_definition: null, prior_period: null, published: null, blind: false,
      evidence: [{ doc_id: "d", doc_type: "10-K", title: "Evidence doc", quote: "Capex was 12 EUR m", page: 7, company_id: "c1", source_filename: "ar.pdf", page_text: null, page_start: null }],
      documents: [{ doc_id: "d", doc_type: "10-K", title: "ar.pdf", pages: 90 }],
    })) as never);
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    const edit = await waitFor(() => {
      const el = document.querySelector('.review-dock [data-decision="correct"]') as HTMLButtonElement | null;
      if (!el) throw new Error("no Edit button");
      return el;
    });
    fireEvent.click(edit);
    fireEvent.click(await screen.findByRole("button", { name: "Select the source text" }));
    await waitFor(() => expect(document.querySelector(".source-panel h3")?.textContent).toBe("Evidence doc — p. 7"));
  });

  it("pages the source document from the panel and links to the whole document", async () => {
    vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] } as never);
    render(<SourcePanel source={{ title: "ar.pdf — p. 7", src: "/api/companies/c1/10-K/ar.pdf/raw", page: 7, quote: "Capex" }} onClose={() => undefined} />);
    expect(screen.getByText("p. 7")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByText("p. 8")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(screen.getByText("p. 6")).toBeTruthy();
    expect(screen.getByText("Open full document ↗")).toBeTruthy();
  });

  it("pages the stored text of a PDF, shows the page count, and offers the page image next to the text", async () => {
    vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] } as never);
    const getSource = vi.spyOn(api, "getItemSource").mockResolvedValue({ page: 8, pages: 90, page_start: 0, page_text: "Next page text" } as never);
    const src = { title: "ar.pdf", src: "/api/companies/c1/10-K/ar.pdf/raw", quote: "Capex", text: { run_id: "run1", item_key: "k", doc_id: "d", doc_type: "10-K", page: 7, pages: 90, page_start: 0, page_text: "Capex was 12 EUR m" } };
    render(<SourcePanel source={src} onClose={() => undefined} />);
    expect(screen.getByTitle("Page 7 of 90").textContent).toBe("p. 7");
    fireEvent.click(screen.getByRole("button", { name: "Show text" }));
    expect(screen.getByRole("button", { name: "Show page" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(getSource).toHaveBeenCalledWith("run1", "k", "d", 8));
    expect(await screen.findByText("Next page text")).toBeTruthy();
  });

  it("keeps the company rail collapsed until opened, and remembers the choice", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    expect(screen.getByRole("button", { name: "ALP" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Expand companies" }));
    expect(screen.getByRole("button", { name: /Beta plc/ })).toBeTruthy();
    expect(localStorage.getItem("arp.argus.rail")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: /Beta plc/ }));
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
  });

  it("says so when the value is not in the run", async () => {
    setup("nope");
    expect(await screen.findByRole("note")).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain("not in the flow's run");
  });

  it("shows a value nobody has to review as decided, with its checks from the stored field", async () => {
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item("kc2:capex:2025-12-31")] } as never);
    setup();
    expect(await screen.findByText("No review needed")).toBeTruthy();
    expect(api.getItemContext).not.toHaveBeenCalled();
    expect(screen.getByText("NO REVIEW NEEDED")).toBeTruthy();
  });
});

describe("Argus result detail as pairs", () => {
  const schema = { schema_id: "s", name: "Capex plan", description: "", created_at: "", fields: [
    { field_id: "capex", name: "Capex", description: "How much capex was planned?", data_type: "currency_amount" },
    { field_id: "rev", name: "rev", description: "What was the revenue?", data_type: "number" },
  ] };
  const arrow = (el: HTMLElement, key: string, times: number) => { for (let i = 0; i < times; i++) fireEvent.keyDown(el, { key }); };

  it("shows each value with its question, schema line and passage in one card, and the open counts in the header", async () => {
    const getSchema = vi.spyOn(api, "getSchema").mockResolvedValue(schema as never);
    setup();
    expect(await screen.findByText("How much capex was planned?")).toBeTruthy();
    expect(getSchema).toHaveBeenCalledWith("s");
    expect(screen.getByText("Capex plan · Currency amount")).toBeTruthy();
    const cards = document.querySelectorAll("li.field-flow-row");
    expect(cards).toHaveLength(2);
    expect(cards[0].getAttribute("aria-current")).toBe("true");
    expect(cards[0].textContent).toContain("capex · 2025-12-31");
    expect(cards[0].textContent).toContain("Capex was 12 EUR m");
    expect(document.querySelector(".pair-head")?.textContent).toBe("Value · 2 · 1 need youPassage in the source");
  });

  it("leaves the question out when the schema cannot be read, and selects a value by its name", async () => {
    vi.spyOn(api, "getSchema").mockRejectedValue(new Error("no"));
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    expect(document.querySelector(".pair-question")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "rev" }));
    expect(window.location.hash).toContain("rev");
  });

  it("moves the column split with the arrow keys, keeps it between 30 and 70 and remembers it", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    const handle = screen.getAllByRole("button", { name: "Resize value and passage columns" })[0];
    arrow(handle, "ArrowRight", 3);
    expect(localStorage.getItem("arp.argus.split")).toBe("52");
    arrow(handle, "ArrowLeft", 20);
    expect(localStorage.getItem("arp.argus.split")).toBe("30");
    expect((document.querySelector(".field-flow") as HTMLElement).style.getPropertyValue("--split-value")).toBe("30fr");
  });

  it("moves the source panel's width with the arrow keys between 320 and 820", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    const handle = await screen.findByRole("button", { name: "Resize source panel" });
    arrow(handle, "ArrowLeft", 5);
    expect(localStorage.getItem("arp.argus.panelW")).toBe("560");
    arrow(handle, "ArrowRight", 20);
    expect(localStorage.getItem("arp.argus.panelW")).toBe("320");
  });

  it("zooms the source page in steps of 25 % between 75 and 300 %, and Fit width goes back to 100 %", async () => {
    vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] } as never);
    render(<SourcePanel zoomable source={{ title: "ar.pdf — p. 7", src: "/api/companies/c1/10-K/ar.pdf/raw", page: 7, quote: "Capex" }} onClose={() => undefined} />);
    const group = screen.getByRole("group", { name: "Zoom" });
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(group.textContent).toContain("125%");
    fireEvent.click(screen.getByRole("button", { name: "Fit width" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(group.textContent).toContain("75%");
    expect((screen.getByRole("button", { name: "Zoom out" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers no zoom where the panel is not Argus Detail's, or when the file is shown in a frame", () => {
    const { rerender } = render(<SourcePanel source={{ title: "ar.pdf", src: "/x/ar.pdf/raw", page: 7, quote: "Capex" }} onClose={() => undefined} />);
    expect(screen.queryByRole("group", { name: "Zoom" })).toBeNull();
    rerender(<SourcePanel zoomable source={{ title: "sheet.xlsx", src: "/x/sheet.xlsx/raw" }} onClose={() => undefined} />);
    expect(screen.queryByRole("group", { name: "Zoom" })).toBeNull();
  });
});
