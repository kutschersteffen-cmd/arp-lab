import { useEffect, useState } from "react";
import { api } from "../api/client";
import { costText, durationText, tokenText } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import { walkthroughHref } from "../lib/walkthrough";
import type { RunWalkthrough } from "../types";

const STEPS: [string, string][] = [["read", "Read"], ["find", "Find passages"], ["extract", "Extract"], ["check", "Check"], ["combine", "Combine"]];

/** Argus › Walkthrough › Whole run: what the run spent, and where, field by company. */
export function ArgusRunWalkthrough({ runId }: { runId: string }) {
  const [w, setW] = useState<RunWalkthrough | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<{ field: string; company: string } | null>(null);
  useEffect(() => {
    let live = true;
    api.getRunWalkthrough(runId).then((r) => live && setW(r), (e: Error) => live && setError(errorDetail(e)));
    return () => {
      live = false;
    };
  }, [runId]);
  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (!w) return <p className="muted" role="status">Loading…</p>;

  const fieldKey = (c: RunWalkthrough["cells"][number]) => c.field_id ?? c.field ?? "";
  const fields = [...new Set(w.cells.map(fieldKey))];
  const names = new Map(w.cells.map((c) => [fieldKey(c), c.field ?? c.field_id ?? ""]));
  const companies = [...new Map(w.cells.map((c) => [c.company_id ?? "", c.company ?? c.company_id ?? ""])).entries()];
  const at = (field: string, company: string) => w.cells.filter((c) => fieldKey(c) === field && c.company_id === company);
  const tiles: [string, string][] = [
    ["VALUES", String(w.values)], ["TIME", durationText(w.seconds)], ["TOKENS", tokenText(w.tokens)],
    ["COST", costText(w.cost_usd)], ["SECOND MODEL DISAGREED", String(w.disagreed)],
  ];
  const cells = picked ? at(picked.field, picked.company) : [];
  const stepSeconds = (key: string) => (key === "read" ? w.reads[picked!.company] ?? null : cells.reduce((n, c) => n + (c.steps[key] ?? 0), 0));
  const valueHref = cells[0] && walkthroughHref(runId, picked!.company, cells[0].field_id ?? picked!.field, cells[0].period_end);

  return (
    <section aria-label="Whole run">
      <div className="argus-run-tiles">
        {tiles.map(([label, value]) => (
          <div key={label} className="argus-run-tile"><span className="argus-kicker">{label}</span> <strong>{value}</strong></div>
        ))}
      </div>
      <div className="table-wrap">
        <table className="data-table argus-run-walk" aria-label="Seconds per value">
          <thead>
            <tr>
              <th scope="col">Field</th>
              {companies.map(([id, name]) => <th key={id} scope="col">{name}</th>)}
            </tr>
          </thead>
          <tbody>
            {fields.map((f) => (
              <tr key={f}>
                <th scope="row">{names.get(f)}</th>
                {companies.map(([id]) => (
                  <td key={id}>
                    {at(f, id).length === 0 ? "—" : (
                      <button type="button" className="link-button" aria-pressed={picked?.field === f && picked.company === id} onClick={() => setPicked({ field: f, company: id })}>
                        {durationText(at(f, id).reduce((n, c) => n + c.seconds, 0))}
                      </button>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {picked && cells.length > 0 && (
        <section className="card" aria-label="Steps of this value">
          <h2 className="argus-ask-head">{names.get(picked.field)} · {companies.find(([id]) => id === picked.company)?.[1]}</h2>
          <ol className="argus-run-steps">
            {STEPS.map(([key, label]) => {
              const s = stepSeconds(key);
              return <li key={key}><span>{label}</span> <strong>{s == null ? "—" : durationText(s)}</strong></li>;
            })}
          </ol>
          <p className="row-actions">
            <a href={valueHref}>Open the value</a>
            <a href={valueHref}>Show the passage</a>
          </p>
        </section>
      )}
    </section>
  );
}
