// Argus target state, slice 2 (spec argus-target-state): step 1 matched column and Ask ARP, step 2 reading column and boxes.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ArgusFlow } from "../src/pages/ArgusFlow";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const company = (id: string, name: string) => ({ company_id: id, name });
const row = (id: string, name: string, problem: string | null) => ({ company_id: id, central_id: null, name, identifiers: {}, master_identifiers: {}, sector: null, country: null,
  problem, extracted_before: null, documents: 0, document_types: [] });
const file = (id: string, name: string, over: Record<string, unknown> = {}) => ({ key: `${id}:a`, company_id: id, company_name: name, doc_type: "10-K", filename: `${id}.pdf`, year: 2025,
  source: "upload", check: "✓ ok", passes: true, state: "kept", raw_url: "/raw", page_url: null, duplicate_of: null, pages: 120, scanned_pages: 34, ...over });
const base = { flow_id: "f1", step: 1, created_at: "2026-11-30", updated_at: "2026-11-30", started_by: "u1", started_by_name: "A", identity_run_id: null, source: "filings",
  companies: [company("eon", "E.ON SE"), company("nuc", "Nucor Corp")], rows: [row("eon", "E.ON SE", "Two issuers match"), row("nuc", "Nucor Corp", null)], files: [] };

const calls: { path: string; body: string | null }[] = [];
function stub(flow: Record<string, unknown>, assist: Record<string, unknown> | ((step: number) => Record<string, unknown>)) {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(url, "http://x").pathname;
    calls.push({ path, body: (init?.body as string | undefined) ?? null });
    if (path === "/api/argus/flows/f1") return json(flow);
    if (path === "/api/argus/flows/f1/assist") return json(typeof assist === "function" ? assist(JSON.parse(String(init?.body)).step) : assist);
    if (path === "/api/argus/flows/f1/documents/find") return json(flow);
    if (path.startsWith("/api/")) return json({});
    return json({ detail: "unrouted" }, 500);
  }));
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Argus step 1", () => {
  it("has a Matched column and an Ask ARP card whose buttons open the edit forms", async () => {
    stub(base, { message: "Check E.ON.", template: "t", issues: 2, actions: [{ kind: "edit_company", label: "Edit E.ON SE", company_id: "eon" }] });
    render(<ArgusFlow flowId="f1" param="1" />);
    const table = await screen.findByRole("table", { name: "Companies" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toContain("Matched");
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("● Two issuers match")).toBeTruthy();
    expect(rows[1].className).toContain("argus-row-issue");
    expect(within(rows[2]).getByText("✓ one issuer")).toBeTruthy();
    const card = await screen.findByRole("region", { name: "Ask ARP" });
    expect(card.textContent).toContain("2 issues");
    expect(card.textContent).toContain("Check E.ON.");
    fireEvent.click(within(card).getByRole("button", { name: "Edit E.ON SE" }));
    expect(await screen.findByRole("form", { name: "Edit E.ON SE" })).toBeTruthy();
  });

  it("shows no card when the server finds no issue, or cannot answer", async () => {
    stub(base, { message: "", template: "", issues: 0, actions: [] });
    render(<ArgusFlow flowId="f1" param="1" />);
    await screen.findByRole("table", { name: "Companies" });
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/assist"))).toBe(true));
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
  });
});

describe("Argus step 2", () => {
  const two = { ...base, step: 2, rows: [row("eon", "E.ON SE", null), row("nuc", "Nucor Corp", null)],
    files: [file("eon", "E.ON SE"), file("eon", "E.ON SE", { key: "eon:b", filename: "b.pdf", pages: 10, scanned_pages: 0 }), file("x", "X", { key: "x", filename: "x.xlsx", pages: null, scanned_pages: null })] };

  it("reads each file's pages, offers the Research Desk and finds documents for one company", async () => {
    stub(two, { message: "Nucor Corp has no document yet.", template: "t", issues: 1, actions: [{ kind: "find_documents", label: "Find documents for Nucor Corp", company_id: "nuc" }] });
    render(<ArgusFlow flowId="f1" param="2" />);
    const table = await screen.findByRole("table", { name: "Files" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toContain("How it will be read");
    expect(within(table).getByText("scanned, 34 pages need OCR")).toBeTruthy();
    expect(within(table).getByText("born-digital")).toBeTruthy();
    expect(within(table).getByText("—")).toBeTruthy();
    const box = screen.getByRole("region", { name: "Ask these documents first" });
    expect(box.textContent).toContain("3 documents · 2 companies");
    expect(within(box).getByRole("link", { name: "Open in Research Desk →" }).getAttribute("href")).toBe("#/argus/desk?flow=f1");
    fireEvent.click(await screen.findByRole("button", { name: "Find documents for Nucor Corp" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/documents/find"))?.body).toBe(JSON.stringify({ company_id: "nuc" })));
  });

  it("says 1 page needs OCR for a single scanned page, and has no box without files", async () => {
    stub({ ...two, files: [file("eon", "E.ON SE", { scanned_pages: 1 })] }, { message: "", template: "", issues: 0, actions: [] });
    const { unmount } = render(<ArgusFlow flowId="f1" param="2" />);
    expect(await screen.findByText("scanned, 1 page needs OCR")).toBeTruthy();
    unmount();
    stub({ ...two, files: [] }, { message: "", template: "", issues: 0, actions: [] });
    render(<ArgusFlow flowId="f1" param="2" />);
    await screen.findByText(/No documents yet/);
    expect(screen.queryByRole("region", { name: "Ask these documents first" })).toBeNull();
  });
});
