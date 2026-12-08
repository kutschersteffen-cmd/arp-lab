import { useEffect, useRef, useState } from "react";
import { FileFrame } from "../../components/FileLink";
import { documentUrl, type Citation } from "../../lib/transitionWorkbench";

/** The side-panel Doc/PDF viewer: the cited document opened on the cited page, the quoted passage shown
 * highlighted on Evidence Paper above it, page stepping and a jump box. `onExtract` puts a selected passage
 * into the assessment form ("Extract Highlighted Passage"). */
export function DocViewer({ citation, docs, onClose, onExtract }: {
  citation: Citation | null;
  docs?: Citation[];
  onClose: () => void;
  onExtract?: (quote: string) => void;
}) {
  const [page, setPage] = useState(citation?.page ?? 1);
  const [doc, setDoc] = useState(citation);
  const [jump, setJump] = useState("");
  const [picked, setPicked] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    setDoc(citation);
    setPage(citation?.page ?? 1);
    heading.current?.focus({ preventScroll: true });
  }, [citation]);
  if (!doc) {
    return (
      <aside className="ti-viewer ti-viewer-empty" aria-label="Document viewer">
        <p className="muted">Click a cited figure or an approved source to read it here, beside the assessment.</p>
      </aside>
    );
  }
  const shown: Citation = { ...doc, page, quote: page === doc.page ? doc.quote : "" };
  return (
    <aside className="ti-viewer" aria-label="Document viewer">
      <div className="ti-viewer-head">
        <h3 ref={heading} tabIndex={-1} title={doc.title}>{doc.title}</h3>
        <button type="button" className="link-button" onClick={onClose}>Close</button>
      </div>
      {docs && docs.length > 1 && (
        <select aria-label="Document" value={doc.doc_id} onChange={(e) => { const d = docs.find((x) => x.doc_id === e.target.value); if (d) { setDoc(d); setPage(d.page); } }}>
          {docs.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.title}</option>)}
        </select>
      )}
      <div className="toolbar ti-viewer-nav">
        <button type="button" className="secondary" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1}>Prev</button>
        <span className="mono" data-testid="viewer-page">Page {page}</span>
        <button type="button" className="secondary" onClick={() => setPage((p) => p + 1)}>Next</button>
        <form onSubmit={(e) => { e.preventDefault(); const n = Number(jump); if (Number.isInteger(n) && n >= 1) setPage(n); setJump(""); }}>
          <input aria-label="Go to page" inputMode="numeric" placeholder="Page" value={jump} onChange={(e) => setJump(e.target.value)} className="ti-jump" />
        </form>
      </div>
      {shown.quote && (
        <figure className="source-excerpt">
          <figcaption className="source-excerpt-meta">Cited passage · p. {doc.page}</figcaption>
          <blockquote
            className="source-excerpt-page cite-highlight"
            onMouseUp={() => setPicked(window.getSelection()?.toString().trim() ?? "")}
          >
            <mark>{shown.quote}</mark>
          </blockquote>
        </figure>
      )}
      {onExtract && (
        <button type="button" className="secondary" disabled={!(picked || shown.quote)} onClick={() => onExtract(picked || shown.quote)}>
          Extract Highlighted Passage
        </button>
      )}
      <FileFrame key={`${doc.doc_id}:${page}`} className="ti-viewer-frame" url={documentUrl(shown)} title={`${doc.title}, page ${page}`} />
    </aside>
  );
}
