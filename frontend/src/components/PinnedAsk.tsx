import "./pinnedAsk.css";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { askErrorText } from "../lib/askError";
import type { AgentSkill, AgentTurn, TurnContext } from "../types";
import { TurnCard } from "./TurnCard";

/** Ask ARP pinned beside a page: one thread, questions at the bottom, and an answer window that is always there
 * (empty it says what to ask). Each question goes to the agent turn router with `context`, what the page shows
 * (spec agent-panel); an answer says which route it took and why. */
export function PinnedAsk({ about, canAsk, suggestions, prefill, context }: { about: string; canAsk: boolean; suggestions: string[]; prefill?: { text: string }; context: TurnContext }) {
  const [turns, setTurns] = useState<AgentTurn[]>([]);
  const [skills, setSkills] = useState<AgentSkill[]>([]);
  const [skill, setSkill] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<{ question: string; text: string } | null>(null);
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!prefill) return;
    setText(prefill.text);
    field.current?.focus();
  }, [prefill]);
  useEffect(() => {
    if (canAsk) api.listAgentSkills().then(setSkills, () => undefined);
  }, [canAsk]);
  const threadId = turns.at(-1)?.thread_id;

  useEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, asking]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q || asking !== null || !canAsk) return;
    setAsking(q);
    setError(null);
    try {
      const turn = await api.postAgentTurn({ question: q, context, thread_id: threadId, skill: skill || undefined });
      setTurns((xs) => [...xs, turn]);
      setText("");
    } catch (e) {
      setError({ question: q, text: askErrorText(e) });
    } finally {
      setAsking(null);
    }
  }

  return (
    <aside className="ask-panel" aria-label="Ask ARP">
      <header className="ask-panel-head">
        <span className="ask-panel-dot" aria-hidden="true" />
        <div>
          <h2>Ask ARP</h2>
          <p className="muted">about {about}</p>
        </div>
      </header>
      <div ref={log} className="ask-panel-window" role="log" aria-live="polite" aria-label="Answers" tabIndex={0}>
        {turns.length === 0 && asking === null && (
          <div className="ask-panel-empty">
            <p className="muted">{canAsk ? `Answers appear here, with their sources. Ask about ${about}.` : "Your role can read answers but not ask questions."}</p>
            {canAsk && (
              <ul>
                {suggestions.map((s) => (
                  <li key={s}>
                    <button type="button" className="secondary" onClick={() => void ask(s)}>{s}</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {turns.map((t) => (
          <div key={t.turn_id} className="ask-turn">
            <p className="ask-question">{t.question}</p>
            <TurnCard turn={t} />
          </div>
        ))}
        {asking !== null && (
          <div className="ask-turn">
            <p className="ask-question">{asking}</p>
            <p className="ask-card muted" role="status">Working…</p>
          </div>
        )}
        {error && (
          <div className="ask-turn">
            <p className="ask-question">{error.question}</p>
            <p className="error-text" role="alert">{error.text}</p>
          </div>
        )}
      </div>
      <form
        className="ask-panel-form"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(text);
        }}
      >
        {skills.length > 0 && (
          <label className="ask-panel-skill">
            Skill
            <select value={skill} onChange={(e) => setSkill(e.target.value)}>
              <option value="">No skill</option>
              {skills.map((s) => <option key={s.id} value={s.id}>{s.id}</option>)}
            </select>
          </label>
        )}
        <input ref={field} type="text" aria-label={`Ask about ${about}`} placeholder={`Ask about ${about}`} value={text} disabled={!canAsk} onChange={(e) => setText(e.target.value)} autoComplete="off" enterKeyHint="send" />
        <button type="submit" disabled={!canAsk || asking !== null || !text.trim()}>Ask</button>
      </form>
    </aside>
  );
}
