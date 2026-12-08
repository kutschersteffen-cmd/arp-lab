// Present threads on the Agent screen (spec presentation-agent, slice 5): the Present composer mode, a Present
// thread's stream and stage, and Turn into a deck… from an ask, an exploration and a plan.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Agent } from "../src/pages/Agent";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import type { Selection } from "../src/lib/agent";

type Handler = (body: unknown) => unknown;
type Call = { key: string; body: unknown };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Routes fetch by "METHOD path" (a `*` suffix matches a prefix); an unrouted call answers 404. */
function routeFetch(routes: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const url = req ? req.url : String(input);
    const u = new URL(url, "http://x");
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

const R = "rpt_1";
const manifest = (over: Record<string, unknown> = {}) => ({
  report_id: R, created_at: "2026-11-29T01:00:00Z", updated_at: "2026-11-29T01:00:00Z", status: "storyline_ready",
  title: "Q3 climate update", output_format: "house_deck", input_tokens: 1100, output_tokens: 220, output_files: [],
  has_deck: false, deck_edited_since_render: false, ...over,
});
const STORYLINE = {
  title: "Q3 climate update", subtitle: "", answer: "B leads A.", approved: false, figures: [{ label: "Total", value: "30" }],
  slides: [{ headline: "A and B compared", purpose: "compare", kicker: "" }, { headline: "How it works", purpose: "", kicker: "" }],
};
const SOURCES = {
  run_refs: ["run_1"], datasets: [{ dataset_id: "d1", name: "d1", rows: 2 }], notes: "Source: ask a1\nScope 1 fell 12%",
  images: ["logo"], theme: "light",
};
const DECK_HTML = '<html><head></head><body><section class="slide" data-slide="0">One</section><section class="slide" data-slide="1">Two</section></body></html>';
const turn = (id: number, over: Record<string, unknown> = {}) => ({
  turn_id: id, user_id: "alice", message: `m${id}`, reply: "Done", status: "done", done: 0, total: 0, changed: [], not_changed: [],
  check_figures: [], error: null, created_at: `2026-11-29T01:0${id}:00Z`, ...over,
});
const row = (status: string) => ({
  report_id: R, title: "Q3 climate update", status, source_kind: "brief", source_id: null, has_deck: status === "completed",
  deck_edited_since_render: false, input_tokens: 0, output_tokens: 0, updated_at: "2026-11-29T01:00:00Z",
});

/** The routes every Agent render reads, plus `extra`. */
function agentRoutes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/plans": () => [],
    "GET /api/agent/ask-threads": () => [],
    "GET /api/agent/explorations": () => [],
    "GET /api/agent/inbox": () => [],
    "GET /api/waiting": () => ({ total: 0 }),
    "GET /api/refine/threads": () => [],
    "GET /api/agent/presentations": () => [row("storyline_ready")],
    "GET /api/reports/templates": () => ({ templates: [{ template_id: "t1", source_filename: "house.pptx" }] }),
    "GET /api/runs": () => ({ runs: [{ run_id: "run_9", run_type: "extraction", status: "completed", updated_at: "2026-11-29T00:00:00Z" }] }),
    ...extra,
  };
}

/** The Agent screen with its selection held here, as App holds it. */
function Screen({ initial, canAsk = true }: { initial: Selection; canAsk?: boolean }) {
  const [selected, setSelected] = useState<Selection>(initial);
  return (
    <>
      <p data-testid="sel">{selected ? `${selected.kind}:${selected.id}` : "none"}</p>
      <Agent selected={selected} onSelect={setSelected} canAsk={canAsk} focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />
    </>
  );
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} });
  // The Board reads theme colours through a 1x1 canvas, which jsdom does not draw.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    { fillStyle: "", fillRect: () => {}, getImageData: () => ({ data: [0, 0, 0, 255] }) } as unknown as CanvasRenderingContext2D);
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.scrollTo = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const stage = () => screen.getByRole("complementary", { name: "Stage" });
const tab = (name: string) => fireEvent.click(within(stage()).getByRole("tab", { name }));

describe("Present mode", () => {
  it("sends the brief with its settings and attachments, then opens the new thread (AC-1)", async () => {
    const calls = routeFetch(agentRoutes({
      "POST /api/reports/datasets/upload": () => ({ dataset_id: "q3", name: "q3", columns: [], rows: [] }),
      "POST /api/reports/images": () => ({ image_id: "img_1" }),
      "POST /api/agent/presentations": () => json({ report_id: R }, 202),
      [`GET /api/reports/${R}`]: () => manifest({ status: "pending" }),
      "GET /api/refine/*": () => [],
    }));
    render(<Screen initial={null} />);
    fireEvent.click(await screen.findByRole("button", { name: "Present" }));
    fireEvent.change(screen.getByLabelText("Profile"), { target: { value: "executive" } });
    fireEvent.change(screen.getByLabelText("Purpose"), { target: { value: "review" } });
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "dark" } });
    fireEvent.change(await screen.findByLabelText("Template"), { target: { value: "t1" } });
    fireEvent.change(await screen.findByLabelText("Run"), { target: { value: "run_9" } });
    const files = screen.getByLabelText("Files (CSV, XLSX, PNG, JPEG)");
    fireEvent.change(files, { target: { files: [new File(["a,b"], "q3.csv"), new File(["x"], "My Logo.png")] } });
    await screen.findByText("My-logo".toLowerCase());
    fireEvent.change(files, { target: { files: [new File(["x"], "notes.txt")] } });
    expect(await screen.findByText("notes.txt: attach a CSV, XLSX, PNG or JPEG file.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Deck brief"), { target: { value: "Q3 climate update" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft storyline" }));
    await waitFor(() => expect(screen.getByTestId("sel").textContent).toBe(`presentation:${R}`));
    const post = calls.find((c) => c.key === "POST /api/agent/presentations")!;
    expect(post.body).toEqual({
      profile: "executive", purpose: "review", theme: "dark", template_id: "t1", prompt: "Q3 climate update",
      run_refs: [{ kind: "run", ref_id: "run_9" }], datasets: [{ dataset_id: "q3", name: "q3", columns: [], rows: [] }],
      images: [{ image_id: "img_1", name: "my-logo", alt: "" }],
    });
    expect(await screen.findByText("Gathering sources and drafting the storyline…")).toBeTruthy();
  });

  it("clears attachments, and a viewer has no Present button", async () => {
    routeFetch(agentRoutes());
    const { unmount } = render(<Screen initial={null} />);
    fireEvent.click(await screen.findByRole("button", { name: "Present" }));
    fireEvent.change(await screen.findByLabelText("Run"), { target: { value: "run_9" } });
    expect(screen.getByText("Run run_9")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.queryByText("Run run_9")).toBeNull();
    unmount();
    render(<Screen initial={null} canAsk={false} />);
    await screen.findByRole("button", { name: "Plan" });
    expect(screen.queryByRole("button", { name: "Present" })).toBeNull();
  });
});

describe("a Present thread", () => {
  it("in storyline_ready: rail chip, tokens, storyline, sources, a storyline turn and Approve & Build (AC-2, AC-24b)", async () => {
    let status = "storyline_ready";
    const calls = routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest({ status }),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [turn(1, { changed: [2], not_changed: [{ id: 7, reason: "No slide 7" }] })],
      [`GET /api/refine/deck/${R}/turns`]: () => [],
      [`POST /api/refine/storyline/${R}/turns`]: () => json({ turn_id: 2 }, 202),
      [`POST /api/refine/storyline/${R}/undo`]: () => json({ detail: "Nothing to undo." }, 409),
      [`POST /api/reports/${R}/storyline/approve`]: () => { status = "completed"; return manifest({ status }); },
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText("1,320 tokens")).toBeTruthy();
    expect(within(screen.getByRole("complementary", { name: /Threads/ }) ?? document.body).getAllByText("storyline ready").length).toBeGreaterThan(0);
    expect(await within(stage()).findByText("A and B compared")).toBeTruthy();
    expect(within(stage()).getByText("How it works")).toBeTruthy();
    expect(within(stage()).getByText("B leads A.")).toBeTruthy();
    expect(screen.getByText("Changed: Slide 2")).toBeTruthy();
    expect(screen.getByText("Not changed: Slide 7 (No slide 7)")).toBeTruthy();
    tab("Sources");
    expect(await within(stage()).findByText("d1 (2 rows)")).toBeTruthy();
    expect(within(stage()).getByText("run_1")).toBeTruthy();
    expect(within(stage()).getByText(/Source: ask a1/)).toBeTruthy();
    expect(within(stage()).getByText("logo")).toBeTruthy();
    tab("Deck");
    expect(within(stage()).getByText("The deck shows here once you approve the storyline.")).toBeTruthy();
    tab("Findings");
    expect(within(stage()).getByText("Findings show here once the deck is built.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Instruction"), { target: { value: "sharpen slide 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/refine/storyline/${R}/turns`)).toBe(true));
    expect(calls.find((c) => c.key === `POST /api/refine/storyline/${R}/turns`)!.body).toEqual({
      message: "sharpen slide 2", history: [{ message: "m1", reply: "Done" }],
    });
    fireEvent.click(screen.getByRole("button", { name: "Undo last turn" }));
    expect(await screen.findByText("Nothing to undo.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve & Build" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/reports/${R}/storyline/approve`)).toBe(true));
  });

  it("with a deck: findings open the slide, Ask agent to fix fills the composer, re-render and downloads (AC-22, AC-23, AC-29)", async () => {
    let edited = true;
    const calls = routeFetch(agentRoutes({
      "GET /api/agent/presentations": () => [row("completed")],
      [`GET /api/reports/${R}`]: () => manifest({ status: "completed", has_deck: true, deck_edited_since_render: edited }),
      [`GET /api/reports/${R}/storyline`]: () => ({ ...STORYLINE, approved: true }),
      [`GET /api/reports/${R}/deck/html`]: () => new Response(DECK_HTML),
      [`GET /api/reports/${R}/findings`]: () => ({ findings: [{ slide: 1, stage: "lint", rule: "exclamation", message: "No exclamation marks" }, { slide: 0, stage: "qa", rule: "x", message: "Tight" }] }),
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [turn(1)],
      [`GET /api/refine/deck/${R}/turns`]: () => [turn(2, { changed: [2], check_figures: [2] }), turn(3, { status: "failed", error: "Model down" }), turn(4, { status: "undone" })],
      [`POST /api/reports/${R}/render`]: () => { edited = false; return manifest({ status: "completed", has_deck: true }); },
      [`GET /api/reports/${R}/download?file=output.pptx`]: () => json({ detail: "Slide 2 needs review" }, 409),
      [`POST /api/reports/${R}/slides/2/approve`]: () => ({}),
      [`GET /api/reports/${R}/download?file=output.pdf`]: () => new Response("pdf"),
      [`POST /api/refine/deck/${R}/undo`]: () => ({ id: 2, status: "undone" }),
    }));
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await within(stage()).findByRole("button", { name: "Download PPTX" })).toBeTruthy();
    expect(screen.getByText("Check figures: Slide 2")).toBeTruthy();
    expect(screen.getByText("Model down")).toBeTruthy();
    expect(screen.getByText("undone")).toBeTruthy();
    expect(within(stage()).getByRole("link", { name: "Open in Report Builder" }).getAttribute("href")).toBe(`#/reporting/${R}`);
    tab("Findings");
    expect(within(stage()).getByRole("heading", { name: "lint" })).toBeTruthy();
    fireEvent.click(within(stage()).getAllByRole("button", { name: "Slide 2" })[0]);
    expect(within(stage()).getByRole("tab", { name: "Deck" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(within(stage()).getByRole("button", { name: "Ask agent to fix" }));
    expect((screen.getByLabelText("Instruction") as HTMLTextAreaElement).value).toBe("Fix slide 2: No exclamation marks");
    fireEvent.click(within(stage()).getByRole("button", { name: "Download PPTX" }));
    fireEvent.click(await within(stage()).findByRole("button", { name: "Approve slide 2" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/reports/${R}/slides/2/approve`)).toBe(true));
    fireEvent.click(within(stage()).getByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(calls.some((c) => c.key === `GET /api/reports/${R}/download?file=output.pdf`)).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Re-render PPTX & PDF" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Re-render PPTX & PDF" })).toBeNull());
    fireEvent.click(within(stage()).getByRole("button", { name: "Re-render" }));
    await waitFor(() => expect(calls.filter((c) => c.key === `POST /api/reports/${R}/render`).length).toBe(2));
    fireEvent.click(screen.getByRole("button", { name: "Undo last turn" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/refine/deck/${R}/undo`)).toBe(true));
  });

  it("shows a failed report's error, and a turn the API refuses", async () => {
    routeFetch(agentRoutes({
      "GET /api/agent/presentations": () => json({ detail: "down" }, 500),
      [`GET /api/reports/${R}`]: () => manifest({ status: "failed", error: "Gathering failed" }),
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      "GET /api/refine/*": () => [],
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText("Gathering failed")).toBeTruthy();
    const send = screen.getByRole("button", { name: "Send" }) as HTMLButtonElement; // closed, not "Sending…"
    expect(send.disabled).toBe(true);
    expect(await screen.findByText(/Present threads could not be loaded/)).toBeTruthy();
    expect(within(stage()).getByText("The storyline shows here once the sources are gathered.")).toBeTruthy();
  });

  it("refuses a storyline turn with the API's detail", async () => {
    routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest(),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => json({ detail: "x" }, 404),
      "GET /api/refine/*": () => [],
      [`POST /api/refine/storyline/${R}/turns`]: () => json({ detail: "A change is already running on this document." }, 409),
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    await within(stage()).findByText("A and B compared");
    tab("Sources");
    expect(within(stage()).getByText("The sources show here once they are gathered.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Instruction"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("A change is already running on this document.")).toBeTruthy();
  });
});

describe("Turn into a deck…", () => {
  const started = { "POST /api/agent/presentations": () => json({ report_id: R }, 202), [`GET /api/reports/${R}`]: () => manifest({ status: "pending" }), "GET /api/refine/*": () => [] };

  it("on an answered ask sends the ask thread as the source (AC-21b)", async () => {
    const calls = routeFetch(agentRoutes({
      ...started,
      "GET /api/agent/asks?thread_id=a1": () => [{
        id: "k1", thread_id: "a1", question: "How did scope 1 move?", standalone_question: "How did scope 1 move?", error: null,
        response: { kind: "text", text: "Scope 1 fell 12%" }, plans: [], explorations: [], created_at: "2026-11-29T00:00:00Z",
      }],
    }));
    render(<Screen initial={{ kind: "ask", id: "a1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn into a deck…" }));
    await waitFor(() => expect(screen.getByTestId("sel").textContent).toBe(`presentation:${R}`));
    expect(calls.find((c) => c.key === "POST /api/agent/presentations")!.body).toEqual({ prompt: "How did scope 1 move?", source: { kind: "ask", id: "a1" } });
  });

  it("on an accepted exploration and on a done plan (AC-21)", async () => {
    const calls = routeFetch(agentRoutes({
      ...started,
      "GET /api/agent/explorations/e1": () => ({
        id: "e1", question: "Which holdings lack a plan?", status: "done", label: "accepted", accepted_at: "2026-11-29T00:00:00Z",
        accepted_by: "alice", code: "", result: [], tool_calls: [], created_at: "2026-11-29T00:00:00Z", source_ask: null, miniapp_html: null,
      }),
      "GET /api/plans/p1": () => ({
        id: "p1", brief: "Board pack", status: "done", version: 1, script: "", dry_run: [], calls: [], previous_scripts: [],
        approved_by: null, approved_at: null, created_at: "2026-11-29T00:00:00Z", source_ask: null, source_exploration_id: null,
      }),
      "GET /api/agent/boards/exploration/e1": () => ({ thread_kind: "exploration", thread_id: "e1", blocks: [] }),
      "GET /api/agent/boards/plan/p1": () => ({ thread_kind: "plan", thread_id: "p1", blocks: [] }),
    }));
    const { unmount } = render(<Screen initial={{ kind: "exploration", id: "e1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn into a deck…" }));
    await waitFor(() => expect(screen.getByTestId("sel").textContent).toBe(`presentation:${R}`));
    expect(calls.find((c) => c.key === "POST /api/agent/presentations")!.body).toEqual({ prompt: "Which holdings lack a plan?", source: { kind: "exploration", id: "e1" } });
    unmount();
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn into a deck…" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "POST /api/agent/presentations").length).toBe(2));
    expect(calls.filter((c) => c.key === "POST /api/agent/presentations")[1].body).toEqual({ prompt: "Board pack", source: { kind: "plan", id: "p1" } });
  });
});

describe("Steps tab (declarative-plans slice 2)", () => {
  const plan = {
    id: "p1", brief: "Board pack", status: "draft", version: 1, script: '{"steps": [\n{"id": "u", "kind": "universe_build", "args": {}}]}\n',
    dry_run: [], calls: [], previous_scripts: [], approved_by: null, approved_at: null, created_at: "2026-11-29T00:00:00Z",
    source_ask: null, source_exploration_id: null,
  };
  const routes = () => agentRoutes({
    "GET /api/plans/p1": () => plan,
    "GET /api/agent/boards/plan/p1": () => ({ thread_kind: "plan", thread_id: "p1", blocks: [] }),
    "GET /api/agent/explorations/e1": () => ({
      id: "e1", question: "Which holdings lack a plan?", status: "done", label: "accepted", accepted_at: "2026-11-29T00:00:00Z",
      accepted_by: "alice", code: "", result: [], tool_calls: [], created_at: "2026-11-29T00:00:00Z", source_ask: null, miniapp_html: null,
    }),
    "GET /api/agent/boards/exploration/e1": () => ({ thread_kind: "exploration", thread_id: "e1", blocks: [] }),
  });

  it("shows the plan's steps read-only on the Steps tab, one numbered line each (AC-20)", async () => {
    routeFetch(routes());
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    await waitFor(() => expect(within(stage()).getByRole("tab", { name: "Steps" })).toBeTruthy());
    tab("Steps");
    const pre = await screen.findByLabelText("Plan steps, read-only");
    expect(pre.textContent).toContain('"kind": "universe_build"');
    expect(within(stage()).queryByRole("tab", { name: "Script" })).toBeNull();
  });

  it("the Diff tab of a plan without a re-plan says there are no earlier steps (AC-21)", async () => {
    routeFetch(routes());
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    await waitFor(() => expect(within(stage()).getByRole("tab", { name: "Diff" })).toBeTruthy());
    tab("Diff");
    expect(await screen.findByText("No re-plan yet, so there are no earlier steps to compare.")).toBeTruthy();
  });

  it("says an exploration has no steps (AC-20)", async () => {
    routeFetch(routes());
    render(<Screen initial={{ kind: "exploration", id: "e1" }} />);
    await screen.findByRole("button", { name: "Turn into a deck…" });
    tab("Steps");
    expect(screen.getByText("An exploration has no steps, changes or audit trail: its code and tool calls are in the stream.")).toBeTruthy();
  });
});

it("Report Builder opens the report named in the address", async () => {
  const calls = routeFetch({
    "GET /api/reports/templates": () => ({ templates: [] }),
    "GET /api/reports": () => ({ reports: [] }),
    [`GET /api/reports/${R}`]: () => manifest({ status: "completed", has_deck: true }),
    [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
    [`GET /api/reports/${R}/findings`]: () => ({ findings: [] }),
    "GET *": () => ({}),
  });
  render(<ReportBuilder openId={R} />);
  await waitFor(() => expect(calls.some((c) => c.key === `GET /api/reports/${R}`)).toBe(true));
});
