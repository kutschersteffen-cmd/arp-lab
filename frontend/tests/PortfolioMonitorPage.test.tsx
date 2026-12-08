import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ChartSpec, Issuer, MonitorResponse } from "../src/features/stewardiq/portfolio-monitor/format";

const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: api,
  unwrap: (r: { data?: unknown; error?: { detail?: string } }) => {
    if (r.error) throw new Error(`422: ${r.error.detail}`);
    return r.data;
  },
}));

import { PortfolioMonitor } from "../src/features/stewardiq/portfolio-monitor/PortfolioMonitor";
import { ChartSpecView } from "../src/features/stewardiq/portfolio-monitor/ChartSpecView";

const issuer = (name: string, exposure: number, extra: Partial<Issuer> = {}): Issuer =>
  ({
    company_id: name.toLowerCase(),
    issuer_name: name,
    sector: "Utilities",
    region: "DE",
    exposure_eur: exposure,
    equity_eur: exposure,
    fixed_income_eur: 0,
    portfolios_holding: 1,
    portfolio_ids: ["p1"],
    waci_tco2e_per_eur_m: 10,
    financed_emissions_ktco2e: 1,
    walk_talk_gap: 0,
    composite_risk_score: 50,
    active_engagement_id: null,
    is_hotspot: false,
    programme_gaps: {},
    ...extra,
  }) as Issuer;

const chart: ChartSpec = {
  chart_id: "exposure_by_sector",
  chart_type: "bar",
  title: "Exposure by Sector",
  subtitle: "As of 2026-10-31 · Currency: EUR",
  currency: "EUR",
  metric: "exposure_eur",
  group_by: "sector",
  unit: "EUR",
  as_of_date: "2026-10-31",
  coverage_pct: null,
  cli_command: "arp portfolio chart --type bar --group-by sector --metric exposure_eur --top 10",
  data: [{ label: "Utilities", value: 300 }, { label: "Energy", value: 100, cumulative_pct: 100 }],
} as ChartSpec;

function monitor(issuers: Issuer[]): MonitorResponse {
  return {
    kpis: {
      exposure_eur: 300, equity_eur: 300, fixed_income_eur: 0, financed_emissions_ktco2e: 2,
      waci_tco2e_per_eur_m: issuers.length ? 10 : null, waci_coverage_pct: 100, issuer_count: issuers.length,
      hotspot_count: 1, engaged_exposure_pct: 50,
    },
    by_sector: [{ label: "Utilities", exposure_eur: 300, weight_pct: 100, financed_emissions_ktco2e: 2, issuer_count: 2 }],
    by_region: [{ label: "DE", exposure_eur: 300, weight_pct: 100, financed_emissions_ktco2e: 2, issuer_count: 2 }],
    programme_gaps: [{ programme_id: "climate", label: "Climate", assessed_issuers: 2, flagged_issuers: 1, avg_gap_score: 40 }],
    portfolios: [{ portfolio_id: "p1", name: "Fund One" }],
    charts: issuers.length ? [chart] : [],
    issuers,
  } as unknown as MonitorResponse;
}

const ISSUERS = [
  issuer("Alpha", 200, { is_hotspot: true, active_engagement_id: "e1", composite_risk_score: 80 }),
  issuer("Beta", 100, { composite_risk_score: null }),
];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <PortfolioMonitor />
    </QueryClientProvider>,
  );
}

const names = () => screen.getAllByRole("row").slice(1).map((r) => within(r).queryAllByRole("link")[0]?.textContent).filter(Boolean);

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("PortfolioMonitor page", () => {
  it("shows KPIs, charts, gaps and a sortable, searchable ledger", async () => {
    api.GET.mockImplementation(() => Promise.resolve({ data: monitor(ISSUERS) }));
    renderPage();
    expect(await screen.findByRole("link", { name: "Alpha" })).toBeTruthy();
    expect(screen.getByText("Hotspot")).toBeTruthy();
    expect(screen.getByText("Engaged")).toBeTruthy();
    expect(screen.getByText("Climate")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Exposure by Sector" })).toBeTruthy();
    expect(names()).toEqual(["Alpha", "Beta"]);

    fireEvent.click(screen.getByRole("button", { name: /^Exposure/ }));
    expect(names()).toEqual(["Beta", "Alpha"]);

    fireEvent.change(screen.getByRole("searchbox", { name: "Search issuers" }), { target: { value: "bet" } });
    expect(names()).toEqual(["Beta"]);
  });

  it("sends filters and says when they match nothing", async () => {
    api.GET.mockImplementation((_path: string, opts: { params: { query: Record<string, unknown> } }) =>
      Promise.resolve({ data: monitor(opts.params.query.sector ? [] : ISSUERS) }),
    );
    renderPage();
    await screen.findByRole("link", { name: "Alpha" });
    fireEvent.change(screen.getByRole("combobox", { name: "Portfolio" }), { target: { value: "p1" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Asset class" }), { target: { value: "equity" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Region" }), { target: { value: "DE" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Hotspots only" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Sector" }), { target: { value: "Utilities" } });
    expect(await screen.findByText("No issuers match these filters.")).toBeTruthy();
    expect(api.GET).toHaveBeenLastCalledWith("/api/portfolio/monitor", {
      params: { query: { portfolio_id: "p1", asset_class: "equity", sector: "Utilities", region: "DE", hotspots_only: true } },
    });
  });

  it("says no registry-linked holdings on an empty stack and shows errors without the status", async () => {
    api.GET.mockResolvedValue({ data: monitor([]) });
    renderPage();
    expect(await screen.findByText("No registry-linked holdings yet.")).toBeTruthy();
    cleanup();
    api.GET.mockResolvedValue({ error: { detail: "Unknown portfolio" } });
    renderPage();
    expect((await screen.findByRole("alert")).textContent).toBe("Unknown portfolio");
  });

  it("asks the portfolio and shows the answer with its chart", async () => {
    api.GET.mockResolvedValue({ data: monitor(ISSUERS) });
    api.POST.mockResolvedValue({ data: { answer_text: "Exposure is EUR 300.", chart_spec: { ...chart, title: "Ask chart" } } });
    renderPage();
    await screen.findByRole("link", { name: "Alpha" });
    fireEvent.change(screen.getByRole("textbox", { name: "Question" }), { target: { value: " exposure by sector " } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("Exposure is EUR 300.")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Ask chart" })).toBeTruthy();
    expect(api.POST).toHaveBeenCalledWith("/api/portfolio/ask", { body: { question: "exposure by sector", portfolio_ids: [] } });
  });
});

describe("ChartSpecView", () => {
  it("renders bars, cumulative share and copies the CLI command", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<ChartSpecView spec={chart} />);
    expect(screen.getByText("Utilities")).toBeTruthy();
    expect(screen.getByText(/cum\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(chart.cli_command);
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    vi.unstubAllGlobals();
  });

  it("says when there is no data", () => {
    render(<ChartSpecView spec={{ ...chart, data: [], cli_command: null } as ChartSpec} />);
    expect(screen.getByText("No data for this selection.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull();
  });
});
