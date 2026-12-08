import { Fragment, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { FileLink } from "../components/FileLink";
import { ReviewControls, decisionLabel } from "../components/ReviewControls";
import { ResultDecision } from "../components/argus/ResultDecision";
import { ReviewBar } from "../components/argus/ReviewBar";
import { PinnedAsk } from "../components/PinnedAsk";
import { useMe } from "../lib/reviewer";
import type { ActiveSource } from "../components/SourcePanel";
import { SourceSplit } from "../components/SourceSplit";
import { WalkthroughLink } from "../components/WalkthroughLink";
import { decisionOptions, detailHref } from "../lib/argusDetail";
import { ledgerHref } from "../lib/argusLedger";
import { TRANSITION_PLAN_TEMPLATE, earlierFailedLine, flowReviewHref, groupByCompany, notInRun, periodText, walkTalkLine } from "../lib/argusFlow";
import type { ArgusFlow as Flow, DataPointSchema, ReviewDecision, TransitionPlanIndicatorDef } from "../types";
import { citationSource } from "../lib/citationSource";
import { useResultRows, type Row } from "./argusResultsData";

/** The row a "How was this found?" link belongs to, named for a screen reader. */
/** The words of a row's STATE column. */
function stateText(r: Row, d: ReviewDecision | undefined): string {
  if (!r.item) return d ? decisionLabel(d) : "No review needed";
  if (r.item.escalated) return "escalated";
  if (r.item.state === "first_done") return "awaiting second review";
  if (r.item.state === "disagreed") return "reviewers disagree";
  return "awaiting review";
}

/** Companies shown as chips before the rest sit behind "+ n". */
const CHIPS = 4;
/** With more companies than this, only the first few start open. */
const OPEN_GROUPS = 3;
const walkRow = (r: { field: string; period?: string | null; company: string }) => [r.field, r.period, r.company].filter(Boolean).join(", ");

/** Step 5: every value of the flow's run with its decision; what needs a person first, decided in place. */
export function ArgusResults({ flow, title }: { flow: Flow; title?: string }) {
  const runId = flow.run_id!;
  const { rows, inRun, decisions, error, earlierFailed, records, load } = useResultRows(flow);
  const [mineOnly, setMineOnly] = useState(false);
  /** The item keys the Review bar's "Show the n" narrowed the list to. */
  const [quick, setQuick] = useState<string[] | null>(null);
  const [ask, setAsk] = useState<{ text: string } | null>(null);
  const me = useMe();
  const [source, setSource] = useState<ActiveSource | null>(null);
  /** The row whose source is open: marked in the list by its background. */
  const [selected, setSelected] = useState<string | null>(null);
  const [company, setCompany] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [allChips, setAllChips] = useState(false);
  /** Groups the person opened or closed by hand; the others follow the default. */
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  /** The row whose full decision controls are open under it, and the decision to start with. */
  const [more, setMore] = useState<{ id: string; start?: "correct" } | null>(null);
  /** The row the keyboard is on. */
  const [cursor, setCursor] = useState<string | null>(null);
  const filterInput = useRef<HTMLInputElement>(null);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const [indicators, setIndicators] = useState<TransitionPlanIndicatorDef[] | null>(null);
  const choice = flow.schema_choice;
  const transitionPlan = choice?.kind === "schema" && choice.schema_id === TRANSITION_PLAN_TEMPLATE;

  useEffect(() => {
    if (choice?.kind !== "schema" || !choice.schema_id || !choice.version) return;
    api.getSchema(choice.schema_id, choice.version).then(setSchema, () => setSchema(null));
    if (transitionPlan) api.getTransitionPlanIndicators().then(setIndicators, () => setIndicators(null));
  }, [choice?.kind, choice?.schema_id, choice?.version, transitionPlan]);

  // the viewer opens below the table: bring it into view, or the click looks like it did nothing
  useEffect(() => {
    if (source) document.querySelector(".argus-results .source-panel")?.scrollIntoView({ block: "nearest" });
  }, [source]);

  const list = rows ?? [];
  const isRejected = (r: Row) => decisions[r.runId]?.[r.key]?.decision === "reject";
  // the counts in a header are the company's, with the filter on too; the filters only thin the rows under it
  const all = groupByCompany(list, isRejected);
  const needle = query.trim().toLowerCase();
  const thin = (rs: Row[]) => rs.filter((r) => (!needle || r.field.toLowerCase().includes(needle)) && (!mineOnly || r.item) && (!quick || (r.runId === runId && quick.includes(r.key))));
  const groups = all.filter((g) => (!company || g.key === company) && (!mineOnly || g.open > 0) && (!quick || g.rows.some((r) => r.runId === runId && quick.includes(r.key)))).map((g) => ({ ...g, rows: thin(g.rows) })).filter((g) => g.rows.length > 0 || (!needle && !mineOnly && !quick));
  const tickers = new Map(records.map((r) => [r.company_id, r.ticker]));
  // the transition-plan template's field names are indicator ids: its question says what was asked
  const question = new Map(transitionPlan ? (schema?.fields ?? []).map((f) => [f.name, f.description]) : []);
  const missing = notInRun(flow.companies, inRun, flow.repeat, flow.repeat_rows);
  const rowId = (r: Row) => `${r.runId}/${r.key}`;
  const showSource = (r: Row, s: ActiveSource) => {
    setSelected(rowId(r));
    setSource(s);
  };
  const open = (r: Row) => {
    const src = citationSource(r.citation);
    if (src) showSource(r, src);
  };
  const folding = all.length > OPEN_GROUPS + 1 && !company && !needle;
  const isOpen = (key: string, at: number) => folded[key] ?? !(folding && at >= OPEN_GROUPS);
  const visible = groups.flatMap((g, at) => (isOpen(g.key, at) ? g.rows : []));
  // the row the keys act on: the one picked, else the first that waits on a person (drawn highlighted, as in the layout)
  const first = visible.find((r) => r.item);
  const cur = cursor ?? (first ? rowId(first) : null);
  const openTotal = list.filter((r) => r.item).length;
  const chips = allChips ? all : all.slice(0, CHIPS);

  // J/K move the row cursor, Enter opens the detail, A approves, E starts a correction, / filters
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest?.("input, textarea, select, dialog, [contenteditable], button, a")) return;
      const at = visible.findIndex((r) => rowId(r) === cur);
      const k = e.key.toLowerCase();
      const here = at >= 0 ? visible[at] : null;
      if (k === "j" || k === "k") {
        const next = visible[Math.max(0, Math.min(visible.length - 1, at + (k === "j" ? 1 : -1)))];
        if (next) setCursor(rowId(next));
      } else if (k === "/") {
        e.preventDefault();
        filterInput.current?.focus();
      } else if (here && k === "enter" && !here.companyLevel) window.location.hash = detailHref(flow.flow_id, here.key);
      else if (here?.item && k === "a") document.querySelector<HTMLElement>(`tr[data-row="${rowId(here)}"] [data-primary]`)?.click();
      else if (here?.item && k === "e" && !here.companyLevel && decisionOptions(here).choices?.includes("correct")) setMore({ id: rowId(here), start: "correct" });
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
    // rowId and the rows it reads are rebuilt every render; the cursor and the visible ids name what matters
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cur, visible.map(rowId).join("|"), flow.flow_id]);
  useEffect(() => {
    if (cursor) document.querySelector(`tr[data-row="${cursor}"]`)?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  if (!rows) return error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>;

  const chip = (key: string | null, label: string, n?: number) => (
    <button key={key ?? "all"} type="button" className="argus-chip" aria-pressed={company === key} onClick={() => setCompany(company === key ? null : key)}>
      {label}{n !== undefined && n > 0 && <span className="argus-chip-n await-text"> {n}</span>}
    </button>
  );

  const renderRow = (r: Row) => {
    const id = rowId(r);
    const d = decisions[r.runId]?.[r.key];
    const grounded = r.citation?.grounded !== false;
    return (
      <Fragment key={id}>
        <tr data-row={id} aria-current={selected === id ? "true" : undefined} data-cursor={cur === id ? "true" : undefined} className={r.item ? "argus-row-await" : undefined} onClick={(e) => !(e.target as HTMLElement).closest("a, button, input, select, textarea") && setCursor(id)}>
          <td data-label="Company">
            <span className="visually-hidden">{r.company}</span>
            {r.kept && <span className="xbrl-sub">kept from the extraction of {r.kept}</span>}
          </td>
          <td data-label="Field" className="argus-field">
            {question.get(r.field) ? <>{question.get(r.field)} <span className="mono muted">{r.field}</span></> : r.field}
          </td>
          <td data-label="Period" className="argus-period">{periodText(r.period)}</td>
          <td data-label="Value" className="argus-value">
            {r.accepted !== undefined ? <>Accepted: {r.accepted}<br />New: {r.value}</> : r.value}
          </td>
          <td data-label="Conf" className="argus-conf">{r.confidence !== undefined ? r.confidence.toFixed(2) : "—"}</td>
          <td data-label="Source" className="argus-src">
            {r.citation?.company_id && r.citation.source_filename && grounded ? (
              <button type="button" className="link-button" onClick={() => open(r)}>
                {r.citation.page ? `p. ${r.citation.page}` : r.citation.source_filename}
              </button>
            ) : r.citation && !grounded ? <span className="argus-ungrounded">— not grounded</span> : "—"}
          </td>
          <td data-label="State" className="argus-st">
            <span className={`argus-mark${r.item ? " await-text" : isRejected(r) ? " argus-mark-rejected" : ""}`} aria-hidden="true" />
            <span className={r.item ? "await-text" : undefined}>{stateText(r, d)}</span>
          </td>
          <td data-label="Decision" className="argus-decision">
            {r.item ? (
              <ResultDecision
                runId={r.runId}
                row={{ ...r, item: r.item }}
                href={detailHref(flow.flow_id, r.key)}
                onDone={() => void load()}
                open={more?.id === id}
                onToggle={() => setMore(more?.id === id ? null : { id })}
              />
            ) : (
              <span className="argus-actions">
                {!r.companyLevel && <a className="argus-review-link" href={detailHref(flow.flow_id, r.key)}>Details →</a>}
                {r.walkthrough && <WalkthroughLink href={r.walkthrough} row={walkRow(r)} />}
              </span>
            )}
          </td>
        </tr>
        {r.item && more?.id === id && (
          <tr className="argus-row-more">
            <td colSpan={8}>
              <ReviewControls
                key={`${id}/${more.start ?? ""}`}
                runId={r.runId}
                itemKey={r.key}
                item={r.item}
                start={more.start}
                onDone={() => {
                  setMore(null);
                  void load();
                }}
                onOpenSource={(s) => showSource(r, s)}
                extra={r.walkthrough && <WalkthroughLink href={r.walkthrough} row={walkRow(r)} />}
                {...decisionOptions(r)}
              />
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  return (
    <div className={ask ? "argus-layout" : undefined}>
    <section className="argus-results" aria-label="Results">
      <div className="argus-results-head">
        <div className="argus-toolbar">
          <label className="argus-mine">
            <input type="checkbox" aria-label="Only what needs me" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} /> Only what needs me <b className="argus-mine-n await-text">{openTotal}</b>
          </label>
          {quick && <button type="button" className="argus-chip" aria-pressed="true" title="Show every value again" onClick={() => setQuick(null)}>{quick.length} shown</button>}
          <span className="argus-toolbar-rule" aria-hidden="true" />
          <span className="argus-chips" role="group" aria-label="Company">
            {chip(null, `All ${all.length}`)}
            {chips.map((g) => chip(g.key, g.company.split(" ")[0], g.open))}
            {all.length > CHIPS && <button type="button" className="argus-chip" aria-expanded={allChips} onClick={() => setAllChips(!allChips)}>{allChips ? "less" : `+ ${all.length - CHIPS}`}</button>}
          </span>
          <label className="argus-filter">
            <input ref={filterInput} type="search" aria-label="Filter fields" placeholder="Filter fields…" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === "Escape" && (setQuery(""), e.currentTarget.blur())} />
            <kbd aria-hidden="true">/</kbd>
          </label>
        </div>
        <span className="argus-results-links">
          <a className="button-link secondary" href={`#/argus/${flow.flow_id}/review`}>Open the run review</a>
          {flow.companies.length === 1 && <a href={ledgerHref(flow.companies[0].company_id)}>Open in Company ledger</a>}
          <FileLink className="button-link" url={api.exportRunCsvUrl(runId)} name={`${runId}.csv`}>Download CSV</FileLink>
        </span>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      <ReviewBar flowId={flow.flow_id} watch={String(openTotal)} onShow={setQuick} onAsk={() => setAsk({ text: `About these ${openTotal} open values of ${title ?? "this run"}: ` })} />
      {earlierFailed.map((id) => <p key={id} className="error-text" role="alert">{earlierFailedLine(id)}</p>)}
      {missing.length > 0 && (
        <p className="muted" role="note">
          This run covers {flow.companies.length - missing.length} of {flow.companies.length} companies. Not in it:{" "}
          {missing.map((m, i) => (
            <span key={m.name}>
              {i > 0 && ", "}
              {m.name}
              {m.earlier && (
                <>
                  {" "}(kept from the extraction of {m.earlier.date}, <a href={flowReviewHref(choice && { kind: choice.kind, profile: choice.profile ?? undefined }, m.earlier.run_id)}>open</a>)
                </>
              )}
            </span>
          ))}
          . To extract a missing company, go back to step 3; a draft schema runs on one company until it is released.
        </p>
      )}
      {transitionPlan && indicators && records.length > 0 && (
        <>
          <p className="argus-walk-talk-caption">Disclosure per company (of {indicators.length} indicators)</p>
          <ul className="argus-walk-talk" aria-label="Indicators by company">
            {records.map((r) => (
              <li key={r.company_id}>
                <span className="argus-walk-talk-name">{r.name}</span>
                <span className="argus-walk-talk-line">{walkTalkLine(r, indicators)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <SourceSplit className="argus-results-split" source={source} onClose={() => { setSource(null); setSelected(null); }}>
          <div className="table-wrap">
            <table className="data-table stack-on-phone argus-table" aria-label="Extracted values">
              <thead>
                <tr>
                  <th scope="col"><span className="visually-hidden">Company</span></th>
                  <th scope="col">Field</th>
                  <th scope="col">Period</th>
                  <th scope="col">Value</th>
                  <th scope="col">Conf</th>
                  <th scope="col">Source</th>
                  <th scope="col">State</th>
                  <th scope="col">Decision</th>
                </tr>
              </thead>
              {groups.map((g, at) => (
                <tbody key={g.key} className="argus-group">
                  <tr className="argus-group-head">
                    <th scope="rowgroup" colSpan={8}>
                      <button type="button" className="argus-fold" aria-expanded={isOpen(g.key, at)} aria-label={`${g.company}, ${isOpen(g.key, at) ? "collapse" : "expand"}`} onClick={() => setFolded({ ...folded, [g.key]: !isOpen(g.key, at) })}>
                        {isOpen(g.key, at) ? "▾" : "▸"}
                      </button>
                      <span className="argus-group-name">{g.company}</span>
                      {tickers.get(g.companyId) && <span className="argus-group-ticker">{tickers.get(g.companyId)}</span>}
                      <span className="argus-group-count">
                        {g.open > 0 && <><span className="await-text">{g.open} open</span> · </>}{g.approved} approved{g.rejected > 0 && ` · ${g.rejected} rejected`}
                      </span>
                    </th>
                  </tr>
                  {isOpen(g.key, at) && g.rows.map((r) => (
                    renderRow(r)
                  ))}
                </tbody>
              ))}
            </table>
          </div>
          {groups.length === 0 && (
            <p className="muted">{needle || company ? "No value matches." : mineOnly ? "Nothing waits on you in this run." : "This run has no values yet."}</p>
          )}
      </SourceSplit>
      <p className="argus-keys">
        <span>{visible.length} of {rows.length} values shown · {openTotal} need you</span>
        <span>J/K move · Enter review · A approve · E edit · / filter</span>
      </p>
    </section>
    {ask && <PinnedAsk about="these results" canAsk={!!me && me.role !== "viewer"} suggestions={[]} prefill={ask} context={{ workspace: "argus", run_id: runId }} />}
    </div>
  );
}
