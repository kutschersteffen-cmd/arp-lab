import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { components } from "../../../api/schema.gen";
import { useMe } from "../../../lib/reviewer";
import { RANK, canRatify, e8Label } from "./reporting";

type Audience = "external" | "internal_audit";
type Framework = "fir_voice" | "uksc" | "srd2" | "sfdr";
type Toggles = components["schemas"]["LayerBToggles"];
type Flag = { phrase: string; suggestion?: string; category?: string };

const FRAMEWORKS: { id: Framework; label: string }[] = [
  { id: "fir_voice", label: "FIR VOICE outcome brief" },
  { id: "uksc", label: "UK Stewardship Code" },
  { id: "srd2", label: "SRD II disclosure" },
  { id: "sfdr", label: "SFDR PAI brief" },
];
const TOGGLE_LABELS: [keyof Toggles, string][] = [
  ["engagement", "Engagement objectives"],
  ["voting", "Proxy voting"],
  ["evidence_triad", "Evidence triad"],
  ["anonymise", "Anonymise issuers"],
];
function download(path: string, name: string, setError: (e: string | null) => void) {
  setError(null);
  downloadFile(api.stewardshipReportingUrl(path), name).catch((e: Error) => setError(e.message));
}

function LayerA({ role }: { role: string }) {
  const [audience, setAudience] = useState<Audience>("external");
  const [error, setError] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["stewardiq", "layer-a", audience],
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/reporting/layer-a", { params: { query: { audience } } })),
  });
  const d = q.data;
  return (
    <section aria-label="Layer A ledger">
      <div className="toolbar">
        <span className="muted">Audience:</span>
        <button className={audience === "external" ? "nav-tab active" : "nav-tab"} aria-pressed={audience === "external"} onClick={() => setAudience("external")}>
          External
        </button>
        {RANK[role] >= 1 && (
          <button className={audience === "internal_audit" ? "nav-tab active" : "nav-tab"} aria-pressed={audience === "internal_audit"} onClick={() => setAudience("internal_audit")}>
            Internal audit
          </button>
        )}
        {d && (
          <span className="muted" role="status">
            {d.column_count} columns · {d.row_count} rows · {d.masked_l3_count} held · {d.excluded_dialogues_count} {d.excluded_dialogues_count === 1 ? "dialogue" : "dialogues"} excluded
          </span>
        )}
        <button className="secondary" onClick={() => download(`/layer-a.csv?audience=${audience}`, `voice_layer_a_${audience}.csv`, setError)}>
          Download CSV
        </button>
        <button className="secondary" onClick={() => download(`/layer-a.pdf?audience=${audience}`, `voice_layer_a_${audience}.pdf`, setError)}>
          Download PDF
        </button>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.isPending && <p className="muted" role="status">Loading…</p>}
      {d && d.rows.length === 0 && (
        <p className="muted">No engagements in the ledger yet. Run `arp stewardship voice-demo-seed` for demo data.</p>
      )}
      {d && d.rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead>
              <tr>
                <th>Issuer</th>
                <th>Objective</th>
                <th>Level</th>
                <th>Category</th>
                <th>Gate</th>
                <th>Derivation</th>
              </tr>
            </thead>
            <tbody>
              {d.rows.map((r) => {
                const row = r as Record<string, string | number | null>;
                return (
                  <tr key={`${row.case_id}:${row.objective_id}`}>
                    <td data-label="Issuer">{row.issuer_name}</td>
                    <td data-label="Objective">{row.objective_description ?? row.objective_id}</td>
                    <td data-label="Level">{row.reportable_influence_level ?? "withheld"}</td>
                    <td data-label="Category">{row.derived_voice_category}</td>
                    <td data-label="Gate">{row.reporting_gate_status}</td>
                    <td data-label="Derivation" className="muted">{row.voice_derivation_formula}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function LayerB() {
  const me = useMe();
  const qc = useQueryClient();
  const [framework, setFramework] = useState<Framework>("fir_voice");
  const [toggles, setToggles] = useState<Toggles>({ engagement: true, voting: true, evidence_triad: true, anonymise: false });
  const [text, setText] = useState("");
  const [flags, setFlags] = useState<Flag[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [savedText, setSavedText] = useState<string | null>(null);
  // What the current text was generated with: a draft records that, not later changes to the controls.
  const [used, setUsed] = useState<{ framework: Framework; toggles: Toggles } | null>(null);
  // Set synchronously on click, so a double click cannot save the same text twice.
  const saving = useRef(false);
  const runs = useQuery({
    queryKey: ["stewardiq", "layer-b-runs"],
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/reporting/layer-b/runs")).runs,
  });

  // E8 re-check of the edited text, debounced 500 ms.
  useEffect(() => {
    if (!text.trim()) {
      setFlags([]);
      return;
    }
    const t = setTimeout(() => {
      typedApi.POST("/api/stewardship/style/check", { body: { text } }).then(
        (r) => setFlags(((unwrap(r) as { flags: Flag[] }).flags) ?? []),
        () => undefined,
      );
    }, 500);
    return () => clearTimeout(t);
  }, [text]);

  const generate = useMutation({
    mutationFn: async () => unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b", { body: { framework, toggles } })),
    onSuccess: (d) => {
      setText(d.markdown);
      setUsed({ framework: d.framework as Framework, toggles: d.toggles as Toggles });
      setFlags(d.e8_flags as Flag[]);
      setError(null);
    },
    onError: (e: Error) => setError(e.message),
  });
  const save = useMutation({
    mutationFn: async (markdown: string) =>
      unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b/runs", { body: { ...(used ?? { framework, toggles }), markdown } })),
    onSuccess: (_run, markdown) => {
      setError(null);
      setSavedText(markdown);
      qc.invalidateQueries({ queryKey: ["stewardiq", "layer-b-runs"] });
    },
    onError: (e: Error) => setError(e.message),
    onSettled: () => {
      saving.current = false;
    },
  });
  const saveDraft = () => {
    if (saving.current || text === savedText) return;
    saving.current = true;
    save.mutate(text);
  };
  // Runs this page has sent a ratify for: their button stays off until the list shows them ratified.
  const [ratifying, setRatifying] = useState<Set<string>>(new Set());
  const ratifyClicked = useRef(new Set<string>());
  const ratify = useMutation({
    mutationFn: async (id: string) =>
      unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b/runs/{run_id}/ratify", { params: { path: { run_id: id } } })),
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["stewardiq", "layer-b-runs"] });
    },
    onError: (e: Error, id) => {
      setError(e.message);
      ratifyClicked.current.delete(id);
      setRatifying((s) => new Set([...s].filter((x) => x !== id)));
    },
  });
  const ratifyRun = (id: string) => {
    if (ratifyClicked.current.has(id)) return;
    ratifyClicked.current.add(id);
    setRatifying((s) => new Set(s).add(id));
    ratify.mutate(id);
  };
  const canWrite = !!me && RANK[me.role] >= 1;

  return (
    <section aria-label="Layer B narrative">
      <div className="toolbar">
        <label>
          Framework{" "}
          <select id="layer-b-framework" value={framework} onChange={(e) => setFramework(e.target.value as Framework)}>
            {FRAMEWORKS.map((f) => (
              <option key={f.id} value={f.id}>{f.label}</option>
            ))}
          </select>
        </label>
        {TOGGLE_LABELS.map(([k, label]) => (
          <label key={k}>
            <input id={`layer-b-${k}`} type="checkbox" checked={!!toggles[k]} onChange={(e) => setToggles((t) => ({ ...t, [k]: e.target.checked }))} /> {label}
          </label>
        ))}
        <button disabled={!canWrite || generate.isPending} onClick={() => generate.mutate()}>
          Generate
        </button>
      </div>
      {!canWrite && <p className="muted">Generating and saving a narrative needs the analyst role.</p>}
      <textarea
        id="layer-b-text"
        aria-label="Narrative (Markdown)"
        rows={16}
        style={{ width: "100%", minHeight: "20rem", fontFamily: "var(--font-mono, monospace)" }}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Generate a narrative, then edit it here."
      />
      <div className="toolbar">
        <span role="status" className={flags.length ? "error-text" : "muted"}>E8 style check: {e8Label(flags)}</span>
        <button disabled={!canWrite || !text.trim() || save.isPending || text === savedText} onClick={saveDraft}>
          {text === savedText ? "Saved" : "Save draft"}
        </button>
      </div>
      {flags.length > 0 && (
        <ul className="muted">
          {flags.map((f, i) => (
            <li key={i}>
              <strong>{f.phrase}</strong>
              {f.suggestion ? `: ${f.suggestion}` : ""}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <h3>Report runs</h3>
      {runs.isError && <p className="error-text" role="alert">{(runs.error as Error).message}</p>}
      {runs.data && runs.data.length === 0 && <p className="muted">No saved reports yet.</p>}
      {runs.data && runs.data.length > 0 && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead>
              <tr>
                <th>Saved</th>
                <th>Framework</th>
                <th>Status</th>
                <th>Written by</th>
                <th>Ratified by</th>
                <th>E8</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.report_run_id}>
                  <td data-label="Saved">{r.created_at?.slice(0, 16).replace("T", " ")}</td>
                  <td data-label="Framework">{r.framework}</td>
                  <td data-label="Status">{r.status}</td>
                  <td data-label="Written by">{r.generated_by}</td>
                  <td data-label="Ratified by">{r.ratified_by ?? "—"}</td>
                  <td data-label="E8">{r.e8_style_status}</td>
                  <td data-label="Actions">
                    <div className="toolbar">
                      {r.status === "draft" && (
                        <button
                          disabled={!canRatify(r, me) || ratify.isPending || ratifying.has(r.report_run_id)}
                          title={canRatify(r, me) ? "Ratify this report" : "Needs an approver who did not write it"}
                          onClick={() => ratifyRun(r.report_run_id)}
                        >
                          Ratify
                        </button>
                      )}
                      {r.status === "ratified" &&
                        (["md", "pdf", "pptx"] as const).map((fmt) => (
                          <button
                            key={fmt}
                            className="secondary"
                            onClick={() =>
                              download(`/layer-b/runs/${encodeURIComponent(r.report_run_id)}/export?format=${fmt}`, `voice_layer_b_${r.framework}_${r.report_run_id}.${fmt}`, setError)
                            }
                          >
                            Export {fmt.toUpperCase()}
                          </button>
                        ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** StewardIQ Reporting: the FIR VOICE Layer A ledger and the Layer B narrative with four-eyes ratification. */
export function StewardReporting() {
  const me = useMe();
  const [layer, setLayer] = useState<"a" | "b">("a");
  return (
    <div>
      <nav className="toolbar" aria-label="Reporting layers">
        <button className={layer === "a" ? "nav-tab active" : "nav-tab"} aria-pressed={layer === "a"} onClick={() => setLayer("a")}>
          Layer A ledger
        </button>
        <button className={layer === "b" ? "nav-tab active" : "nav-tab"} aria-pressed={layer === "b"} onClick={() => setLayer("b")}>
          Layer B narrative
        </button>
      </nav>
      {layer === "a" ? <LayerA role={me?.role ?? "viewer"} /> : <LayerB />}
    </div>
  );
}
