import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import { ChartSpecView } from "./ChartSpecView";
import {
  formatEur,
  formatNum,
  formatPct,
  nextSort,
  searchIssuers,
  sortIssuers,
  type MonitorResponse,
  type Sort,
  type SortKey,
} from "./format";

type Filters = { portfolio_id: string; asset_class: string; sector: string; region: string; hotspots_only: boolean };

const NO_FILTERS: Filters = { portfolio_id: "", asset_class: "", sector: "", region: "", hotspots_only: false };

const SORTABLE: [SortKey, string][] = [
  ["exposure_eur", "Exposure"],
  ["financed_emissions_ktco2e", "Financed emissions"],
  ["waci_tco2e_per_eur_m", "WACI"],
  ["composite_risk_score", "Composite"],
  ["walk_talk_gap", "Walk-talk gap"],
];

function loadMonitor(f: Filters): Promise<MonitorResponse> {
  const query = {
    portfolio_id: f.portfolio_id || undefined,
    asset_class: f.asset_class || undefined,
    sector: f.sector || undefined,
    region: f.region || undefined,
    hotspots_only: f.hotspots_only || undefined,
  };
  return typedApi.GET("/api/portfolio/monitor", { params: { query } }).then((r) => unwrap(r));
}

/** #/portfolioMonitor: EUR exposure, financed emissions, hotspots and programme gaps across portfolios
 * (spec stewardiq-portfolio-monitor-design D11). Every number comes from GET /api/portfolio/monitor. */
export function PortfolioMonitor() {
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [sort, setSort] = useState<Sort>({ key: "exposure_eur", dir: "desc" });
  const [search, setSearch] = useState("");
  const [question, setQuestion] = useState("");

  const all = useQuery({ queryKey: ["portfolio-monitor", NO_FILTERS], queryFn: () => loadMonitor(NO_FILTERS) });
  const monitor = useQuery({ queryKey: ["portfolio-monitor", filters], queryFn: () => loadMonitor(filters), placeholderData: keepPreviousData });
  const ask = useMutation({
    mutationFn: (q: string) =>
      typedApi
        .POST("/api/portfolio/ask", { body: { question: q, portfolio_ids: filters.portfolio_id ? [filters.portfolio_id] : [] } })
        .then((r) => unwrap(r)),
  });

  const data = monitor.data;
  const ledger = useMemo(() => (data ? sortIssuers(searchIssuers(data.issuers, search), sort) : []), [data, search, sort]);
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  const options = all.data;

  return (
    <div className="page pm-page">
      <h1>Portfolio Monitor</h1>
      <p className="muted">Exposure, financed emissions and engagement coverage across the latest holdings snapshots. All figures in EUR.</p>

      <div className="toolbar pm-filters">
        <label>
          Portfolio
          <select value={filters.portfolio_id} onChange={(e) => set({ portfolio_id: e.target.value })}>
            <option value="">All portfolios</option>
            {options?.portfolios.map((p) => (
              <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>
            ))}
          </select>
        </label>
        <label>
          Asset class
          <select value={filters.asset_class} onChange={(e) => set({ asset_class: e.target.value })}>
            <option value="">All</option>
            <option value="equity">Equity</option>
            <option value="fixed_income">Fixed income</option>
          </select>
        </label>
        <label>
          Sector
          <select value={filters.sector} onChange={(e) => set({ sector: e.target.value })}>
            <option value="">All</option>
            {options?.by_sector.map((s) => <option key={s.label} value={s.label}>{s.label}</option>)}
          </select>
        </label>
        <label>
          Region
          <select value={filters.region} onChange={(e) => set({ region: e.target.value })}>
            <option value="">All</option>
            {options?.by_region.map((s) => <option key={s.label} value={s.label}>{s.label}</option>)}
          </select>
        </label>
        <label className="pm-check">
          <input type="checkbox" checked={filters.hotspots_only} onChange={(e) => set({ hotspots_only: e.target.checked })} />
          Hotspots only
        </label>
      </div>

      {monitor.error && <p className="error-text" role="alert">{detailOf(monitor.error)}</p>}
      {!data && !monitor.error && <p className="muted" role="status">Loading…</p>}

      {data && (
        <>
          <div className="pm-kpis">
            <Tile label="Exposure" value={formatEur(data.kpis.exposure_eur)} />
            <Tile label="Financed emissions" value={`${formatNum(data.kpis.financed_emissions_ktco2e)} ktCO2e`} />
            <Tile
              label="WACI"
              value={data.kpis.waci_tco2e_per_eur_m === null || data.kpis.waci_tco2e_per_eur_m === undefined ? "–" : `${formatNum(data.kpis.waci_tco2e_per_eur_m)} tCO2e/EUR m`}
              note={`Coverage ${formatPct(data.kpis.waci_coverage_pct)}`}
            />
            <Tile label="Issuers" value={String(data.kpis.issuer_count)} />
            <Tile label="Hotspots" value={String(data.kpis.hotspot_count)} />
            <Tile label="Engaged exposure" value={formatPct(data.kpis.engaged_exposure_pct)} />
          </div>

          {data.issuers.length === 0 ? (
            <p className="card muted" role="status">
              {options && options.issuers.length > 0 ? "No issuers match these filters." : "No registry-linked holdings yet."}
            </p>
          ) : (
            <>
              <div className="pm-charts">
                {data.charts.map((c) => <ChartSpecView key={c.chart_id} spec={c} />)}
              </div>

              <h2>Programme gaps</h2>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr><th>Programme</th><th>Assessed</th><th>Flagged</th><th>Avg gap</th></tr>
                  </thead>
                  <tbody>
                    {data.programme_gaps.map((g) => (
                      <tr key={g.programme_id}>
                        <td>{g.label}</td>
                        <td>{g.assessed_issuers}</td>
                        <td>{g.flagged_issuers}</td>
                        <td>{formatNum(g.avg_gap_score)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h2>Issuers</h2>
              <input
                type="search"
                className="pm-search"
                aria-label="Search issuers"
                placeholder="Search issuers"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <div className="table-wrap pm-ledger">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Issuer</th>
                      <th>Sector</th>
                      <th>Region</th>
                      {SORTABLE.map(([key, label]) => (
                        <th key={key} aria-sort={sort.key === key ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}>
                          <button type="button" className="link-button" onClick={() => setSort((s) => nextSort(s, key))}>
                            {label}
                            {sort.key === key ? (sort.dir === "desc" ? " ↓" : " ↑") : ""}
                          </button>
                        </th>
                      ))}
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.map((i) => (
                      <tr key={i.company_id}>
                        <td><a href={`#/companies/${encodeURIComponent(i.company_id)}`}>{i.issuer_name}</a></td>
                        <td>{i.sector}</td>
                        <td>{i.region}</td>
                        <td>{formatEur(i.exposure_eur)}</td>
                        <td>{formatNum(i.financed_emissions_ktco2e)}</td>
                        <td>{formatNum(i.waci_tco2e_per_eur_m)}</td>
                        <td>{formatNum(i.composite_risk_score)}</td>
                        <td>{formatNum(i.walk_talk_gap)}</td>
                        <td>
                          <span className="pm-status">
                            {i.is_hotspot && <span className="badge badge-low">Hotspot</span>}
                            {i.active_engagement_id && <span className="badge badge-high">Engaged</span>}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}

      <section className="card pm-ask">
        <h2>Ask the portfolio</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (question.trim()) ask.mutate(question.trim());
          }}
        >
          <input aria-label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="e.g. What is our exposure by sector?" />
          <button type="submit" disabled={ask.isPending || !question.trim()}>{ask.isPending ? "Asking…" : "Ask"}</button>
        </form>
        {ask.error && <p className="error-text" role="alert">{detailOf(ask.error)}</p>}
        {ask.data && (
          <>
            <p>{ask.data.answer_text || ask.data.clarification_needed}</p>
            {ask.data.chart_spec && <ChartSpecView spec={ask.data.chart_spec} />}
          </>
        )}
      </section>
    </div>
  );
}

/** The response's `detail`, without the `<status>: ` prefix `unwrap` adds. */
function detailOf(error: unknown): string {
  return (error as Error).message.replace(/^\d{3}: /, "");
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="metric-tile">
      <span className="metric-tile-label">{label}</span>
      <span className="metric-tile-value">{value}</span>
      {note && <span className="metric-tile-source">{note}</span>}
    </div>
  );
}
