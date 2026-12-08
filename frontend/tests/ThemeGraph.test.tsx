// Theme graph view (spec theme-graph-view): AC-16 to AC-19, AC-22 to AC-24, AC-26, AC-27, AC-38 to AC-41, AC-42 to AC-46 (review box) against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { columnsOf, countsLine, edgePath, graphUrl, stepsFor } from "../src/lib/themeGraphView";
import { ThemeGraph } from "../src/pages/ThemeGraph";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const provenance = { sources: [{ title: "t", quote: "q" }], proposer: { kind: "user", id: "u" }, proposed_at: "2026-12-06T10:00:00Z", reviewed_by: null, reviewed_at: null, review_reason: null, methodology_version: "m1", effective_from: null, effective_to: null };
const node = (node_id: string, name: string, kind: string, status = "approved", extra = {}) => ({
  node_id, name, kind, status, definition: "", synonyms: [], abbreviations: [], translations: {}, industry_codes: [], external_ids: [], activity_id: null, ...provenance, ...extra,
});
const edge = (a: string, b: string, relation: string, status = "approved") => ({
  edge_id: `${a}-${b}`, relation, from_node_id: a, to_node_id: b, specificity: null, dependency: null, substitutability: null, geography: [], ...provenance, status,
});
const NODES = [
  node("th", "Electrolysers", "Theme"),
  node("h2", "Green hydrogen production", "Application"),
  node("grid", "Grid balancing services", "Application", "proposed"),
  node("stack", "PEM electrolyser stack", "ProductTechnology", "approved", { definition: "D-stack", industry_codes: [{ scheme: "CPA", code: "28.29" }] }),
  node("ccm", "Catalyst-coated membrane", "ProductTechnology"),
];
const EDGES = [edge("stack", "h2", "USED_IN"), edge("stack", "grid", "USED_IN", "proposed"), edge("h2", "th", "CONTRIBUTES_TO"), edge("grid", "th", "CONTRIBUTES_TO", "proposed"), edge("ccm", "stack", "COMPONENT_OF")];
const GRAPH = { taxonomy_id: "tax_e", version: 1, taxonomy_status: "draft", nodes: NODES, edges: EDGES, entries: [] };
const STEPS: Record<string, Record<string, number>> = {
  th: { th: 0, h2: -1, grid: -1, stack: -2 },
  stack: { stack: 0, ccm: -1, h2: 1, grid: 1, th: 2 },
  grid: { grid: 0, stack: -1, th: 1 },
};
const traceFor = (focus: string, includeProposed: boolean) => {
  const nodes = NODES.filter((n) => n.node_id in STEPS[focus] && (includeProposed || n.status === "approved")).map((n) => ({ ...n, step: STEPS[focus][n.node_id], distance: 1, path_to_theme: [] }));
  const ids = new Set(nodes.map((n) => n.node_id));
  return { taxonomy_id: "tax_e", version: 1, taxonomy_status: "draft", focus, nodes, edges: EDGES.filter((e) => ids.has(e.from_node_id) && ids.has(e.to_node_id) && (includeProposed || e.status === "approved")), more: {} };
};

const WORDS = ["PEM stack manufacturing", "PEM electrolyser stack", "PEM stack", "Bipolar plate", "Catalyst-coated membrane", "CCM"];
const PREVIEW = {
  taxonomy_id: "tax_e", version: 1,
  activities: [{
    node_id: "mfg", name: "PEM stack manufacturing", field_count: 16, words: WORDS,
    fields: Array.from({ length: 16 }, (_, i) => ({ field_id: `f${i}`, name: `PEM stack manufacturing: field ${i}`, data_type: "percentage" })),
  }],
  left_out: [{ node_id: "scs", name: "Stack component supply" }],
};

let graphResponse: () => Response;
let reviewResponse: (body: { item_id: string; decision: string; reason: string }) => Response;
let reviewed: { item_id: string; decision: string; reason: string }[] = [];
beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({ versions: [{ taxonomy_id: "tax_e", name: "Electrolysers", version: 1, status: "draft" }] } as never);
  graphResponse = () => json(GRAPH);
  reviewResponse = () => json({ ok: true });
  reviewed = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), "http://localhost");
    if (url.pathname.endsWith("/trace")) return json(traceFor(url.searchParams.get("node")!, url.searchParams.get("include_proposed") === "true"));
    if (url.pathname.endsWith("/review")) {
      const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body));
      reviewed.push(body);
      return reviewResponse(body);
    }
    if (url.pathname.endsWith("/schema-preview")) return json(PREVIEW);
    if (url.pathname.endsWith("/graph") || url.pathname === "/api/theme-graph/tax_e/1") return graphResponse();
    return json({ detail: "not found" }, 404);
  }));
});
afterEach(() => {
  cleanup();
  setMe(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const renderPage = (nodeId?: string) => render(<QueryClientProvider client={createQueryClient()}><ThemeGraph taxonomyId="tax_e" version={1} nodeId={nodeId} /></QueryClientProvider>);

describe("trace layout helpers", () => {
  it("fills the columns of the chosen direction and depth", () => {
    expect(stepsFor("both", 2)).toEqual([-2, -1, 0, 1, 2]);
    expect(stepsFor("up", 3)).toEqual([-3, -2, -1, 0]);
    expect(stepsFor("down", 1)).toEqual([0, 1]);
  });

  it("shows 12 cards per column and counts the rest, the API's cap included", () => {
    const nodes = Array.from({ length: 15 }, (_, i) => ({ ...NODES[1], node_id: `n${i}`, step: -1, distance: null, path_to_theme: [] }));
    const [col] = columnsOf({ ...traceFor("th", true), nodes, more: { "-1": 5 } } as never, "up", 1);
    expect([col.nodes.length, col.hidden]).toEqual([12, 8]);
  });

  it("bows an edge inside one column out to the left", () => {
    const at = (y: number) => ({ node: NODES[0] as never, x: 0, y });
    expect(edgePath(at(0), at(72))).toBe("M0 28 C-36 28 -36 100 0 100");
  });

  it("counts like the spec: rejected never, proposed only when shown", () => {
    const nodes = [...NODES, node("r", "Ruthenium", "InputMaterial", "rejected")];
    expect(countsLine(nodes as never, EDGES as never, true)).toBe("5 nodes · 5 edges · 3 proposed");
    expect(countsLine(nodes as never, EDGES as never, false)).toBe("4 nodes · 3 edges · 0 proposed");
    expect(graphUrl("tax e", 2, "n 1")).toBe("#/taxonomy/graph/tax%20e/2/n%201");
  });
});

describe("theme graph page", () => {
  it("AC-16: the theme node is the focus, with the upstream columns around it", async () => {
    renderPage();
    const stage = await screen.findByRole("region", { name: "Trace of Electrolysers" });
    expect(within(stage).getByRole("button", { name: /Electrolysers/ }).getAttribute("aria-current")).toBe("true");
    expect(stage.textContent).toContain("Upstream 2");
    expect(within(stage).getByRole("button", { name: /Green hydrogen production/ }).hasAttribute("data-proposed")).toBe(false);
  });

  it("AC-17, AC-18: counts line and the Proposed prefix", async () => {
    renderPage();
    expect(await screen.findByText("5 nodes · 5 edges · 3 proposed")).toBeTruthy();
    expect((await screen.findByRole("button", { name: /Proposed · Application.*Grid balancing services/ })).getAttribute("data-proposed")).toBe("true");
  });

  it("AC-19: search lists matches and picking one goes to its URL", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("Find a node"), { target: { value: "pem" } });
    fireEvent.click(within(screen.getByRole("listbox")).getByRole("button", { name: "PEM electrolyser stack" }));
    expect(window.location.hash).toBe("#/taxonomy/graph/tax_e/1/stack");
  });

  it("AC-21: the side panel shows kind, status, definition, codes and the links", async () => {
    renderPage("stack");
    const panel = await screen.findByRole("complementary", { name: "Node details" });
    expect(panel.textContent).toContain("Technology");
    expect(panel.textContent).toContain("Approved");
    expect(panel.textContent).toContain("D-stack");
    expect(panel.textContent).toContain("CPA 28.29");
    expect(panel.textContent).toContain("“q”");
    const links = within(panel).getByRole("list", { name: "Links" });
    // Each link row reads: relation, the node at the other end, the link's status.
    expect(within(links).getAllByRole("listitem").map((li) => [...li.children].map((c) => c.textContent))).toEqual([
      ["→ USED_IN", "Green hydrogen production", "Approved"],
      ["→ USED_IN", "Grid balancing services", "Proposed"],
      ["← COMPONENT_OF", "Catalyst-coated membrane", "Approved"],
    ]);
  });

  it("the tab row shows the graph tab and the size of the review queue", async () => {
    renderPage("stack");
    expect((await screen.findByRole("tab", { name: "Graph" })).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("Review queue · 3")).toBeTruthy();
  });

  it("AC-22, AC-23: Approved only hides the proposed items, and they come back", async () => {
    renderPage("stack");
    await screen.findByText("5 nodes · 5 edges · 3 proposed");
    fireEvent.click(screen.getByRole("button", { name: "Approved only" }));
    expect(await screen.findByText("4 nodes · 3 edges · 0 proposed")).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("button", { name: /Grid balancing services/ })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Approved + proposed" }));
    expect(await screen.findByRole("button", { name: /Grid balancing services/ })).toBeTruthy();
  });

  it("AC-24: clicking a card moves the URL to that node", async () => {
    renderPage("stack");
    fireEvent.click(await screen.findByRole("button", { name: /Catalyst-coated membrane/ }));
    expect(window.location.hash).toBe("#/taxonomy/graph/tax_e/1/ccm");
  });

  it("AC-26: no graph shows the text, and an analyst on a draft version gets the start button", async () => {
    graphResponse = () => json({ detail: "no graph" }, 404);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "u", role: "analyst" } as never);
    renderPage();
    expect(await screen.findByText("No graph yet for this taxonomy version")).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Start the graph" })).toBeTruthy();
  });

  it("AC-27: no button on a ratified version", async () => {
    graphResponse = () => json({ detail: "no graph" }, 404);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "u", role: "analyst" } as never);
    vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({ versions: [{ taxonomy_id: "tax_e", name: "Electrolysers", version: 1, status: "ratified" }] } as never);
    renderPage();
    expect(await screen.findByText("No graph yet for this taxonomy version")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start the graph" })).toBeNull();
  });
});

describe("schema preview tab", () => {
  const open = async () => {
    renderPage("stack");
    fireEvent.click(await screen.findByRole("tab", { name: "Schema preview" }));
  };

  it("AC-38, AC-39: a row per approved activity with 16 fields and 6 words, and a banner for the left-out one", async () => {
    await open();
    const row = (await screen.findByRole("button", { name: "PEM stack manufacturing" })).closest("tr")!;
    expect([...row.children].map((c) => c.textContent)).toEqual(["PEM stack manufacturing", "16", "+6"]);
    expect(screen.getByRole("status").textContent).toContain("Stack component supply");
  });

  it("AC-40: the side list shows the 16 fields and the words of the picked activity", async () => {
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "PEM stack manufacturing" }));
    const fields = within(screen.getByRole("complementary", { name: "Activity fields" })).getByRole("list", { name: "Fields" });
    expect(within(fields).getAllByRole("listitem")).toHaveLength(16);
    expect(screen.getByLabelText("Words").textContent).toBe(WORDS.join(", "));
  });

  it("AC-41: the Workbench button is disabled and says why", async () => {
    await open();
    const button = (await screen.findByRole("button", { name: "Create in Schema Workbench" })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText("Available when the Schema Workbench is released")).toBeTruthy();
  });
});

describe("review in the side panel", () => {
  const signIn = (role: "viewer" | "analyst" | "approver") => setMe({ user_id: "u", name: "U", role });
  const reason = (about: string) => screen.getByRole("textbox", { name: `Reason for ${about}` });

  it("AC-42, AC-43: an approver needs a reason, then Approve posts the decision", async () => {
    signIn("approver");
    renderPage("grid");
    const approve = (await screen.findByRole("button", { name: "Approve" })) as HTMLButtonElement;
    expect([approve.disabled, (screen.getByRole("button", { name: "Reject" }) as HTMLButtonElement).disabled]).toEqual([true, true]);
    fireEvent.change(reason("Grid balancing services"), { target: { value: "checked" } });
    expect(approve.disabled).toBe(false);
    fireEvent.click(approve);
    await waitFor(() => expect(reviewed).toHaveLength(1));
    expect(reviewed[0]).toEqual({ item_id: "grid", decision: "approve", reason: "checked" });
  });

  it("AC-44: an analyst sees no review buttons", async () => {
    signIn("analyst");
    renderPage("grid");
    await screen.findByRole("complementary", { name: "Node details" });
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reject" })).toBeNull();
  });

  it("AC-45, AC-46: a proposed link opens its own box, and an API error is shown as returned", async () => {
    signIn("approver");
    reviewResponse = () => json({ detail: "edge needs approved nodes: grid" }, 409);
    renderPage("grid");
    fireEvent.click(await screen.findByRole("button", { name: /CONTRIBUTES_TO/ }));
    fireEvent.change(reason("CONTRIBUTES_TO Electrolysers"), { target: { value: "ok" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" }).at(-1)!);
    expect((await screen.findByRole("alert")).textContent).toBe("edge needs approved nodes: grid");
    expect(reviewed[0].item_id).toBe("grid-th");
  });
});
