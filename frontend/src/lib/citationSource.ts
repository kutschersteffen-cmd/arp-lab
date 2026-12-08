import { api } from "../api/client";
import type { ActiveSource } from "../components/SourcePanel";
import type { Citation } from "../types";

/** A citation the source panel can show: the document at its page, the quote boxed on the page image. Null when the citation names no stored document. */
export function citationSource(c: Citation | null | undefined): ActiveSource | null {
  if (!c?.company_id || !c.source_filename) return null;
  return {
    title: `${c.source_filename}${c.page ? ` — p. ${c.page}` : ""}`,
    src: `${api.documentRawUrl(c.company_id, c.doc_type, c.source_filename)}${c.page ? `#page=${c.page}` : ""}`,
    quote: c.quote,
    page: c.page,
  };
}
