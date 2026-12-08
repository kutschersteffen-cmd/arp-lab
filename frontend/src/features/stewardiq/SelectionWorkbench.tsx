import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ACTION_LABELS, ASSESSMENT_STATUSES, EXIT_REASON_CODES, QUEUES, allowedActions, errorDetail, formatExposure,
  historyLine, selection,
  type Action, type ActionKind, type AssessmentStatus, type Candidate, type Dossier, type DossierProgramme, type Queue,
} from "./selectionApi";

type Draft = { action: ActionKind | ""; exit_reason_code: string; non_selection_rationale: string };
const EMPTY: Draft = { action: "", exit_reason_code: "", non_selection_rationale: "" };

/** Selection Workbench (StewardIQ slice 6): stage per-programme lifecycle decisions, ratify under four-eyes. */
export function SelectionWorkbench() {
  const [queue, setQueue] = useState<Queue>("all");
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["selection", "candidates", queue, search], queryFn: () => selection.candidates(queue, search) });

  return (
    <div className="sw-page">
      <section className="sw-list" aria-label="Candidates">
        <h1>Selection Workbench</h1>
        <p className="muted">Decide per programme whether the house starts, continues, ends or declines engagement.</p>
        <div className="toolbar sw-queues">
          {QUEUES.map(([id, label]) => (
            <button key={id} type="button" className={queue === id ? "" : "secondary"} aria-pressed={queue === id} onClick={() => setQueue(id)}>
              {label}
            </button>
          ))}
        </div>
        <label className="sw-search">
          <span>Search companies</span>
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {list.error && <p className="error-text" role="alert">{errorDetail(list.error)}</p>}
        {list.data && list.data.count === 0 && <p className="muted">No companies in this queue.</p>}
        <ul className="sw-candidates">
          {list.data?.candidates.map((c) => (
            <li key={c.company_uuid}>
              <CandidateRow c={c} active={chosen === c.company_uuid} onChoose={() => setChosen(c.company_uuid)} />
            </li>
          ))}
        </ul>
      </section>
      <section className="sw-dossier" aria-label="Dossier">
        {chosen ? <DossierPanel key={chosen} companyUuid={chosen} /> : <p className="muted">Choose a company to see its programmes.</p>}
      </section>
    </div>
  );
}

function CandidateRow({ c, active, onChoose }: { c: Candidate; active: boolean; onChoose: () => void }) {
  const badge = c.open_review ? (c.open_review.four_eyes_required ? "Awaiting four-eyes" : "Staged") : null;
  return (
    <button type="button" className={`sw-candidate${active ? " active" : ""}`} aria-current={active || undefined} onClick={onChoose}>
      <span className="sw-name">{c.name ?? c.company_uuid}</span>
      <span className="mono muted">{formatExposure(c.exposure_eur)}</span>
      <span className="muted sw-progs">{c.active_programmes.length ? c.active_programmes.join(", ") : "No active programme"}</span>
      {badge && <span className="proposed-tag">{badge}</span>}
    </button>
  );
}

function DossierPanel({ companyUuid }: { companyUuid: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["selection", "dossier", companyUuid], queryFn: () => selection.dossier(companyUuid) });
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [memo, setMemo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>, reset = false) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      if (reset) {
        setDrafts({});
        setMemo("");
      }
      await qc.invalidateQueries({ queryKey: ["selection"] });
    } catch (e) {
      setError(errorDetail(e));
    } finally {
      setBusy(false);
    }
  }

  if (q.error) return <p className="error-text" role="alert">{errorDetail(q.error)}</p>;
  if (!q.data) return <p className="muted">Loading…</p>;
  const d: Dossier = q.data;
  const labels = Object.fromEntries(d.programmes.map((p) => [p.programme_id, p.label]));
  const actions: Action[] = Object.entries(drafts)
    .filter(([, v]) => v.action)
    .map(([programme_id, v]) => ({
      programme_id,
      action: v.action as ActionKind,
      exit_reason_code: v.action === "TERMINATE" ? v.exit_reason_code || null : null,
      non_selection_rationale: v.action === "DECLINE_MONITOR" ? v.non_selection_rationale : null,
      promoted_expectation_ids: [],
    }));
  const incomplete = actions.some(
    (a) => (a.action === "TERMINATE" && !a.exit_reason_code) || (a.action === "DECLINE_MONITOR" && !a.non_selection_rationale?.trim()),
  );

  return (
    <div className="sw-detail">
      <h2>{d.company.name}</h2>
      <p className="muted mono">{formatExposure(d.company.exposure_eur)}</p>
      {error && <p className="error-text" role="alert">{error}</p>}
      {d.open_review && (
        <div className="card sw-review" aria-label="Open review">
          <h3>Open review</h3>
          <p>
            {d.open_review.four_eyes_required ? "Awaiting four-eyes" : "Staged"} · staged by {d.open_review.analyst_id}
          </p>
          {d.open_review.four_eyes_required && <p className="ti-await-box">Needs a second person to ratify</p>}
          <ul>
            {d.open_review.actions.map((a) => (
              <li key={a.programme_id}>
                {labels[a.programme_id] ?? a.programme_id}: {ACTION_LABELS[a.action]}
                {a.exit_reason_code ? ` (${a.exit_reason_code})` : ""}
              </li>
            ))}
          </ul>
          {d.open_review.rationale_memo && <p className="muted">{d.open_review.rationale_memo}</p>}
          <div className="toolbar">
            <button type="button" disabled={busy} onClick={() => void run(() => selection.ratify(companyUuid))}>Ratify</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void run(() => selection.withdraw(companyUuid))}>Withdraw</button>
          </div>
        </div>
      )}
      <div className="sw-programmes">
        {d.programmes.map((p) => (
          <ProgrammeCard key={p.programme_id} p={p} draft={drafts[p.programme_id] ?? EMPTY}
            onDraft={(v) => setDrafts((prev) => ({ ...prev, [p.programme_id]: v }))}
            onAssess={(eid, status) => void run(() => selection.assess(companyUuid, eid, status))} busy={busy} />
        ))}
      </div>
      <label className="sw-memo">
        <span>Decision memo</span>
        <textarea value={memo} onChange={(e) => setMemo(e.target.value)} rows={3} />
      </label>
      <button type="button" disabled={busy || actions.length === 0 || incomplete}
        onClick={() => void run(() => selection.stage(companyUuid, actions, memo), true)}>
        Stage review
      </button>
      <h3>History</h3>
      {d.history.length === 0 ? <p className="muted">No lifecycle decisions yet.</p> : (
        <ul className="sw-history">
          {d.history.map((e) => <li key={e.lifecycle_event_id}>{historyLine(e, labels)}</li>)}
        </ul>
      )}
    </div>
  );
}

function ProgrammeCard({ p, draft, onDraft, onAssess, busy }: {
  p: DossierProgramme; draft: Draft; onDraft: (d: Draft) => void; onAssess: (eid: string, s: AssessmentStatus) => void; busy: boolean;
}) {
  const [pick, setPick] = useState<Record<string, AssessmentStatus>>({});
  const id = `sw-${p.programme_id}`;
  return (
    <div className="card sw-card">
      <div className="sw-card-head">
        <h3>{p.label}</h3>
        <span className={p.active ? "sw-active" : "muted"}>{p.active ? "Active" : "Not active"}</span>
      </div>
      <ul className="sw-expectations">
        {p.expectations.map((e) => (
          <li key={e.expectation_id}>
            <span>{e.title}</span>
            <span className="mono sw-status">{e.status}</span>
            <span className="sw-assess">
              <select aria-label={`Record assessment for ${e.title}`} value={pick[e.expectation_id] ?? e.status}
                onChange={(ev) => setPick((prev) => ({ ...prev, [e.expectation_id]: ev.target.value as AssessmentStatus }))}>
                {ASSESSMENT_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <button type="button" className="secondary" disabled={busy}
                onClick={() => onAssess(e.expectation_id, pick[e.expectation_id] ?? (e.status as AssessmentStatus))}>Save</button>
            </span>
          </li>
        ))}
        {p.expectations.length === 0 && <li className="muted">No house expectations yet.</li>}
      </ul>
      <label htmlFor={`${id}-action`}>Decision</label>
      <select id={`${id}-action`} value={draft.action} onChange={(e) => onDraft({ ...draft, action: e.target.value as ActionKind | "" })}>
        <option value="">No change</option>
        {allowedActions(p.active).map((a) => <option key={a} value={a}>{ACTION_LABELS[a]}</option>)}
      </select>
      {draft.action === "TERMINATE" && (
        <>
          <label htmlFor={`${id}-exit`}>Exit reason</label>
          <select id={`${id}-exit`} required value={draft.exit_reason_code} onChange={(e) => onDraft({ ...draft, exit_reason_code: e.target.value })}>
            <option value="">Choose…</option>
            {EXIT_REASON_CODES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </>
      )}
      {draft.action === "DECLINE_MONITOR" && (
        <>
          <label htmlFor={`${id}-why`}>Rationale</label>
          <textarea id={`${id}-why`} required rows={2} value={draft.non_selection_rationale}
            onChange={(e) => onDraft({ ...draft, non_selection_rationale: e.target.value })} />
        </>
      )}
    </div>
  );
}
