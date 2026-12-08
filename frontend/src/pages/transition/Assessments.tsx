import { ScreenHead } from "../../components/ScreenHead";
import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileLink } from "../../components/FileLink";
import { Modal } from "../../components/Modal";
import { useMe } from "../../lib/reviewer";
import { companyHref, fmtPct } from "../../lib/transitionWorkbench";
import { GROUP_NAMES, contributions, scaleOf, slice6, type AssessedCompany, type Assessment } from "../../lib/transitionScorecard";

/** Screen 6 (`#/transition/assessments`): the ratified scorecard run over the project's companies, ranked, with
 * four-eyes rating overrides, CSV export and the two StewardIQ handoffs. */
export function Assessments() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["transition", "assessments"], queryFn: slice6.assessments });
  const [chosen, setChosen] = useState<string | null>(null);
  const id = chosen ?? list.data?.[0]?.assessment_id ?? null;
  const run = useQuery({ queryKey: ["transition", "assessment", id], queryFn: () => slice6.assessment(id!), enabled: !!id });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const a = await slice6.runAssessment();
      await qc.invalidateQueries({ queryKey: ["transition", "assessments"] });
      setChosen(a.assessment_id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const a = run.data;
  const company = a?.companies.find((c) => c.issuer_ref === open) ?? null;
  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Assessments & Rankings"]]} title="Assessments & Rankings" lead="The ratified scorecard run over every company with inputs: ranked letter ratings, four-eyes overrides, and handoffs to StewardIQ and CSV." />
      <div className="toolbar ti-filters">
        <button type="button" disabled={busy} onClick={start}>Run assessment</button>
        {(list.data?.length ?? 0) > 0 && (
          <label className="ti-check">
            Run
            <select value={id ?? ""} onChange={(e) => setChosen(e.target.value)}>
              {list.data!.map((r) => <option key={r.assessment_id} value={r.assessment_id}>{(r.created_at ?? "").slice(0, 16).replace("T", " ")} · {r.scorecard_id} v{r.scorecard_version}</option>)}
            </select>
          </label>
        )}
      </div>
      {error && (
        <p className="error-text" role="alert">
          {error}{error.includes("no ratified scorecard") && <> · <a href="#/transition/scorecard">Ratify a scorecard first →</a></>}
        </p>
      )}
      {(list.isError || run.isError) && <p className="error-text" role="alert">{((list.error ?? run.error) as Error).message}</p>}
      {list.data?.length === 0 && (
        <div className="card ti-empty">
          <h2>No assessment yet</h2>
          <p className="muted">Run one once the project has a ratified scorecard. Each run keeps its result, so rankings and overrides stay as they were when it ran.</p>
        </div>
      )}
      {a && (
        <>
          <div className="table-wrap">
            <table className="data-table ti-matrix ti-rank">
              <thead>
                <tr>
                  <th>Rank</th><th>Company</th><th>Composite</th><th>Letter</th>
                  {a.groups.map((g) => <th key={g} title={GROUP_NAMES[g]}>{g}</th>)}
                  <th>Tech-barrier exposure</th><th>Triggered</th><th>Coverage</th><th>Override</th>
                </tr>
              </thead>
              <tbody>
                {a.companies.map((c) => (
                  <tr key={c.issuer_ref}>
                    <td className="mono">{c.rank}</td>
                    <td><button type="button" className="link-button ti-company" onClick={() => setOpen(c.issuer_ref)}>{c.company}</button><div className="muted ti-sub">{c.sector ?? ""}</div></td>
                    <td className="mono">{c.composite ?? "—"}</td>
                    <td><Letter c={c} /></td>
                    {a.groups.map((g) => <td key={g} className="mono">{c.groups[g]?.score ?? "—"}</td>)}
                    <td className="mono">{c.abatement_on_l_or_m_tech_pct == null ? "—" : `${c.abatement_on_l_or_m_tech_pct}%`}</td>
                    <td className="ti-sub">{[...c.tags.map((t) => t.replace(/_/g, " ")), c.provisional ? "provisional" : ""].filter(Boolean).join(", ") || "—"}</td>
                    <td className="mono">{fmtPct(c.coverage_pct)}</td>
                    <td><OverrideMark status={c.override_status} /></td>
                  </tr>
                ))}
                {a.companies.length === 0 && <tr><td colSpan={8 + a.groups.length} className="muted">No company has inputs in this project.</td></tr>}
              </tbody>
            </table>
          </div>
          <Handoffs a={a} />
        </>
      )}
      {a && company && <CompanyModal a={a} c={company} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Letter({ c }: { c: AssessedCompany }) {
  const overridden = c.computed_letter_rating != null && c.letter_rating !== c.computed_letter_rating;
  return (
    <span className="ti-letter">
      <span className="mono ti-letter-main">{c.letter_rating ?? "—"}</span>
      {overridden && <span className="muted ti-sub" title="Computed before the ratified override"> (computed {c.computed_letter_rating})</span>}
    </span>
  );
}

/** D20-style: amber only while a person still has to ratify. */
function OverrideMark({ status }: { status: AssessedCompany["override_status"] }) {
  if (status === "proposed") return <span className="ti-status proposed-tag">✎ Override Proposed</span>;
  if (status === "ratified") return <span className="ti-status ti-status-ratified">Override Ratified</span>;
  return <span className="muted">—</span>;
}

function Handoffs({ a }: { a: Assessment }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<ReactNode>(null);
  const [error, setError] = useState<string | null>(null);
  const [cohort, setCohort] = useState<string[]>([]);
  const [programme, setProgramme] = useState("Transition laggards");
  const act = async (fn: () => Promise<ReactNode>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      setNote(await fn());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const rated = a.companies.filter((c) => c.stewardiq_grade != null).length;
  return (
    <section className="card ti-card" aria-labelledby="ti-handoffs">
      <h2 id="ti-handoffs">Downstream handoffs</h2>
      <div className="ti-handoff-grid">
        <div>
          <h3 className="ti-sub-h">Live ratings</h3>
          <p className="muted ti-sub">Sends each rated company's StewardIQ grade to the worklist, where it replaces the simulated grade and reads Live · Ratified.</p>
          <button type="button" disabled={busy || rated === 0} onClick={() => act(async () => {
            await slice6.handoffGrades(a.assessment_id);
            return <>Published {rated} live rating{rated === 1 ? "" : "s"}. <a href="#/stewardship/workbench">Open the StewardIQ worklist →</a></>;
          })}>Publish Live Ratings → StewardIQ</button>
        </div>
        <div>
          <h3 className="ti-sub-h">Engagement cohort</h3>
          <p className="muted ti-sub">Adds the chosen companies as proposed members of a StewardIQ programme, with asks from their failed indicators and lever gaps.</p>
          <fieldset className="ti-cohort" aria-label="Cohort">
            {a.companies.map((c) => (
              <label key={c.issuer_ref} className="ti-check">
                <input type="checkbox" checked={cohort.includes(c.issuer_ref)} onChange={(e) => setCohort(e.target.checked ? [...cohort, c.issuer_ref] : cohort.filter((x) => x !== c.issuer_ref))} />
                {c.company} <span className="mono muted">{c.letter_rating ?? ""}</span>
              </label>
            ))}
          </fieldset>
          <label className="ti-field">Programme name<input value={programme} onChange={(e) => setProgramme(e.target.value)} /></label>
          <button type="button" className="secondary" disabled={busy || cohort.length === 0 || !programme.trim()} onClick={() => act(async () => {
            const h = await slice6.handoffProgramme(a.assessment_id, cohort, programme.trim());
            const asks = Object.values((h.asks ?? {}) as Record<string, unknown[]>).reduce((n, x) => n + x.length, 0);
            return <>Pushed {cohort.length} compan{cohort.length === 1 ? "y" : "ies"} to “{programme.trim()}” with {asks} engagement ask{asks === 1 ? "" : "s"}. <a href="#/stewardship/workbench">Open StewardIQ →</a></>;
          })}>Push Selected Cohort → StewardIQ Programme</button>
        </div>
        <div>
          <h3 className="ti-sub-h">Committee pack</h3>
          <p className="muted ti-sub">One row per company in rank order, with group scores, exposure, coverage and override status.</p>
          <FileLink className="button-link" url={slice6.csvUrl(a.assessment_id)} name={`${a.assessment_id}.csv`}>Export CSV</FileLink>
        </div>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {note && <p className="muted" role="status">{note}</p>}
    </section>
  );
}

function CompanyModal({ a, c, onClose }: { a: Assessment; c: AssessedCompany; onClose: () => void }) {
  const qc = useQueryClient();
  const me = useMe();
  const letters = scaleOf(a.definition.rating_scale).bands.map((b) => b.letter);
  const [letter, setLetter] = useState("");
  const [rationale, setRationale] = useState("");
  const [evidence, setEvidence] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const parts = contributions(a.definition, c);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["transition", "assessment", a.assessment_id] });
      setRationale("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={`${c.rank}. ${c.company}`} onClose={onClose}>
      <p className="muted ti-sub">
        Composite {c.composite ?? "—"} · letter {c.letter_rating ?? "—"} · StewardIQ grade {c.stewardiq_grade ?? "—"} · <a href={companyHref(c.issuer_ref)}>Company page →</a>
      </p>
      <h3 className="ti-sub-h">Rating overrides (four eyes)</h3>
      <ul className="ti-history">
        {c.overrides.map((o) => (
          <li key={o.override_id}>
            <span className={`ti-origin${o.status === "ratified" ? " ti-origin-ratified" : ""}`}>{o.status === "proposed" ? <span className="proposed-tag">✎ Proposed</span> : o.status}</span>
            <span className="mono">{o.letter_rating}</span>
            <span className="muted ti-sub">{o.proposed_by}{o.ratified_by ? ` · ratified by ${o.ratified_by}` : ""} · {o.rationale}{o.evidence_url ? <> · <a href={o.evidence_url} target="_blank" rel="noreferrer">evidence</a></> : null}</span>
            {o.status === "proposed" && (o.proposed_by === me?.user_id
              ? <span className="muted ti-sub">Waiting for a second approver</span>
              : me?.role === "approver" && <button type="button" className="secondary" disabled={busy} onClick={() => act(() => slice6.ratifyOverride(a.assessment_id, o.override_id))}>Ratify</button>)}
          </li>
        ))}
        {c.overrides.length === 0 && <li className="muted">No override proposed.</li>}
      </ul>
      <form className="ti-override" onSubmit={(e) => { e.preventDefault(); void act(() => slice6.proposeOverride(a.assessment_id, { issuer_ref: c.issuer_ref, letter_rating: letter, rationale: rationale.trim(), evidence_url: evidence.trim() || null })); }}>
        <label className="ti-field">
          Letter rating
          <select value={letter} onChange={(e) => setLetter(e.target.value)}>
            <option value="" disabled>Choose…</option>
            {letters.map((l) => <option key={l} disabled={l === c.letter_rating}>{l}</option>)}
          </select>
        </label>
        <label className="ti-field ti-grow">Rationale (required)<input value={rationale} onChange={(e) => setRationale(e.target.value)} /></label>
        <label className="ti-field ti-grow">Evidence link<input type="url" value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="https://…" /></label>
        <button type="submit" disabled={busy || !rationale.trim() || !letter || letter === c.letter_rating}>Propose override</button>
      </form>
      <p className="muted ti-sub">The current letter is {c.letter_rating ?? "—"}; an override must change it. The person who proposes an override cannot ratify it.</p>

      <h3 className="ti-sub-h">Scorecard trace</h3>
      {a.definition.groups.map((g) => (
        <details key={g.id} className="ti-trace-details">
          <summary>
            <span>{g.id}{GROUP_NAMES[g.id] ? ` · ${GROUP_NAMES[g.id]}` : ""} ({g.indicators.length})</span>
            <span className="mono">score {c.groups[g.id]?.score ?? "—"} → {parts[g.id] ?? "—"}</span>
          </summary>
          <table className="data-table ti-trace">
            <tbody>
              {g.indicators.map((x) => <tr key={x.id}><td className="mono">{x.id}</td><td className="mono">{c.groups[g.id]?.indicators[x.id]?.output ?? "missing"}</td></tr>)}
            </tbody>
          </table>
        </details>
      ))}
      {c.levers.length > 0 && <p className="ti-sub">Levers: {c.levers.map((l) => `${l.name ?? "—"} (${l.verdict.replace(/_/g, " ")})`).join("; ")}</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </Modal>
  );
}
