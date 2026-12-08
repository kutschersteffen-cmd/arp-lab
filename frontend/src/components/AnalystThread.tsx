// The analyst agent's thread on the Agent screen (spec analyst-agent-lab, D7): `#/agent/analyst/<brief_id>`. The stream holds
// the brief (confirmed here) and the run's steps, the stage the package. Agent.tsx mounts these; the rules live in lib/analyst.ts.
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api/client";
import { ElapsedLine } from "./ElapsedLine";
import { apiMessage } from "../lib/apiError";
import { costText, durationText } from "../lib/argusFlow";
import { untilCancelled } from "../lib/agent";
import {
  BASE_UNIVERSE_LABEL,
  MEMO_EVENT,
  ROLE_LABEL,
  deckHref,
  isFinal,
  loadMemos,
  offLedgerLine,
  partialReason,
  saveMemo,
  sortedUniverse,
  splitLines,
  stepRows,
  threadStatus,
  type AnalystBrief,
  type AnalystMemo,
  type AnalystPackage,
} from "../lib/analyst";
import { usePoll } from "../lib/poll";
import { elapsedLabel } from "../lib/progress";
import "../styles/analyst.css";

const POLL_MS = 2000;
const LIST_MS = 5000;
const STATE_LABEL = { done: "Done", running: "Running", failed: "Failed", skipped: "Skipped", stopped: "Stopped", waiting: "Waiting", not_run: "Not run" } as const;
const THEME_LABEL = { ratified: "Ratified", draft: "Draft", missing: "Not in the catalog" } as const;

/** The analyst threads for the threads column: the server's briefs with the status of their newest run, plus the briefs this
 * browser remembers that the server did not list (the lists are re-read every 5 s; without them the memory carries the rail). */
export function useAnalystThreads(): AnalystMemo[] {
  const [memos, setMemos] = useState(loadMemos);
  const [served, setServed] = useState<AnalystMemo[]>([]);
  useEffect(() => {
    const reload = () => setMemos(loadMemos());
    window.addEventListener(MEMO_EVENT, reload);
    return () => window.removeEventListener(MEMO_EVENT, reload);
  }, []);
  usePoll(async () => {
    try {
      const [briefs, runs] = await Promise.all([api.listAnalystBriefs(), api.listAnalystRuns()]);
      setServed(briefs.map((b) => {
        const run = runs.find((r) => r.brief.brief_id === b.brief_id) ?? null; // newest first
        return { brief_id: b.brief_id, title: b.question.slice(0, 60), run_id: run?.run_id ?? null, status: threadStatus(run?.run_id ?? null, run), created_at: b.created_at };
      }));
    } catch {
      // not served (yet): the browser's memory carries the rail
    }
  }, LIST_MS);
  // A run this browser just started shows before the next list read has it.
  const started = (m: AnalystMemo) => (m.run_id === null ? memos.find((x) => x.brief_id === m.brief_id && x.run_id !== null) ?? m : m);
  const known = new Set(served.map((m) => m.brief_id));
  return [...served.map(started), ...memos.filter((m) => !known.has(m.brief_id))];
}

export type Analyst = ReturnType<typeof useAnalyst>;

/** The open analyst thread: its brief, its run and the package the run returns, polled while the run goes. */
export function useAnalyst(briefId: string | null) {
  const [brief, setBrief] = useState<AnalystBrief | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [pkg, setPkg] = useState<AnalystPackage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setBrief(null);
    setPkg(null);
    setError(null);
    const remembered = briefId === null ? null : (loadMemos().find((m) => m.brief_id === briefId)?.run_id ?? null);
    setRunId(remembered);
    if (briefId === null) return;
    // The server knows a brief's newest run; the browser's memory only stands in when the runs cannot be listed.
    return untilCancelled(
      Promise.all([api.getAnalystBrief(briefId), api.listAnalystRuns(briefId).catch(() => null)]),
      ([b, runs]) => {
        setBrief(b);
        if (runs === null) return;
        setRunId(runs[0]?.run_id ?? null);
        if (runs[0]) setPkg(runs[0]);
      },
      (e) => setError(apiMessage(e)),
    );
  }, [briefId]);

  const shown = pkg && pkg.run_id === runId ? pkg : null; // another thread's package stays hidden until this one's loads
  const running = runId !== null && !isFinal(shown?.status);
  usePoll(async () => {
    try {
      setPkg(await api.getAnalystRun(runId!));
      setError(null);
    } catch (e) {
      setError(apiMessage(e));
    }
  }, POLL_MS, running);

  const status = threadStatus(runId, shown);
  useEffect(() => {
    if (brief) saveMemo({ brief_id: brief.brief_id, title: brief.question.slice(0, 60), run_id: runId, status });
  }, [brief, runId, status]);

  /** Confirms the brief with the lists as edited (when it is not confirmed yet), then starts its run. */
  async function confirm(edit: { include: string[]; exclude: string[] }) {
    setBusy(true);
    setError(null);
    try {
      const confirmed = brief!.confirmed ? brief! : await api.confirmAnalystBrief(brief!.brief_id, edit);
      setBrief(confirmed);
      setPkg(null);
      setRunId((await api.startAnalystRun(confirmed.brief_id)).run_id);
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return { brief, runId, pkg: shown, running, busy, error, confirm };
}

/** The stream: the brief, to confirm or as confirmed, and the run's steps with their seconds. */
export function AnalystStream({ a, canRun }: { a: Analyst; canRun: boolean }) {
  const { brief } = a;
  if (!brief) return a.error ? <p className="error-text" role="alert">{a.error}</p> : <p className="muted" role="status">Loading the brief…</p>;
  return (
    <div className="an-thread">
      {a.error && <p className="error-text" role="alert">{a.error}</p>}
      <section className="ask-card" aria-labelledby="an-brief-h">
        <h2 id="an-brief-h">Analyst brief</h2>
        <p className="an-question">{brief.question}</p>
        <dl className="an-facts">
          <dt>Theme</dt>
          <dd>{brief.theme.name ?? "No match"} <span className="an-pill" data-state={brief.theme.status}>{THEME_LABEL[brief.theme.status]}</span></dd>
          <dt>Base universe</dt>
          <dd>{BASE_UNIVERSE_LABEL[brief.base_universe] ?? brief.base_universe}</dd>
          <dt>Language</dt>
          <dd>{brief.language}</dd>
        </dl>
        {brief.theme.status !== "ratified" && (
          <p className="an-note">
            {brief.theme.status === "missing"
              ? "This theme is not in the catalog. The run returns a preview and says what is missing."
              : "This theme is still a draft taxonomy. The run returns a preview until it is ratified."}
          </p>
        )}
        {!brief.confirmed ? (
          <BriefForm key={brief.brief_id} brief={brief} busy={a.busy} canRun={canRun} onConfirm={(edit) => void a.confirm(edit)} />
        ) : (
          <>
            <dl className="an-facts">
              <dt>Always include</dt>
              <dd>{brief.include.join(", ") || "none"}</dd>
              <dt>Always exclude</dt>
              <dd>{brief.exclude.join(", ") || "none"}</dd>
            </dl>
            {a.runId === null && (
              <div className="an-actions">
                <button type="button" disabled={a.busy || !canRun} onClick={() => void a.confirm({ include: brief.include, exclude: brief.exclude })}>{a.busy ? "Starting…" : "Start run"}</button>
              </div>
            )}
          </>
        )}
      </section>
      {a.runId !== null && <Steps a={a} />}
    </div>
  );
}

/** The lists to edit and the button that confirms the brief and starts its run. */
function BriefForm({ brief, busy, canRun, onConfirm }: { brief: AnalystBrief; busy: boolean; canRun: boolean; onConfirm: (edit: { include: string[]; exclude: string[] }) => void }) {
  const [include, setInclude] = useState(brief.include.join("\n"));
  const [exclude, setExclude] = useState(brief.exclude.join("\n"));
  return (
    <>
      <div className="an-lists">
        <label className="field-label">Always include (one per line)
          <textarea value={include} onChange={(e) => setInclude(e.target.value)} rows={3} />
        </label>
        <label className="field-label">Always exclude (one per line)
          <textarea value={exclude} onChange={(e) => setExclude(e.target.value)} rows={3} />
        </label>
      </div>
      <div className="an-actions">
        <button type="button" disabled={busy || !canRun} onClick={() => onConfirm({ include: splitLines(include), exclude: splitLines(exclude) })}>
          {busy ? "Starting…" : "Confirm and run"}
        </button>
      </div>
      {!canRun && <p className="muted">Starting a run needs the analyst role.</p>}
    </>
  );
}

function Steps({ a }: { a: Analyst }) {
  const steps = stepRows(a.pkg?.trace.steps ?? [], a.running);
  const done = a.pkg !== null && isFinal(a.pkg.status);
  return (
    <section className="ask-card" aria-labelledby="an-run-h">
      <h2 id="an-run-h">Run</h2>
      <ol className="an-steps" aria-label="Steps">
        {steps.map((s) => (
          <li key={s.name} data-state={s.state}>
            <span className="an-step-label">{s.label}</span>
            <span className="an-step-state">{STATE_LABEL[s.state]}</span>
            <span className="an-step-time mono">{s.seconds !== null ? durationText(s.seconds) : ""}</span>
          </li>
        ))}
      </ol>
      {a.running && <ElapsedLine text={(s) => `Working… ${elapsedLabel(s)} elapsed. This can take a few minutes; keep this page open.`} />}
      {done && <p className="an-sub" role="status">{headline(a.pkg!)}. The result is in the Stage.</p>}
    </section>
  );
}

const headline = (pkg: AnalystPackage) =>
  ({ complete: "Complete", partial: "Partial result", failed: "The run failed" } as Record<string, string>)[pkg.status] ?? pkg.status;

/** The stage: the package once the run has ended. */
export function AnalystStage({ a, head }: { a: Analyst; head?: ReactNode }) {
  const pkg = a.pkg && isFinal(a.pkg.status) ? a.pkg : null;
  const supported = pkg?.verdicts.filter((v) => v.verdict === "supported").length ?? 0;
  return (
    <>
      <div className="agent-side-head">
        <h2>Result</h2>
        {head}
      </div>
      {!pkg ? (
        <p className="muted">{a.runId === null ? "Confirm the brief to start the run." : "The universe, bands and open points appear here when the run has ended."}</p>
      ) : (
        <div className="an-thread">
          <p className="an-sub">
            {headline(pkg)} · {durationText(pkg.trace.seconds)} · {costText(pkg.trace.cost_usd)} · {pkg.universe.length} {pkg.universe.length === 1 ? "company" : "companies"}
            {pkg.verdicts.length > 0 && ` · ${supported} of ${pkg.verdicts.length} claims supported by a page`}
          </p>
          {pkg.partial_reason && <p className="an-note">{partialReason(pkg.partial_reason)}</p>}
          {pkg.report_id && <p><a className="button-link" href={deckHref(pkg.report_id)}>Open the deck</a></p>}
          {pkg.universe.length > 0 && (
            <div className="table-wrap">
              <table className="data-table" aria-label="Universe">
                <thead>
                  <tr><th scope="col">Company</th><th scope="col">Role</th><th scope="col">Band</th><th scope="col">Why</th></tr>
                </thead>
                <tbody>
                  {sortedUniverse(pkg.universe).map((m) => (
                    <tr key={m.company_id ?? `${m.name}/${m.isin ?? m.ticker ?? ""}`}>
                      <th scope="row">
                        {m.company_id ? <a href={`#/companies/${encodeURIComponent(m.company_id)}`}>{m.name}</a> : m.name}
                        {offLedgerLine(m) && <span className="an-drivers">{offLedgerLine(m)}</span>}
                      </th>
                      <td>{ROLE_LABEL[m.role]}</td>
                      <td className="mono">{(m.company_id && pkg.rating?.bands[m.company_id]) || "–"}</td>
                      <td>
                        {m.reason}
                        {m.company_id && (pkg.rating?.drivers[m.company_id] ?? []).length > 0 && <span className="an-drivers">Drivers: {pkg.rating!.drivers[m.company_id].join(", ")}</span>}
                        <div className="an-pages">
                          {m.evidence.length === 0 && <span className="muted">No page cited</span>}
                          {m.evidence.map((e, i) => <span key={i} className="mono" title={e.quote}>{e.doc_id} p. {e.page}</span>)}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {pkg.open_points.length > 0 && (
            <section aria-labelledby="an-open-h">
              <h3 id="an-open-h">Open points</h3>
              <ul>{pkg.open_points.map((p, i) => <li key={i}>{p}</li>)}</ul>
            </section>
          )}
        </div>
      )}
    </>
  );
}
