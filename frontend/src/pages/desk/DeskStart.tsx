import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import { RdLabHead } from "../../components/RdLabHead";
import { OrbChat } from "../../components/argus/OrbChat";
import { ScopeChips } from "../../components/argus/ScopeChips";
import { UniverseSelect } from "../../components/UniverseSelect";
import { DeskChatNav } from "./DeskChatNav";
import type { DeskCompanies, DeskScopeItem } from "../../types";
import "../../styles/rdLabDesk.css";

export type DeskMode = "quick" | "thorough";

const TRY = ["Which utilities name a coal exit year?", "Compare green capex share 2024 vs 2025", "Who mentions hydrogen DRI?", "Which companies name cybersecurity as a risk, and how do they mitigate it?"];
const MAX_SCOPE = 50; // the server's scope limit

/** The two-button Quick / Thorough toggle. */
export function ModeToggle({ mode, onChange }: { mode: DeskMode; onChange: (mode: DeskMode) => void }) {
  return (
    <div className="desk-mode" role="group" aria-label="How hard to look">
      <button type="button" className="secondary" aria-pressed={mode === "quick"} onClick={() => onChange("quick")}>Quick</button>
      <button type="button" className="secondary" aria-pressed={mode === "thorough"} onClick={() => onChange("thorough")}>Thorough</button>
    </div>
  );
}

/** #/argus/desk: ask about the companies you pick, with the chat list beside it. */
export function DeskStart() {
  const [scope, setScope] = useState<DeskScopeItem[]>([]);
  const [mode, setMode] = useState<DeskMode>("quick");
  const [prefill, setPrefill] = useState<{ text: string }>();
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [companies, setCompanies] = useState<DeskCompanies["items"] | null>(null);
  const [companiesFailed, setCompaniesFailed] = useState(false); // kept apart from `error`, which is the ask's
  const [withRisks, setWithRisks] = useState<DeskCompanies["items"]>([]); // every company that has 10-K risks, whatever the search
  const latest = useRef(0); // only the newest search's answer is shown

  useEffect(() => {
    api.listDeskCompanies("", 100).then((r) => setWithRisks(r.items.filter((c) => c.risk_factors > 0)), () => setWithRisks([]));
  }, []);

  useEffect(() => {
    const n = ++latest.current;
    api.listDeskCompanies(q).then(
      (r) => { if (n === latest.current) { setCompanies(r.items); setCompaniesFailed(false); } },
      () => { if (n === latest.current) setCompaniesFailed(true); },
    );
  }, [q]);

  const picked = (id: string) => scope.some((s) => s.kind === "company" && s.ref === id);
  const toggle = (c: DeskCompanies["items"][number]) => setScope(picked(c.company_id)
    ? scope.filter((s) => !(s.kind === "company" && s.ref === c.company_id))
    : [...scope, { kind: "company", ref: c.company_id, label: c.name }]);

  const addAllWithRisks = () => setScope([...scope, ...withRisks.filter((c) => !picked(c.company_id))
    .map((c) => ({ kind: "company", ref: c.company_id, label: c.name }))].slice(0, MAX_SCOPE));

  const ask = async (question: string) => {
    try {
      const { id } = await api.createDeskChat();
      await api.putDeskScope(id, scope.map(({ kind, ref }) => ({ kind, ref })));
      await api.postDeskTurn(id, question, mode);
      window.location.hash = `#/argus/desk/${id}`;
      return true;
    } catch (err) {
      setError(errorDetail(err as Error));
      return false;
    }
  };

  return (
    <div className="page desk-page scr-page">
      <RdLabHead workspace={["Argus", "#/argus"]} title="Research Desk" purpose="Ask about the companies you pick; every quote and every calculation in the answer is checked against its source." />
      <div className="desk-shell">
      <DeskChatNav />
      <div className="desk-content">
      <OrbChat context="Research Desk" phase="READY" placeholder="Ask anything about the companies you pick" ready={scope.length > 0} onAction={ask} prefill={prefill}>
        <div className="desk-try">
          <span className="desk-cap">Try</span>
          {TRY.map((t) => <button key={t} type="button" className="secondary desk-try-chip" onClick={() => setPrefill({ text: t })}>{t}</button>)}
        </div>
        <div className="desk-controls">
          <div className="desk-scope-row">
            <ScopeChips scope={scope} onChange={setScope} />
            <UniverseSelect scope={scope} onChange={setScope} />
          </div>
          <ModeToggle mode={mode} onChange={setMode} />
        </div>
      </OrbChat>
      {error && <p className="error-text" role="alert">{error}</p>}
      <section className="desk-saved" aria-labelledby="desk-saved-h">
        <h2 id="desk-saved-h">Saved company data</h2>
        {withRisks.length > 0 && <button type="button" className="secondary" onClick={addAllWithRisks}>Add all {withRisks.length} companies with 10-K risks</button>}
        <input type="search" aria-label="Find a company" placeholder="Find a company" value={q} onChange={(e) => setQ(e.target.value)} />
        {companiesFailed && <p className="muted">Saved company data could not load.</p>}
        {companies === null && !companiesFailed && <p className="muted" role="status">Loading…</p>}
        {companies?.length === 0 && <p className="muted">No saved company matches.</p>}
        <ul>
          {companies?.map((c) => (
            <li key={c.company_id}>
              <label>
                <input type="checkbox" checked={picked(c.company_id)} onChange={() => toggle(c)} />
                {c.name}
              </label>
              <span className="muted desk-saved-counts">
                {c.reports} reports · {c.reviewed_values} reviewed values{c.risk_factors > 0 && ` · ${c.risk_factors} 10-K risks`}{c.xbrl_first_year !== null && ` · XBRL facts ${c.xbrl_first_year}–${c.xbrl_last_year}`}
              </span>
            </li>
          ))}
        </ul>
      </section>
      </div>
      </div>
    </div>
  );
}
