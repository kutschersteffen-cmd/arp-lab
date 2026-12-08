// Research Desk target state (spec rd-lab-target-state, slice 3): chat list, answer table, copy, try chips, universe picker.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { DeskStart } from "../src/pages/desk/DeskStart";
import { DeskChat } from "../src/pages/desk/DeskChat";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function routeFetch(routes: Record<string, (url: string) => unknown>) {
  const calls: { key: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const u = new URL(url, "http://x");
    const key = `${init.method ?? "GET"} ${u.pathname}${u.search}`;
    calls.push({ key, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 500);
    const out = hit[1](url);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

const chats = [
  { id: 3, title: "Older chat", turns: 1, updated_at: "2026-11-05T12:00:00Z" },
  { id: 7, title: "Acme margins", turns: 2, updated_at: "2026-11-29T12:00:00Z" },
];

const turn = {
  id: 2, chat_id: 7, question: "Margin?", mode: "quick", status: "done", error: null, created_at: "2026-01-01T00:00:00Z",
  stages: [],
  sources: [
    { n: 1, kind: "report", company_name: "Acme", filename: "acme.pdf", text: "Margin was 12%.", used: true },
    { n: 2, kind: "report", company_name: "Beta", filename: "beta.pdf", text: "x", used: true },
    { n: 3, kind: "report", company_name: "Gamma", filename: "g.pdf", text: "y", used: false },
    { n: 4, kind: "report", company_name: "Delta", filename: "d.pdf", text: "z", used: false },
    { n: 5, kind: "report", company_name: "Eps", filename: "e.pdf", text: "w", used: false },
  ],
  answer: {
    sentences: [
      { n: 1, text: "Acme's margin was 12%.", status: "found", calculation: null, citations: [{ source: 1, quote: "Margin was 12%.", grounded: true, page: 4 }] },
      { n: 2, text: "Beta grew 5%.", status: "calculated", calculation: null, citations: [{ source: 2, quote: "grew", grounded: false, page: null }] },
      { n: 3, text: "Costs are unclear.", status: "to_check", calculation: null, citations: [] },
    ],
    calculations: [],
    check: { found: 1, calculated: 1, to_check: 1 },
  },
};

const chatRoutes = {
  "GET /api/desk/chats": () => chats,
  "GET /api/desk/chats/7": () => ({ id: 7, title: "Acme margins", created_at: "2026-01-01T00:00:00Z", scope: [],
    turns: [{ id: 2, question: "Margin?", status: "done", mode: "quick", created_at: "2026-01-01T00:00:00Z" }] }),
  "GET /api/desk/turns/2": () => turn,
  "GET /api/outputs*": () => ({ outputs: [] }),
};

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("chat list", () => {
  it("counts the chats, dates them and marks the open one (AC-36, AC-37, AC-38)", async () => {
    routeFetch(chatRoutes);
    render(<DeskChat chatId="7" />);
    const nav = await screen.findByRole("navigation", { name: "Chats" });
    expect(await within(nav).findByRole("heading", { name: "Chats (2)" })).toBeTruthy();
    const older = within(nav).getByRole("link", { name: /^Older chat/ });
    expect(older.textContent).toMatch(/^Older chat\d{1,2} Nov$/);
    expect(older.getAttribute("aria-current")).toBeNull();
    expect(within(nav).getByRole("link", { name: /^Acme margins/ }).getAttribute("aria-current")).toBe("page");
    expect(within(nav).getByRole("link", { name: "New chat" })).toHaveProperty("hash", "#/argus/desk");
  });

  it("says so when there are no chats (AC-39)", async () => {
    routeFetch({ "GET /api/desk/chats": () => [], "GET /api/desk/companies*": () => ({ items: [], total: 0 }), "GET /api/outputs*": () => ({ outputs: [] }) });
    render(<DeskStart />);
    const nav = screen.getByRole("navigation", { name: "Chats" });
    expect(await within(nav).findByRole("heading", { name: "Chats (0)" })).toBeTruthy();
    expect(screen.getAllByText("No chats yet.")).toHaveLength(1);
  });

  it("keeps the page when the list fetch fails (AC-72)", async () => {
    const calls = routeFetch({ ...chatRoutes, "GET /api/desk/chats": () => json({ detail: "forbidden" }, 403) });
    render(<DeskChat chatId="7" />);
    const nav = await screen.findByRole("navigation", { name: "Chats" });
    await screen.findByRole("table", { name: "Answer figures" });
    await waitFor(() => expect(calls.some((c) => c.key === "GET /api/desk/chats")).toBe(true));
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); // the rejection has been handled
    expect(within(nav).getByRole("heading").textContent).toBe("Chats");
    expect(within(nav).getByRole("link", { name: "New chat" })).toBeTruthy();
    expect(within(nav).queryByText("No chats yet.")).toBeNull();
    expect(within(nav).queryAllByRole("link")).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("answer", () => {
  it("shows the figures table between the lead and the first paragraph (AC-71)", async () => {
    routeFetch(chatRoutes);
    render(<DeskChat chatId="7" />);
    const table = await screen.findByRole("table", { name: "Answer figures" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Company", "Statement", "Source", "Check"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    const lead = document.querySelector(".desk-lead")!;
    const first = document.querySelector(".desk-sentence")!;
    expect(lead.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(table.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("copies the answer with its sources, then says Copied (AC-46)", async () => {
    routeFetch(chatRoutes);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "Copy answer with sources" }));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith("Acme's margin was 12%. [1]\n\nBeta grew 5%. [2]\n\nCosts are unclear.\n\n[1] Acme · acme.pdf\n[2] Beta · beta.pdf");
  });

  it("says Copy failed when the clipboard refuses (AC-47)", async () => {
    routeFetch(chatRoutes);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error("no")) } });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "Copy answer with sources" }));
    expect(await screen.findByRole("button", { name: "Copy failed" })).toBeTruthy();
  });

  it("goes back to the button after two seconds", async () => {
    routeFetch(chatRoutes);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    render(<DeskChat chatId="7" />);
    const button = await screen.findByRole("button", { name: "Copy answer with sources" });
    vi.useFakeTimers();
    await act(async () => { fireEvent.click(button); });
    expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy();
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getByRole("button", { name: "Copy answer with sources" })).toBeTruthy();
  });

  it("still opens the citation panel beside the chat list (AC-48)", async () => {
    routeFetch(chatRoutes);
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "1" }));
    expect(screen.getByRole("dialog", { name: "Source 1" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Chats" })).toBeTruthy();
  });

  it("lists every figure with its check in how it was found (AC-79)", async () => {
    routeFetch(chatRoutes);
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("link", { name: "How was this found?" }));
    const heading = screen.getByRole("heading", { name: "Every figure, checked" });
    const items = heading.nextElementSibling!.querySelectorAll("li");
    expect([...items].map((li) => li.querySelector(".desk-pill")!.textContent)).toEqual(["found in source", "calculated", "to check"]);
    expect(screen.getByText("5 passages found · 2 cited")).toBeTruthy();
  });
});

describe("start page", () => {
  const startRoutes = { ...chatRoutes, "GET /api/desk/companies*": () => ({ items: [], total: 0 }) };

  it("fills the ask box from a try chip without sending (AC-76, AC-77)", async () => {
    const calls = routeFetch(startRoutes);
    render(<DeskStart />);
    const chips = ["Which utilities name a coal exit year?", "Compare green capex share 2024 vs 2025", "Who mentions hydrogen DRI?"];
    for (const t of chips) expect(screen.getByRole("button", { name: t })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Who mentions hydrogen DRI?" }));
    const input = screen.getByRole("textbox", { name: "Ask anything about the companies you pick" }) as HTMLInputElement;
    expect(input.value).toBe("Who mentions hydrogen DRI?");
    expect(document.activeElement).toBe(input);
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: chips[0] }));
    expect(input.value).toBe(chips[0]);
  });

  it("adds a saved universe as a scope chip and sends it (AC-78)", async () => {
    const calls = routeFetch({
      ...startRoutes,
      "GET /api/outputs*": () => ({ outputs: [{ kind: "universe", id: "_universes/eu.csv", name: "eu listed", version: null, as_of: null, status: "saved", by: null, used_by: [] }] }),
      "POST /api/desk/chats": () => ({ id: 9 }),
      "PUT /api/desk/chats/9/scope": () => ({ scope: [] }),
      "POST /api/desk/chats/9/turns": () => ({ turn_id: 1, chat_id: 9 }),
    });
    render(<DeskStart />);
    const select = (await screen.findByRole("combobox", { name: "Pick a saved universe" })) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    fireEvent.change(select, { target: { value: "_universes/eu.csv" } });
    expect(screen.getByText("eu listed", { selector: ".desk-chip" })).toBeTruthy();
    expect(select.value).toBe("");
    fireEvent.change(screen.getByRole("textbox", { name: "Ask anything about the companies you pick" }), { target: { value: "q" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(calls.some((c) => c.key === "POST /api/desk/chats/9/turns")).toBe(true));
    expect(calls.find((c) => c.key === "PUT /api/desk/chats/9/scope")?.body).toEqual({ items: [{ kind: "universe", ref: "_universes/eu.csv" }] });
  });

  it("offers the same picker on the chat page", async () => {
    routeFetch({ ...chatRoutes, "GET /api/outputs*": () => ({ outputs: [{ kind: "universe", id: "u1", name: "eu listed", version: null, as_of: null, status: "saved", by: null, used_by: [] }] }) });
    render(<DeskChat chatId="7" />);
    const select = (await screen.findByRole("combobox", { name: "Pick a saved universe" })) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    fireEvent.change(select, { target: { value: "u1" } });
    expect(screen.getByText("eu listed", { selector: ".desk-chip" })).toBeTruthy();
  });
});

describe("page head", () => {
  it("shows the R&D Lab drawing before the title on the start page and the chat page (AC-65)", async () => {
    routeFetch({ ...chatRoutes, "GET /api/desk/companies*": () => ({ items: [], total: 0 }) });
    const { unmount } = render(<DeskStart />);
    for (const _ of [0, 1]) {
      const h1 = await screen.findByRole("heading", { level: 1, name: "Research Desk" });
      const drawings = document.querySelectorAll('[data-workspace-drawing="rdLab"]');
      expect(drawings).toHaveLength(1);
      expect(drawings[0].compareDocumentPosition(h1) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      if (_ === 0) { unmount(); render(<DeskChat chatId="7" />); }
    }
  });
});
