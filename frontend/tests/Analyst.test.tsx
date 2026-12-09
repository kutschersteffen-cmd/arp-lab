// analyst-agent-lab, slice H (AC-17): an analyst thread on the Agent screen: the brief to confirm, the run's steps, the package.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Agent } from "../src/pages/Agent";
import type { Selection } from "../src/lib/agent";
import type { AnalystBrief, AnalystPackage } from "../src/lib/analyst";

type Handler = (body: unknown) => unknown;
type Call = { key: string; body: unknown };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Routes fetch by "METHOD path" (a `*` suffix matches a prefix); an unrouted call answers 404. */
function routeFetch(routes: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const u = new URL(req ? req.url : String(input), "http://x");
    const key = `${req?.method ?? init.method ?? "GET"} ${u.pathname}${u.search}`;
    const raw = req ? await req.clone().text() : init.body;
    let body: unknown = raw;
    if (typeof raw === "string" && raw) try { body = JSON.parse(raw); } catch { /* not JSON */ }
    calls.push({ key, body });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 404);
    const out = hit[1](body);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

const BRIEF: AnalystBrief = {
  brief_id: "brief_1",
  question: "Baue mir ein Universum für Netzspeicher und bewerte es",
  language: "de",
  theme: { catalog_id: "th_1", name: "Grid-scale battery storage", taxonomy_id: "tx_1", taxonomy_version: 1, status: "ratified" },
  include: ["Fluence"],
  exclude: [],
  base_universe: "msci_world",
  rating_questions: [],
  confirmed: false,
  created_at: "2026-12-08T10:00:00Z",
};

const MEMBER = { in_ledger: true, index: "world" as const, isin: null, ticker: null, country: null };
const step = (name: string, seconds: number, status = "done") => ({ name, status, seconds, model_calls: 3, cost_usd: 0.02 });
const DONE: AnalystPackage = {
  run_id: "run_1",
  brief: { ...BRIEF, confirmed: true },
  universe: [
    { ...MEMBER, company_id: "c2", name: "Minor Co", role: "minor", reason: "Sells a few inverters.", evidence: [] },
    { ...MEMBER, company_id: "c1", name: "Fluence", role: "pure_play", reason: "Builds storage systems.", evidence: [{ doc_id: "doc_a", page: 12, quote: "storage revenue" }] },
  ],
  rating: { scorecard_id: "sc_1", bands: { c1: "AA", c2: "B" }, drivers: { c1: ["order backlog"] } },
  claims: [{ claim_id: "k1", text: "Fluence grew 40%" }],
  verdicts: [{ claim_id: "k1", verdict: "supported", reason: "" }],
  report_id: "rep_1",
  open_points: ["Eine Zahl ohne Seite."],
  trace: { steps: ["theme_resolve", "universe", "fill_gaps", "rating", "check", "deck"].map((n, i) => step(n, i + 1)), seconds: 21, cost_usd: 0.12 },
  status: "complete",
  partial_reason: null,
};

function agentRoutes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/plans": () => [],
    "GET /api/agent/ask-threads": () => [],
    "GET /api/agent/explorations": () => [],
    "GET /api/agent/inbox": () => [],
    "GET /api/waiting": () => ({ total: 0 }),
    "GET /api/refine/threads": () => [],
    "GET /api/agent/presentations": () => [],
    "GET /api/analyst/briefs/brief_1": () => BRIEF,
    "GET /api/analyst/briefs": () => [BRIEF],
    "GET /api/analyst/runs": () => [],
    ...extra,
  };
}

/** The Agent screen with its selection held here, as App holds it. */
function Screen({ canAsk = true, start = { kind: "analyst", id: "brief_1" } }: { canAsk?: boolean; start?: Selection }) {
  const [selected, setSelected] = useState<Selection>(start);
  return <Agent selected={selected} onSelect={setSelected} canAsk={canAsk} focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />;
}

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.scrollTo = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const stage = () => screen.getByRole("complementary", { name: "Stage" });
const rail = () => screen.getByRole("complementary", { name: "Threads" });
const confirmAndRun = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Confirm and run" }));
};

describe("Analyst thread", () => {
  it("shows the brief with its theme and status, no composer, and lists the thread in the rail", async () => {
    routeFetch(agentRoutes());
    render(<Screen />);
    await screen.findByRole("heading", { name: "Analyst brief" });
    expect(screen.getByText("Grid-scale battery storage")).toBeTruthy();
    expect(screen.getByText("Ratified")).toBeTruthy();
    expect(screen.getByText("MSCI World companies in the ledger")).toBeTruthy();
    expect((screen.getByLabelText(/Always include/) as HTMLTextAreaElement).value).toBe("Fluence");
    expect(screen.queryByRole("textbox", { name: "Question" })).toBeNull();
    await waitFor(() => expect(within(rail()).getByRole("button", { name: BRIEF.question.slice(0, 60) })).toBeTruthy());
    expect(within(rail()).getByText("draft")).toBeTruthy();
    expect(stage().textContent).toContain("Confirm the brief to start the run.");
  });

  it("warns when the theme is missing or still a draft", async () => {
    routeFetch(agentRoutes({ "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, theme: { ...BRIEF.theme, catalog_id: null, name: null, status: "missing" } }) }));
    render(<Screen />);
    expect(await screen.findByText(/not in the catalog. The run returns a preview/)).toBeTruthy();
    cleanup();
    routeFetch(agentRoutes({ "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, theme: { ...BRIEF.theme, status: "draft" } }) }));
    render(<Screen />);
    expect(await screen.findByText(/still a draft taxonomy/)).toBeTruthy();
  });

  it("confirms the edited lists, starts the run, shows each step with its seconds, then the package in the stage", async () => {
    const calls = routeFetch(agentRoutes({
      "POST /api/analyst/briefs/brief_1/confirm": () => ({ ...BRIEF, confirmed: true }),
      "POST /api/analyst/runs": () => json({ run_id: "run_1", status: "running" }, 202),
      "GET /api/analyst/runs/run_1": () => DONE,
    }));
    render(<Screen />);
    fireEvent.change(await screen.findByLabelText(/Always exclude/), { target: { value: "Tesla\n\nSunPower " } });
    await confirmAndRun();

    await waitFor(() => expect(calls.find((c) => c.key === "POST /api/analyst/briefs/brief_1/confirm")?.body).toEqual({ include: ["Fluence"], exclude: ["Tesla", "SunPower"] }));
    expect(calls.find((c) => c.key === "POST /api/analyst/runs")?.body).toEqual({ brief_id: "brief_1" });

    await within(stage()).findByRole("table", { name: "Universe" });
    for (const label of ["Find the theme", "Build the universe", "Fill evidence gaps", "Rate the companies", "Check the claims", "Write the deck"]) expect(screen.getByText(label)).toBeTruthy();
    expect(screen.getByText("6 s")).toBeTruthy();
    expect(stage().textContent).toContain("Complete · 21 s · $0.12 · 2 companies · 1 of 1 claims supported by a page");

    const rows = within(within(stage()).getByRole("table", { name: "Universe" })).getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("Fluence");
    expect(rows[0].textContent).toContain("Pure play");
    expect(rows[0].textContent).toContain("AA");
    expect(rows[0].textContent).toContain("doc_a p. 12");
    expect(rows[1].textContent).toContain("Minor Co");
    expect(within(stage()).getByText("Eine Zahl ohne Seite.")).toBeTruthy();
    expect(within(stage()).getByRole("link", { name: "Open the deck" }).getAttribute("href")).toBe("#/agent/presentation/rep_1");
    expect(within(stage()).getByRole("link", { name: "Fluence" }).getAttribute("href")).toBe("#/companies/c1");
    await waitFor(() => expect(within(rail()).getByText("done")).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Confirm and run" })).toBeNull();
  });

  it("shows a skipped, an errored and a not run step the way the run slice reports them", async () => {
    const steps = [step("theme_resolve", 1), step("universe", 0, "skipped"), step("fill_gaps", 2, "error")];
    routeFetch(agentRoutes({
      "POST /api/analyst/briefs/brief_1/confirm": () => ({ ...BRIEF, confirmed: true }),
      "POST /api/analyst/runs": () => json({ run_id: "run_1", status: "running" }, 202),
      "GET /api/analyst/runs/run_1": () => ({ ...DONE, status: "failed", partial_reason: "error:fill_gaps", report_id: null, trace: { ...DONE.trace, steps } }),
    }));
    render(<Screen />);
    await confirmAndRun();
    await within(stage()).findByText('The step "Fill evidence gaps" failed.');
    expect(screen.getByText("Skipped")).toBeTruthy();
    expect(screen.getByText("Failed")).toBeTruthy();
    expect(screen.getAllByText("Done")).toHaveLength(1);
    expect(screen.getAllByText("Not run")).toHaveLength(3);
    expect(within(stage()).queryByRole("link", { name: "Open the deck" })).toBeNull();
  });

  it("reopens a remembered run without asking for the confirmation again", async () => {
    localStorage.setItem("arp.analyst.threads", JSON.stringify([{ brief_id: "brief_1", title: "x", run_id: "run_1", status: "done", created_at: "2026-12-08T10:00:00Z" }]));
    routeFetch(agentRoutes({
      "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, confirmed: true }),
      "GET /api/analyst/runs/run_1": () => DONE,
    }));
    render(<Screen />);
    await within(stage()).findByRole("table", { name: "Universe" });
    expect(screen.queryByRole("button", { name: "Confirm and run" })).toBeNull();
    expect(screen.getByText("Always include")).toBeTruthy();
  });

  it("shows a company outside the ledger by name with no link and no band (spec D3)", async () => {
    const off = { ...MEMBER, company_id: null, in_ledger: false, index: "em" as const, ticker: "ABC", country: "KR", name: "Offshore Storage", role: "pure_play" as const, reason: "Makes cells.", evidence: [] };
    routeFetch(agentRoutes({
      "POST /api/analyst/briefs/brief_1/confirm": () => ({ ...BRIEF, confirmed: true }),
      "POST /api/analyst/runs": () => json({ run_id: "run_1", status: "running" }, 202),
      "GET /api/analyst/runs/run_1": () => ({ ...DONE, universe: [off, ...DONE.universe] }),
    }));
    render(<Screen />);
    await confirmAndRun();
    const table = await within(stage()).findByRole("table", { name: "Universe" });
    const row = within(table).getByText("Offshore Storage").closest("tr")!;
    expect(within(row).queryByRole("link")).toBeNull();
    expect(row.textContent).toContain("Off ledger · MSCI EM · ABC · KR");
    expect(within(row).getAllByRole("cell")[1].textContent).toBe("–");
    expect(within(table).getByRole("link", { name: "Fluence" }).getAttribute("href")).toBe("#/companies/c1");
    expect(table.innerHTML).not.toContain("companies/null");
  });

  it("names the global base universe", async () => {
    routeFetch(agentRoutes({ "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, base_universe: "global" }) }));
    render(<Screen />);
    expect(await screen.findByText("Global listed companies incl. small caps")).toBeTruthy();
  });

  it("finds a confirmed brief's run on the server, so another browser shows no confirm form", async () => {
    routeFetch(agentRoutes({
      "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, confirmed: true }),
      "GET /api/analyst/runs?brief_id=brief_1": () => [DONE],
    }));
    render(<Screen />);
    await within(stage()).findByRole("table", { name: "Universe" });
    expect(screen.queryByRole("button", { name: "Confirm and run" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Start run" })).toBeNull();
  });

  it("starts the run of a confirmed brief that has none, without confirming again", async () => {
    const calls = routeFetch(agentRoutes({
      "GET /api/analyst/briefs/brief_1": () => ({ ...BRIEF, confirmed: true }),
      "GET /api/analyst/runs?brief_id=brief_1": () => [],
      "POST /api/analyst/runs": () => json({ run_id: "run_1", status: "running" }, 202),
      "GET /api/analyst/runs/run_1": () => DONE,
    }));
    render(<Screen />);
    expect(screen.queryByRole("button", { name: "Confirm and run" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await within(stage()).findByRole("table", { name: "Universe" });
    expect(calls.some((c) => c.key.endsWith("/confirm"))).toBe(false);
  });

  it("lists the server's briefs in the rail with the status of their newest run", async () => {
    const other = { ...BRIEF, brief_id: "brief_2", question: "Universum für Wasserstoff", created_at: "2026-12-08T11:00:00Z" };
    routeFetch(agentRoutes({
      "GET /api/analyst/briefs": () => [other, BRIEF],
      "GET /api/analyst/runs": () => [{ ...DONE, run_id: "run_2", brief: { ...other, confirmed: true }, status: "partial" }],
    }));
    render(<Screen />);
    await within(rail()).findByRole("button", { name: "Universum für Wasserstoff" });
    expect(within(rail()).getByText("partial")).toBeTruthy();
    expect(within(rail()).getByRole("button", { name: BRIEF.question.slice(0, 60) })).toBeTruthy();
  });

  it("shows the API's message when the brief cannot be loaded", async () => {
    routeFetch(agentRoutes({ "GET /api/analyst/briefs/brief_1": () => json({ detail: "Unknown brief" }, 404) }));
    render(<Screen />);
    expect((await screen.findByText("Unknown brief")).getAttribute("role")).toBe("alert");
  });

  it("a viewer cannot start", async () => {
    routeFetch(agentRoutes());
    render(<Screen canAsk={false} />);
    await screen.findByRole("heading", { name: "Analyst brief" });
    expect(screen.getByText("Starting a run needs the analyst role.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Confirm and run" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the Agent composer (AC-17): a question goes through the turn router", () => {
  const TURN = {
    turn_id: "t1", thread_id: "th1", route: "analyst", capability: null, question: BRIEF.question, standalone_question: BRIEF.question,
    reason: "builds a universe", status: "done", brief_id: "brief_1",
  };
  const ASK = { id: "a1", thread_id: "T1", question: "q", asked_by: "u", created_at: "2026-12-09T00:00:00Z", error: null, plans: [], explorations: [], response: null, standalone_question: null, tool: null };
  const base = { "GET /api/agent/*": () => [], "GET /api/analyst/*": () => [], "GET /api/plans*": () => [], "GET /api/me*": () => ({}) };
  const type = async (q: string) => {
    render(<Screen start={null} />);
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: q } });
    fireEvent.click(screen.getAllByRole("button", { name: "Ask" }).find((b) => b.getAttribute("type") === "submit")!);
  };

  it("shows the Brief prüfen card for the analyst question, and never calls /api/agent/asks", async () => {
    const calls = routeFetch({ ...base, "POST /api/agent/turns": () => TURN });
    await type(BRIEF.question);
    const link = await screen.findByRole("link", { name: "Brief prüfen" });
    expect(link.getAttribute("href")).toBe("#/agent/analyst/brief_1");
    expect(calls.find((c) => c.key === "POST /api/agent/turns")?.body).toEqual({ question: BRIEF.question, context: { workspace: "home" }, routes: ["analyst", "plan"] });
    expect(calls.some((c) => c.key === "POST /api/agent/asks")).toBe(false);
  });

  it("sends only the analyst and plan routes to the router", async () => {
    const calls = routeFetch({ ...base, "POST /api/agent/turns": () => TURN });
    await type(BRIEF.question);
    await screen.findByRole("link", { name: "Brief prüfen" });
    expect(calls.find((c) => c.key === "POST /api/agent/turns")?.body).toMatchObject({ routes: ["analyst", "plan"] });
  });

  it.each([{ route: "code", status: "declined" }, { route: "read", status: "declined" }, { route: "analyst", status: "failed" }])(
    "answers a normal question ($route, $status) through the ask path and creates no exploration", async (t) => {
      const calls = routeFetch({ ...base, "POST /api/agent/turns": () => ({ ...TURN, ...t, brief_id: null }), "POST /api/agent/asks": () => ASK });
      await type("What is our exposure to Germany?");
      await waitFor(() => expect(calls.some((c) => c.key === "POST /api/agent/asks")).toBe(true));
      expect(calls.some((c) => c.key === "POST /api/agent/explorations")).toBe(false);
      expect(screen.queryByRole("link", { name: "Brief prüfen" })).toBeNull();
    });

  it("falls back to the ask path when the router fails", async () => {
    const calls = routeFetch({ ...base, "POST /api/agent/turns": () => json({ detail: "no model" }, 503),
      "POST /api/agent/asks": () => (ASK) });
    await type("What is our exposure to Germany?");
    await waitFor(() => expect(calls.some((c) => c.key === "POST /api/agent/asks")).toBe(true));
  });
});
