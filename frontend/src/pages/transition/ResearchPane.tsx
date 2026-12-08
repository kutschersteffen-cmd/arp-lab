import { useEffect, useRef, useState } from "react";
import { PROJECT, workbench, type Citation } from "../../lib/transitionWorkbench";

type Result = { source_id: string; title: string; url: string; snippet: string; authority_score: number };
export type Approved = { source_id: string; title: string; isDoc: boolean };

/** Research Agent & Authoritative Sources: search the registries or upload a PDF, approve trusted sources, then
 * ask the research agent for a grounded ✎ Proposed draft. Agents only ever propose (spec §3). */
export function ResearchPane({ agent, onDraft, onOpen }: {
  agent: { label: string; run: (sessionId: string, sourceIds: string[]) => Promise<{ value: Record<string, unknown>; ungrounded: string[]; proposal: unknown }> };
  onDraft: () => void;
  onOpen: (c: Citation) => void;
}) {
  const session = useRef<string | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[]>([]);
  const [approved, setApproved] = useState<Approved[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<{ value: Record<string, unknown>; ungrounded: string[]; stored: boolean } | null>(null);
  const r = workbench.research;

  // Pick up the project's latest session, so approved sources survive a reload and are shared between analysts.
  useEffect(() => {
    let live = true;
    r.latestSession(PROJECT).then((s) => {
      if (!live || !s.session_id) return;
      session.current ??= s.session_id;
      if (session.current !== s.session_id) return;
      setApproved((a) => [...a, ...s.approved.filter((x) => !a.some((y) => y.source_id === x.source_id))
        .map((x) => ({ source_id: x.source_id, title: x.title ?? x.source_id, isDoc: x.doc_id != null }))]);
    }).catch(() => undefined);
    return () => { live = false; };
  }, [r]);

  async function withSession<T>(what: string, f: (sid: string) => Promise<T>): Promise<T | undefined> {
    setBusy(what);
    setError("");
    try {
      session.current ??= (await r.newSession(PROJECT)).session_id;
      return await f(session.current);
    } catch (e) {
      setError((e as Error).message);
      return undefined;
    } finally {
      setBusy("");
    }
  }

  const approve = (source_id: string, title: string, isDoc: boolean) =>
    withSession("approve", async (sid) => {
      await r.approve(PROJECT, sid, source_id);
      setApproved((a) => (a.some((x) => x.source_id === source_id) ? a : [...a, { source_id, title, isDoc }]));
    });

  return (
    <section className="card ti-card" aria-labelledby="ti-research">
      <h2 id="ti-research">Research agent &amp; authoritative sources</h2>
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); if (query.trim()) void withSession("search", async (sid) => setResults((await r.search(PROJECT, sid, query.trim())).results)); }}>
        <input type="search" aria-label="Search authoritative sources" placeholder="EUR-Lex, IEA, IRENA, ACT, SBTi…" value={query} onChange={(e) => setQuery(e.target.value)} className="ti-grow" />
        <button type="submit" disabled={!!busy}>Search</button>
        <label className="secondary ti-upload">
          Attach PDF
          <input type="file" accept="application/pdf" className="visually-hidden" onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void withSession("upload", async (sid) => { const { doc_id } = await r.upload(PROJECT, sid, f); await r.approve(PROJECT, sid, doc_id); setApproved((a) => [...a, { source_id: doc_id, title: f.name, isDoc: true }]); });
          }} />
        </label>
      </form>
      {busy && <p className="muted" role="status">Working…</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {results.length > 0 && (
        <ul className="ti-results">
          {[...results].sort((a, b) => b.authority_score - a.authority_score).map((s) => (
            <li key={s.source_id}>
              <div>
                <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> <span className="mono muted">authority {s.authority_score}/100</span>
                <p className="muted ti-sub">{s.snippet}</p>
              </div>
              <button type="button" className="secondary" disabled={approved.some((a) => a.source_id === s.source_id)} onClick={() => void approve(s.source_id, s.title, false)}>
                {approved.some((a) => a.source_id === s.source_id) ? "Approved" : "Approve"}
              </button>
            </li>
          ))}
        </ul>
      )}
      <h3>Approved sources</h3>
      {approved.length === 0 ? <p className="muted">None yet. Agents may only cite sources you approve.</p> : (
        <ul className="ti-approved">
          {approved.map((a) => (
            <li key={a.source_id}>
              {a.isDoc ? <button type="button" className="link-button" onClick={() => onOpen({ doc_id: a.source_id, title: a.title, page: 1, quote: "" })}>{a.title}</button> : a.title}
            </li>
          ))}
        </ul>
      )}
      <div className="toolbar">
        <button type="button" disabled={!approved.length || !!busy} onClick={() => void withSession("draft", async (sid) => {
          const res = await agent.run(sid, approved.map((a) => a.source_id));
          setDraft({ value: res.value, ungrounded: res.ungrounded, stored: res.proposal != null });
          onDraft();
        })}>
          Draft with {agent.label}
        </button>
      </div>
      {draft && (
        <div className="proposed ti-draft">
          <span className="proposed-tag">{draft.stored ? "✎ Proposed · agent draft" : "Nothing grounded, nothing stored"}</span>
          <dl className="ti-dl">
            {Object.entries(draft.value).map(([k, v]) => <div key={k}><dt className="mono">{k}</dt><dd>{String(v)}</dd></div>)}
          </dl>
          {draft.ungrounded.length > 0 && <p className="muted">Ungrounded, left out: <span className="mono">{draft.ungrounded.join(", ")}</span></p>}
        </div>
      )}
    </section>
  );
}
