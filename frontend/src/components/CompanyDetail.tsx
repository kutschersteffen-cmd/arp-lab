import { useEffect, useRef, type ReactNode } from "react";
import { CitationList } from "./CitationList";
import type { ActiveSource } from "./SourcePanel";
import type { AgentOpinion, CompanyMatch } from "../types";
import "./themeBuilder.css";

export type DetailTab = "source" | "debate" | "checks";
const TABS: [DetailTab, string][] = [["source", "Source"], ["debate", "Debate"], ["checks", "Checks"]];
const NOTHING = "Nothing recorded for this company.";
const EXPOSURE_LABEL: Record<string, string> = { pure_play: "Pure play", significant: "Significant", minor: "Minor", none: "None" };
const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function Opinion({ title, o }: { title: string; o: AgentOpinion }) {
  return (
    <>
      <h4>{title}</h4>
      <p><strong>{o.stance}</strong> · {EXPOSURE_LABEL[o.exposure_estimate] ?? o.exposure_estimate}</p>
      <p>{o.rationale}</p>
    </>
  );
}

function Debate({ m }: { m: CompanyMatch }) {
  const empty = !m.advocate && !m.opposing && !m.adjudicator_rationale && m.calibrated_confidence == null;
  if (empty) return <p className="muted">{NOTHING}</p>;
  return (
    <>
      {m.advocate && <Opinion title="Advocate" o={m.advocate} />}
      {m.opposing && <Opinion title="Opposing agent" o={m.opposing} />}
      {m.adjudicator_rationale && (
        <>
          <h4>Adjudicator</h4>
          <p>{m.adjudicator_rationale}</p>
        </>
      )}
      {m.calibrated_confidence != null && <p>Confidence: correct {Math.round(m.calibrated_confidence * 10)} in 10 at this level</p>}
    </>
  );
}

function Checks({ m }: { m: CompanyMatch }) {
  const rev = m.revenue_exposure;
  const io = m.indirect_exposure;
  if (!rev && !io) return <p className="muted">{NOTHING}</p>;
  return (
    <>
      {rev && (
        <>
          <h4>Revenue/CapEx exposure</h4>
          <ul>
            {(["revenue", "capex"] as const).map((k) => (
              <li key={k}>
                {k === "revenue" ? "Revenue" : "CapEx"}: {rev[k].value_pct != null ? pct(rev[k].value_pct) : "unresolved"} ({rev[k].source})
                {rev[k].matched_catalogue_labels.length > 0 && ` — ${rev[k].matched_catalogue_labels.join(", ")}`}
              </li>
            ))}
            <li className="muted">Sector-relevant to this company: {rev.sector_relevant ? "yes" : "no"}</li>
          </ul>
        </>
      )}
      {io && (
        <>
          <h4>
            Indirect (structural) exposure: {io.isic_label ?? io.isic_code} {io.core_sector && <span className="badge badge-high">core sector</span>}
          </h4>
          <ul>
            <li>Upstream exposure: {pct(io.upstream_exposure)} — share of this industry's total input requirement traceable to the activity's core sectors</li>
            <li>Downstream exposure: {pct(io.downstream_exposure)} — share of this industry's output propagation landing in the activity's core sectors</li>
            <li className="muted">Computed from {io.io_edition}</li>
          </ul>
        </>
      )}
    </>
  );
}

/**
 * The panel beside the results table (spec rd-lab-target-state D8): one company row's source, debate and checks.
 * Escape closes it unless a source document is open on top of it (that closes first).
 */
export function CompanyDetail({ match, tab, onTab, onClose, onOpenSource, sourceOpen }: {
  match: CompanyMatch;
  tab: DetailTab;
  onTab: (t: DetailTab) => void;
  onClose: () => void;
  onOpenSource: (s: ActiveSource) => void;
  sourceOpen: boolean;
}) {
  const ref = useRef<HTMLElement>(null);
  // Stacked under the table (narrow screens) the panel can open far below the clicked row: bring it into view.
  useEffect(() => {
    const el = ref.current;
    if (el && getComputedStyle(el).position === "static") el.scrollIntoView?.({ block: "nearest" });
  }, [match.company_id, match.activity_id]);
  useEffect(() => {
    if (sourceOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target as HTMLElement | null)?.closest?.("input, textarea, select, dialog, [role='dialog']")) return;
      onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [sourceOpen, onClose]);
  const body: Record<DetailTab, ReactNode> = {
    source: match.citations.length > 0 ? <CitationList citations={match.citations} onOpenSource={onOpenSource} /> : <p className="muted">{NOTHING}</p>,
    debate: <Debate m={match} />,
    checks: <Checks m={match} />,
  };
  return (
    <aside ref={ref} className="company-detail" aria-label="Company detail">
      <div className="company-detail-head">
        <h3>{match.name}{match.ticker && <span className="muted"> ({match.ticker})</span>} · {match.activity_name}</h3>
        <button type="button" className="link-button" onClick={onClose}>Close company detail</button>
      </div>
      <div role="tablist" aria-label="Company detail sections">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" id={`company-tab-${key}`} aria-selected={tab === key} aria-controls="company-tabpanel" onClick={() => onTab(key)}>
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="company-tabpanel" aria-labelledby={`company-tab-${tab}`}>{body[tab]}</div>
    </aside>
  );
}
