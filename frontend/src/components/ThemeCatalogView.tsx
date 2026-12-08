import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { errorDetail } from "../lib/themeLayers";
import type { S } from "../types";

type CatalogStatus = S["CatalogStatus"];
const STATUSES: CatalogStatus[] = ["candidate", "drafted", "failed", "merged"];

/** The theme catalog (spec theme-catalog, slice 6): the candidates with a status filter, and the EXIOBASE sectors no taxonomy covers yet. */
export function ThemeCatalogView() {
  const [status, setStatus] = useState<CatalogStatus | "">("");
  const candidates = useQuery({
    queryKey: ["theme-catalog", status],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-catalog", { params: { query: { status: status || undefined } } })).candidates,
    placeholderData: keepPreviousData, // the table stays while a new filter loads
  });
  const gaps = useQuery({
    queryKey: ["theme-catalog", "gaps"],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-catalog/gaps")),
  });

  return (
    <>
      <section className="card">
        <h2>Theme candidates</h2>
        <label className="field-label">
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as CatalogStatus | "")}>
            <option value="">All</option>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        {candidates.isError && <p className="error-text" role="alert">The catalog could not be loaded: {errorDetail(candidates.error)}</p>}
        {candidates.isPending && <p className="muted" role="status">Loading the catalog…</p>}
        {candidates.data?.length === 0 && <p className="help-text">No candidates yet. Import some with <code>arp theme-catalog import --seed</code>.</p>}
        {candidates.data && candidates.data.length > 0 && (
          <div className="table-wrap">
            <table className="data-table stack-on-phone">
              <thead>
                <tr><th>Name</th><th>Status</th><th>Sources</th><th></th></tr>
              </thead>
              <tbody>
                {candidates.data.map((c) => (
                  <tr key={c.candidate_id}>
                    <td data-label="Name">{c.name}</td>
                    <td data-label="Status"><span className="status-dot" data-state={c.status}>{c.status}</span></td>
                    <td data-label="Sources">{c.sources.length}</td>
                    <td>
                      {c.status === "drafted" && c.taxonomy_id && (
                        <a href={`#/taxonomy/open/${encodeURIComponent(c.taxonomy_id)}`} aria-label={`Open taxonomy ${c.name}`}>Open taxonomy</a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Sectors no taxonomy covers yet</h2>
        {gaps.isError && <p className="error-text" role="alert">The sector gaps could not be loaded: {errorDetail(gaps.error)}</p>}
        {gaps.isPending && <p className="muted" role="status">Loading the sector gaps…</p>}
        {gaps.data && (
          <>
            <ul className="plain-list" aria-label="Uncovered sectors">
              {gaps.data.uncovered.map((u) => (
                <li key={u.sector}>{u.sector} <span className="muted">NACE {u.nace2_codes.join(", ")}</span></li>
              ))}
            </ul>
            <p className="status-text">{gaps.data.covered} of {gaps.data.total} sectors covered</p>
          </>
        )}
      </section>
    </>
  );
}
