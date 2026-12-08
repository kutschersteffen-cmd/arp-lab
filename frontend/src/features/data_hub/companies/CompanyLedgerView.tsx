import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { InspectorModal } from "../../../components/InspectorModal";
import { StepTabs } from "../../../components/StepTabs";
import { FactTrailPanel } from "../../../pages/company/FactTrailPanel";
import type { FactCitation, FactTrail, S } from "../../../types";
import { companyLedger } from "./api";
import { LedgerBody } from "./LedgerTabs";
import { LEDGER_TABS, ledgerHref, filingText, pctText, valueText, webUrl, type LedgerTab } from "./ledgerFormat";
import "./ledger.css";

const shownId = (i: { scheme: string }) => i.scheme !== "USER" && i.scheme !== "UNIVERSE";

type Head = S["LedgerHead"];
const LEDGER_STALE_MS = 60_000; // a ledger is point-in-time data: switching back to a tab does not refetch it
type Figure = "revenue" | "capex" | "rnd";
const FIGURES: [Figure, string, "capex_pct" | "rnd_pct" | null][] = [["revenue", "Revenue", null], ["capex", "Capex", "capex_pct"], ["rnd", "R&D", "rnd_pct"]];

/** One company's ledger: the head with its three figures, the ten tabs, and the fact trail of a clicked value. */
export function CompanyLedgerView({ companyRef, tab, onTab, embedded }: {
  companyRef: string;
  tab: LedgerTab;
  onTab: (t: LedgerTab) => void;
  embedded?: boolean;
}) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["ledger", companyRef, tab],
    queryFn: () => companyLedger(companyRef, tab),
    placeholderData: keepPreviousData, // parents remount this view per company, so the previous data is the same company's
    staleTime: LEDGER_STALE_MS,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const [trail, setTrail] = useState<FactTrail | null>(null);
  const [trailError, setTrailError] = useState("");
  const [viewer, setViewer] = useState<{ title: string; src: string } | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (selected == null) return;
    let live = true;
    setTrail(null);
    setTrailError("");
    api.getFactTrail(selected).then((t) => live && setTrail(t), (err: Error) => live && setTrailError(err.message));
    return () => {
      live = false;
    };
  }, [selected]);

  function openFact(factId: number, el: HTMLElement) {
    opener.current = el;
    setSelected(factId);
  }
  function closeTrail() {
    setSelected(null);
    opener.current?.focus();
  }

  /** A head figure has no fact id of its own: its fact is the same-year value in the Trends tab. */
  async function openFigure(kind: Figure, fy: number, el: HTMLElement) {
    try {
      const trends = await qc.fetchQuery({ queryKey: ["ledger", companyRef, "trends"], queryFn: () => companyLedger(companyRef, "trends"), staleTime: LEDGER_STALE_MS });
      const row = (trends.content as S["TrendsContent"]).series[kind]?.find((r) => r?.fy === fy);
      if (row) openFact(row.fact_id, el);
      else setTrailError("This value has no fact trail.");
    } catch (err) {
      setTrailError((err as Error).message);
    }
  }

  function openCitation(c: FactCitation) {
    setTrailError("");
    if (c.source_filename) {
      setViewer({
        title: `${c.title}${c.page != null ? ` — p. ${c.page}` : ""}`,
        src: `${api.documentRawUrl(c.company_id, c.doc_type, c.source_filename)}${c.page != null ? `#page=${c.page}` : ""}`,
      });
    } else if (webUrl(c.source_url)) {
      window.open(c.source_url ?? "", "_blank", "noopener");
    } else {
      setTrailError(`“${c.title}” has no stored file to open.`);
    }
  }

  if (q.isError) {
    const missing = q.error.message.startsWith("404");
    return <p className="error-text" role="alert">{missing ? "Company not found." : q.error.message} <a href="#/companies">Back to the company list</a></p>;
  }
  if (!q.data) return <p className="muted" role="status">Loading…</p>;
  const { head } = q.data;
  const Title = embedded ? "h2" : "h1";

  return (
    <div className="ledger">
      <header className="ledger-head">
        <div className="ledger-head-top">
          <Title>{head.name}</Title>
          <HeadLinks head={head} />
        </div>
        <p className="muted mono">{[head.ticker, head.sector, head.country, head.latest_filing && filingText(head.latest_filing)].filter(Boolean).join(" · ")}</p>
        {/* USER (the id from the user's own list) and UNIVERSE (a saved universe's internal ref) are left out, as in Argus step 1 */}
        {head.identifiers.some(shownId) && (
          <p className="muted ledger-ids">
            {head.identifiers.filter(shownId).map((i) => <span key={`${i.scheme}:${i.value}`}>{i.scheme} <span className="mono">{i.value}</span></span>)}
          </p>
        )}
        {head.parent && <p className="muted">Part of <a href={ledgerHref(head.parent.id)}>{head.parent.name}</a></p>}
        <dl className="ledger-figures">
          {FIGURES.map(([kind, label, pct]) => {
            const money = head[kind];
            const share = pct ? head[pct] : null;
            return (
              <div key={kind}>
                <dt>{label}</dt>
                <dd>
                  {money ? <button type="button" className="link-button mono" onClick={(e) => openFigure(kind, money.fy, e.currentTarget)}>{valueText(money.value, money.unit)}</button> : "—"}
                  {money && <small className="muted"> FY{money.fy}</small>}
                  {share != null && <small className="muted mono"> {pctText(share)}</small>}
                </dd>
              </div>
            );
          })}
        </dl>
      </header>
      {trailError && selected == null && <p className="error-text" role="alert">{trailError}</p>}
      {selected != null && (
        <div className="ledger-trail">
          <FactTrailPanel trail={trail} error={trailError} onClose={closeTrail} onOpenCitation={openCitation} />
        </div>
      )}
      <StepTabs label="Company ledger sections" tabs={LEDGER_TABS} active={tab} onSelect={(id) => onTab(id as LedgerTab)} />
      <div role="tabpanel" className="ledger-panel" aria-busy={q.isPlaceholderData}>
        <LedgerBody data={q.data} onFact={openFact} />
      </div>
      {viewer && <InspectorModal title={viewer.title} src={viewer.src} onClose={() => setViewer(null)} />}
    </div>
  );
}

function HeadLinks({ head }: { head: Head }) {
  const filing = webUrl(head.latest_filing?.source_url);
  return (
    <span className="ledger-links">
      {filing && <a className="ledger-filing" href={filing} target="_blank" rel="noopener noreferrer">Filing ↗</a>}
      <a href={`${ledgerHref(head.id)}/facts`}>All facts</a>
    </span>
  );
}
