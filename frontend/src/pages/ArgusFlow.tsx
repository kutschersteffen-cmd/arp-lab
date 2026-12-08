import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { CompanyFields, CompanyPicker, type OneCompany } from "../components/CompanyPicker";
import { AskArpCard } from "../components/argus/AskArpCard";
import { ScreenHead } from "../components/argus/ScreenHead";
import { SetupChain } from "../components/argus/SetupChain";
import { companiesLocked, continueFilesLabel, documentsText, extractedBeforeText, flowHref, identifierList, identityPolls, identityStatus, matchedText, setupTarget, typedCompany } from "../lib/argusFlow";
import { companiesSummary } from "../lib/argusStart";
import { errorDetail } from "../lib/barrier";
import { neighbour, useRowFocus } from "../lib/rowFocus";
import { ArgusDocuments } from "./ArgusDocuments";
import { ArgusFlowSettings } from "./ArgusFlowSettings";
import { ReviewAndStart } from "./ReviewAndStart";
import "../styles/argusSetup.css";
import { ArgusSchema } from "./ArgusSchema";
import type { ArgusFlow as Flow } from "../types";

/** Step 1: one row's Name, Ticker, ISIN, LEI and CIK, open for a correction. Saving registers the row again. */
function EditCompanyRow({ company, busy, onSave, onCancel }: {
  company: Flow["companies"][number];
  busy: boolean;
  onSave: (company: OneCompany) => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState({ name: company.name, ticker: company.ticker ?? "", isin: company.isin ?? "", lei: company.lei ?? "", cik: company.cik ?? "" });
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => ref.current?.querySelector("input")?.focus(), []); // Edit was just removed from under the keyboard's focus
  return (
    <tr>
      <td colSpan={8}>
        <form
          ref={ref}
          className="argus-one"
          aria-label={`Edit ${company.name}`}
          onSubmit={(e) => {
            e.preventDefault();
            if (!busy) onSave(typedCompany(form));
          }}
        >
          <fieldset>
            <legend>Edit {company.name}</legend>
            <CompanyFields value={form} onChange={setForm} />
            {/* aria-disabled, not disabled: a disabled button loses the keyboard's focus, and a Save that fails never gets it back */}
            <button type="submit" aria-disabled={busy}>Save</button>
            <button type="button" className="link-button" onClick={onCancel}>Cancel</button>
          </fieldset>
        </form>
      </td>
    </tr>
  );
}

/** #/argus/<flow_id>/<step>: one extraction being set up (Settings, Companies, Documents, Schema). The flow lives on the server, so a reload or a teammate's link shows the same step and data.
 * The retired steps 4 and 5 and /review send you to where the flow's run is now (Monitor, Review). */
export function ArgusFlow({ flowId, param, itemKey }: { flowId: string; param: string | undefined; itemKey?: string }) {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The step 1 row being edited: its position and name, not its company_id, which an identity result can change
  // while the form is open. `opened` is the id it was opened under, the form's key, so what was typed stays.
  const [editing, setEditing] = useState<{ row: number; name: string; opened: string } | null>(null);
  const [companiesTable, focusRow] = useRowFocus();
  const [reviewing, setReviewing] = useState(false);
  const [schemaName, setSchemaName] = useState<string | null>(null);
  const target = flow ? setupTarget(param, flow, itemKey) : null;
  const step = target && "step" in target ? target.step : null;
  // A retired step is read fresh (the flow shown may be older than its run) before it sends you on.
  const retired = param === "4" || param === "5" || param === "review";
  useEffect(() => {
    if (!flow || retired || !target || !("to" in target)) return;
    window.location.replace(target.to);
  }, [flow, retired, target]);
  useEffect(() => {
    if (!retired) return;
    let live = true;
    api.getArgusFlow(flowId).then((f) => live && window.location.replace((setupTarget(param, f, itemKey) as { to: string }).to), () => {});
    return () => {
      live = false;
    };
  }, [retired, flowId, param, itemKey]);

  // the chosen schema's name is the page's title; until it is read (or when none is chosen) the title stays "New extraction"
  const choice = flow?.schema_choice;
  const choiceId = choice?.schema_id ?? null;
  const choiceVersion = choice?.version ?? null;
  useEffect(() => {
    setSchemaName(null);
    if (!choiceId || !choiceVersion) return;
    let live = true;
    api.getSchema(choiceId, choiceVersion).then((s) => live && setSchemaName(s.name), () => {});
    return () => {
      live = false;
    };
  }, [choiceId, choiceVersion]);

  // bumped at the start and end of every change, so a background read that began before it is dropped
  const changes = useRef(0);
  // Read again on every step change: a run that finished on step 4 changes what step 3 must show (the repeat
  // warning), and a stale flow let Start through to a 400 that named a list not on screen.
  useEffect(() => {
    const at = changes.current;
    api.getArgusFlow(flowId).then(
      (f) => at === changes.current && setFlow(f),
      (e: Error) => at === changes.current && (/not found/i.test(e.message) ? setMissing(true) : setError(errorDetail(e))),
    );
  }, [flowId, param]);

  const act = useCallback(async (fn: () => Promise<Flow | void>) => {
    changes.current++;
    setBusy(true);
    setError("");
    try {
      const f = await fn();
      if (f) setFlow(f);
      return true;
    } catch (e) {
      setError(errorDetail(e as Error));
      return false;
    } finally {
      changes.current++;
      setBusy(false);
    }
  }, []);
  const refresh = useCallback(() => {
    const at = changes.current;
    api.getArgusFlow(flowId).then((f) => at === changes.current && setFlow(f), () => {}); // a failed poll just waits for the next
  }, [flowId]);
  // an identity run's result is applied on the server when the flow is read after the run has ended
  const identityRuns = identityPolls(flow?.identity?.status);
  useEffect(() => {
    if (step !== 1 || !identityRuns) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [step, identityRuns, refresh]);

  if (missing)
    return (
      <div className="page">
        <h1>Argus</h1>
        <p>This extraction does not exist.</p>
        <a href="#/argus">Back to Argus</a>
      </div>
    );
  if (!flow) return <div className="page">{error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>}</div>;

  const unmatched = flow.rows.filter((r) => r.problem);
  const identity = identityStatus(flow.identity_run_id, flow.identity?.status ?? null, unmatched.length);
  const unmatchedCompanies = flow.companies.filter((c) => !c.entity_id);
  const n = flow.companies.length;
  const locked = companiesLocked(flow);

  if (step === null) return <div className="page"><p className="muted" role="status">Loading…</p></div>;

  return (
    <div className="page argus-flow">
      <ScreenHead screen="New extraction" crumbs={<><span className="mono scr-run">{flow.flow_id}</span>{n > 0 && <> · {companiesSummary(flow.companies.map((c) => c.name))}</>}</>}>
        {step === "settings" && <a className="button-link" href={flowHref(flow.flow_id, 1)}>Continue to companies</a>}
        {step === 1 && (
          <button
            type="button"
            disabled={busy || n === 0}
            onClick={() =>
              act(async () => {
                const f = await api.patchArgusFlow(flow.flow_id, { step: 2 });
                window.location.hash = flowHref(flow.flow_id, 2);
                return f;
              })
            }
          >
            Continue to documents
          </button>
        )}
        {step === 2 && (
          <button
            type="button"
            disabled={busy || continueFilesLabel(flow.files).disabled}
            onClick={() =>
              act(async () => {
                const f = await api.patchArgusFlow(flow.flow_id, { step: 3 });
                window.location.hash = flowHref(flow.flow_id, 3);
                return f;
              })
            }
          >
            Continue to schema
          </button>
        )}
        {step === 3 && <button type="button" disabled={busy || !flow.schema_choice || n === 0} onClick={() => setReviewing(true)}>Review and start</button>}
      </ScreenHead>
      <SetupChain flowId={flow.flow_id} current={step} />
      {error && <p className="error-text" role="alert">{error}</p>}
      {reviewing && <ReviewAndStart flow={flow} schemaName={schemaName} onClose={() => setReviewing(false)} />}
      {step === "settings" ? (
        <ArgusFlowSettings flow={flow} busy={busy} act={act} />
      ) : step === 2 ? (
        <ArgusDocuments
          flow={flow}
          busy={busy}
          act={act}
          refresh={refresh}
        />
      ) : step === 3 ? (
        <ArgusSchema flow={flow} busy={busy} act={act} />
      ) : (
        <div className="stp">
          <div className="stp-main">
            <div className="table-wrap">
              <table ref={companiesTable} tabIndex={-1} className="data-table stack-on-phone argus-companies" aria-label="Companies">
                <thead>
                  <tr>
                    <th scope="col">Company</th>
                    <th scope="col">Matched</th>
                    <th scope="col">Identifiers</th>
                    <th scope="col">Sector</th>
                    <th scope="col">Country</th>
                    <th scope="col">Extracted before</th>
                    <th scope="col">Documents on file</th>
                    {!locked && <th scope="col"><span className="visually-hidden">Actions</span></th>}
                  </tr>
                </thead>
                <tbody>
                  {flow.rows.map((r, i) => !locked && editing?.row === i && editing.name === r.name && flow.companies.some((c) => c.company_id === r.company_id) ? (
                    <EditCompanyRow
                      key={`edit:${editing.opened}`}
                      company={flow.companies.find((c) => c.company_id === r.company_id)!}
                      busy={busy}
                      onCancel={() => (setEditing(null), focusRow(r.company_id))}
                      onSave={async (company) => {
                        if (!(await act(() => api.updateFlowCompany(flow.flow_id, r.company_id, company)))) return;
                        setEditing(null);
                        focusRow(r.company_id); // a row whose key the edit changed is not found: the table takes focus
                      }}
                    />
                  ) : (
                    <tr key={r.company_id} data-row={r.company_id} className={r.problem ? "argus-row-await argus-row-issue" : undefined}>
                      <td data-label="Company">
                        <div>
                          <span className="xbrl-name">{r.name}</span>
                          {r.central_id && <span className="xbrl-sub mono">Central ID {r.central_id}</span>}
                        </div>
                      </td>
                      <td data-label="Matched" className={r.problem ? "await-text" : undefined}>{matchedText(r.problem)}</td>
                      <td data-label="Identifiers" className="mono">
                        {/* one block, so the identifiers stack inside a phone's label/value row */}
                        {identifierList(r).length > 0 && <div>{identifierList(r).map((x) => <span key={x} className="xbrl-sub">{x}</span>)}</div>}
                      </td>
                      <td data-label="Sector">{r.sector ?? ""}</td>
                      <td data-label="Country">{r.country ?? ""}</td>
                      <td data-label="Extracted before">{extractedBeforeText(r.extracted_before)}</td>
                      <td data-label="Documents on file">{documentsText(r.documents, r.document_types)}</td>
                      {!locked && (
                        <td>
                          <span className="row-actions">
                            <button type="button" className="link-button" aria-label={`Edit ${r.name}`} disabled={busy} onClick={() => setEditing({ row: i, name: r.name, opened: r.company_id })}>Edit</button>
                            <button
                              type="button"
                              className="link-button"
                              aria-label={`Remove ${r.name}`}
                              aria-disabled={busy} // as Save: the button keeps the focus while, and after, a Remove fails
                              onClick={async () => {
                                if (busy || !(await act(() => api.removeFlowCompany(flow.flow_id, r.company_id)))) return;
                                setEditing((e) => (e && i < e.row ? { ...e, row: e.row - 1 } : e)); // a form open further down moves up with its row
                                focusRow(neighbour(flow.rows, i)?.company_id);
                              }}
                            >
                              Remove
                            </button>
                          </span>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {n === 0 && <p className="muted">No companies yet. Upload a list, pick a saved universe or add one company.</p>}
          </div>
          <aside className="stp-rail" aria-label="Selected companies">
            <div className="stp-rail-head">
              <h2>Selected</h2>
              <span className="mono">{n}</span>
            </div>
            <AskArpCard
              flowId={flow.flow_id}
              step={1}
              watch={flow.rows.map((r) => `${r.company_id}:${r.problem ?? ""}`).join("|")}
              disabled={busy || locked}
              onAction={(a) => {
                const i = flow.rows.findIndex((r) => r.company_id === a.company_id);
                if (i >= 0) setEditing({ row: i, name: flow.rows[i].name, opened: a.company_id });
              }}
            />
            <div className="row-actions argus-flow-actions">
              {identity && (
                <span role="status">
                  {identity.text} <a href="#/history">Open identity runs</a>
                </span>
              )}
              {unmatched.length > 0 && (!identity || identity.again) && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const run = await api.startIdentityRun({ companies: unmatchedCompanies });
                      return api.patchArgusFlow(flow.flow_id, { identity_run_id: run.run_id });
                    })
                  }
                >
                  Resolve identities
                </button>
              )}
            </div>
            <CompanyPicker
              busy={busy}
              onUpload={(file) => act(() => api.uploadFlowCompanies(flow.flow_id, file))}
              onUniverse={(path) => act(() => api.addFlowCompanies(flow.flow_id, { universe_path: path }))}
              onAddOne={(company) => act(() => api.addFlowCompanies(flow.flow_id, { company }))}
            />
          </aside>
        </div>
      )}
    </div>
  );
}
