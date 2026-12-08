import { useCallback, useEffect, useState, type ReactNode } from "react";
import { SourcePanel, type ActiveSource } from "./SourcePanel";

/** The open source of a list page: `open` shows a document in the panel, `close` hides it. */
export function useSourcePanel() {
  const [source, setSource] = useState<ActiveSource | null>(null);
  const close = useCallback(() => setSource(null), []);
  return { source, open: setSource, close };
}

/**
 * A list with its source document beside it: the one layout every review list shares (Needs you, Argus results,
 * theme matches, the Data Library). The document opens on the right and Esc closes it; `showEmpty` keeps a hint
 * panel in place while nothing is open.
 */
export function SourceSplit({ source, onClose, showEmpty = false, className, children }: { source: ActiveSource | null; onClose: () => void; showEmpty?: boolean; className?: string; children: ReactNode }) {
  useEffect(() => {
    if (!source) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target as HTMLElement | null)?.closest?.("input, textarea, select, dialog, [role='dialog']")) return;
      onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [source, onClose]);
  return (
    <div className={`split-review${className ? ` ${className}` : ""}`}>
      <div className="split-review-main">{children}</div>
      {(source || showEmpty) && <SourcePanel source={source} onClose={onClose} />}
    </div>
  );
}
