import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api/client";
import { AskArpCard } from "../components/argus/AskArpCard";
import { FileImg } from "../components/FileLink";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { DOC_TYPES, askFirstLine, continueFilesLabel, docTypeLabel, previousYear, readingText, searchStatusText } from "../lib/argusFlow";
import type { ArgusFlow as Flow, FlowFile } from "../types";

type Source = "upload" | "import" | "filings" | "filings_web";
const SOURCES: [Source, string][] = [
  ["upload", "I upload them"],
  ["import", "From the import folder (not available yet)"],
  ["filings", "Official filings"],
  ["filings_web", "Filings + company websites"],
];
const SOURCE_WORDS: Record<FlowFile["source"], string> = { upload: "Uploaded", filings: "Official filing", web: "Company website" };

/** Step 2 of an Argus flow: find or take the companies' documents, check each, keep or remove it in this flow. */
export function ArgusDocuments({ flow, busy, act, refresh }: {
  flow: Flow;
  busy: boolean;
  act: (fn: () => Promise<Flow | void>) => void;
  refresh: () => void;
}) {
  const [docType, setDocType] = useState("10-K");
  const [hover, setHover] = useState<{ key: string; top: number; left: number } | null>(null);
  const [open, setOpen] = useState<ActiveSource | null>(null);
  const year = flow.reporting_year ?? previousYear(new Date());
  const running = flow.discovery && !["completed", "partially_completed", "failed", "cancelled"].includes(flow.discovery.status);
  const id = flow.flow_id;

  // a discovery run writes its files as it goes: read the flow again until the run ends
  useEffect(() => {
    if (!running) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [running, refresh]);

  // fixed to the viewport and rendered on <body>: the table's scroll box would clip a preview placed inside it
  const showPreview = (key: string, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setHover({ key, top: Math.min(r.bottom + 6, window.innerHeight - 300), left: r.left });
  };
  const go = continueFilesLabel(flow.files);
  const real = flow.files.filter((f) => !f.duplicate_of);
  const uploaded = new Map<string, FlowFile[]>();
  for (const f of real) if (f.source === "upload" && f.state !== "removed") uploaded.set(f.company_id, [...(uploaded.get(f.company_id) ?? []), f]);
  const kept = real.filter((f) => f.state === "kept").length;
  const needLook = real.filter((f) => !f.passes && f.state !== "removed").length;
  const noFile = flow.companies.filter((c) => !real.some((f) => f.company_id === c.company_id && f.state !== "removed")).length;
  const rawUrl = (f: FlowFile) => api.documentRawUrl(f.company_id, f.doc_type, f.filename);

  return (
    <div className={open ? "argus-docs stp-docs argus-docs-open" : "argus-docs stp-docs"}>
      <div className="argus-docs-main">
        <p className="stp-strip" aria-label="Documents of this run">
          <span><b>{real.length}</b> {real.length === 1 ? "document" : "documents"}</span>
          <span><b>{kept}</b> kept</span>
          <span><b>{needLook}</b> {needLook === 1 ? "needs" : "need"} a look</span>
          <span><b>{noFile}</b> {noFile === 1 ? "company" : "companies"} without a file</span>
          <span className="stp-strip-end">{go.text}</span>
        </p>
        <section className="card argus-docs-setup" aria-label="Where the documents come from">
          <label className="field-label argus-year">
            Reporting year
            <input
              id="argus-reporting-year"
              type="number"
              min={1990}
              max={2100}
              defaultValue={year}
              key={year}
              disabled={busy}
              onBlur={(e) => {
                const y = Number(e.target.value);
                if (y && y !== year) act(() => api.patchArgusFlow(id, { reporting_year: y }));
              }}
            />
          </label>
          <fieldset className="argus-sources">
            <legend>Documents</legend>
            {SOURCES.map(([value, label]) => (
              <label key={value} className="argus-source">
                <input
                  type="radio"
                  name="argus-source"
                  value={value}
                  checked={flow.source === value}
                  disabled={busy || value === "import"}
                  onChange={() => act(() => api.patchArgusFlow(id, { source: value }))}
                />
                {label}
              </label>
            ))}
          </fieldset>
          {(flow.source === "filings" || flow.source === "filings_web") && (
            <div className="row-actions">
              {/* not disabled while a search runs: a search whose worker died stays "running", and the server refuses a live one */}
              <button type="button" disabled={busy} onClick={() => act(() => api.findFlowDocuments(id))}>
                Find documents
              </button>
              {flow.discovery && (
                <span role="status" className="muted">
                  {searchStatusText(flow.discovery.status, flow.files.length)} <a href="#/history">Run history</a>
                </span>
              )}
            </div>
          )}
          {flow.source === "upload" && (
            <div className="argus-uploads">
              <div className="argus-uploads-bar">
                <label className="field-label">
                  Type
                  <select id="argus-upload-type" value={docType} onChange={(e) => setDocType(e.target.value)}>
                    {DOC_TYPES.map(([v, l]) => (
                      <option key={v} value={v}>{l}</option>
                    ))}
                  </select>
                </label>
                <span className="muted argus-uploads-count" role="status">
                  {uploaded.size} of {flow.companies.length} companies have a file
                </span>
              </div>
              <ul className="argus-upload-rows" aria-label="Upload a file per company">
                {flow.companies.map((c) => {
                  const mine = uploaded.get(c.company_id) ?? [];
                  return (
                    <li key={c.company_id} className="argus-upload-row">
                      <span className="argus-upload-co">{c.name}</span>
                      <span className={mine.length ? "argus-upload-file" : "argus-upload-file muted"}>
                        <i className={mine.length ? "argus-upload-dot argus-upload-dot-ok" : "argus-upload-dot"} aria-hidden="true" />
                        {mine.length ? <span className="argus-upload-name" title={mine.map((f) => f.filename).join(", ")}>{mine.map((f) => f.filename).join(", ")}</span> : "No file yet"}
                      </span>
                      <button
                        type="button"
                        className={mine.length ? "link-button" : "secondary"}
                        disabled={busy}
                        aria-label={`${mine.length ? "Add another" : "Add file"} for ${c.name}`}
                        onClick={() => document.getElementById(`argus-upload-${c.company_id}`)?.click()}
                      >
                        {mine.length ? "Add another" : "Add file"}
                      </button>
                      <input
                        id={`argus-upload-${c.company_id}`}
                        className="visually-hidden"
                        aria-label={c.name}
                        tabIndex={-1}
                        type="file"
                        accept=".pdf,.html,.htm,.txt,.xlsx"
                        disabled={busy}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = "";
                          if (file) act(() => api.uploadFlowDocument(id, c.company_id, docType, file));
                        }}
                      />
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>

        <div className="argus-ask-row">
          <AskArpCard
            flowId={id}
            step={2}
            watch={`${flow.files.length}:${flow.companies.length}:${flow.discovery?.status ?? ""}`}
            disabled={busy}
            onAction={(a) => a.kind === "find_documents" && act(() => api.findFlowDocuments(id, a.company_id))}
          />
          {real.length > 0 && (
            <section className="card argus-ask-first" aria-label="Ask these documents first">
              <h2 className="argus-ask-head">Ask these documents first</h2>
              <p className="muted">{askFirstLine(flow.files)}</p>
              <a href={`#/argus/desk?flow=${encodeURIComponent(id)}`}>Open in Research Desk →</a>
            </section>
          )}
        </div>
        {flow.files.length > 0 && (
          <div className="row-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.decideFlowFiles(id, { all_that_pass: true }))}>
              Keep all that pass
            </button>
            <button type="button" className="secondary" disabled={busy || real.length === 0} onClick={() => act(() => api.decideFlowFiles(id, { all: true, state: "removed" }))}>
              Remove all
            </button>
          </div>
        )}
        <div className="table-wrap">
          <table className="data-table stack-on-phone" aria-label="Files">
            <thead>
              <tr>
                <th scope="col">Company</th>
                <th scope="col">File</th>
                <th scope="col">Type</th>
                <th scope="col">Year</th>
                <th scope="col">Source</th>
                <th scope="col">Check</th>
                <th scope="col">How it will be read</th>
                <th scope="col">In this extraction</th>
              </tr>
            </thead>
            <tbody>
              {flow.files.map((f) => (
                <tr key={f.key} className={f.passes ? undefined : "argus-row-await"}>
                  <td data-label="Company">{f.company_name}</td>
                  <td data-label="File" className="argus-file">
                    {f.duplicate_of ? (
                      f.filename
                    ) : f.key.startsWith("doc:") ? (
                      // a filing with no local file: its source is another site, so it opens there, never through the app's signed-in fetch
                      f.raw_url ? <a href={f.raw_url} target="_blank" rel="noreferrer">{f.filename}</a> : f.filename
                    ) : (
                      <button
                        type="button"
                        className="link-button"
                        onMouseEnter={(e) => showPreview(f.key, e.currentTarget)}
                        onMouseLeave={() => setHover(null)}
                        onFocus={(e) => showPreview(f.key, e.currentTarget)}
                        onBlur={() => setHover(null)}
                        onClick={() => setOpen({ title: `${f.company_name}: ${f.filename}`, src: rawUrl(f) })}
                      >
                        {f.filename}
                      </button>
                    )}
                    {hover?.key === f.key && f.page_url &&
                      createPortal(
                        <span className="argus-file-preview" style={{ top: hover.top, left: hover.left }}>
                          <FileImg url={api.documentPageUrl(rawUrl(f), 1)} alt={`First page of ${f.filename}`} />
                        </span>,
                        document.body,
                      )}
                  </td>
                  <td data-label="Type">{docTypeLabel(f.doc_type)}</td>
                  <td data-label="Year">{f.year ?? ""}</td>
                  <td data-label="Source">{SOURCE_WORDS[f.source]}</td>
                  <td data-label="Check" className={f.passes ? undefined : "await-text"}>{f.check}</td>
                  <td data-label="How it will be read">{readingText(f)}</td>
                  <td data-label="In this extraction">
                    {!f.duplicate_of && (
                      <span className="argus-keep">
                        <span className={`argus-state argus-state-${f.state ?? "undecided"}`}>{f.state === "kept" ? "Kept" : f.state === "removed" ? "Removed" : "Not decided"}</span>
                        {f.state !== "kept" && (
                          <button type="button" className="link-button" disabled={busy} onClick={() => act(() => api.decideFlowFiles(id, { keys: [f.key], state: "kept" }))}>
                            Keep
                          </button>
                        )}
                        {f.state !== "removed" && (
                          <button type="button" className="link-button" disabled={busy} onClick={() => act(() => api.decideFlowFiles(id, { keys: [f.key], state: "removed" }))}>
                            Remove
                          </button>
                        )}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {flow.files.length === 0 && <p className="muted">No documents yet. Choose where they come from above.</p>}
      </div>
      {open && <SourcePanel source={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
