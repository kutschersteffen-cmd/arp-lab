import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useNavigate } from "react-router-dom";
import Root, { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import { ErrorBoundary } from "../src/components/ErrorBoundary";
import { setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
}

function renderEntry(initialEntries: string[], extra?: React.ReactNode) {
  const client = createQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppEntry />
        {extra}
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// Stub WebGL / canvas / dialog / matchMedia / scrollTo for jsdom.
beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
  }
  if (!HTMLDialogElement.prototype.close) {
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open");
    };
  }
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const url = requestUrl(input);
      if (url.includes("/api/me")) {
        return new Response(JSON.stringify({ id: "u1", name: "Analyst", role: "analyst" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/waiting")) {
        return new Response(JSON.stringify({ total: 0, by_type: {} }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/stewardship/drafts")) {
        return new Response(JSON.stringify({ drafts: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/runs")) {
        return new Response(JSON.stringify({ runs: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/agent/plans") || url.includes("/api/agent/ask") || url.includes("/api/agent/explorations") || url.includes("/api/agent/refine")) {
        return new Response(JSON.stringify({ plans: [], threads: [], explorations: [], items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
});

afterEach(() => {
  setLeaveGuard(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function NavButton({ to, label }: { to: string; label: string }) {
  const nav = useNavigate();
  return <button onClick={() => nav(to)}>{label}</button>;
}

describe("App routing with HashRouter / MemoryRouter", () => {
  it("renders Landing on / and /welcome", () => {
    const { unmount } = renderEntry(["/"]);
    expect(document.querySelector(".app-shell-start")).toBeNull();
    unmount();

    renderEntry(["/welcome"]);
    expect(document.querySelector(".app-shell-start")).toBeNull();
  });

  it("renders the app shell and Start page on /home and unknown routes", async () => {
    renderEntry(["/home"]);
    expect(screen.getByText("Skip to content")).toBeTruthy();
    await waitFor(() => expect(document.title).toContain("Start"));
    cleanup();

    renderEntry(["/does-not-exist"]);
    await waitFor(() => expect(document.title).toContain("Start"));
  });

  it("the company routes: the list, one company's ledger, and the facts view of that company (company-data-model AC-106, AC-108)", async () => {
    renderEntry(["/companies"]);
    expect(await screen.findByRole("heading", { name: "Companies", level: 1 })).toBeTruthy();
    cleanup();

    renderEntry(["/companies/c-1/facts"]);
    expect(await screen.findByRole("heading", { name: "Facts" })).toBeTruthy();
    cleanup();

    renderEntry(["/companies/c-1"]);
    expect(await screen.findByText("← All companies")).toBeTruthy();
  });

  it("#/analyst is no page: it opens Start, and an analyst thread opens on the Agent screen (analyst-agent-lab AC-17, AC-24)", async () => {
    renderEntry(["/analyst"]);
    await waitFor(() => expect(document.title).toContain("Start"));
    cleanup();

    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    renderEntry(["/agent/analyst/brief_1"]);
    await waitFor(() => expect(document.title).toContain("Runs"));
    expect(await screen.findByRole("complementary", { name: "Stage" })).toBeTruthy();
  });

  it("redirects retired routes and legacy aliases to their target screens", async () => {
    renderEntry(["/extraction"]);
    await waitFor(() => expect(document.title).toContain("Argus"));
    cleanup();

    renderEntry(["/themeMachine"]);
    await waitFor(() => expect(document.title).toContain("R&D Lab"));
    cleanup();

    renderEntry(["/processes/extract"]);
    await waitFor(() => expect(document.title).toContain("Argus"));
  });

  it("R&D Lab pages carry Ask ARP for a user who may ask; node and sub views do not (rd-lab-target-state AC-11, AC-13)", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    for (const [path, label] of [["/taxonomy", "Ask about Taxonomies"], ["/designStrategy", "Ask about Build a thematic universe"], ["/valueChain", "Ask about Value Chain Explorer"]]) {
      renderEntry([path]);
      const input = (await screen.findByLabelText(label)) as HTMLInputElement;
      await waitFor(() => expect(input.disabled).toBe(false));
      expect(document.querySelectorAll("aside[aria-label=\"Ask ARP\"]")).toHaveLength(1);
      cleanup();
    }
    renderEntry(["/valueChain/some-node"]);
    await screen.findByRole("heading", { level: 1 });
    expect(document.querySelector("aside[aria-label=\"Ask ARP\"]")).toBeNull();
    cleanup();
    renderEntry(["/valueChain/portfolio"]);
    await screen.findByRole("heading", { name: "Portfolio" });
    expect(document.querySelector("aside[aria-label=\"Ask ARP\"]")).toBeNull();
    vi.restoreAllMocks();
  });

  it("blocks navigation when canLeave() returns false without scrolling to top", async () => {
    const guard = vi.fn(() => false);
    setLeaveGuard(guard);
    renderEntry(["/home"], <NavButton to="/rdLab" label="Go RD" />);
    await waitFor(() => expect(document.title).toContain("Start"));
    fireEvent.click(screen.getByText("Go RD"));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    expect(document.title).toContain("Start");
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("opens command palette on Ctrl+K and navigates to Agent on Ctrl+J when allowed", async () => {
    renderEntry(["/home"]);
    await waitFor(() => expect(document.title).toContain("Start"));
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByRole("dialog")).toBeTruthy();

    fireEvent.keyDown(window, { key: "j", ctrlKey: true });
    await waitFor(() => expect(document.title).toContain("Runs"));
  });

  it("mounts default Root with HashRouter cleanly", async () => {
    window.location.hash = "#/home";
    render(<Root />);
    await waitFor(() => expect(document.title).toContain("Start"));
  });

  it("clears ErrorBoundary error when resetKey changes", () => {
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    function Boom({ fail }: { fail: boolean }) {
      if (fail) throw new Error("boom");
      return <div>recovered</div>;
    }
    const { rerender } = render(
      <ErrorBoundary resetKey="a">
        <Boom fail={true} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("This screen stopped working")).toBeTruthy();
    rerender(
      <ErrorBoundary resetKey="b">
        <Boom fail={false} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("recovered")).toBeTruthy();
    errSpy.mockRestore();
  });
});

describe("Taxonomy routes (theme-catalog slice 6)", () => {
  const taxonomy = { taxonomy_id: "tax_wind", name: "Offshore wind", derivation_method: "manual", version: 1, status: "draft", ratified_by: null, source_notes: "From theme catalog tc_2", theme: { name: "Offshore wind", description: "", activities: [] } };

  beforeEach(() => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [taxonomy] } as never);
    const fallback = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = requestUrl(input);
      if (url.includes("/api/theme-catalog/gaps")) return new Response(JSON.stringify({ uncovered: [], covered: 163, total: 163 }), { status: 200, headers: { "Content-Type": "application/json" } });
      if (url.includes("/api/theme-catalog")) return new Response(JSON.stringify({ candidates: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      return fallback(input, init);
    });
  });

  it("#/taxonomy/catalog opens the Theme catalog tab", async () => {
    renderEntry(["/taxonomy/catalog"]);
    expect(await screen.findByText("163 of 163 sectors covered")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Theme catalog" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("#/taxonomy/open/<id> expands that taxonomy in the library", async () => {
    renderEntry(["/taxonomy/open/tax_wind"]);
    expect(await screen.findByText("From theme catalog tc_2")).toBeTruthy();
  });
});
