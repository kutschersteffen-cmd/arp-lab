import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { CompanyRiskFactors } from "../../types";
import { riskMeta, themeLabel, themeOptions } from "./riskFactors";

const LIMIT = 10;

/** The 10-K's Item 1A risks (`arp risk-view import`), below Transition. Renders nothing once loaded without risks. */
export function RiskFactorsSection({ companyRef, onOpenTrail }: { companyRef: string; onOpenTrail: (factId: number, el: HTMLElement) => void }) {
  const [data, setData] = useState<CompanyRiskFactors | null>(null);
  const [error, setError] = useState("");
  const [theme, setTheme] = useState("");
  const [all, setAll] = useState(false);

  useEffect(() => {
    api.getCompanyRiskFactors(companyRef).then(setData, (err: Error) => setError(err.message));
  }, [companyRef]);

  if (data && !data.risks?.length) return null;  // also when an older or mocked response lacks `risks`
  const matching = data ? data.risks.filter((r) => !theme || r.theme === theme) : [];
  const shown = all ? matching : matching.slice(0, LIMIT);
  return (
    <section className="page-body risk-factors" aria-labelledby="risk-factors-heading">
      <h2 id="risk-factors-heading">Risk factors</h2>
      {error && <p className="error-text" role="alert">{error}</p>}
      {!data && !error && <p className="muted" role="status">Loading…</p>}
      {data && (
        <>
          <p className="muted company-meta">{riskMeta(data)}</p>
          {data.filing?.source_url && (
            <p><a className="button-link secondary" href={data.filing.source_url} target="_blank" rel="noopener">Open 10-K on sec.gov</a></p>
          )}
          <form className="inline-fields company-filters" onSubmit={(e) => e.preventDefault()}>
            <label className="field-label inline-label">
              Theme
              <select value={theme} onChange={(e) => { setTheme(e.target.value); setAll(false); }}>
                <option value="">All themes ({data.risks.length})</option>
                {themeOptions(data.risks).map((t) => <option key={t.key} value={t.key}>{t.label} ({t.count})</option>)}
              </select>
            </label>
          </form>
          <ol className="risk-list">
            {shown.map((r) => (
              <li key={r.fact_id}>
                <p className="risk-heading">“{r.heading}”</p>
                <div className="risk-meta-row">
                  <p className="muted risk-theme">{r.category ? `${themeLabel(r.theme)} · ${r.category}` : themeLabel(r.theme)}</p>
                  <button type="button" className="secondary" aria-label={`Trail of risk ${r.risk_id}`} onClick={(e) => onOpenTrail(r.fact_id, e.currentTarget)}>
                    Trail
                  </button>
                </div>
                {r.mitigations.map((mt) => (
                  <p key={mt.fact_id} className="risk-mitigation">Mitigation: “{mt.quote}”</p>
                ))}
              </li>
            ))}
          </ol>
          {shown.length < matching.length && (
            <button type="button" className="secondary risk-show-all" onClick={() => setAll(true)}>Show all {matching.length} risks</button>
          )}
        </>
      )}
    </section>
  );
}
