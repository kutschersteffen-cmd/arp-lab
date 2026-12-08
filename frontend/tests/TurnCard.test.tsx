// How an agent turn shows in the pinned Ask ARP panel (spec agent-panel D3, D4).
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { TurnCard } from "../src/components/TurnCard";
import { turn } from "./agentTurn";

afterEach(cleanup);

const obj = (i: number) => Object.fromEntries(Array.from({ length: 8 }, (_, k) => [`k${k}`, `v${i}.${k}`]));
const show = (over: Parameters<typeof turn>[0]) => render(<TurnCard turn={turn(over)} />);

describe("read answers", () => {
  it("shows answer_text as text, without a table", () => {
    const { container } = show({ result: { answer_text: "Acme is on track.", rows: [{ a: 1 }] } });
    expect(screen.getByText("Acme is on track.")).toBeTruthy();
    expect(container.querySelector("table")).toBeNull();
  });

  it("shows the first list as a table of 10 rows and 6 columns with a +N more line", () => {
    const { container } = show({ result: { rows: Array.from({ length: 12 }, (_, i) => obj(i)) } });
    expect([...container.querySelectorAll("th")].map((h) => h.textContent)).toEqual(["k0", "k1", "k2", "k3", "k4", "k5"]);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(10);
    expect(screen.getByText("+2 more")).toBeTruthy();
  });

  it("shows no more-line for exactly 10 rows, and takes the first list key in order", () => {
    const { container } = show({ result: { total: 2, first: [{ a: 1 }], second: [{ b: 2 }] } });
    expect([...container.querySelectorAll("th")].map((h) => h.textContent)).toEqual(["a"]);
    expect(screen.queryByText(/more$/)).toBeNull();
    cleanup();
    const ten = show({ result: { rows: Array.from({ length: 10 }, (_, i) => obj(i)) } });
    expect(ten.container.querySelectorAll("tbody tr")).toHaveLength(10);
    expect(screen.queryByText(/more$/)).toBeNull();
  });

  it("shows No rows. for an empty list", () => {
    show({ result: { rows: [] } });
    expect(screen.getByText("No rows.")).toBeTruthy();
  });

  it("shows anything but a scalar as … in a cell and a missing key as —", () => {
    const { container } = show({ result: { rows: [{ a: 1, b: { x: 1 }, c: [1], d: null }, { a: 2 }] } });
    expect([...container.querySelectorAll("tbody tr")].map((r) => [...r.children].map((c) => c.textContent))).toEqual([["1", "…", "…", "—"], ["2", "…", "…", "…"]]);
  });

  it("shows the scalar keys as a list when there is no list of rows", () => {
    const { container } = show({ result: { count: 3, as_of: "2026-12-01", ok: true, nothing: null, nested: { a: 1 }, mixed: [1, 2] } });
    expect([...container.querySelectorAll("dl > div")].map((d) => [d.querySelector("dt")!.textContent, d.querySelector("dd")!.textContent])).toEqual([
      ["count", "3"], ["as_of", "2026-12-01"], ["ok", "true"], ["nothing", "—"],
    ]);
  });

  it("shows an empty list for a result that is not an object", () => {
    const { container } = show({ result: null });
    expect(container.querySelectorAll("dl > div")).toHaveLength(0);
  });
});

describe("other routes", () => {
  it("links a drafted plan", () => {
    show({ route: "plan", status: "draft", plan_id: "p1", capability: null });
    expect(screen.getByText("A plan was drafted for your approval.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Review plan" }).getAttribute("href")).toBe("#/agent/p1");
  });

  it("links the Research Desk chat of a running documents turn", () => {
    show({ route: "documents", status: "running", desk_chat_id: 7, capability: null });
    expect(screen.getByText("Reading the documents in the Research Desk.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open in Research Desk" }).getAttribute("href")).toBe("#/argus/desk/7");
  });

  it("links the exploration of a code turn", () => {
    show({ route: "code", exploration_id: "x1", capability: null });
    expect(screen.getByText("Explored with code.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open exploration" }).getAttribute("href")).toBe("#/agent/exploration/x1");
  });

  it("shows no card text for a route the panel does not use", () => {
    const { container } = show({ route: "edit", status: "running", capability: null });
    expect(container.querySelector(".ask-card > :not(details)")).toBeNull();
  });

  it("says the error of a failed turn in an alert, with the exploration link when there is one", () => {
    show({ route: "code", status: "failed", error: "E1", exploration_id: "x1", capability: null });
    expect(screen.getByRole("alert").textContent).toBe("E1");
    expect(screen.getByRole("link", { name: "Open exploration" }).getAttribute("href")).toBe("#/agent/exploration/x1");
    cleanup();
    show({ route: "documents", status: "failed", error: "documents needs context.company_id", capability: null });
    expect(screen.getByRole("alert").textContent).toBe("documents needs context.company_id");
    expect(screen.queryByRole("link")).toBeNull();
  });
});

describe("Why this answer", () => {
  it("names the route, capability and reason, and no Read as line when the question stands alone", () => {
    show({ reason: "R1" });
    fireEvent.click(screen.getByText("Why this answer"));
    const why = screen.getByText("Why this answer").closest("details")!;
    expect(within(why).getByText("Route: read")).toBeTruthy();
    expect(within(why).getByText("Capability: query_transition_plan")).toBeTruthy();
    expect(within(why).getByText("Reason: R1")).toBeTruthy();
    expect(within(why).queryByText(/^Read as:/)).toBeNull();
  });

  it("shows the standalone question when it differs, and no Capability line without one", () => {
    show({ question: "And theirs?", standalone_question: "Acme plan?", route: "plan", status: "draft", capability: null });
    const why = screen.getByText("Why this answer").closest("details")!;
    expect(within(why).getByText("Read as: Acme plan?")).toBeTruthy();
    expect(within(why).queryByText(/^Capability:/)).toBeNull();
  });
});

describe("analyst answers", () => {
  it("links to the brief to confirm (analyst-agent-lab AC-23)", () => {
    show({ route: "analyst", brief_id: "brief 1" } as Parameters<typeof turn>[0]);
    expect(screen.getByRole("link", { name: "Brief prüfen" }).getAttribute("href")).toBe("#/agent/analyst/brief%201");
  });
  it("shows no link without a brief id", () => {
    show({ route: "analyst" } as Parameters<typeof turn>[0]);
    expect(screen.queryByRole("link", { name: "Brief prüfen" })).toBeNull();
  });
});
