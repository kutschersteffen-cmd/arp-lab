import { usePref } from "../../lib/usePref";
import type { RailCompany } from "../../lib/argusDetail";

/** The flow's companies beside the detail, a narrow strip of tickers until opened; the choice is kept in the browser. */
export function CompanyRail({ companies, currentId, onOpen }: { companies: RailCompany[]; currentId: string; onOpen: (c: RailCompany) => void }) {
  const [expanded, setExpanded] = usePref("arp.argus.rail", false);
  const open = companies.reduce((n, c) => n + c.open, 0);
  return (
    <aside className={`company-rail${expanded ? " company-rail-open" : ""}`} aria-label="Companies">
      <button type="button" className="company-rail-toggle" aria-expanded={expanded} aria-label={expanded ? "Collapse companies" : "Expand companies"} title={`Companies · ${companies.length}`} onClick={() => setExpanded(!expanded)}>
        {expanded ? "‹" : "›"}
      </button>
      <ul>
        {companies.map((c) => (
          <li key={c.id}>
            <button type="button" className="company-rail-item" aria-current={c.id === currentId ? "true" : undefined} title={`${c.name} · ${c.open} open`} onClick={() => onOpen(c)}>
              <span className="company-rail-label">{expanded ? c.name : c.label}</span>
              {expanded && <span className="company-rail-count">{c.open > 0 ? <span className="await-text">{c.open} open</span> : "done"}</span>}
            </button>
          </li>
        ))}
      </ul>
      <p className="company-rail-total" title={`${open} open values`}><span className="await-text">{open}</span> open</p>
    </aside>
  );
}
