// Research Desk slice 3 (spec research-desk-wave1): saved rows as sources and the saved company data panel.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { DeskStart } from "../src/pages/desk/DeskStart";
import { DeskChat } from "../src/pages/desk/DeskChat";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function routeFetch(routes: Record<string, (url: string) => unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const u = new URL(url, "http://x");
    const key = `${init.method ?? "GET"} ${u.pathname}${u.search}`;
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 500);
    const out = hit[1](url);
    return out instanceof Response ? out : json(out);
  }));
}

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const savedTurn = {
  id: 2, chat_id: 7, question: "Capex?", mode: "quick", status: "done", error: null, created_at: "2026-01-01T00:00:00Z",
  stages: [],
  sources: [
    { n: 1, kind: "review_value", company_id: "acme", company_name: "Acme Power", run_id: "r1", text: "Acme · capex · 6400 EUR m", used: true },
    { n: 2, kind: "xbrl_fact", company_id: "acme", company_name: "Acme Power", form: "10-K", filed: "2026-02-01", text: "Capex · FY2025 · 6400000000 USD", used: true },
  ],
  answer: {
    sentences: [{ n: 1, text: "Capex was EUR 6,400 million.", status: "found", calculation: null, citations: [
      { source: 1, quote: "6400 EUR m", grounded: true, page: null, source_kind: "review_value" },
      { source: 2, quote: "6400000000 USD", grounded: true, page: null, source_kind: "xbrl_fact" },
    ] }],
    calculations: [],
    check: { found: 1, calculated: 0, to_check: 0 },
  },
};

describe("DeskChat saved sources", () => {
  it("labels reviewed values and XBRL facts in the panel and in how it was found", async () => {
    routeFetch({
      "GET /api/desk/chats/7": () => ({ id: 7, title: "Acme", created_at: "2026-01-01T00:00:00Z", scope: [],
        turns: [{ id: 2, question: "Capex?", status: "done", mode: "quick", created_at: "2026-01-01T00:00:00Z" }] }),
      "GET /api/desk/turns/2": () => savedTurn,
    });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "1 Reviewed value" }));
    const first = screen.getByRole("dialog", { name: "Source 1" });
    expect(within(first).getByText("Run r1")).toBeTruthy();
    expect(within(first).getByText("Reviewed value")).toBeTruthy();
    fireEvent.click(within(first).getByRole("button", { name: "Source 2 →" }));
    const second = screen.getByRole("dialog", { name: "Source 2" });
    expect(within(second).getByText("10-K filed 2026-02-01")).toBeTruthy();
    expect(within(second).getByText("XBRL fact")).toBeTruthy();
    fireEvent.click(within(second).getByRole("button", { name: "Close" }));

    fireEvent.click(screen.getByRole("link", { name: "How was this found?" }));
    expect(screen.getByText("Acme Power · Reviewed value")).toBeTruthy();
    expect(screen.getByText("Acme Power · XBRL fact")).toBeTruthy();
  });
});

describe("DeskStart saved company data", () => {
  it("lists counts, ticks a company into the scope and unticks it", async () => {
    routeFetch({
      "GET /api/desk/chats": () => [],
      "GET /api/desk/companies*": () => ({ total: 2, items: [
        { company_id: "acme", name: "Acme Power", reports: 2, reviewed_values: 36, xbrl_first_year: 2019, xbrl_last_year: 2025 },
        { company_id: "beta", name: "Beta Grid", reports: 1, reviewed_values: 0, xbrl_first_year: null, xbrl_last_year: null },
      ] }),
    });
    render(<DeskStart />);
    const panel = screen.getByRole("region", { name: "Saved company data" });
    expect(await within(panel).findByText("2 reports · 36 reviewed values · XBRL facts 2019–2025")).toBeTruthy();
    expect(within(panel).getByText("1 reports · 0 reviewed values")).toBeTruthy();
    const box = within(panel).getByRole("checkbox", { name: "Acme Power" }) as HTMLInputElement;
    fireEvent.click(box);
    expect(box.checked).toBe(true);
    expect(screen.getByText("Acme Power", { selector: ".desk-chip" })).toBeTruthy();
    fireEvent.click(box);
    expect(box.checked).toBe(false);
    expect(screen.queryByText("Acme Power", { selector: ".desk-chip" })).toBeNull();
  });

  it("says when the saved data cannot load and keeps the chat list's own error", async () => {
    routeFetch({
      "GET /api/desk/chats": () => [],
      "GET /api/desk/companies*": () => json({ detail: "down" }, 500),
    });
    render(<DeskStart />);
    expect(await screen.findByText("Saved company data could not load.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

// Spec desk-risk-factors (AC-16, AC-17).
describe("10-K risk factors in the Desk", () => {
  const risk = (url: string | null) => ({
    ...savedTurn,
    sources: [{ n: 1, kind: "risk_factor", company_id: "CVX", company_name: "Chevron Corp.", period_end: "2025-12-31", source_url: url, text: "Chevron Corp. · risk r1", used: true }],
    answer: { ...savedTurn.answer, sentences: [{ n: 1, text: "Tariffs raise costs.", status: "found", calculation: null, citations: [
      { source: 1, quote: "Tariff exposure raises our costs.", grounded: true, page: null, source_kind: "risk_factor" },
    ] }] },
  });
  const chat = () => ({ id: 7, title: "Risks", created_at: "2026-01-01T00:00:00Z", scope: [],
    turns: [{ id: 2, question: "Tariffs?", status: "done", mode: "quick", created_at: "2026-01-01T00:00:00Z" }] });

  it("labels a risk source and links to the 10-K only when there is a URL", async () => {
    const url = "https://www.sec.gov/x/cvx-20251231.htm";
    routeFetch({ "GET /api/desk/chats/7": chat, "GET /api/desk/turns/2": () => risk(url) });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "1 10-K risk factor" }));
    const panel = screen.getByRole("dialog", { name: "Source 1" });
    expect(within(panel).getByText("10-K 2025-12-31")).toBeTruthy();
    expect(within(panel).getByText("10-K risk factor")).toBeTruthy();
    const link = within(panel).getByRole("link", { name: "Open the 10-K" });
    expect([link.getAttribute("href"), link.getAttribute("target"), link.getAttribute("rel")]).toEqual([url, "_blank", "noreferrer"]);
    cleanup();
    routeFetch({ "GET /api/desk/chats/7": chat, "GET /api/desk/turns/2": () => risk(null) });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "1 10-K risk factor" }));
    expect(screen.queryByRole("link", { name: "Open the 10-K" })).toBeNull();
  });

  it("counts risks, adds every company that has them and offers the tariff question", async () => {
    routeFetch({
      "GET /api/desk/chats": () => [],
      "GET /api/desk/companies*": () => ({ total: 2, items: [
        { company_id: "CVX", name: "Chevron Corp.", reports: 0, reviewed_values: 0, risk_factors: 3, xbrl_first_year: null, xbrl_last_year: null },
        { company_id: "beta", name: "Beta Grid", reports: 1, reviewed_values: 0, risk_factors: 0, xbrl_first_year: null, xbrl_last_year: null },
      ] }),
    });
    render(<DeskStart />);
    const panel = screen.getByRole("region", { name: "Saved company data" });
    expect(await within(panel).findByText("0 reports · 0 reviewed values · 3 10-K risks")).toBeTruthy();
    expect(within(panel).getByText("1 reports · 0 reviewed values")).toBeTruthy();
    fireEvent.click(await within(panel).findByRole("button", { name: "Add all 1 companies with 10-K risks" }));
    expect(screen.getByText("Chevron Corp.", { selector: ".desk-chip" })).toBeTruthy();
    expect(screen.queryByText("Beta Grid", { selector: ".desk-chip" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Which companies name cybersecurity as a risk, and how do they mitigate it?" }));
    expect((screen.getByRole("textbox") as HTMLTextAreaElement | HTMLInputElement).value).toBe("Which companies name cybersecurity as a risk, and how do they mitigate it?");
  });
});
