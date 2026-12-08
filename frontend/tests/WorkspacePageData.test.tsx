// What a workspace page counts and lists (spec app-layout-linear, slice 4: AC-48, AC-49).
import { describe, expect, it } from "vitest";
import { WORKSPACES } from "../src/lib/processes";
import { headPill, kindPills, oldestFirst, percentDone, workspaceActivity, workspaceKpis } from "../src/lib/workspacePage";
import type { ReviewItem, RunManifest } from "../src/types";

const rdLab = WORKSPACES.find((w) => w.id === "rdLab")!;
const run = (run_id: string, run_type: string, status: string, created_at: string, extra: Partial<RunManifest> = {}) =>
  ({ run_id, run_type, status, created_at, updated_at: created_at, company_count: 0, completed_count: 0, failed_count: 0, review_count: 0, ...extra }) as unknown as RunManifest;
const item = (run_id: string, item_key: string, kind = "value", run_type = "theme") => ({ run_id, item_key, kind, run_type, payload: {}, state: "pending", escalated: false, high_risk: false, decision: null }) as unknown as ReviewItem;

const runs = [
  run("a", "theme", "running", "2026-11-30T10:00:00Z", { company_count: 8, completed_count: 2, failed_count: 1 }),
  run("b", "theme", "completed", "2026-11-05T10:00:00Z"),
  run("c", "theme", "completed", "2026-10-30T10:00:00Z"),
  run("d", "extraction", "running", "2026-11-30T11:00:00Z"),
];
const now = new Date("2026-11-30T12:00:00Z");

describe("workspaceKpis", () => {
  it("counts the runs and items of the workspace's run types only", () => {
    const k = workspaceKpis(rdLab, runs, [item("a", "k1"), item("d", "k2", "value", "extraction")], now);
    expect(k.map((x) => [x.id, x.label, x.total])).toEqual([["needs", "Needs you", 1], ["running", "Running", 1], ["month", "Runs this month", 2], ["last", "Last run", 3]]);
    expect(k[3].value).toBe("30 Nov");
  });

  it("lists the first three rows and has `—` without runs", () => {
    const k = workspaceKpis(rdLab, [], [], now);
    expect(k.map((x) => x.value)).toEqual(["0", "0", "0", "—"]);
    expect(workspaceKpis(rdLab, runs, [], now)[3].rows.map((r) => r.key)).toEqual(["a", "b", "c"]);
  });
});

describe("items and activity", () => {
  it("orders items by the created date of their run, then by key", () => {
    expect(oldestFirst([item("a", "z"), item("c", "y"), item("a", "b")], runs).map((i) => `${i.run_id}/${i.item_key}`)).toEqual(["c/y", "a/b", "a/z"]);
  });

  it("groups the activity and counts a run's progress in whole percent", () => {
    const act = workspaceActivity(rdLab, [...runs, run("e", "theme", "failed", "2026-11-29T10:00:00Z")]);
    expect([act.running.map((r) => r.run_id), act.failed.map((r) => r.run_id), act.finished?.run_id]).toEqual([["a"], ["e"], "b"]);
    expect(percentDone(runs[0])).toBe(37);
    expect(percentDone(runs[1])).toBeNull();
  });

  it("has pills per kind, most items first, and a head pill that counts what runs", () => {
    expect(kindPills([item("a", "1", "value"), item("a", "2", "conflict"), item("a", "3", "conflict")]).map((p) => [p.label, p.count])).toEqual([["All", 3], ["Conflict", 2], ["Value", 1]]);
    expect(headPill(4, 1)).toBe("4 items need you · 1 step running");
    expect(headPill(1, 2)).toBe("1 item needs you · 2 steps running");
    expect(headPill(0, 0)).toBe("0 items need you");
  });
});
