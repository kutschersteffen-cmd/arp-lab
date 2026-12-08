import { useEffect, useState } from "react";
import { api } from "../api/client";
import { detailHref, keepPick } from "../lib/argusDetail";
import type { ArgusFlow as Flow, ItemPassages, ItemSource } from "../types";
import { useResultRows } from "./argusResultsData";

const ZOOM = { min: 50, max: 200, step: 10, start: 110 };
const go = (href: string) => {
  window.location.hash = href;
};

/** The passage as the list shows it: "p. 102 · score 0.91 · used". */
export const passageLabel = (p: { page: number; score: number | null; used: boolean }) =>
  [`p. ${p.page}`, p.score != null && `score ${p.score.toFixed(2)}`, p.used && "used"].filter(Boolean).join(" · ");

/** Page text with every match of `q` marked; `current` is the match (counted within this page) to stress. */
function Marked({ text, q, current }: { text: string; q: string; current: number | null }) {
  const needle = q.trim().toLowerCase();
  if (!needle) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  const low = text.toLowerCase();
  let at = 0;
  let n = 0;
  for (let i = low.indexOf(needle); i >= 0; i = low.indexOf(needle, at)) {
    parts.push(text.slice(at, i));
    parts.push(<mark key={i} className={n === current ? "source-mark-current" : undefined} data-current={n === current ? "true" : undefined}>{text.slice(i, i + needle.length)}</mark>);
    at = i + needle.length;
    n += 1;
  }
  parts.push(text.slice(at));
  return <>{parts}</>;
}

/** #/argus/<flow>/5/<item>/source: the value's document on a page of its own, with the pages the run found passages on. */
export function ArgusSource({ flow, itemKey }: { flow: Flow; itemKey: string }) {
  const { rows } = useResultRows(flow);
  const row = rows?.find((r) => r.key === itemKey) ?? null;
  const runId = row?.runId;
  const [found, setFound] = useState<ItemPassages | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState<number | null>(null);
  const [text, setText] = useState<ItemSource | null>(null);
  const [zoom, setZoom] = useState(ZOOM.start);
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<{ page: number; offset: number }[]>([]);
  const [at, setAt] = useState(0);
  const docId = found?.doc_id;

  useEffect(() => {
    if (!runId) return;
    let live = true;
    api.getItemPassages(runId, itemKey).then((p) => {
      if (!live) return;
      setFound(p);
      setPage(p.used_page ?? p.passages[0]?.page ?? 1);
    }, (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [runId, itemKey]);

  useEffect(() => {
    if (!runId || !docId) return;
    let live = true;
    api.getItemSource(runId, itemKey, docId, page).then((t) => live && setText(t), (e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [runId, itemKey, docId, page]);

  useEffect(() => {
    if (!runId || !docId || !query.trim()) {
      setMatches([]);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      api.searchItemDocument(runId, itemKey, docId, query).then((r) => {
        if (!live) return;
        setMatches(r.matches);
        setAt(0);
        if (r.matches[0]) setPage(r.matches[0].page);
      }, () => live && setMatches([]));
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [runId, itemKey, docId, query]);

  const back = <a className="argus-detail-back" href={detailHref(flow.flow_id, itemKey)}>← Value</a>;
  if (!rows) return <p className="muted" role="status">Loading…</p>;
  if (!row || error || !found) return <section className="argus-source-page-view" aria-label="Source"><p>{back}</p><p className={error ? "error-text" : "muted"} role={error ? "alert" : "status"}>{error || (row ? "Loading…" : "This value is not in the flow's run.")}</p></section>;

  const move = (to: number) => {
    setAt(to);
    if (matches[to]) setPage(matches[to].page);
  };
  const onPage = (matches.slice(0, at).filter((m) => m.page === page).length);
  const pick = found.passages.find((p) => p.page === picked);
  const pages = found.pages ?? text?.pages ?? null;

  return (
    <section className="argus-source-page-view" aria-label="Source">
      <div className="argus-detail-bar">
        {back}
        <span className="argus-detail-sep" aria-hidden="true">|</span>
        <span className="argus-detail-crumb">{row.company} / <strong>{row.field}</strong>{row.period ? ` · ${row.period}` : ""} / {found.title ?? found.source_filename}</span>
      </div>
      <div className="argus-source-grid">
        <aside className="argus-source-list" aria-label="Passages found">
          <h2 className="argus-ask-head">Passages found <span className="muted">{found.passages.length}</span></h2>
          <ul>
            {found.passages.map((p) => (
              <li key={p.page}>
                <button type="button" className="secondary" aria-pressed={p.page === page} onClick={() => { setPicked(p.page); setPage(p.page); }}>{passageLabel(p)}</button>
              </li>
            ))}
          </ul>
          {pick && !pick.used && (
            <button type="button" onClick={() => {
              keepPick({ item_key: itemKey, doc_id: found.doc_id, doc_type: found.doc_type ?? "", page: pick.page, quote: pick.quote });
              go(detailHref(flow.flow_id, itemKey));
            }}>Use this passage instead</button>
          )}
        </aside>
        <div className="argus-source-viewer">
          <div className="toolbar source-pagebar">
            <button type="button" className="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
            <span className="source-pagebar-page">p. {page}{pages ? ` / ${pages}` : ""}</span>
            <button type="button" className="secondary" aria-label="Next page" disabled={pages != null && page >= pages} onClick={() => setPage(page + 1)}>›</button>
            <span className="argus-source-zoom">
              <button type="button" className="secondary" aria-label="Zoom out" disabled={zoom <= ZOOM.min} onClick={() => setZoom(Math.max(ZOOM.min, zoom - ZOOM.step))}>−</button>
              <span aria-live="polite">{zoom} %</span>
              <button type="button" className="secondary" aria-label="Zoom in" disabled={zoom >= ZOOM.max} onClick={() => setZoom(Math.min(ZOOM.max, zoom + ZOOM.step))}>+</button>
            </span>
            <label className="argus-filter">
              <input type="search" aria-label="Search the document" placeholder="Search the document…" value={query} onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && matches.length > 0 && (e.preventDefault(), move((at + 1) % matches.length))} />
            </label>
            {query.trim() && <span className="muted" aria-live="polite">{matches.length > 0 ? `${at + 1} of ${matches.length}` : "no match"}</span>}
          </div>
          <pre className="argus-source-page" style={{ fontSize: `${zoom / 100}em` }} aria-label={`Page ${page}`}>
            {text && text.page === page ? <Marked text={text.page_text} q={query} current={matches[at]?.page === page ? onPage : null} /> : "Loading…"}
          </pre>
        </div>
      </div>
    </section>
  );
}
