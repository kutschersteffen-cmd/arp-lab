// Argus target state, slice 3 (spec argus-target-state): step 4 stage columns, run tiles and the live log.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { ArgusExtract } from "../src/pages/ArgusExtract";
import { logLine, tokensCost } from "../src/lib/argusFlow";
import type { ArgusFlow } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const stages = (s: string[]) => Object.fromEntries(["read", "find", "extract", "check", "combine"].map((k, i) => [k, s[i]]));
const progress = (status: string) => ({
  run_id: "r1", started_at: "2026-11-30T10:00:00Z", done: 1, finished: 1, total: 2, minutes_left: 3, cost_usd: 3.9, status, stopping: false, tokens: 740000, stop_reason: null,
  companies: [
    { company_id: "a", name: "Alpha AG", status: "Done", percent: 100, needs_you: 3, retryable: false, document_problem: false, reason: null, stages: stages(["done", "done", "done", "done", "done"]) },
    { company_id: "b", name: "Beta plc", status: "Extracting", percent: 50, needs_you: 1, retryable: false, document_problem: false, reason: null, stages: stages(["done", "done", "running", "waiting", "waiting"]) },
  ],
});
const flow = { flow_id: "f1", run_id: "r1" } as unknown as ArgusFlow;

function stub(status: string, logs: { events: unknown[]; next: number }[]) {
  let n = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const u = new URL(url, "http://x");
    if (u.pathname.endsWith("/progress")) return json({ ...progress(status), stop_reason: status === "cancelled" ? "Cost limit reached" : null });
    if (u.pathname.endsWith("/log")) return json(logs[Math.min(n++, logs.length - 1)]);
    return json({}, 500);
  }));
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Argus step 4", () => {
  it("shows the five stage columns with their marks, and the NEED YOU and TOKENS · COST tiles", async () => {
    stub("running", [{ events: [], next: 0 }]);
    render(<ArgusExtract flow={flow} onEnded={() => {}} />);
    const table = await screen.findByRole("table", { name: "Companies in this run" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(
      ["Company", "Status", "READ", "FIND", "EXTRACT", "CHECK", "COMBINE", "Progress", "Needs you"]);
    const beta = within(table).getByText("Beta plc").closest("tr") as HTMLElement;
    expect(Array.from(beta.querySelectorAll("td.argus-stage")).map((c) => c.textContent?.slice(0, 1))).toEqual(["●", "●", "◐", "○", "○"]);
    const alpha = within(table).getByText("Alpha AG").closest("tr") as HTMLElement;
    expect(Array.from(alpha.querySelectorAll("td.argus-stage")).map((c) => c.textContent?.slice(0, 1))).toEqual(["●", "●", "●", "●", "●"]);
    const tiles = screen.getByRole("group", { name: "Run totals" });
    expect(tiles.textContent).toContain("NEED YOU4");
    expect(tiles.textContent).toContain("TOKENS · COST0.74 M · $3.90");
    expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
  });

  it("lists the log newest first and shows a new event within the next poll", async () => {
    const e = (text: string, at: string) => ({ at, company: "Alpha AG", text });
    stub("running", [
      { events: [e("reading documents", "2026-11-30T10:00:01"), e("done · 2 of 3 values", "2026-11-30T10:00:05")], next: 2 },
      { events: [e("extracting", "2026-11-30T10:00:07")], next: 3 },
    ]);
    render(<ArgusExtract flow={flow} onEnded={() => {}} />);
    const log = await screen.findByRole("region", { name: "Live log" });
    await waitFor(() => expect(within(log).getAllByRole("listitem")).toHaveLength(2));
    expect(within(log).getAllByRole("listitem").map((l) => l.textContent)).toEqual([
      "10:00:05 Alpha AG · done · 2 of 3 values", "10:00:01 Alpha AG · reading documents"]);
    await waitFor(() => expect(within(log).getAllByRole("listitem")).toHaveLength(3), { timeout: 3500 });
    expect(within(log).getAllByRole("listitem")[0].textContent).toBe("10:00:07 Alpha AG · extracting");
  });

  it("says why a run stopped by itself", async () => {
    stub("cancelled", [{ events: [], next: 0 }]);
    render(<ArgusExtract flow={flow} onEnded={() => {}} />);
    expect(await screen.findByText("Cost limit reached")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  });
});

describe("step 4 text helpers", () => {
  it("formats the tokens and cost tile and a log line", () => {
    expect(tokensCost(740000, 3.9)).toBe("0.74 M · $3.90");
    expect(tokensCost(0, 0)).toBe("0.00 M · $0.00");
    expect(logLine({ at: "2026-11-30T09:05:03", company: "RWE AG", text: "failed · boom" })).toBe("09:05:03 RWE AG · failed · boom");
  });
});
