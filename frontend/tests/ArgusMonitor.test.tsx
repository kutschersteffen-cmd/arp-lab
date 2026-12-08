// The Monitor (spec app-layout-linear, slice 6): AC-62 to AC-66.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ArgusMonitor } from "../src/pages/ArgusMonitor";
import { createQueryClient } from "../src/lib/queryClient";
import { clock, companyStatus, pickRun, stageLine, tokenText, type CompanyProgress, type StageProgress } from "../src/lib/runTrace";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = (o: Record<string, unknown> = {}) => ({ run_id: "R", run_type: "extraction", status: "running", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "S" },
  company_count: 2, completed_count: 1, failed_count: 0, review_count: 2, input_tokens: 1000, output_tokens: 200, cache_read_tokens: 410, estimated_cost_usd: 4.256, ...o });
const stage = (status: string, extra: Partial<StageProgress> = {}): StageProgress => ({ status: status as StageProgress["status"], done_fields: 0, total_fields: 8, started_at: null, ended_at: null, error: null, ...extra });
const done = () => stage("done", { done_fields: 8, started_at: "2026-12-06T10:00:00Z", ended_at: "2026-12-06T10:00:41Z" });
const progress = {
  companies: [
    { company_id: "C1", name: "Aven Grid", percent: 100, stages: { read: done(), find: done(), extract: done(), check: done(), combine: done() } },
    { company_id: "C2", name: "Nordwerk Energy", percent: 40, stages: { read: done(), find: done(), extract: stage("failed", { error: "Attempt 1 timed out", started_at: "2026-12-06T10:00:00Z", ended_at: "2026-12-06T10:00:30Z" }), check: stage("not_reached"), combine: stage("not_reached") } },
  ],
};
const item = (company_id: string) => ({ run_id: "R", run_type: "extraction", kind: "value", item_key: `k-${company_id}`, state: "pending", escalated: false, high_risk: false, decision: null, payload: { company_id } });

function stub(runs: unknown[], posts: string[] = [], gets: string[] = []) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const method = init?.method ?? (input instanceof Request ? input.method : "GET");
    if (method === "POST") { posts.push(url.pathname); return json({}); }
    gets.push(url.pathname);
    if (url.pathname === "/api/runs") return json({ runs });
    if (url.pathname === "/api/runs/R/progress") return json(progress);
    if (url.pathname === "/api/runs/R/attempts") return json([{ attempt_no: 1, status: "failed", started_at: "2026-12-06T10:00:00Z", ended_at: null, resumed_from: null, principal: null }]);
    if (url.pathname === "/api/review/items") return json({ items: [item("C1"), item("C1")] });
    return json({});
  }));
}
function Hash() { return <p data-testid="hash">{useLocation().pathname}</p>; }
function mount(runId: string | null) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[runId ? `/argus/monitor/${runId}` : "/argus/monitor"]}>
        <Hash />
        <Routes>
          <Route path="/argus/monitor/:id?" element={<ArgusMonitor runId={runId} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Monitor page", () => {
  it("AC-62: no id opens the running run; one table row per company", async () => {
    stub([run()]);
    mount(null);
    await waitFor(() => expect(screen.getByTestId("hash").textContent).toBe("/argus/monitor/R"));
    cleanup();
    mount("R");
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3)); // header + 2
  });

  it("AC-63: five stage cells per row carry the status of /progress", async () => {
    stub([run()]);
    mount("R");
    const row = (await screen.findByText("Nordwerk Energy")).closest("tr")!;
    const cells = within(row).getAllByRole("img").map((e) => e.getAttribute("aria-label"));
    expect(cells).toEqual(["Read: done", "Find: done", "Extract: failed", "Check: not_reached", "Combine: not_reached"]);
  });

  it("AC-64: choosing the failed company shows its name and Resume from checkpoint posts one resume", async () => {
    const posts: string[] = [];
    stub([run()], posts);
    mount("R");
    fireEvent.click(await screen.findByText("Nordwerk Energy"));
    expect(screen.getByText(/stages/).closest("p")!.textContent).toContain("Nordwerk Energy");
    fireEvent.click(screen.getByRole("button", { name: "Resume from checkpoint" }));
    await waitFor(() => expect(posts).toEqual(["/api/runs/R/resume"]));
  });

  it("resuming a failed run reloads the run, so its polling can start again", async () => {
    const gets: string[] = [];
    stub([run({ status: "failed" })], [], gets);
    mount("R");
    fireEvent.click(await screen.findByText("Nordwerk Energy"));
    const before = gets.filter((p) => p === "/api/runs").length;
    fireEvent.click(screen.getByRole("button", { name: "Resume from checkpoint" }));
    await waitFor(() => expect(gets.filter((p) => p === "/api/runs").length).toBe(before + 1));
  });

  it("AC-66: Stop run posts one cancel and shows only while running", async () => {
    const posts: string[] = [];
    stub([run()], posts);
    mount("R");
    fireEvent.click(await screen.findByRole("button", { name: "Stop run" }));
    await waitFor(() => expect(posts).toEqual(["/api/runs/R/cancel"]));
  });

  it("no Stop run for a finished run; KPIs and review counts read from the run and its items", async () => {
    stub([run({ status: "completed" })]);
    mount("R");
    await screen.findByText("Nordwerk Energy");
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull();
    expect(screen.getByText("1200")).toBeTruthy();
    expect(screen.getByText(/\$4\.26 · 41 % cached/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "2 to review" }).getAttribute("href")).toBe("#/argus/review/R");
  });

  it("AC-65: only a theme run -> no extraction runs yet", async () => {
    stub([run({ run_type: "theme" })]);
    mount(null);
    expect(await screen.findByText(/No extraction runs yet/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "New extraction" }).getAttribute("href")).toBe("#/argus/new");
  });
});

describe("run trace helpers", () => {
  it("pickRun prefers the newest active extraction run, else the newest one", () => {
    const a = run({ run_id: "A", status: "completed", created_at: "2026-12-06T12:00:00Z" });
    const b = run({ run_id: "B", status: "running", created_at: "2026-12-06T09:00:00Z" });
    expect(pickRun([a, b] as never)?.run_id).toBe("B");
    expect(pickRun([a] as never)?.run_id).toBe("A");
    expect(pickRun([run({ run_type: "theme" })] as never)).toBeNull();
  });
  it("tokens, clock, company status and stage lines", () => {
    expect(tokenText(31200)).toBe("31200");
    expect(tokenText(1_180_000)).toBe("1.18M");
    expect(clock("2026-12-06T10:00:00Z", "2026-12-06T10:00:41Z", 0)).toBe("0:41");
    expect(companyStatus(progress.companies[1] as unknown as CompanyProgress)).toBe("failed");
    expect(companyStatus(progress.companies[0] as unknown as CompanyProgress)).toBe("completed");
    expect(stageLine("check", stage("not_reached"))).toBe("Waits for Extract");
    expect(stageLine("find", done())).toBe("8 of 8 fields");
  });
});
