import { Fragment, useEffect, useState } from "react";
import { api } from "../api/client";
import { activatable } from "../lib/activatable";
import type { RiskResults } from "../types";

type Label = RiskResults["results"][number]["label"];

// Chip and Exposure wording, in the order the chips show (spec theme-risk-mode, slice 4).
const LABELS: [Label, string][] = [
  ["exposed_disclosed", "Disclosed"],
  ["exposed_undisclosed", "Not disclosed"],
  ["not_exposed", "Not exposed"],
  ["not_assessed", "Not assessed"],
];
const LABEL_TEXT = Object.fromEntries(LABELS) as Record<Label, string>;
const MITIGATION_TEXT = { stated: "stated", none_stated: "none" } as const;

/** The Risk exposure region of a risk theme run (the caller renders it only for those). */
/** `results` is the run's results as last loaded: when they change (run finished, Refresh results), risk is fetched again. */
export function ThemeRiskRegion({ runId, results }: { runId: string; results: unknown }) {
  const [risk, setRisk] = useState<RiskResults | "error" | null>(null);
  const [only, setOnly] = useState<Label | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  useEffect(() => {
    setRisk(null);
    setOnly(null);
    setExpanded(null);
  }, [runId]);

  useEffect(() => {
    let current = true;
    api.getThemeRisk(runId).then(
      (r) => current && setRisk(r),
      () => current && setRisk("error"),
    );
    return () => {
      current = false;
    };
  }, [runId, results]);

  const data = risk && risk !== "error" ? risk : null;
  // A refresh can drop the chosen label's count to 0, which removes its chip: then show all rows.
  const active = data && only && data.counts[only] > 0 ? only : null;
  const rows = data ? data.results.filter((r) => !active || r.label === active) : [];

  return (
    <section className="card risk-exposure" aria-labelledby="risk-exposure-heading">
      <h2 id="risk-exposure-heading">Risk exposure</h2>
      {risk === null && <p className="muted">Loading…</p>}
      {risk === "error" && <p className="error-text">Risk results could not be loaded.</p>}
      {risk && risk !== "error" && risk.results.length === 0 && <p className="muted">No companies assessed yet.</p>}
      {risk && risk !== "error" && risk.results.length > 0 && (
        <>
          <div role="group" aria-label="Filter by exposure" className="filter-chips risk-filter">
            {LABELS.filter(([k]) => risk.counts[k] > 0).map(([k, text]) => (
              <button key={k} type="button" className="filter-chip" aria-pressed={active === k} onClick={() => setOnly(active === k ? null : k)}>
                {`${text} ${risk.counts[k]}`}
              </button>
            ))}
          </div>
          <p className="help-text">“Not disclosed” means the company does not name the risk, but its documents show it is exposed.</p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>Exposure</th>
                  <th>Channels</th>
                  <th>Mitigation</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const open = expanded === r.company_id;
                  const d = r.disclosure;
                  return (
                    <Fragment key={r.company_id}>
                      <tr {...activatable(() => setExpanded(open ? null : r.company_id), open)} className="clickable-row">
                        <td>{r.name}</td>
                        <td>{r.label === "exposed_undisclosed" ? <span className="badge badge-mid">{LABEL_TEXT[r.label]}</span> : LABEL_TEXT[r.label]}</td>
                        <td>{r.channels.length ? r.channels.join(", ") : "–"}</td>
                        <td>{r.mitigation ? MITIGATION_TEXT[r.mitigation] : "–"}</td>
                      </tr>
                      {open && (
                        <tr>
                          <td colSpan={4} className="detail-cell">
                            {d ? (
                              <>
                                <p>Named as a risk: “{d.quote}”</p>
                                <p className="muted">
                                  Found in: {d.where === "document" ? "document text" : "risk section"}
                                  {d.page != null && `, page ${d.page}`}
                                </p>
                                {(r.mitigation_quotes ?? []).map((q, i) => (
                                  <p key={i}>Stated mitigation: “{q}”</p>
                                ))}
                              </>
                            ) : (
                              <p>Not named as a risk in the documents checked.</p>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
