import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { S } from "../../../types";
import { CompanyLedgerView } from "./CompanyLedgerView";
import { PAGE, canShowMore, companyList } from "./api";
import { ledgerHref, filingText, pctText, valueText, type LedgerTab } from "./ledgerFormat";

type Row = S["CompanyListRow"];

/** The list shows the ledger beside it from this width; below it a row opens the company's own page. */
const SIDE_BY_SIDE = "(min-width: 1100px)";
const sideBySide = () => typeof window.matchMedia === "function" && window.matchMedia(SIDE_BY_SIDE).matches;

const Amount = ({ money, pct }: { money?: S["Money"] | null; pct?: number | null }) =>
  money ? (
    <span>
      <span className="mono">{valueText(money.value, money.unit)}</span> <small className="muted">FY{money.fy}</small>
      {pct != null && <small className="muted mono"> {pctText(pct)}</small>}
    </span>
  ) : <>—</>;

/** `#/companies`: companies by revenue, with name / ticker / ISIN search and a country filter. */
export function CompanyList() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [country, setCountry] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<string | null>(null);
  const [tab, setTab] = useState<LedgerTab>("profile");

  useEffect(() => {
    const t = setTimeout(() => {
      setQ(typed.trim());
      setLimit(PAGE);
    }, 250);
    return () => clearTimeout(t);
  }, [typed]);

  const filters = { q, country, limit };
  const list = useQuery({ queryKey: ["company-list", filters], queryFn: () => companyList(filters), placeholderData: keepPreviousData });
  const rows = list.data?.rows;

  function select(e: React.MouseEvent, row: Row) {
    e.preventDefault();
    if (!sideBySide()) {
      window.location.hash = ledgerHref(row.id).slice(1);
      return;
    }
    setOpen(row.id);
    setTab("profile");
  }

  return (
    <div className="page ledger-page">
      <h1>Companies</h1>
      <form className="inline-fields ledger-filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <label className="field-label inline-label">
          Search
          <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Name, ticker or ISIN" />
        </label>
        <label className="field-label inline-label">
          Country
          <select value={country} onChange={(e) => { setCountry(e.target.value); setLimit(PAGE); }}>
            <option value="">All</option>
            {(list.data?.countries ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
      </form>
      {list.isError && <p className="error-text" role="alert">{list.error.message}</p>}
      {!list.data && !list.isError && <p className="muted" role="status">Loading…</p>}
      {list.data && (
        <p className="muted" role="status">{list.data.total} {list.data.total === 1 ? "company" : "companies"}, largest revenue first</p>
      )}
      <div className={open ? "ledger-split ledger-split-open" : "ledger-split"}>
        {rows && (rows.length === 0 ? <p className="muted">No company matches.</p> : (
          <div className="ledger-list-pane">
            <div className="table-wrap">
              <table className="data-table stack-on-phone ledger-table">
                <caption className="visually-hidden">Companies by revenue</caption>
                <thead>
                  <tr><th scope="col">Company</th><th scope="col">Revenue</th><th scope="col">Top segment</th><th scope="col">Capex</th><th scope="col">R&amp;D</th></tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} aria-current={r.id === open ? "true" : undefined} onClick={(e) => select(e, r)}>
                      <td data-label="Company">
                        <span>
                          <a href={ledgerHref(r.id)}>{r.name}</a>
                          <br />
                          <small className="muted mono">{[r.ticker, r.country, r.latest_filing && filingText(r.latest_filing)].filter(Boolean).join(" · ")}</small>
                        </span>
                      </td>
                      <td data-label="Revenue"><Amount money={r.revenue} /></td>
                      <td data-label="Top segment">{r.top_segment ? <span>{r.top_segment.name}{r.top_segment.share_pct != null && <small className="muted mono"> {pctText(r.top_segment.share_pct)}</small>}</span> : "—"}</td>
                      <td data-label="Capex"><Amount money={r.capex} pct={r.capex_pct} /></td>
                      <td data-label="R&D"><Amount money={r.rnd} pct={r.rnd_pct} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {list.data && canShowMore(filters, list.data.total) && (
              <button type="button" onClick={() => setLimit((n) => n + PAGE)}>Show more</button>
            )}
          </div>
        ))}
        {open && (
          <div className="ledger-side">
            <CompanyLedgerView key={open} companyRef={open} tab={tab} onTab={setTab} embedded />
          </div>
        )}
      </div>
    </div>
  );
}
