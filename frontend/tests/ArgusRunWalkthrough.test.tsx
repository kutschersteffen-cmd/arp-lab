// Argus target state, slice 6 (spec argus-target-state): the walkthrough of a whole run.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { durationText, tokenText } from "../src/lib/argusFlow";
import { ArgusWalkthrough } from "../src/pages/ArgusWalkthrough";
import type { RunWalkthrough } from "../src/types";

const cell = (field: string, company: string, seconds: number, steps = { find: 5, extract: 20, check: 10, combine: 3 }) =>
  ({ field, field_id: field.toLowerCase(), company_id: company, company: company.toUpperCase(), period_end: "2025-12-31", seconds, steps });
const walk: RunWalkthrough = { run_id: "r1", values: 60, seconds: 462, tokens: 1_180_000, cost_usd: 6.12, disagreed: 7,
  cells: [cell("Capex", "c1", 48), cell("Capex", "c2", 72), cell("Revenue", "c1", 12, { find: 1, extract: 6, check: 3, combine: 2 })], reads: { c1: 14, c2: null } };

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("run-wide walkthrough", () => {
  it("writes time and tokens the way the tiles do", () => {
    expect([48, 72, 462, 3900].map(durationText)).toEqual(["48 s", "1 m 12 s", "7 m 42 s", "1 h 5 m"]);
    expect([1_180_000, 640_000].map(tokenText)).toEqual(["1.18 M", "640 k"]);
  });

  it("shows five tiles and a table of seconds, field by company", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(walk);
    render(<ArgusWalkthrough params={["run", "r1"]} />);
    const tiles = await screen.findAllByText(/^(VALUES|TIME|TOKENS|COST|SECOND MODEL DISAGREED)$/);
    expect(tiles.map((t) => t.parentElement?.textContent)).toEqual(["VALUES 60", "TIME 7 m 42 s", "TOKENS 1.18 M", "COST $6.12", "SECOND MODEL DISAGREED 7"]);
    const table = screen.getByRole("table", { name: "Seconds per value" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Field", "C1", "C2"]);
    expect(within(table).getByRole("button", { name: "48 s" })).toBeTruthy();
    expect(within(table).getByRole("button", { name: "1 m 12 s" })).toBeTruthy();
  });

  it("opens the steps of a value under the table, Read from the step tally", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(walk);
    render(<ArgusWalkthrough params={["run", "r1"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "48 s" }));
    const steps = screen.getByRole("region", { name: "Steps of this value" });
    expect([...steps.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Read 14 s", "Find passages 5 s", "Extract 20 s", "Check 10 s", "Combine 3 s"]);
    expect(within(steps).getByRole("link", { name: "Open the value" })).toBeTruthy();
    expect(within(steps).getByRole("link", { name: "Show the passage" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "1 m 12 s" }));
    expect(steps.querySelector("li")?.textContent).toBe("Read —");
  });

  it("has a switch with One value selected on the page without a run", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [], total: 0 } as never);
    render(<ArgusWalkthrough params={[]} />);
    const group = screen.getByRole("group", { name: "Walkthrough of" });
    expect(within(group).getByRole("link", { name: "One value" }).getAttribute("aria-current")).toBe("true");
    expect(within(group).getByRole("link", { name: "Whole run" }).getAttribute("aria-current")).toBeNull();
  });
});
