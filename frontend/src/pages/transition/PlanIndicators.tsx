import { ScreenHead } from "../../components/ScreenHead";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../lib/reviewer";
import {
  PROJECT, citationsOf, workbench,
  type Citation, type DataType, type Indicator, type IndicatorCategory, type IndicatorFields, type IndicatorRule, type OverlayStatus,
} from "../../lib/transitionWorkbench";
import { DocViewer } from "./DocViewer";
import { StatusMark } from "./marks";
import { FocusLayout } from "./PolicyPathways";
import { ResearchPane } from "./ResearchPane";

const CATEGORIES: IndicatorCategory[] = ["target", "governance", "strategy", "tracking"];
const DATA_TYPES: DataType[] = ["boolean", "percentage", "number", "currency_amount", "enum"];
const KEY = ["transition", "indicators"] as const;
const href = (id: string) => `#/transition/indicators/${encodeURIComponent(id)}`;
type StatusFilter = "" | "bundled" | "proposed" | "ratified" | "custom";

/** D20 bucket an indicator is filtered by: Custom is a ratified indicator with no bundled entry. */
function bucket(i: Indicator): Exclude<StatusFilter, ""> {
  if (i.status === "ratified" && !i.has_bundled) return "custom";
  return i.status;
}

const ruleKinds = (i: Indicator) => new Set(i.rules.map((r) => r.kind));

/** Screen 3 (`#/transition/indicators`): the walk/talk indicators and their rules; an indicator or + Add Indicator
 * opens the full-window workbench with the Indicator Research Agent and the Doc/PDF viewer beside it. */
export function PlanIndicators({ params }: { params: string[] }) {
  const [id] = params;
  if (id) return <IndicatorWorkbench key={id} id={id === "new" ? null : id} />;
  return <Overview />;
}

function Overview() {
  const q = useQuery({ queryKey: KEY, queryFn: workbench.indicators });
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("");
  const [rule, setRule] = useState("");
  const [status, setStatus] = useState<StatusFilter>("");
  const [search, setSearch] = useState("");
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (q.data ?? []).filter((i) =>
      (!category || i.category === category) &&
      (!kind || i.classification === kind) &&
      (!rule || (rule === "requires" ? ruleKinds(i).has("requires") : ruleKinds(i).has("threshold") || ruleKinds(i).has("series"))) &&
      (!status || bucket(i) === status) &&
      (!needle || i.id.toLowerCase().includes(needle) || (i.question ?? "").toLowerCase().includes(needle)));
  }, [q.data, category, kind, rule, status, search]);
  const proposed = (q.data ?? []).filter((i) => i.status === "proposed").length;
  return (
    <div className="page ti-page scr-page">
      <ScreenHead
        crumbs={[["Plan Indicators"]]}
        title="Plan Indicators"
        lead="The walk/talk indicators the audit and scorecard read, with their validation rules. Analysts propose, approvers ratify; ratified edits flow into Evidence, Scorecard and Extraction Schemas."
        aside={<a className="button-link" href={href("new")}>+ Add Indicator</a>}
      />
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.isPending && <p className="muted" role="status">Loading…</p>}
      {q.data && (
        <>
          <div className="toolbar ti-filters" role="group" aria-label="Filters">
            <label className="ti-check">Category
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">All</option>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            <label className="ti-check">Walk / talk
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">Both</option><option value="walk">walk</option><option value="talk">talk</option>
              </select>
            </label>
            <label className="ti-check">Rules
              <select value={rule} onChange={(e) => setRule(e.target.value)}>
                <option value="">Any</option><option value="requires">requires</option><option value="numeric">numeric / series</option>
              </select>
            </label>
            <label className="ti-check">Status
              <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)}>
                <option value="">Any</option><option value="bundled">Bundled</option><option value="proposed">✎ Proposed</option>
                <option value="ratified">Ratified</option><option value="custom">Custom</option>
              </select>
            </label>
            <input type="search" className="ti-search" placeholder="Search indicators" aria-label="Search indicators" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <p className="muted">{rows.length} of {q.data.length} indicators{proposed > 0 && <> · <span className="proposed-tag ti-proposed-mark">{proposed} ✎ Proposed awaiting ratification</span></>}</p>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Indicator</th><th>Category</th><th>Walk / talk</th><th>Type</th><th>Rules</th><th>Status</th></tr></thead>
              <tbody>
                {rows.map((i) => (
                  <tr key={i.id} data-testid={`indicator-${i.id}`}>
                    <td className="detail-cell"><a href={href(i.id)} className="mono">{i.id}</a><span className="muted ti-sub"> {i.question}</span></td>
                    <td>{i.category ?? "—"}</td>
                    <td>{i.classification ?? "—"}</td>
                    <td className="mono">{i.data_type}</td>
                    <td className="mono">{i.rules.length ? i.rules.map((r) => r.kind).join(", ") : "—"}</td>
                    <td><StatusMark status={i.status as OverlayStatus} hasBundled={i.has_bundled} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function IndicatorWorkbench({ id }: { id: string | null }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: KEY, queryFn: workbench.indicators });
  const [viewing, setViewing] = useState<Citation | null>(null);
  const item = id ? q.data?.find((i) => i.id === id) : undefined;
  const refresh = () => void qc.invalidateQueries({ queryKey: ["transition"] });
  const cited = citationsOf(item?.proposed?.approved_sources);
  return (
    <FocusLayout
      back={["#/transition/indicators", "Plan Indicators"]}
      kicker={id ? `${item?.category ?? "indicator"} · ${item?.classification ?? ""}` : "New indicator"}
      title={id ?? "Add indicator"}
      viewer={<DocViewer citation={viewing} docs={cited} onClose={() => setViewing(null)} />}
    >
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {id && q.data && !item && <p className="error-text" role="alert">No indicator {id} in this project.</p>}
      {(item || !id) && (
        <>
          {item && (
            <div className="card ti-card ti-live">
              <div><p className="ti-sub muted">Status</p><StatusMark status={item.status} hasBundled={item.has_bundled} /></div>
              {item.proposed && <div className="ti-await-box"><span className="muted ti-sub">proposed by {item.proposed.by} · {item.proposed.origin === "agent_draft" ? "agent draft" : "analyst"}</span></div>}
            </div>
          )}
          {item && cited.length > 0 && (
            <div className="card ti-card">
              <h2>Cited passages</h2>
              <ul className="ti-cited">
                {cited.map((c, i) => <li key={i}><button type="button" className="link-button" onClick={() => setViewing({ ...c })}>“{c.quote || c.title}”</button><span className="muted ti-sub"> {c.title} · p. {c.page}</span></li>)}
              </ul>
            </div>
          )}
          {item && (
            <ResearchPane
              agent={{ label: "Indicator Research Agent", run: (sid, ids) => workbench.research.draftIndicator(PROJECT, sid, ids, item.id) }}
              onDraft={refresh}
              onOpen={setViewing}
            />
          )}
          <IndicatorForm key={`${item?.id ?? "new"}:${item?.proposed?.at ?? item?.status ?? ""}`} item={item ?? null} known={(q.data ?? []).map((i) => i.id)} onSaved={refresh} />
        </>
      )}
    </FocusLayout>
  );
}

function IndicatorForm({ item, known, onSaved }: { item: Indicator | null; known: string[]; onSaved: () => void }) {
  const start: Partial<IndicatorFields> = { ...item, ...(item?.proposed ?? {}) };
  const [newId, setNewId] = useState("");
  const [category, setCategory] = useState<IndicatorCategory>(start.category ?? "target");
  const [classification, setClassification] = useState<"walk" | "talk">(start.classification ?? "walk");
  const [dataType, setDataType] = useState<DataType>(start.data_type ?? "boolean");
  const [question, setQuestion] = useState(start.question ?? "");
  const [guideline, setGuideline] = useState(start.guideline ?? "");
  const [rules, setRules] = useState<IndicatorRule[]>(start.rules ?? []);
  const [parent, setParent] = useState("");
  const [error, setError] = useState("");
  const canRatify = useMe()?.role === "approver";
  const body = { category, classification, data_type: dataType, question, guideline, rules };
  const save = () => {
    setError("");
    const id = item?.id ?? newId.trim();
    const call = item ? workbench.proposeIndicator(id, body) : workbench.addIndicator({ id, ...body });
    call.then(() => { onSaved(); if (!item) window.location.hash = `#/transition/indicators/${encodeURIComponent(id)}`; }, (e: Error) => setError(e.message));
  };
  const ratify = () => { setError(""); workbench.ratifyIndicator(item!.id).then(onSaved, (e: Error) => setError(e.message)); };
  return (
    <section className="card ti-card" aria-labelledby="ti-def">
      <h2 id="ti-def">Indicator definition</h2>
      {!item && <label className="ti-field">Identifier<input className="mono" value={newId} onChange={(e) => setNewId(e.target.value)} placeholder="tp_custom_1" /></label>}
      <div className="toolbar ti-filters">
        <label className="ti-check">Category<select value={category} onChange={(e) => setCategory(e.target.value as IndicatorCategory)}>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}</select></label>
        <label className="ti-check">Walk / talk<select value={classification} onChange={(e) => setClassification(e.target.value as "walk" | "talk")}><option value="walk">walk</option><option value="talk">talk</option></select></label>
        <label className="ti-check">Data type<select value={dataType} onChange={(e) => setDataType(e.target.value as DataType)}>{DATA_TYPES.map((d) => <option key={d}>{d}</option>)}</select></label>
      </div>
      <label className="ti-field">Question<textarea rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
      <label className="ti-field">Extraction guideline<textarea rows={3} value={guideline} onChange={(e) => setGuideline(e.target.value)} /></label>
      <h3>Rules</h3>
      {rules.length === 0 ? <p className="muted">No rules.</p> : (
        <ul className="ti-approved">
          {rules.map((r, n) => (
            <li key={n}>
              <span className="mono">{r.kind === "requires" ? `requires ${r.field} == ${String(r.equals)}` : `${r.kind} rule`}</span>{" "}
              <button type="button" className="link-button" onClick={() => setRules(rules.filter((_, k) => k !== n))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); if (parent) { setRules([...rules, { kind: "requires", field: parent, equals: "YES" }]); setParent(""); } }}>
        <label className="ti-check">Requires
          <select value={parent} onChange={(e) => setParent(e.target.value)} aria-label="Parent indicator">
            <option value="">parent indicator…</option>
            {known.filter((k) => k !== item?.id).map((k) => <option key={k}>{k}</option>)}
          </select>
          <span className="mono">== YES</span>
        </label>
        <button type="submit" className="secondary" disabled={!parent}>Add rule</button>
      </form>
      <div className="toolbar">
        <button type="button" disabled={!item && !newId.trim()} onClick={save}>Save as proposal</button>
        {item?.proposed && canRatify && <button type="button" className="secondary" onClick={ratify}>Ratify ✎ Proposed</button>}
        {item?.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}
