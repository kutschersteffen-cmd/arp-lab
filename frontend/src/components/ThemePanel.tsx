import "./radar.css";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { CandidateStatusBadge } from "./ConfidenceBadge";
import { ContextBriefBody } from "./ContextBrief";
import { DecisionBar } from "./DecisionBar";
import { MentionCitationList } from "./MentionCitationList";
import { dossierHref, dossierOfCandidate } from "../lib/dossiers";
import { errorDetail } from "../lib/themeLayers";
import { flagLine, one, percent } from "../lib/radar";
import type { EmergingThemeCandidate, RadarTheme } from "../types";

type Decision = "promote" | "reject" | "disconfirm";

/** The side panel of one radar theme (spec theme-radar-screen): why the flag is up, its scans, and either its candidate with
 * the decision actions or the signals it has so far. */
export function ThemePanel({
  theme,
  universePath,
  onClose,
  onDecided,
  onNavigate,
}: {
  theme: RadarTheme;
  universePath: string | null;
  onClose: () => void;
  /** Called after a decision went through, so the radar loads again. */
  onDecided: () => void;
  onNavigate?: (tab: "taxonomy" | "theme") => void;
}) {
  const ref = theme.candidate;
  const qc = useQueryClient();
  const key = ["emerging-themes", "candidates", ref?.run_id] as const;
  const loaded = useQuery({ queryKey: key, queryFn: () => api.getEmergingThemesCandidates(ref!.run_id), enabled: ref !== null });
  const candidate = loaded.data?.candidates.find((c) => c.theme_id === ref?.theme_id);
  const dossiers = useQuery({ queryKey: ["dossiers"], queryFn: () => api.listDossiers().then((r) => r.items), enabled: candidate !== undefined });

  const [reason, setReason] = useState("");
  const [taxonomyId, setTaxonomyId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [gated, setGated] = useState<string | null>(null);

  async function decide(c: EmergingThemeCandidate, kind: Decision) {
    const why = reason.trim();
    if (!why || !ref) return;
    setBusy(true);
    setError(null);
    try {
      if (kind === "promote") await api.promoteEmergingThemeCandidate(ref.run_id, c.theme_id, why, taxonomyId || null);
      else if (kind === "reject") await api.rejectEmergingThemeCandidate(ref.run_id, c.theme_id, why);
      else await api.disconfirmEmergingThemeCandidate(ref.run_id, c.theme_id, why);
      setReason("");
      await qc.invalidateQueries({ queryKey: key });
      onDecided();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runCompanyExposure(c: EmergingThemeCandidate) {
    if (!c.promoted_to_taxonomy_id) return;
    if (!universePath) return setError('Choose the company universe under "Run a scan now" first.');
    setBusy(true);
    setError(null);
    try {
      const started = await api.startThemeRun({ taxonomy_id: c.promoted_to_taxonomy_id, universe_path: universePath });
      window.location.hash = `#/theme/${encodeURIComponent(started.run_id)}`;
    } catch (err) {
      const message = (err as Error).message;
      // A promoted taxonomy is a draft: it runs once ratified and its schema released in the Library.
      if (message.startsWith("409")) setGated(message.replace(/^409: /, ""));
      else setError(message);
    } finally {
      setBusy(false);
    }
  }

  const dossier = candidate && ref ? dossierOfCandidate(dossiers.data ?? [], ref.run_id, candidate.theme_id) : undefined;
  const open = candidate && (candidate.status === "candidate" || candidate.status === "under_review");
  const disabled = busy || !reason.trim();

  return (
    <aside className="radar-panel" aria-label="Theme details">
      <div className="radar-panel-head">
        <h2>{theme.label}</h2>
        <button className="secondary" onClick={onClose}>Close</button>
      </div>
      <p className="radar-flagline">{flagLine(theme)}</p>

      <h3>Scan history</h3>
      <table aria-label="Scan history">
        <thead>
          <tr><th>Scan</th><th>Mentions</th><th>Share</th><th>Burst</th></tr>
        </thead>
        <tbody>
          {[...theme.history].reverse().map((h) => (
            <tr key={h.period}><td>{h.period}</td><td>{h.mention_count}</td><td>{percent(h.share)}</td><td>{one(h.burst)}</td></tr>
          ))}
        </tbody>
      </table>

      <div className="radar-panel-detail">
        {ref && loaded.isError && <p className="error-text" role="alert">Candidates could not be loaded: {errorDetail(loaded.error)}</p>}
        {ref && loaded.isPending && <p className="muted" role="status">Loading the candidate…</p>}
        {candidate ? (
          <>
            <h3>Candidate <CandidateStatusBadge status={candidate.status} /></h3>
            {dossier && <p><a href={dossierHref(dossier.dossier_id)}>Open dossier</a></p>}
            <p>{candidate.description}</p>
            <p>
              <strong>Discovery signal:</strong> novelty {Math.round(candidate.novelty * 100)}%, breadth {Math.round(candidate.breadth * 100)}% of the
              scanned universe, velocity {candidate.signal_velocity.toFixed(2)}&times; baseline,{" "}
              {candidate.persistence > 0 ? `persisted ${candidate.persistence} period(s)` : "first period seen"}, action evidence{" "}
              {Math.round(candidate.action_score * 100)}% (share of evidence describing a concrete action, not just a mention), materiality{" "}
              {Math.round(candidate.materiality * 100)}% (share linked to revenue/margin/cash flow/assets/risk), contradiction{" "}
              {Math.round(candidate.contradiction * 100)}% (share describing a delay, cancellation, impairment, or target withdrawal).
            </p>
            <p><strong>Rationale:</strong> {candidate.rationale}</p>
            <p><strong>Why this would move markets:</strong> {candidate.economic_rationale}</p>
            <p><strong>Corroborating sources:</strong></p>
            <MentionCitationList citations={candidate.corroborating_sources} />

            {candidate.xbrl_corroboration.length > 0 && (
              <>
                <p><strong>SEC XBRL corroboration:</strong></p>
                <ul>
                  {candidate.xbrl_corroboration.map((x) => (
                    <li key={x.company_id}>
                      {x.company_id}: CapEx {x.capex_pct_change != null ? `${x.capex_pct_change >= 0 ? "+" : ""}${Math.round(x.capex_pct_change * 100)}%` : "n/a"}, R&amp;D{" "}
                      {x.rnd_pct_change != null ? `${x.rnd_pct_change >= 0 ? "+" : ""}${Math.round(x.rnd_pct_change * 100)}%` : "n/a"}{" "}
                      <span className="muted">(YoY, most recent annual filing)</span>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {candidate.contradiction_evidence.length > 0 && (
              <>
                <p><strong>Contradicting evidence</strong> <span className="muted">(retained regardless of status — delays, cancellations, impairments, or target withdrawals):</span></p>
                <MentionCitationList citations={candidate.contradiction_evidence} />
              </>
            )}

            {candidate.company_exposure.length > 0 && (
              <>
                <p>
                  <strong>Company exposure</strong>{" "}
                  <span className="muted">(role + Risk/Action strength/Evidence-quality — Revenue/Capex/Demand/Enablement are resolved separately once promoted, via "Run company exposure" below):</span>
                </p>
                <ul>
                  {candidate.company_exposure.map((x) => (
                    <li key={x.company_id}>
                      <strong>{x.company_id}</strong> — {x.role.replace(/_/g, " ")}: {x.role_rationale}{" "}
                      <span className="muted">
                        (risk {Math.round(x.risk * 100)}%, action strength {x.action_strength ?? "–"}, evidence quality {Math.round(x.evidence_quality * 100)}%)
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}

            <details open className="context-brief-section">
              <summary><strong>Context brief</strong></summary>
              <ContextBriefBody brief={candidate.context_brief ?? null} />
            </details>

            {open && (
              <div className="toolbar">
                <input aria-label="Reason" placeholder="Reason (required)" value={reason} onChange={(e) => setReason(e.target.value)} />
                <input aria-label="Existing ratified taxonomy id" placeholder="Existing ratified taxonomy_id (optional)" value={taxonomyId} onChange={(e) => setTaxonomyId(e.target.value)} />
                <DecisionBar approveLabel="Promote" onApprove={() => decide(candidate, "promote")} onReject={() => decide(candidate, "reject")} disabled={disabled}>
                  <button onClick={() => decide(candidate, "disconfirm")} disabled={disabled} className="danger-outline">Disconfirm</button>
                </DecisionBar>
              </div>
            )}
            {candidate.status === "promoted" && (
              <p className="status-text">
                Promoted &rarr; taxonomy {candidate.promoted_to_taxonomy_id} v{candidate.promoted_to_taxonomy_version}
                {candidate.decision_reason && <> — "{candidate.decision_reason}"</>}.{" "}
                {onNavigate && <button className="link-button" onClick={() => onNavigate("taxonomy")}>View in Taxonomies</button>}{" "}
                <button onClick={() => runCompanyExposure(candidate)} disabled={busy} title="Runs the full Revenue/Capex/Demand/Enablement exposure pipeline (Tool 1) against this taxonomy.">
                  Run company exposure
                </button>
                {gated && (
                  <span className="muted" role="status">
                    {gated}{" "}
                    <button className="secondary" onClick={() => onNavigate?.("taxonomy")}>Open Taxonomies</button>
                  </span>
                )}
              </p>
            )}
            {candidate.status === "rejected" && candidate.decision_reason && <p className="muted">Rejected — "{candidate.decision_reason}"</p>}
            {candidate.status === "disconfirmed" && candidate.decision_reason && <p className="muted">Disconfirmed — "{candidate.decision_reason}"</p>}
            {error && <p className="error-text" role="alert">{error}</p>}
          </>
        ) : (
          !loaded.isError && !(ref && loaded.isPending) && (
            <>
              <h3>Signals</h3>
              <ul>{theme.labels.map((l) => <li key={l}>{l}</li>)}</ul>
              <p className="muted">No candidate yet: this theme has not passed the source and action checks.</p>
              <p className="muted">{theme.company_count} companies named</p>
            </>
          )
        )}
      </div>
    </aside>
  );
}
