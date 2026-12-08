import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { titleWithoutCategory } from "../../../lib/triageTitle";
import { CATEGORY_LABELS, errorDetail, ratifyBlock, shortcut, triageApi, triageKey, visibleItems, type TriageItem, type TriageQueue, type TriageTab } from "./triage";

/** `#/triage` (spec stewardiq-triage-inbox-design): every four-eyes checkpoint someone else proposed, ratified in one step. */
export function TriageInbox() {
  const me = useMe();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: triageKey, queryFn: triageApi.queue });
  const [tab, setTab] = useState<TriageTab>("pending");
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState(0);
  const [status, setStatus] = useState("");
  const busy = useRef(false);

  const items = q.data ? visibleItems(q.data.items, tab, category) : [];
  useEffect(() => setSelected(0), [tab, category]);

  async function ratify(item: TriageItem) {
    if (busy.current || ratifyBlock(item, me)) return;
    busy.current = true;
    try {
      const done = await triageApi.ratify(item.id);
      qc.setQueryData<TriageQueue>(triageKey, (old) =>
        old && { ...old, pending_count: old.pending_count - 1, ratified_count: old.ratified_count + 1, items: old.items.map((i) => (i.id === done.id ? done : i)) },
      );
      setStatus(`Ratified: ${item.title}`);
      setSelected((s) => Math.max(0, Math.min(s, items.length - 2)));
    } catch (e) {
      setStatus(errorDetail(e));
      void qc.invalidateQueries({ queryKey: triageKey });  // e.g. a 409: someone else ratified it, so reload the queue
    } finally {
      busy.current = false;
    }
  }

  const keyState = useRef({ items, selected, tab, ratify });
  keyState.current = { items, selected, tab, ratify };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const action = shortcut(e.key, (e.target as HTMLElement | null)?.tagName ?? "");
      const s = keyState.current;
      if (!action || s.items.length === 0) return;
      e.preventDefault();
      if (action === "next") setSelected((i) => Math.min(i + 1, s.items.length - 1));
      else if (action === "prev") setSelected((i) => Math.max(i - 1, 0));
      else if (s.tab === "pending" && s.items[s.selected]) void s.ratify(s.items[s.selected]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="page triage-page">
      <header>
        <h1>Triage Inbox</h1>
        <p className="muted">Checkpoints that need a second person. <kbd>J</kbd> / <kbd>K</kbd> move, <kbd>A</kbd> ratifies.</p>
      </header>
      {q.isError && <p className="error-text" role="alert">{errorDetail(q.error)}</p>}
      {!q.data && !q.isError && <p className="muted" role="status">Loading…</p>}
      {q.data && (
        <>
          <div className="triage-bar">
            <div className="sub-nav" role="tablist" aria-label="Queue">
              <button type="button" role="tab" aria-selected={tab === "pending"} className={tab === "pending" ? "nav-tab active" : "nav-tab"} onClick={() => setTab("pending")}>
                Needs ratification ({q.data.pending_count})
              </button>
              <button type="button" role="tab" aria-selected={tab === "ratified"} className={tab === "ratified" ? "nav-tab active" : "nav-tab"} onClick={() => setTab("ratified")}>
                Ratified ({q.data.ratified_count})
              </button>
            </div>
            <label className="triage-filter">
              Category
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">All categories</option>
                {CATEGORY_LABELS.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
          </div>
          <p role="status" className="triage-status">{status}</p>
          {tab === "pending" && q.data.pending_count === 0 ? (
            <div className="card triage-zero">
              <h2>Inbox zero</h2>
              <p className="muted">All four-eyes checkpoints are cleared.</p>
            </div>
          ) : items.length === 0 ? (
            <p className="muted">No items in this category.</p>
          ) : (
            <ul className="triage-list">
              {items.map((item, idx) => {
                const block = ratifyBlock(item, me);
                return (
                  <li key={item.id} className={idx === selected ? "card triage-row selected" : "card triage-row"} aria-current={idx === selected ? "true" : undefined} onClick={() => setSelected(idx)}>
                    <div className="triage-main">
                      <span className="chip">{item.category_label}</span>
                      <strong title={item.title}>{titleWithoutCategory(item.title, item.category_label)}</strong>
                      <span className="muted">
                        {item.issuer_name} · Proposed by {item.proposed_by ?? "unknown"}
                        {tab === "ratified" && <> · Ratified by {item.ratified_by ?? "unknown"}</>}
                      </span>
                    </div>
                    {tab === "pending" && (
                      <button type="button" className={idx === selected ? undefined : "secondary"} disabled={block !== null} title={block ?? undefined} onClick={() => void ratify(item)}>
                        Ratify
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
