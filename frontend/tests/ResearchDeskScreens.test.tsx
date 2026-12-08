// Research Desk slice 2 (spec research-desk-wave1): the start screen, the chat screen and the turn event stream.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { DeskStart } from "../src/pages/desk/DeskStart";
import { DeskChat } from "../src/pages/desk/DeskChat";
import { StageList } from "../src/components/argus/StageList";

type Handler = (url: string, init: RequestInit) => unknown;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function stream(text: string): Response {
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      c.enqueue(new TextEncoder().encode(text));
      c.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

/** Routes fetch by "METHOD path"; an unrouted call fails the test. */
function routeFetch(routes: Record<string, Handler>) {
  const calls: { key: string; body: unknown }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(url, "http://x").pathname + new URL(url, "http://x").search;
    const key = `${init.method ?? "GET"} ${path}`;
    calls.push({ key, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 500);
    const out = hit[1](url, init);
    return out instanceof Response ? out : json(out);
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

const stage = (name: string, status: string, ms: number | null = null) => ({ name, status, ms, detail: null });

const chat = (turns: { id: number; question: string }[], scope = [{ kind: "company", ref: "c1", label: "Acme" }]) => ({
  id: 7, title: "Acme margins", created_at: "2026-01-01T00:00:00Z", scope,
  turns: turns.map((t) => ({ ...t, status: "done", mode: "quick", created_at: "2026-01-01T00:00:00Z" })),
});

const doneTurn = {
  id: 2, chat_id: 7, question: "What was Acme's margin?", mode: "quick", status: "done", error: null,
  created_at: "2026-01-01T00:00:00Z",
  stages: [stage("search", "done", 1200), stage("split", "skipped"), stage("write", "done", 800), stage("custom", "done", null)],
  sources: [
    { n: 1, company_name: "Acme", filename: "acme-2025.pdf", text: "Margin was 12%.", scores: { fulltext: 3.21, vector: 0.62 }, used: true },
    { n: 2, company_name: null, filename: "notes.pdf", text: "Revenue rose.", scores: {}, used: true },
    { n: 3, company_name: "Other", filename: "x.pdf", text: "unused", scores: {}, used: false },
  ],
  answer: {
    sentences: [
      { n: 1, text: "Acme's margin was 12%.", status: "found", calculation: null,
        citations: [{ source: 1, quote: "Margin was 12%.", grounded: true, page: 4 }] },
      { n: 2, text: "Revenue grew 5%.", status: "calculated", calculation: "k1",
        citations: [{ source: 2, quote: "Revenue rose.", grounded: false, page: null }] },
      { n: 3, text: "Costs are unclear.", status: "to_check", calculation: null, citations: [] },
    ],
    calculations: [
      { id: "k1", display: "5", unit: "%", formula: "105 / 100 - 1", error: null },
      { id: "k2", display: null, unit: "", formula: null, error: "no inputs" },
    ],
    check: { found: 1, calculated: 1, to_check: 1 },
  },
};

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("DeskStart", () => {
  it("lists recent chats, adds a saved company, and asks in a new chat", async () => {
    const calls = routeFetch({
      "GET /api/desk/chats": () => [{ id: 3, title: "Older chat", turns: 1, updated_at: "2026-01-01T00:00:00Z" }],
      "GET /api/desk/companies*": () => ({ items: [{ company_id: "c1", name: "Acme" }, { company_id: "c2", name: "Beta" }], total: 2 }),
      "POST /api/desk/chats": () => ({ id: 9 }),
      "PUT /api/desk/chats/9/scope": () => ({ scope: [] }),
      "POST /api/desk/chats/9/turns": () => ({ turn_id: 1, chat_id: 9 }),
    });
    render(<DeskStart />);
    const nav = await screen.findByRole("navigation", { name: "Chats" });
    expect(await within(nav).findByRole("link", { name: /^Older chat/ })).toHaveProperty("hash", "#/argus/desk/3");

    const ask = screen.getByRole("button", { name: "Ask" }) as HTMLButtonElement;
    fireEvent.change(screen.getByRole("textbox", { name: "Ask anything about the companies you pick" }), { target: { value: " margins? " } });
    expect(ask.disabled).toBe(true); // nothing picked yet

    fireEvent.click(screen.getByRole("button", { name: "+ Saved company" }));
    fireEvent.change(await screen.findByRole("searchbox", { name: "Find a saved company" }), { target: { value: "ac" } });
    fireEvent.click(await screen.findByRole("button", { name: "Acme" }));
    expect(screen.getByText("Acme", { selector: ".desk-chip" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Thorough" }));
    expect(screen.getByRole("button", { name: "Thorough" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(ask);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/9"));
    expect(calls.find((c) => c.key === "PUT /api/desk/chats/9/scope")?.body).toEqual({ items: [{ kind: "company", ref: "c1" }] });
    expect(calls.find((c) => c.key === "POST /api/desk/chats/9/turns")?.body).toEqual({ question: "margins?", mode: "thorough" });
    expect(calls.some((c) => c.key === "GET /api/desk/companies?q=ac")).toBe(true);
  });

  it("removes a chip, says when no company matches, and shows a failed ask", async () => {
    routeFetch({
      "GET /api/desk/chats": () => [],
      "GET /api/desk/companies*": (url) => (url.includes("q=zz") ? { items: [], total: 0 } : { items: [{ company_id: "c1", name: "Acme" }], total: 1 }),
      "POST /api/desk/chats": () => json({ detail: "desk is off" }, 503),
    });
    render(<DeskStart />);
    expect(await screen.findByText("No chats yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "+ Saved company" }));
    fireEvent.click(await screen.findByRole("button", { name: "Acme" }));
    fireEvent.click(screen.getByRole("button", { name: "+ Saved company" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a saved company" }), { target: { value: "zz" } });
    expect(await screen.findByText("No saved company matches.")).toBeTruthy();

    fireEvent.change(screen.getByRole("textbox", { name: "Ask anything about the companies you pick" }), { target: { value: "q" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect((await screen.findByRole("alert")).textContent).toContain("desk is off");

    fireEvent.click(screen.getByRole("button", { name: "Remove Acme" }));
    expect(screen.queryByText("Acme", { selector: ".desk-chip" })).toBeNull();
  });

  it("shows a chat list that cannot load without an error, and a company search that fails", async () => {
    routeFetch({
      "GET /api/desk/chats": () => json({ detail: "no desk" }, 500),
      "GET /api/desk/companies*": () => json({ detail: "search down" }, 500),
    });
    render(<DeskStart />);
    const nav = screen.getByRole("navigation", { name: "Chats" });
    fireEvent.click(screen.getByRole("button", { name: "+ Saved company" }));
    expect(await screen.findByText(/search down/)).toBeTruthy();
    expect(within(nav).getByRole("heading").textContent).toBe("Chats"); // the list failed: no count, no error, no chat link
    expect(screen.queryByText("No chats yet.")).toBeNull();
    expect(screen.queryByText(/no desk/)).toBeNull();
  });
});

describe("DeskChat", () => {
  it("shows the answer, its figure check, citations and how it was found", async () => {
    routeFetch({
      "GET /api/desk/chats/7": () => chat([{ id: 1, question: "Earlier question" }, { id: 2, question: doneTurn.question }]),
      "GET /api/desk/turns/2": () => doneTurn,
    });
    render(<DeskChat chatId="7" />);
    expect(await screen.findByRole("heading", { name: "Acme's margin was 12%." })).toBeTruthy();
    expect(screen.getByText("1 to check.")).toBeTruthy();
    expect(screen.getByText("How the 5% was worked out")).toBeTruthy();
    expect(screen.queryByText(/no inputs/)).toBeNull();
    expect(screen.getByText("Earlier question")).toBeTruthy();

    fireEvent.click(screen.getAllByRole("button", { name: "1" })[0]);
    const panel = screen.getByRole("dialog", { name: "Source 1" });
    expect(within(panel).getByText("found word for word")).toBeTruthy();
    expect(within(panel).getByText(/Page 4/)).toBeTruthy();
    fireEvent.click(within(panel).getByRole("button", { name: "Source 2 →" }));
    const next = screen.getByRole("dialog", { name: "Source 2" });
    expect(within(next).getByText("Unknown source")).toBeTruthy();
    expect(within(next).getByText("not found in the source")).toBeTruthy();
    fireEvent.click(within(next).getByRole("button", { name: "← Source 1" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "1" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("link", { name: "How was this found?" }));
    expect(screen.getByRole("heading", { name: "How this answer was found" })).toBeTruthy();
    expect(screen.getByText("The 2 passages the answer used")).toBeTruthy();
    expect(screen.getByText("3.21")).toBeTruthy();
    expect(screen.getByText("1st")).toBeTruthy();
    expect(screen.getByText("2nd")).toBeTruthy();
    expect(screen.getByText("custom")).toBeTruthy();
    expect(screen.queryByText("Split the question")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Back to the answer" }));
    expect(screen.getByRole("link", { name: "How was this found?" })).toBeTruthy();
  });

  it("follows a running turn's event stream, then reads the finished turn", async () => {
    let reads = 0;
    routeFetch({
      "GET /api/desk/chats/7": () => chat([{ id: 2, question: doneTurn.question }]),
      "GET /api/desk/turns/2": () => (reads++ === 0
        ? { ...doneTurn, status: "running", answer: null, stages: [stage("search", "running"), stage("write", "pending")] }
        : doneTurn),
      "GET /api/desk/turns/2/events": () => stream(
        `event: stage\ndata: ${JSON.stringify(stage("search", "done", 900))}\n\n` +
        `event: stage\ndata: ${JSON.stringify(stage("write", "running"))}\n\n` +
        `event: end\ndata: {"status": "done"}\n\n`,
      ),
    });
    render(<DeskChat chatId="7" />);
    expect(await screen.findByRole("heading", { name: "Acme's margin was 12%." })).toBeTruthy();
    expect(reads).toBe(2);
  });

  it("asks a follow-up, saving a changed scope first", async () => {
    let turns = [{ id: 2, question: doneTurn.question }];
    const calls = routeFetch({
      "GET /api/desk/chats/7": () => chat(turns),
      "GET /api/desk/turns/2": () => doneTurn,
      "GET /api/desk/turns/3": () => ({ ...doneTurn, id: 3, question: "And costs?" }),
      "PUT /api/desk/chats/7/scope": () => ({ scope: [] }),
      "POST /api/desk/chats/7/turns": () => { turns = [...turns, { id: 3, question: "And costs?" }]; return { turn_id: 3, chat_id: 7 }; },
    });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Acme" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Ask a follow-up or a new question" }), { target: { value: "And costs?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("And costs?", { selector: ".desk-question p" })).toBeTruthy();
    expect(calls.find((c) => c.key === "PUT /api/desk/chats/7/scope")?.body).toEqual({ items: [] });
    expect(calls.find((c) => c.key === "POST /api/desk/chats/7/turns")?.body).toEqual({ question: "And costs?", mode: "quick" });
  });

  it("keeps the scope when unchanged, and shows a failed follow-up", async () => {
    const calls = routeFetch({
      "GET /api/desk/chats/7": () => chat([{ id: 2, question: doneTurn.question }]),
      "GET /api/desk/turns/2": () => doneTurn,
      "POST /api/desk/chats/7/turns": () => json({ detail: "too many questions" }, 429),
    });
    render(<DeskChat chatId="7" />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Ask a follow-up or a new question" }), { target: { value: "Again?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect((await screen.findByRole("alert")).textContent).toContain("too many questions");
    expect(calls.some((c) => c.key.startsWith("PUT "))).toBe(false);
  });

  it("says when the chat is missing, when it cannot load, and when its turn failed or cannot be read", async () => {
    routeFetch({ "GET /api/desk/chats/7": () => json({ detail: "Not Found" }, 404) });
    render(<DeskChat chatId="7" />);
    expect(await screen.findByText("Chat not found.")).toBeTruthy();
    cleanup();

    routeFetch({ "GET /api/desk/chats/7": () => json({ detail: "db down" }, 500) });
    render(<DeskChat chatId="7" />);
    expect((await screen.findByRole("alert")).textContent).toContain("db down");
    cleanup();

    routeFetch({
      "GET /api/desk/chats/7": () => chat([{ id: 2, question: "Broken" }]),
      "GET /api/desk/turns/2": () => ({ ...doneTurn, status: "failed", error: "model timed out", answer: null }),
    });
    render(<DeskChat chatId="7" />);
    expect(await screen.findByText("This question failed: model timed out")).toBeTruthy();
    cleanup();

    routeFetch({
      "GET /api/desk/chats/7": () => chat([{ id: 2, question: "Unreadable" }]),
      "GET /api/desk/turns/2": () => json({ detail: "turn gone" }, 500),
    });
    render(<DeskChat chatId="7" />);
    expect((await screen.findByRole("alert")).textContent).toContain("turn gone");
    cleanup();

    routeFetch({ "GET /api/desk/chats/7": () => chat([]) });
    render(<DeskChat chatId="7" />);
    expect(await screen.findByRole("button", { name: "Ask" })).toBeTruthy();
  });
});

describe("deskTurnEvents and StageList", () => {
  it("returns null when the stream closes without an end event", async () => {
    routeFetch({ "GET /api/desk/turns/5/events": () => stream(`event: stage\ndata: ${JSON.stringify(stage("search", "done", 10))}\n\n`) });
    const seen: string[] = [];
    expect(await api.deskTurnEvents(5, (s) => seen.push(s.name), new AbortController().signal)).toBeNull();
    expect(seen).toEqual(["search"]);
  });

  it("counts the running step, or the done ones, and marks failed stages", () => {
    const { unmount } = render(<StageList stages={[stage("search", "done", 1500), stage("split", "skipped"), stage("rank", "running"), stage("write", "pending")]} />);
    expect(screen.getByRole("status").textContent).toBe("Working on it · step 2 of 3");
    expect(screen.getByText("1.5 s")).toBeTruthy();
    unmount();
    render(<StageList stages={[stage("search", "done", 100), stage("check", "failed")]} />);
    expect(screen.getByRole("status").textContent).toBe("Working on it · step 1 of 2");
    expect(screen.getByText("✕")).toBeTruthy();
  });
});
