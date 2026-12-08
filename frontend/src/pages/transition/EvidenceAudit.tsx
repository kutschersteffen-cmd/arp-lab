import { ScreenHead } from "../../components/ScreenHead";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  REGION_SHORT, REVIEW_LABEL, VERDICT_LABEL, factCitation, fmtPct, workbench,
  type Citation, type EvidenceAudit as Audit, type Lever,
} from "../../lib/transitionWorkbench";
import { DocViewer } from "./DocViewer";
import { RatingMark } from "./marks";

const href = (ref: string) => `#/transition/evidence/${encodeURIComponent(ref)}`;
const BARRIERS = [["tech", "Tech"], ["regulatory", "Reg."], ["demand", "Dem."]] as const;

function shown(v: unknown): string {
  if (v === true) return "YES";
  if (v === false) return "NO";
  if (v == null || v === "") return "—";
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

/** Screen 4 (`#/transition/evidence/<ref>`): one company's levers against the live sector barriers (Section A)
 * and its plan indicators against the Argus extractions (Section B), with the Doc/PDF viewer beside them. */
export function EvidenceAudit({ params }: { params: string[] }) {
  const companies = useQuery({ queryKey: ["transition", "analysis"], queryFn: workbench.analysis });
  const list = companies.data?.companies ?? [];
  const ref = params[0] ?? list[0]?.issuer_ref;
  const [viewing, setViewing] = useState<Citation | null>(null);
  // In the one-column layout the viewer sits below both tables, so bring it into view.
  const open = (c: Citation) => {
    setViewing(c);
    if (window.matchMedia("(max-width: 980px)").matches) {
      requestAnimationFrame(() => document.querySelector(".ti-viewer")?.scrollIntoView({ block: "start" }));
    }
  };
  return (
    <div className="page ti-page ti-focus scr-page">
      <ScreenHead
        crumbs={[["Evidence & Action-Barriers"]]}
        title="Evidence & Action-Barriers"
        lead="Each lever against the live, ratified tech, regulatory and demand barriers of its region, and each plan indicator against what Argus extracted."
        aside={list.length > 0 && (
          <label className="ti-check">Company
            <select value={ref ?? ""} onChange={(e) => { window.location.hash = href(e.target.value); }}>
              {list.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{c.company}</option>)}
            </select>
          </label>
        )}
      />
      {companies.isError && <p className="error-text" role="alert">{(companies.error as Error).message}</p>}
      {companies.isPending && <p className="muted" role="status">Loading…</p>}
      {companies.data && !ref && (
        <div className="card ti-empty">
          <h2>No issuers in scope yet</h2>
          <p className="muted">An issuer appears here once an analyst enters its plan inputs or Argus extracts them with the transition presets.</p>
          <a href="#/transition/plans">Open Plan Analysis →</a>
        </div>
      )}
      {ref && (
        <div className="ti-focus-grid">
          <div className="ti-focus-main"><CompanyAudit key={ref} companyRef={ref} onOpen={open} /></div>
          <DocViewer citation={viewing} onClose={() => setViewing(null)} />
        </div>
      )}
    </div>
  );
}

function CompanyAudit({ companyRef, onOpen }: { companyRef: string; onOpen: (c: Citation) => void }) {
  const q = useQuery({ queryKey: ["transition", "evidence", companyRef], queryFn: () => workbench.evidenceAudit(companyRef) });
  if (q.isError) return <p className="error-text" role="alert">{(q.error as Error).message}</p>;
  if (!q.data) return <p className="muted" role="status">Loading…</p>;
  const a = q.data;
  return (
    <>
      <p className="muted">{a.sector ?? "No sector"} · {a.region ?? "no home region"} · <a href={`#/transition/company/${encodeURIComponent(a.issuer_ref)}`}>company page →</a></p>
      <SectionA a={a} />
      <SectionB a={a} onOpen={onOpen} />
    </>
  );
}

function SectionA({ a }: { a: Audit }) {
  return (
    <section className="card ti-card" aria-labelledby="ti-sec-a">
      <h2 id="ti-sec-a">A · Decarbonisation levers vs. sector tech barriers</h2>
      <p data-testid="abatement-at-risk">
        <span className="ti-figure ti-figure-sm">{a.abatement_on_l_or_m_tech_pct == null ? "—" : `${a.abatement_on_l_or_m_tech_pct.toFixed(1)}%`}</span>{" "}
        <span className="muted">of promised abatement dependent on L/M tech barriers</span>
      </p>
      {a.levers.length === 0 ? <p className="muted">No levers recorded for this issuer.</p> : (
        <div className="table-wrap">
          <table className="data-table ti-lever-table">
            <thead><tr><th>Lever</th><th>Status · region</th><th>Abatement</th><th>Capex alloc. / needed</th><th>Barriers</th><th>Verdict</th></tr></thead>
            <tbody>{a.levers.map((l, i) => <LeverRow key={i} l={l} />)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function LeverRow({ l }: { l: Lever }) {
  return (
    <tr>
      <td>{l.name ?? "—"}{l.matched_criterion && <span className="mono muted ti-sub"> {l.matched_criterion}</span>}</td>
      <td>{l.status ?? "—"} · <span className="mono">{l.region ? REGION_SHORT[l.region] : "—"}</span></td>
      <td className="mono">{fmtPct(l.promised_abatement_share)}</td>
      <td className="mono">{l.capex_allocated ?? "—"} / {l.capex_needed ?? "—"}</td>
      <td>
        <ul className="ti-barrier-list">
          {BARRIERS.map(([k, label]) => {
            const b = l.barriers?.[k];
            return <li key={k} title={`${k === "tech" ? "Tech" : k === "regulatory" ? "Regulatory" : "Demand"} barrier${b ? ` ${b.criterion_code}` : ""}`}><span className="muted">{label}</span> {b?.rating ? <RatingMark rating={b.rating} /> : <span className="muted">—</span>}</li>;
          })}
        </ul>
      </td>
      <td><span className={`ti-verdict ti-verdict-${l.verdict}`}>{VERDICT_LABEL[l.verdict]}</span></td>
    </tr>
  );
}

function SectionB({ a, onOpen }: { a: Audit; onOpen: (c: Citation) => void }) {
  const [onlyAnswered, setOnlyAnswered] = useState(false);
  const rows = a.indicators.filter((r) => !onlyAnswered || r.review_status !== "missing");
  return (
    <section className="card ti-card" aria-labelledby="ti-sec-b">
      <h2 id="ti-sec-b">B · Plan indicators vs. Argus extracted information</h2>
      <label className="ti-check"><input type="checkbox" checked={onlyAnswered} onChange={(e) => setOnlyAnswered(e.target.checked)} /> Answered only</label>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Indicator</th><th>Answer</th><th>Review &amp; grounding</th><th>Rule check</th><th>Evidence</th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const c = factCitation(r.evidence);
              return (
                <tr key={r.id}>
                  <td><span className="mono">{r.id}</span><span className="muted ti-sub"> {r.category} · {r.classification}</span></td>
                  <td className="mono">{shown(r.value)}</td>
                  <td><span className={r.review_status === "pending_review" ? "proposed-tag" : r.review_status === "missing" ? "muted" : undefined}>{REVIEW_LABEL[r.review_status]}</span></td>
                  <td className="mono">{r.rule_check ?? "—"}</td>
                  <td className="detail-cell">
                    {r.evidence?.quote && <q>{r.evidence.quote}</q>}{" "}
                    {c ? <button type="button" className="link-button" onClick={() => onOpen(c)}>p. {c.page}</button>
                      : r.evidence?.page ? <span className="muted">p. {r.evidence.page}</span> : null}
                    {!r.evidence && <span className="muted">—</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
