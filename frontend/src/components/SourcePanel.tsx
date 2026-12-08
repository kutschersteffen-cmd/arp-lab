import { decodeEntities } from "../lib/entities";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api } from "../api/client";
import { safeDecode } from "../lib/nav";
import { excerptView, highlightParts } from "../lib/sourceText";
import type { PageBox } from "../types";
import { FileFrame, FileImg, FileLink } from "./FileLink";

const isPdfUrl = (src: string) => !!src && safeDecode(src.split("#")[0]).toLowerCase().endsWith(".pdf/raw");

/** A page of a document's stored text, with the cited span when there is one. */
export interface SourceText {
  run_id: string;
  item_key: string;
  doc_id: string;
  doc_type: string;
  page: number | null;
  pages?: number;
  page_start: number;
  page_text: string;
  char_start?: number;
  char_end?: number;
}

export interface ActiveSource {
  title: string;
  src: string;
  quote?: string;
  /** Review workbench: show the stored text instead of the original file. */
  text?: SourceText;
  /** A PDF's cited page: shown as the page image with `quote` boxed on it, not the plain file. */
  page?: number | null;
  onSelectQuote?: (c: { doc_id: string; doc_type: string; quote: string }) => void;
  /** Where "Open full document ↗" goes when it is the app's own full-page viewer rather than the raw file. */
  fullHref?: string;
}

interface Props {
  source: ActiveSource | null;
  onClose: () => void;
  /** Argus Detail: the header gets zoom buttons for the page image and the excerpt. */
  zoomable?: boolean;
}

const ZOOM_STEP = 0.25;
const ZOOM_MIN = 0.75;
const ZOOM_MAX = 3;

/** "− 100% +" and "Fit width" in the panel header. */
function ZoomGroup({ zoom, onZoom }: { zoom: number; onZoom: (z: number) => void }) {
  return (
    <div className="source-zoom" role="group" aria-label="Zoom">
      <button type="button" className="secondary" aria-label="Zoom out" disabled={zoom <= ZOOM_MIN} onClick={() => onZoom(zoom - ZOOM_STEP)}>−</button>
      <span>{Math.round(zoom * 100)}%</span>
      <button type="button" className="secondary" aria-label="Zoom in" disabled={zoom >= ZOOM_MAX} onClick={() => onZoom(zoom + ZOOM_STEP)}>+</button>
      <button type="button" className="link-button" onClick={() => onZoom(1)}>Fit width</button>
    </div>
  );
}

/**
 * Brings the cited text to the middle of the panel. On the Argus detail page the panel is sticky and scrolls inside itself,
 * so only the panel scrolls there; scrollIntoView would also move the whole page away from the value being reviewed.
 */
function centreMark(el: HTMLElement | null | undefined) {
  if (!el) return;
  const panel = el.closest<HTMLElement>(".argus-detail .source-panel");
  if (!panel) {
    void el.scrollIntoView({ block: "center" });
    return;
  }
  const shift = el.getBoundingClientRect().top - panel.getBoundingClientRect().top - panel.clientHeight / 2;
  panel.scrollTop += shift;
}

/** The right-hand pane of the review split-screen: the original source
 * document (PDF/xlsx/HTML, streamed through the same backend endpoint
 * InspectorModal uses), scrolled to the citation's page via the URL's
 * #page= fragment where one is known. Docked and persistent -- unlike
 * InspectorModal's floating overlay -- specifically so a reviewer moving
 * down a results table doesn't lose their place or re-open a modal for
 * every single citation; clicking a different "view source" link just
 * swaps this pane's contents in place. */
export function SourcePanel({ source, onClose, zoomable }: Props) {
  const [zoom, setZoom] = useState(1);
  if (!source) {
    return (
      <div className="source-panel source-panel-empty">
        <p className="muted">Click "view source" on any citation to see the original document here, side by side with the extracted value.</p>
      </div>
    );
  }
  // the original file in a frame cannot be scaled from here
  const framed = !source.text && !(source.page && source.quote && isPdfUrl(source.src));
  return (
    <div className={`source-panel${zoomable ? " source-panel-zoomable" : ""}`} style={{ "--zoom": zoom } as CSSProperties}>
      <div className="source-panel-header">
        <h3 title={source.title}>{source.title}</h3>
        {zoomable && !framed && <ZoomGroup zoom={zoom} onZoom={setZoom} />}
        <button className="link-button" onClick={onClose}>
          Close
        </button>
      </div>
      <Excerpt source={source} />
      {source.text ? (
        <TextView
          key={`${source.text.doc_id}:${source.text.page_start}:${source.text.char_start ?? ""}`}
          source={source}
          initial={source.text}
        />
      ) : source.page && source.quote && isPdfUrl(source.src) ? (
        <PageImage source={source} page={source.page} quote={source.quote} />
      ) : (
        <FileFrame className="source-panel-iframe" url={source.src} title={source.title} />
      )}
    </div>
  );
}

/** The page toolbar of the panel: "‹ p. 102 ›" and a link to the whole document. */
function PageBar({ page, pages, onPage, src, title, fullHref }: { page: number | null; pages?: number; onPage: (p: number) => void; src: string; title: string; fullHref?: string }) {
  return (
    <div className="toolbar source-pagebar">
      {page != null && (
        <>
          <button type="button" className="secondary" aria-label="Previous page" onClick={() => onPage(page - 1)} disabled={page <= 1}>‹</button>
          <span className="source-pagebar-page" title={pages ? `Page ${page} of ${pages}` : undefined}>p. {page}</span>
          <button type="button" className="secondary" aria-label="Next page" onClick={() => onPage(page + 1)} disabled={pages != null && page >= pages}>›</button>
        </>
      )}
      {fullHref ? (
        <a className="link-button source-pagebar-open" href={fullHref}>Open full document ↗</a>
      ) : src && (
        <FileLink url={src} name={title} open className="link-button source-pagebar-open">
          Open full document ↗
        </FileLink>
      )}
    </div>
  );
}

/** A PDF's cited page as an image, with paging; the quote is boxed on the cited page only. */
function PageImage({ source, page: cited, quote }: { source: ActiveSource; page: number; quote: string }) {
  const [page, setPage] = useState(cited);
  useEffect(() => setPage(cited), [cited, source.src]);
  const raw = source.src.split("#")[0];
  return (
    <>
      <PageBar page={page} onPage={(p) => setPage(Math.max(1, p))} src={source.src} title={source.title} fullHref={source.fullHref} />
      <PageView rawUrl={raw} page={page} mark={page === cited ? quote : undefined} />
    </>
  );
}

/** The stored page text with the span marked inside its highlighted line; a selection becomes a quote. */
function TextView({ source, initial }: { source: ActiveSource; initial: SourceText }) {
  const [text, setText] = useState(initial);
  const [error, setError] = useState("");
  const isPdf = isPdfUrl(source.src);
  const [view, setView] = useState<"page" | "text">(isPdf ? "page" : "text");
  const markRef = useRef<HTMLElement>(null);
  const preRef = useRef<HTMLPreElement>(null);
  const parts =
    text.char_start != null && text.char_end != null
      ? highlightParts(text.page_text, text.char_start - text.page_start, text.char_end - text.page_start)
      : null;

  // A block body: scrollIntoView() returns a promise in current Chrome, and whatever an effect returns is called as its clean-up.
  useEffect(() => {
    centreMark(markRef.current);
  }, [text]);

  function goTo(page: number) {
    setError("");
    api
      .getItemSource(text.run_id, text.item_key, text.doc_id, page)
      .then((s) => setText((t) => ({ ...t, page: s.page, pages: s.pages, page_start: s.page_start, page_text: s.page_text })))
      .catch((err: Error) => setError(err.message));
  }

  function onSelect() {
    const sel = window.getSelection();
    if (!sel || !preRef.current?.contains(sel.anchorNode)) return;
    const quote = sel.toString().trim();
    if (quote && source.onSelectQuote) source.onSelectQuote({ doc_id: text.doc_id, doc_type: text.doc_type, quote });
  }

  return (
    <>
      <PageBar page={text.page} pages={text.pages} onPage={goTo} src={source.src} title={source.title} fullHref={source.fullHref} />
      {isPdf && text.page != null && (
        <div className="toolbar">
          <button className="secondary" onClick={() => setView(view === "page" ? "text" : "page")}>
            {view === "page" ? "Show text" : "Show page"}
          </button>
        </div>
      )}
      {source.onSelectQuote && view === "text" && <p className="muted">Select text to use it as the correction's source.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {view === "page" && text.page != null ? (
        <PageView rawUrl={source.src} page={text.page} mark={parts?.mark} />
      ) : (
        <pre
          ref={preRef}
          className="source-text"
          onMouseUp={onSelect}
          onKeyUp={onSelect}
          tabIndex={0}
          aria-label={source.onSelectQuote ? "Source text: select text to cite it as the correction's source" : "Source text"}
        >
          {parts ? (
            <>
              {parts.before}
              <span className="source-line-hit">
                {parts.lineBefore}
                <mark ref={markRef}>{parts.mark}</mark>
                {parts.lineAfter}
              </span>
              {parts.after}
            </>
          ) : (
            text.page_text
          )}
        </pre>
      )}
    </>
  );
}

/** The PDF page as an image, the cited span boxed on it where the PDF's own text layer has it. */
function PageView({ rawUrl, page, mark }: { rawUrl: string; page: number; mark?: string }) {
  const [boxes, setBoxes] = useState<PageBox[] | null>(null); // null until searched
  const [loaded, setLoaded] = useState(false);
  useEffect(() => setLoaded(false), [rawUrl, page]);
  useEffect(() => {
    setBoxes(null);
    if (!mark?.trim()) return;
    let live = true;
    api
      .documentPageBoxes(rawUrl, page, mark)
      .then((r) => live && setBoxes(r.boxes))
      .catch(() => live && setBoxes([])); // no boxes: the page still shows
    return () => {
      live = false;
    };
  }, [rawUrl, page, mark]);
  return (
    <div className="source-page">
      {boxes?.length === 0 && <p className="muted">The cited text could not be located on this page image; "Show text" has it marked.</p>}
      <div className="source-page-sheet">
        <FileImg url={api.documentPageUrl(rawUrl, page)} alt={`Page ${page} of the source document${boxes?.length ? ", the cited text boxed" : ""}`} className="source-page-img" onLoad={() => setLoaded(true)} />
        {loaded && boxes?.map((b, i) => (
          <div
            key={i}
            aria-hidden="true"
            ref={i === 0 ? centreMark : undefined}
            className="source-page-box"
            style={{ left: `${b.l * 100}%`, top: `${b.t * 100}%`, width: `${(b.r - b.l) * 100}%`, height: `${(b.b - b.t) * 100}%` }}
          />
        ))}
      </div>
    </div>
  );
}

/** The cited text as a page excerpt: the sentences around it in grey, the cited span marked. */
function Excerpt({ source }: { source: ActiveSource }) {
  const ex = excerptView(source);
  if (!ex) return null;
  const p = "parts" in ex ? ex.parts : undefined;
  return (
    <figure className="source-excerpt">
      <figcaption className="source-excerpt-meta">{ex.caption}</figcaption>
      <blockquote className="source-excerpt-page">
        {p ? (
          <>
            {p.lead && <span className="source-excerpt-ctx">{decodeEntities(p.lead)}</span>}
            {decodeEntities(p.before)}
            <mark>{decodeEntities(p.mark)}</mark>
            {decodeEntities(p.after)}
            {p.trail && <span className="source-excerpt-ctx">{decodeEntities(p.trail)}</span>}
          </>
        ) : (
          "quote" in ex && ex.quote && decodeEntities(ex.quote)
        )}
      </blockquote>
    </figure>
  );
}
