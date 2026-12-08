// The Argus Overview (spec app-layout-linear, slice 3): AC-39 to AC-43 and the pure parts of the run list.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { turn } from "./agentTurn";
import { ArgusOverview } from "../src/pages/ArgusOverview";
import { createQueryClient } from "../src/lib/queryClient";
import { headPill, listStatus, oldestItem, overviewRows, percentOf, shortDate, visibleRows, type ListedRun } from "../src/lib/argusOverview";
import type { ArgusDraft } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const listed = (o: Partial<ListedRun> = {}): ListedRun => ({ run_id: "r1", batch_id: null, status: "running", created_at: "2026-12-06T10:00:00Z", schema_name: "Capex facts",
  company_count: 10, completed_count: 4, failed_count: 1, review_count: 0, ...o });
const manifest = (run_id: string, status: string, created_at = "2026-12-06T10:00:00Z") => ({ run_id, run_type: "extraction", status, created_at, updated_at: created_at, params: {}, company_count: 1, completed_count: 0, failed_count: 0, review_count: 0 });
const flow = (o: Record<string, unknown> = {}) => ({ flow_id: "F1", run_id: null, step: 2, companies: [{ name: "Aven Grid" }, { name: "Nordwerk" }, { name: "Third" }], started_from: "Typed", started_by: "u1", started_by_name: "Alice", created_at: "2026-12-05T09:00:00Z", ...o }) as unknown as ArgusDraft;
const item = (run_id: string, key: string) => ({ run_id, run_type: "extraction", kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null, payload: { name: "RWE AG", field_id: "capex" } });

interface Stub { runs?: ListedRun[][]; flows?: unknown[]; schedules?: unknown[] | "fail"; manifests?: unknown[]; items?: unknown[]; posts?: string[]; gets?: string[] }
function stub(o: Stub = {}) {
  const pages = o.runs ?? [[listed(), listed({ run_id: "r2", status: "review", review_count: 3 }), listed({ run_id: "r3", status: "completed" })]];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const method = init?.method ?? (input instanceof Request ? input.method : "GET");
    if (method === "POST") {
      o.posts?.push(url.pathname);
      return json({});
    }
    if (url.pathname.endsWith("/context")) {
      o.gets?.push(url.pathname);
      return json({ etag: "E", value: { value: "6.5", citations: [] }, evidence: [], route_reasons: [] });
    }
    switch (url.pathname) {
      case "/api/argus/runs": {
        const at = Number(url.searchParams.get("cursor") ?? 0);
        return json({ runs: pages[at] ?? [], next_cursor: at + 1 < pages.length ? at + 1 : null });
      }
      case "/api/argus/flows": return json({ flows: o.flows ?? [flow(), flow({ flow_id: "F2", run_id: "r1" })] });
      case "/api/argus/schedules": return o.schedules === "fail" ? json({ detail: "x" }, 404) : json(o.schedules ?? [{ schedule_id: "S1", name: "Weekly capex", schedule: "weekly Mon 07:00", enabled: true, next_run_at: "2026-12-14T06:00:00Z", last_run_id: null }]);
      case "/api/runs": return json({ runs: o.manifests ?? [manifest("r1", "running"), manifest("r2", "completed"), manifest("r4", "failed")] });
      case "/api/review/items": return json({ items: o.items ?? [item("r2", "b"), item("r2", "a")] });
      case "/api/me": return json({ user_id: "u1", role: "analyst", name: "Alice" });
      default: return json([]);
    }
  }));
}
const mount = () => render(<QueryClientProvider client={createQueryClient()}><ArgusOverview /></QueryClientProvider>);

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); window.location.hash = ""; });

describe("Argus Overview page", () => {
  it("AC-39: the head and its two links", async () => {
    stub();
    mount();
    expect((await screen.findByRole("heading", { level: 1, name: "Argus" })).textContent).toBe("Argus");
    expect(screen.getByRole("link", { name: "New extraction run →" }).getAttribute("href")).toBe("#/argus/new");
    expect(screen.getByRole("link", { name: "Open Research Desk" }).getAttribute("href")).toBe("#/argus/desk");
    await waitFor(() => expect(screen.getByText("1 runs active · 2 values need you · 1 stopped")).toBeTruthy());
  });

  it("AC-40: pills with counts over all pages, drafts with a company and schedules", async () => {
    stub({ runs: [[listed()], [listed({ run_id: "r2", status: "review", review_count: 3 })], [listed({ run_id: "r3", status: "completed" })]] });
    mount();
    const all = await screen.findByRole("button", { name: /All runs/ });
    await waitFor(() => expect(all.textContent).toBe("All runs 5")); // 3 runs + 1 draft (the other flow has a run) + 1 schedule
    expect(all.getAttribute("aria-pressed")).toBe("true");
    for (const [name, n] of [["Running", 1], ["Needs you", 1], ["Drafts", 1], ["Planned", 1], ["Completed", 1]] as const) {
      expect(screen.getByRole("button", { name: new RegExp(`^${name} `) }).textContent).toBe(`${name} ${n}`);
    }
    fireEvent.click(screen.getByRole("button", { name: /^Drafts/ }));
    expect(screen.getByRole("button", { name: /^Drafts/ }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("F1")).toBeTruthy();
    expect(screen.queryByText("r1")).toBeNull();
  });

  it("AC-41: Resume on an interrupted run posts one resume", async () => {
    const posts: string[] = [];
    stub({ runs: [[listed({ status: "interrupted" })]], posts });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(posts).toEqual(["/api/runs/r1/resume"]));
  });

  it("a batch is one row; Resume goes to each interrupted sub-run", async () => {
    const posts: string[] = [];
    const batch = listed({ run_id: undefined, batch_id: "B1", status: "interrupted", children: [listed({ run_id: "c1", status: "failed" }), listed({ run_id: "c2", status: "completed" }), listed({ run_id: "c3", status: "cancelled" })] });
    stub({ runs: [[batch]], posts });
    mount();
    expect((await screen.findByText("B1")).closest("li")?.textContent).toContain("3 runs");
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(posts).toEqual(["/api/runs/c1/resume", "/api/runs/c3/resume"]));
  });

  it("AC-42: Continue setup opens the settings of that draft; a review row links to Review", async () => {
    stub();
    mount();
    const row = (await screen.findByText("F1")).closest("li") as HTMLElement;
    expect(within(row).getByText("Aven Grid, Nordwerk +1")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "Continue setup" }).getAttribute("href")).toBe("#/argus/F1/settings");
    const review = screen.getByText("r2").closest("li") as HTMLElement;
    expect(within(review).getByRole("link", { name: "3 to review" }).getAttribute("href")).toBe("#/argus/review/r2");
  });

  it("the Filter box narrows the list by id and label", async () => {
    stub();
    mount();
    await screen.findByText("r3");
    fireEvent.change(screen.getByLabelText("Filter runs"), { target: { value: "r3" } });
    expect(screen.queryByText("r1")).toBeNull();
    expect(screen.getByText("r3")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter runs"), { target: { value: "nothing" } });
    expect(screen.getByText("No run matches.")).toBeTruthy();
  });

  it("the decision panel holds the oldest open item and the strip says Plan, Cite, Approve", async () => {
    const hits: string[] = [];
    stub({ manifests: [manifest("r2", "completed", "2026-12-01T10:00:00Z"), manifest("r9", "completed", "2026-12-03T10:00:00Z")], items: [item("r9", "a"), item("r2", "z")], gets: hits });
    mount();
    expect(await screen.findByRole("region", { name: "Decision" })).toBeTruthy();
    await waitFor(() => expect(hits[0]).toBe("/api/review/runs/r2/items/z/context"));
    expect(screen.getAllByRole("listitem").map((l) => l.textContent).filter((t) => /^0\d · /.test(t ?? "")).map((t) => /^0\d · [A-Z][a-z]+/.exec(t ?? "")?.[0])).toEqual(["01 · Plan", "02 · Cite", "03 · Approve"]);
  });

  it("AC-43: a question in the chat card goes to the router with the Argus workspace", async () => {
    stub();
    const post = vi.spyOn(api, "postAgentTurn").mockResolvedValue(turn());
    mount();
    const box = (await screen.findByLabelText("Ask about Argus")) as HTMLInputElement;
    await waitFor(() => expect(box.disabled).toBe(false));
    fireEvent.change(box, { target: { value: "Which feeds are stale?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0]![0]).toMatchObject({ question: "Which feeds are stale?", context: { workspace: "argus" } });
  });

  it("says so when the schedules cannot be loaded, and keeps the runs", async () => {
    stub({ schedules: "fail" });
    mount();
    expect(await screen.findByText("Scheduled runs could not be loaded.")).toBeTruthy();
    expect(screen.getByText("r3")).toBeTruthy();
  });
});

describe("run list rules", () => {
  it("maps a row's status, and passes a mapped one through", () => {
    expect([["pending", 0], ["failed", 0], ["cancelled", 2], ["partially_completed", 0], ["completed", 2], ["completed", 0], ["review", 3], ["running", 0]].map(([s, n]) => listStatus(s as string, n as number)))
      .toEqual(["open", "interrupted", "interrupted", "interrupted", "review", "completed", "review", "running"]);
  });

  it("percent is the floor of done plus failed over companies", () => {
    expect(percentOf(1, 1, 3)).toBe(66);
    expect(percentOf(0, 0, 0)).toBe(0);
  });

  it("groups: open and running run, interrupted and review need you; a batch counts once, from its sums", () => {
    const rows = overviewRows([
      listed({ run_id: "a", status: "open" }), listed({ run_id: "b", status: "interrupted" }), listed({ run_id: "c", status: "review", review_count: 1 }),
      listed({ run_id: undefined, batch_id: "B", status: "running", company_count: 4, completed_count: 2, failed_count: 0, children: [listed({ run_id: "x" }), listed({ run_id: "y" })] }),
    ], [], []);
    expect(rows.map((r) => [r.id, r.group])).toEqual([["a", "running"], ["b", "needs"], ["c", "needs"], ["B", "running"]]);
    expect(rows[3]).toMatchObject({ percent: 50, line: "2 runs" });
    expect(rows[0]!.action).toMatchObject({ kind: "date" });
    const [batchInReview] = overviewRows([listed({ run_id: undefined, batch_id: "B", status: "review", review_count: 2, children: [listed({ run_id: "x", status: "review", review_count: 2 })] })], [], []);
    expect(batchInReview!.action).toEqual({ kind: "review", count: 2, href: "#/argus/review" }); // a batch id is no run of the queue
  });

  it("drafts need a company and no run; planned rows come by next run", () => {
    const rows = overviewRows([], [flow(), flow({ flow_id: "E", companies: [] }), flow({ flow_id: "R", run_id: "x" })], [
      { schedule_id: "late", name: "L", schedule: "daily 08:00", enabled: true, next_run_at: "2026-12-20T08:00:00Z", last_run_id: null },
      { schedule_id: "soon", name: "S", schedule: "daily 08:00", enabled: false, next_run_at: "2026-12-10T08:00:00Z", last_run_id: null },
    ]);
    expect(rows.map((r) => r.id)).toEqual(["F1", "soon", "late"]);
    expect(rows[1]!.line).toBe("S · daily 08:00 · off");
  });

  it("filters by group and text, and writes the head pill without zero parts", () => {
    const rows = overviewRows([listed({ run_id: "abc" }), listed({ run_id: "xyz", status: "completed" })], [], []);
    expect(visibleRows(rows, "completed", "").map((r) => r.id)).toEqual(["xyz"]);
    expect(visibleRows(rows, null, " ABC ").map((r) => r.id)).toEqual(["abc"]);
    expect(headPill(2, 0, 1)).toBe("2 runs active · 1 stopped");
    expect(headPill(0, 0, 0)).toBeNull();
    expect(shortDate("2026-09-05T10:00:00")).toBe("5 Sep");
  });

  it("the oldest item is of the oldest known run; an unknown run comes last", () => {
    const at = new Map([["old", "2026-12-01"], ["new", "2026-12-05"]]);
    const mk = (run_id: string, item_key: string, run_type = "extraction") => ({ ...item(run_id, item_key), run_type }) as never;
    expect(oldestItem([mk("new", "a"), mk("ghost", "a"), mk("old", "b"), mk("old", "a"), mk("old", "0", "theme")], ["extraction"], at)?.item_key).toBe("a");
    expect(oldestItem([mk("ghost", "a"), mk("new", "z")], ["extraction"], at)?.run_id).toBe("new");
    expect(oldestItem([], ["extraction"], at)).toBeNull();
  });
});
