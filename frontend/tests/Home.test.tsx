// Home (spec app-layout-linear, slice 2): AC-28 to AC-37.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HomePage } from "../src/pages/Home";
import { createQueryClient } from "../src/lib/queryClient";
import { homeRows, itemChip, itemValue, pillWorkspaces, shortDate } from "../src/lib/home";
import type { ReviewItem, RunManifest } from "../src/types";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = (run_id: string, created_at: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "completed", created_at, updated_at: created_at, params: {}, company_count: 1, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o }) as unknown as RunManifest;
const item = (run_id: string, n: number, o: Partial<ReviewItem> = {}): ReviewItem => ({ run_id, run_type: "extraction", kind: "value", item_key: `k${String(n).padStart(2, "0")}`, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: "RWE", field_id: `f${n}`, field: { value: `${n}.0` }, reason_codes: ["verifier_disagrees"] }, ...o });

const RUNS = [run("R2", "2026-11-30T08:00:00Z"), run("R1", "2026-11-29T08:00:00Z")];
const TEN = Array.from({ length: 10 }, (_, i) => item(i < 5 ? "R1" : "R2", i + 1));

let posted: { url: string; body: Record<string, unknown> }[] = [];
function stub(data: { items?: ReviewItem[]; runs?: RunManifest[]; afterDecision?: ReviewItem[] } = {}) {
  posted = [];
  let items = data.items ?? TEN;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (url.pathname === "/api/runs") return json({ runs: data.runs ?? RUNS });
    if (url.pathname === "/api/waiting") return json({ total: 267 });
    if (url.pathname === "/api/review/items") return json({ items });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname.endsWith("/context")) {
      const key = url.pathname.split("/").at(-2)!;
      return json({ item: {}, field_definition: null, value: { value: `6${Number(key.slice(1))}.0`, citations: [] }, evidence: [{ doc_id: "d", doc_type: "annual", title: "AR", source_filename: null, page: 3, quote: "q" }], route_reasons: [], etag: `E${Number(key.slice(1))}` });
    }
    if (url.pathname.endsWith("/decision")) {
      posted.push({ url: url.pathname, body: JSON.parse(String(init?.body)) });
      items = data.afterDecision ?? items.slice(1);
      return json({ state: "final", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
}
const mount = () => render(<QueryClientProvider client={createQueryClient()}><HomePage /></QueryClientProvider>);

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("Home head and cards", () => {
  it("greets by name with the two head links (AC-28, AC-29)", async () => {
    stub();
    mount();
    const h1 = await screen.findByRole("heading", { level: 1, name: /^Good (morning|afternoon|evening), Alice\.$/ });
    expect(h1).toBeTruthy();
    expect(screen.getByRole("link", { name: "Reports" }).getAttribute("href")).toBe("#/reporting");
    expect(screen.getByRole("link", { name: "Open Needs you" }).getAttribute("href")).toBe("#/review");
  });

  it("shows the five workspace cards in order with name and purpose (AC-30)", async () => {
    stub();
    mount();
    const cards = within(await screen.findByRole("region", { name: /Workspaces/ })).getAllByRole("link");
    expect(cards.map((a) => a.getAttribute("href"))).toEqual(["#/argus", "#/rdLab", "#/stewardiq", "#/transitionIntel", "#/dataHub"]);
    expect(cards[0].textContent).toContain("Argus");
    expect(cards[0].textContent).toMatch(/process/);
  });
});

describe("Needs you first", () => {
  it("lists 8 of 10 oldest first with All 10 pressed (AC-31)", async () => {
    stub();
    mount();
    expect(await screen.findByText("Showing 8 of 10")).toBeTruthy();
    expect(screen.getAllByRole("button").filter((b) => b.classList.contains("home-row"))).toHaveLength(8);
    expect(screen.getByRole("button", { name: "All 10" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("filters by workspace pill (AC-32)", async () => {
    stub({ items: [item("R1", 1), item("R1", 2), item("R2", 3, { run_type: "theme" })] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "R&D Lab 1" }));
    expect(screen.getByRole("button", { name: "R&D Lab 1" }).getAttribute("aria-pressed")).toBe("true");
    expect(document.querySelectorAll(".home-row")).toHaveLength(1);
  });

  it("opens the Decision panel on Enter and approves with the item's etag (AC-33, AC-34)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    const first = document.querySelector<HTMLElement>(".home-row")!;
    fireEvent.keyDown(first, { key: "Enter" });
    const panel = await screen.findByRole("region", { name: "Decision" });
    await waitFor(() => expect(within(panel).getByText("61.0")).toBeTruthy());
    expect(panel.parentElement?.className).toContain("home-panel");
    fireEvent.click(within(panel).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe("/api/review/runs/R1/items/k01/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "E1" });
  });

  it("drops the decided row, lowers the counts and announces it (AC-35, AC-35b)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelector<HTMLElement>(".home-row")!);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("button", { name: "All 9" })).toBeTruthy();
    expect(document.querySelector('[aria-live="polite"]')?.textContent).toContain("Approved: ");
  });

  it("sends back with reason other (AC-36)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelectorAll<HTMLElement>(".home-row")[1]);
    fireEvent.click(await screen.findByRole("button", { name: "Send back" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body).toMatchObject({ decision: "reject", reason_code: "other" });
  });

  it("opens a bottom sheet on a phone (AC-37)", async () => {
    stub();
    mount();
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("640px"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
    cleanup();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelector<HTMLElement>(".home-row")!);
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("home helpers", () => {
  it("sorts oldest run first, then item key, and cuts at 8", () => {
    const { rows, total } = homeRows([...TEN].reverse(), RUNS, null);
    expect(total).toBe(10);
    expect(rows.map((i) => i.item_key)).toEqual(["k01", "k02", "k03", "k04", "k05", "k06", "k07", "k08"]);
  });

  it("puts an item whose run is unknown last", () => {
    expect(homeRows([item("X", 1), item("R2", 2)], RUNS, null).rows.map((i) => i.item_key)).toEqual(["k02", "k01"]);
  });

  it("orders pills by count, ties in workspace order", () => {
    const items = [item("R1", 1), item("R1", 2), item("R1", 3, { run_type: "theme" }), item("R1", 4, { run_type: "theme" }), item("R1", 5, { run_type: "xbrl_fetch" })];
    expect(pillWorkspaces(items).map((w) => w.id)).toEqual(["argus", "rdLab"]);
  });

  it("reads chip, value and date", () => {
    expect(itemChip(item("R1", 1))).toBe("Verifier disagrees");
    expect(itemChip(item("R1", 1, { payload: {} }))).toBe("Value");
    expect(itemValue(item("R1", 7))).toBe("7.0");
    expect(itemValue(item("R1", 1, { payload: {} }))).toBe("—");
    expect(shortDate("2026-11-29T23:00:00Z")).toBe("29 Nov");
    expect(shortDate(undefined)).toBe("—");
  });
});
