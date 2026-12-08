import { useState } from "react";
import { api } from "../api/client";
import { ElapsedLine } from "../components/ElapsedLine";
import { ScreenHead } from "../components/ScreenHead";
import { apiMessage } from "../lib/apiError";
import {
  ROLE_LABEL,
  deckHref,
  isFinal,
  partialReason,
  sortedUniverse,
  splitLines,
  stepRows,
  type AnalystBrief,
  type AnalystPackage,
} from "../lib/analyst";
import { costText, durationText } from "../lib/argusFlow";
import { elapsedLabel } from "../lib/progress";
import { usePoll } from "../lib/poll";
import { useMe } from "../lib/reviewer";
import "../styles/analyst.css";

const EXAMPLE = "Baue mir ein Universum für Netzspeicher und bewerte es";
const STATE_LABEL = { done: "Done", running: "Running", failed: "Failed", skipped: "Skipped", stopped: "Stopped", waiting: "Waiting", not_run: "Not run" } as const;
const THEME_LABEL = { ratified: "Ratified", draft: "Draft", missing: "Not in the catalog" } as const;

/** `#/analyst` (lab): a question, its brief to confirm, then the run's steps and the package it returns. */
export function Analyst() {
  const me = useMe();
  const canRun = me != null && me.role !== "viewer";
  const [question, setQuestion] = useState("");
  const [brief, setBrief] = useState<AnalystBrief | null>(null);
  const [include, setInclude] = useState("");
  const [exclude, setExclude] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [pkg, setPkg] = useState<AnalystPackage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const running = runId !== null && !isFinal(pkg?.status);
  usePoll(
    async () => {
      try {
        setPkg(await api.getAnalystRun(runId!));
        setError(null);
      } catch (e) {
        setError(apiMessage(e));
      }
    },
    2000,
    running,
  );

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const makeBrief = () =>
    act(async () => {
      const b = await api.createAnalystBrief(question.trim());
      setBrief(b);
      setInclude(b.include.join("\n"));
      setExclude(b.exclude.join("\n"));
    });

  const confirmAndRun = () =>
    act(async () => {
      const confirmed = await api.confirmAnalystBrief(brief!.brief_id, { include: splitLines(include), exclude: splitLines(exclude) });
      setBrief(confirmed);
      setPkg(null);
      setRunId((await api.startAnalystRun(confirmed.brief_id)).run_id);
    });

  const startOver = () => {
    setBrief(null);
    setRunId(null);
    setPkg(null);
    setError(null);
  };

  return (
    <div className="page scr-page an-page">
      <ScreenHead
        workspace={["Lab", undefined]}
        crumbs={[["Analyst agent"]]}
        title="Analyst agent"
        lead="Ask for a universe in a sentence. The agent finds the theme, builds and rates the universe from filings, checks its claims against the pages and writes a deck."
      />
      {error && <p className="error-text" role="alert">{error}</p>}
      {!canRun && <p className="muted">Starting a run needs the analyst role.</p>}

      {!brief && (
        <form className="card an-ask" onSubmit={(e) => { e.preventDefault(); void makeBrief(); }}>
          <label className="field-label" htmlFor="an-question">Your question</label>
          <textarea id="an-question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={EXAMPLE} rows={2} />
          <div className="an-actions">
            <button type="submit" disabled={busy || !canRun || !question.trim()}>{busy ? "Reading your question…" : "Continue"}</button>
            <button type="button" className="secondary" onClick={() => setQuestion(EXAMPLE)}>Use the example</button>
          </div>
        </form>
      )}

      {brief && !runId && (
        <section className="card" aria-labelledby="an-brief-h">
          <h2 id="an-brief-h">Brief</h2>
          <p className="an-question">{brief.question}</p>
          <dl className="an-facts">
            <dt>Theme</dt>
            <dd>
              {brief.theme.name ?? "No match"} <span className="an-pill" data-state={brief.theme.status}>{THEME_LABEL[brief.theme.status]}</span>
            </dd>
            <dt>Base universe</dt>
            <dd>{brief.base_universe === "msci_world" ? "MSCI World companies in the ledger" : brief.base_universe}</dd>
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
          <div className="an-lists">
            <label className="field-label">Always include (one per line)
              <textarea value={include} onChange={(e) => setInclude(e.target.value)} rows={3} />
            </label>
            <label className="field-label">Always exclude (one per line)
              <textarea value={exclude} onChange={(e) => setExclude(e.target.value)} rows={3} />
            </label>
          </div>
          <div className="an-actions">
            <button type="button" disabled={busy || !canRun} onClick={() => void confirmAndRun()}>{busy ? "Starting…" : "Confirm and run"}</button>
            <button type="button" className="secondary" disabled={busy} onClick={startOver}>Change the question</button>
          </div>
        </section>
      )}

      {runId && <RunView pkg={pkg} running={running} onNew={startOver} />}
    </div>
  );
}

function RunView({ pkg, running, onNew }: { pkg: AnalystPackage | null; running: boolean; onNew: () => void }) {
  const steps = stepRows(pkg?.trace.steps ?? [], running);
  return (
    <>
      <section className="card" aria-labelledby="an-run-h">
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
        {running && <ElapsedLine text={(s) => `Working… ${elapsedLabel(s)} elapsed. This can take a few minutes; keep this page open.`} />}
      </section>
      {pkg && isFinal(pkg.status) && <PackageView pkg={pkg} onNew={onNew} />}
    </>
  );
}

function PackageView({ pkg, onNew }: { pkg: AnalystPackage; onNew: () => void }) {
  const supported = pkg.verdicts.filter((v) => v.verdict === "supported").length;
  const rows = sortedUniverse(pkg.universe);
  const headline = ({ complete: "Complete", partial: "Partial result", failed: "The run failed" } as Record<string, string>)[pkg.status];
  return (
    <>
      <section className="card" aria-labelledby="an-result-h">
        <h2 id="an-result-h">{headline}</h2>
        <p className="an-sub">
          {durationText(pkg.trace.seconds)} · {costText(pkg.trace.cost_usd)} · {pkg.universe.length} {pkg.universe.length === 1 ? "company" : "companies"}
          {pkg.verdicts.length > 0 && ` · ${supported} of ${pkg.verdicts.length} claims supported by a page`}
        </p>
        {pkg.partial_reason && <p className="an-note">{partialReason(pkg.partial_reason)}</p>}
        <div className="an-actions">
          {pkg.report_id && <a className="button-link" href={deckHref(pkg.report_id)}>Open the deck</a>}
          <button type="button" className="secondary" onClick={onNew}>New question</button>
        </div>
      </section>

      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table" aria-label="Universe">
            <thead>
              <tr><th scope="col">Company</th><th scope="col">Role</th><th scope="col">Band</th><th scope="col">Why</th><th scope="col">Pages</th></tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.company_id}>
                  <th scope="row"><a href={`#/companies/${encodeURIComponent(m.company_id)}`}>{m.name}</a></th>
                  <td>{ROLE_LABEL[m.role]}</td>
                  <td className="mono">{pkg.rating?.bands[m.company_id] ?? "–"}</td>
                  <td>
                    {m.reason}
                    {(pkg.rating?.drivers[m.company_id] ?? []).length > 0 && <span className="an-drivers"> Drivers: {pkg.rating!.drivers[m.company_id].join(", ")}</span>}
                  </td>
                  <td>
                    <div className="an-pages">
                      {m.evidence.length === 0 && <span className="muted">none</span>}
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
        <section className="card an-open" aria-labelledby="an-open-h">
          <h2 id="an-open-h">Open points</h2>
          <ul>
            {pkg.open_points.map((p, i) => <li key={i}>{p}</li>)}
          </ul>
        </section>
      )}
    </>
  );
}
