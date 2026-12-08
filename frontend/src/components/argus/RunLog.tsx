import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { logLine } from "../../lib/argusFlow";
import type { RunLogEvent } from "../../types";

/** Step 4's live log: the run's events, newest first, read again every 2 s while the run is going. */
export function RunLog({ flowId, running }: { flowId: string; running: boolean }) {
  const [events, setEvents] = useState<RunLogEvent[]>([]);
  const after = useRef(0);
  useEffect(() => {
    let live = true;
    const read = () =>
      api.getFlowLog(flowId, after.current).then(
        (r) => {
          if (!live) return;
          after.current = r.next;
          if (r.events.length) setEvents((old) => [...old, ...r.events]);
        },
        () => {}, // a failed poll waits for the next
      );
    void read();
    const t = running ? setInterval(() => void read(), 2000) : undefined;
    return () => {
      live = false;
      if (t) clearInterval(t);
    };
  }, [flowId, running]);
  return (
    <section className="card argus-log" aria-label="Live log">
      <h2 className="argus-ask-head">Live log</h2>
      {events.length === 0 ? (
        <p className="muted">Nothing logged yet.</p>
      ) : (
        <ol className="argus-log-list">
          {[...events].reverse().map((e, i) => (
            <li key={events.length - i} className="mono">{logLine(e)}</li>
          ))}
        </ol>
      )}
    </section>
  );
}
