import { useEffect, useState, type CSSProperties } from "react";
import { api } from "../api/client";
import { CompanyRail } from "../components/argus/CompanyRail";
import { FieldFlow, type FlowCard } from "../components/argus/FieldFlow";
import { ItemAskCard } from "../components/argus/ItemAskCard";
import { ReviewDock } from "../components/argus/ReviewDock";
import { PinnedAsk } from "../components/PinnedAsk";
import { ResizeHandle } from "../components/argus/ResizeHandle";
import { ReviewControls, decisionLabel } from "../components/ReviewControls";
import { useMe } from "../lib/reviewer";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { cardLine, dataTypeLabel, decisionOptions, detailHref, fieldOf, neighbourKey, passageLine, questionFor, railCompanies, sourceHref, takePick } from "../lib/argusDetail";
import { flowHref } from "../lib/argusFlow";
import { appliedChecks, type CheckStep } from "../lib/checkLabels";
import { citationSource } from "../lib/citationSource";
import { routedSentences } from "../lib/routeReasons";
import { useNumberPref } from "../lib/usePref";
import type { ArgusFlow as Flow, DataPointSchema, ItemContext } from "../types";
import { useResultRows } from "./argusResultsData";
import { decodeEntities } from "../lib/entities";

const go = (href: string) => {
  window.location.hash = href;
};

/** #/argus/<flow>/5/<item key>: one value with its company's whole flow, the checks applied to it and its source document. */
export function ArgusDetail({ flow, itemKey, title }: { flow: Flow; itemKey: string; title?: string }) {
  const { rows, decisions, error, allRecords, load } = useResultRows(flow);
  const [source, setSource] = useState<ActiveSource | null>(null);
  const [ctx, setCtx] = useState<ItemContext | null>(null);
  const [step, setStep] = useState<string | null>(null);
  /** The note typed on the Ask ARP card; it travels with the decision. */
  const [note, setNote] = useState("");
  const [ask, setAsk] = useState<{ text: string } | null>(null);
  /** The schema of this company's values, read once for the page: the cards show each field's question from it. */
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const [panelW, setPanelW] = useNumberPref("arp.argus.panelW", 460, 320, 820);
  const me = useMe();
  /** A passage chosen on the source page: it opens a correction with that passage as its source. */
  const [picked] = useState(() => takePick(itemKey));
  const row = rows?.find((r) => r.key === itemKey) ?? null;
  const found = row ? fieldOf(allRecords, row.runId, row.companyId, itemKey) : null;
  const { runId, hasItem, companyLevel } = { runId: row?.runId, hasItem: !!row?.item, companyLevel: !!row?.companyLevel };
  const firstSource = citationSource(row?.citation);
  const schemaId = found?.record.schema_id;

  useEffect(() => {
    setSchema(null);
    if (!schemaId) return;
    let live = true;
    api.getSchema(schemaId).then((s) => live && setSchema(s), () => undefined); // without it the cards just leave the question out
    return () => {
      live = false;
    };
  }, [schemaId]);

  // a new value: its own source in the panel, its own context for the checks
  useEffect(() => {
    setStep(null);
    setNote("");
    setAsk(null);
    setCtx(null);
    setSource(firstSource);
    if (!runId || !hasItem || companyLevel) return;
    let live = true;
    api.getItemContext(runId, itemKey).then((c) => live && setCtx(c), () => undefined);
    return () => {
      live = false;
    };
    // firstSource is rebuilt on every render; the row it comes from is named by these three
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [itemKey, runId, hasItem, companyLevel, !!row]);

  // moving on must not leave the selected card scrolled out of view
  useEffect(() => {
    document.querySelector(".pair[aria-current]")?.scrollIntoView({ block: "nearest" });
  }, [itemKey, !!row, !!source]);

  const next = rows ? neighbourKey(rows, itemKey, 1) : null;
  const prev = rows ? neighbourKey(rows, itemKey, -1) : null;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest?.("input, textarea, select, dialog, [contenteditable]")) return;
      const decide = { a: "approve", e: "correct", r: "reject" }[e.key.toLowerCase()];
      if (e.key.toLowerCase() === "j" && next) go(detailHref(flow.flow_id, next));
      else if (e.key.toLowerCase() === "k" && prev) go(detailHref(flow.flow_id, prev));
      else if (decide) document.querySelector<HTMLElement>(`.review-dock [data-decision="${decide}"]`)?.click();
      else if (e.key === "Escape") setSource(null);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [next, prev, flow.flow_id]);

  const back = <a className="argus-detail-back" href={flowHref(flow.flow_id, 5)}>← Results</a>;
  if (!rows) return error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>;
  if (!row || row.companyLevel)
    return (
      <section className="argus-detail" aria-label="Value detail">
        <p>{back}</p>
        <p className="muted" role="note">{row ? `${row.company} stopped before its values were extracted. Decide it in the list.` : "This value is not in the flow's run (any more). Go back to the results."}</p>
      </section>
    );

  const decision = decisions[row.runId]?.[row.key];
  const derived: ItemContext | null = found
    ? ({ value: found.field, failed_checks: [], route_reasons: found.field.route_reasons ?? [], corrections: found.field.corrections ?? [], conflict: null, confidence: null,
        state: row.item ? "pending" : "final", decisions: decision ? [decision] : [], field_names: found.record.field_names } as unknown as ItemContext)
    : null;
  const steps = ctx || derived ? appliedChecks((ctx ?? derived)!) : [];
  const open = rows.filter((r) => r.item).length;
  const siblings = rows.filter((r) => r.runId === row.runId && r.companyId === row.companyId && !r.companyLevel);
  const cards: FlowCard[] = siblings.map((r) => {
    const f = fieldOf(allRecords, r.runId, r.companyId, r.key)?.field;
    const def = schema?.fields.find((d) => d.field_id === f?.field_id);
    const c = r.citation;
    const d = decisions[r.runId]?.[r.key];
    return {
      key: r.key, code: [f?.field_id ?? r.field, r.period].filter(Boolean).join(" · "), field: r.field, value: r.value, open: !!r.item,
      question: def?.description || null, schemaLine: schema && def ? `${schema.name} · ${dataTypeLabel(def.data_type)}` : null,
      line: f ? cardLine(f, !!r.item, d ? decisionLabel(d) : "no review needed") : r.item ? "needs you" : "no review needed",
      passage: c?.quote ? decodeEntities(c.quote) : null, passageLabel: !c?.grounded ? "No grounded page" : c.page ? `p. ${c.page}` : "No page",
      passageLine: f ? passageLine(f, c) : "", passageBad: !!c && !c.grounded,
    };
  });
  const pick = (s: CheckStep) => {
    setStep(s.id);
    const src = citationSource(s.citation);
    if (src) setSource(src);
  };
  const why = ctx ? routedSentences(ctx.route_reasons) : null;
  const { labels, choices } = decisionOptions(row);

  return (
    <section className="argus-detail" aria-label="Value detail">
      <div className="argus-detail-bar">
        {back}
        <span className="argus-detail-sep" aria-hidden="true">|</span>
        <span className="argus-detail-crumb">{title ? `${title} / ` : ""}{row.company} / <strong>{row.field}</strong>{row.period ? ` · ${row.period}` : ""}</span>
        <span className="argus-detail-pos">{open} of {rows.length} open</span>
        <button type="button" aria-label="Previous value" disabled={!prev} onClick={() => prev && go(detailHref(flow.flow_id, prev))}>↑</button>
        <button type="button" aria-label="Next value" disabled={!next} onClick={() => next && go(detailHref(flow.flow_id, next))}>↓</button>
      </div>
      <div className={`argus-detail-grid${source ? " argus-detail-grid-source" : ""}`} style={{ "--panel-w": `${panelW}px` } as CSSProperties}>
        <CompanyRail companies={railCompanies(rows, allRecords)} currentId={`${row.runId}/${row.companyId}`} onOpen={(c) => go(detailHref(flow.flow_id, c.firstKey))} />
        <div className="argus-detail-main">
          <FieldFlow
            company={row.company}
            cards={cards}
            selectedKey={row.key}
            onSelect={(k) => go(detailHref(flow.flow_id, k))}
            onPassage={(k) => {
              const src = citationSource(siblings.find((r) => r.key === k)?.citation);
              if (src) setSource(src);
            }}
          />
          {row.item && (
            <ItemAskCard
              runId={row.runId}
              itemKey={row.key}
              field={row.field}
              note={note}
              onNote={setNote}
              onOtherPassage={() => firstSource && setSource(firstSource)}
              onAsk={() => setAsk({ text: `About ${[row.company, row.field, row.period].filter(Boolean).join(", ")}: ` })}
            />
          )}
          <ReviewDock
            waiting={!!row.item}
            kicker={row.item ? "NEEDS YOU" : decision ? "DECIDED" : "NO REVIEW NEEDED"}
            question={questionFor(row)}
            steps={steps}
            why={row.item ? why : null}
            selectedStep={step}
            onSelectStep={pick}
          >
            {row.item ? (
              <ReviewControls
                key={`${row.runId}/${row.key}`}
                runId={row.runId}
                itemKey={row.key}
                item={row.item}
                compact
                note={note}
                start={picked?.item_key === itemKey ? "correct" : undefined}
                pick={picked?.item_key === itemKey ? picked : undefined}
                labels={labels}
                choices={choices}
                onOpenSource={setSource}
                onDone={() => {
                  // the list is reloaded first, so the value just decided is no longer shown as open when the page moves on
                  void load().then(() => go(next ? detailHref(flow.flow_id, next) : flowHref(flow.flow_id, 5)));
                }}
              />
            ) : (
              <span className="muted">{decision ? decisionLabel(decision) : "No review needed"}</span>
            )}
          </ReviewDock>
        </div>
        {source && (
          <>
            <ResizeHandle label="Resize source panel" className="panel-handle" onDrag={(dx) => setPanelW((w) => w - dx)} onStep={(dir) => setPanelW((w) => w - dir * 20)} />
            <SourcePanel zoomable source={{ ...source, fullHref: sourceHref(flow.flow_id, itemKey) }} onClose={() => setSource(null)} />
          </>
        )}
        {ask && <PinnedAsk about={`${row.company}, ${row.field}`} canAsk={!!me && me.role !== "viewer"} suggestions={[]} prefill={ask} context={{ workspace: "argus", run_id: row.runId, company_id: row.companyId }} />}
      </div>
    </section>
  );
}
