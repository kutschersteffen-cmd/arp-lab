import type { AgentTurn } from "../types";

type Row = Record<string, unknown>;
const ROWS_SHOWN = 10;
const COLUMNS_SHOWN = 6;

const isRow = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const isRowList = (v: unknown): v is Row[] => Array.isArray(v) && v.every(isRow);
const isScalar = (v: unknown) => v === null || ["string", "number", "boolean"].includes(typeof v);
const cell = (v: unknown) => (!isScalar(v) ? "…" : v === null ? "—" : String(v));

/** What a typed read returned (spec agent-panel D3): its `answer_text`, else its first list as a table, else its scalars. */
function ReadResult({ result }: { result: unknown }) {
  const found = isRow(result) ? result : {};
  if (typeof found.answer_text === "string") return <p className="ask-answer">{found.answer_text}</p>;
  const key = Object.keys(found).find((k) => isRowList(found[k]));
  if (key === undefined) {
    return (
      <dl className="ask-facts">
        {Object.entries(found).filter(([, v]) => isScalar(v)).map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd className="mono">{cell(v)}</dd></div>
        ))}
      </dl>
    );
  }
  const rows = found[key] as Row[];
  if (rows.length === 0) return <p className="muted">No rows.</p>;
  const columns = Object.keys(rows[0]).slice(0, COLUMNS_SHOWN);
  return (
    <>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {rows.slice(0, ROWS_SHOWN).map((r, i) => (
              <tr key={i}>{columns.map((c) => <td key={c}>{cell(r[c])}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > ROWS_SHOWN && <p className="muted">{`+${rows.length - ROWS_SHOWN} more`}</p>}
    </>
  );
}

function TurnBody({ turn: t }: { turn: AgentTurn }) {
  const exploration = t.exploration_id ? <a href={`#/agent/exploration/${encodeURIComponent(t.exploration_id)}`}>Open exploration</a> : null;
  if (t.status === "failed") {
    return (
      <>
        <p className="error-text" role="alert">{t.error}</p>
        {exploration}
      </>
    );
  }
  if (t.route === "read") return <ReadResult result={t.result} />;
  if (t.route === "code") return <><p>Explored with code.</p>{exploration}</>;
  if (t.route === "plan") return <><p>A plan was drafted for your approval.</p><a href={`#/agent/${t.plan_id}`}>Review plan</a></>;
  if (t.route === "documents") return <><p>Reading the documents in the Research Desk.</p><a href={`#/argus/desk/${t.desk_chat_id}`}>Open in Research Desk</a></>;
  // The analyst route comes with the agent layer (spec analyst-agent-lab, D7); the generated turn type does not list it yet.
  const brief = t as { route: string; brief_id?: string | null };
  if (brief.route === "analyst" && brief.brief_id) return <><p>An analyst brief was drafted for your confirmation.</p><a href={`#/agent/analyst/${encodeURIComponent(brief.brief_id)}`}>Brief prüfen</a></>;
  return null;
}

/** One answered turn of the pinned Ask ARP panel: what came back by route, and which route the router took and why. */
export function TurnCard({ turn }: { turn: AgentTurn }) {
  return (
    <div className="ask-card">
      <TurnBody turn={turn} />
      <details className="help-text">
        <summary>Why this answer</summary>
        <p>{`Route: ${turn.route}`}</p>
        {turn.capability && <p>{`Capability: ${turn.capability}`}</p>}
        <p>{`Reason: ${turn.reason}`}</p>
        {turn.standalone_question !== turn.question && <p>{`Read as: ${turn.standalone_question}`}</p>}
      </details>
    </div>
  );
}
