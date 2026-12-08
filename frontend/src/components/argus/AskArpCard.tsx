import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { FlowAssist } from "../../types";

/** Ask ARP on Argus steps 1 and 2: how many things need a look, one line about them and a button for each fix the
 *  server can do. Read again when `watch` changes; nothing shows while it loads, fails or has no issue. */
export function AskArpCard({ flowId, step, watch, disabled, onAction }: {
  flowId: string;
  step: 1 | 2;
  watch: string;
  disabled: boolean;
  onAction: (action: FlowAssist["actions"][number]) => void;
}) {
  const [card, setCard] = useState<FlowAssist | null>(null);
  useEffect(() => {
    let live = true;
    api.flowAssist(flowId, step).then((c) => live && setCard(c), () => live && setCard(null));
    return () => {
      live = false;
    };
  }, [flowId, step, watch]);
  if (!card || card.issues === 0) return null;
  return (
    <section className="card argus-ask" aria-label="Ask ARP">
      <h2 className="argus-ask-head">
        Ask ARP <span className="muted">{card.issues} {card.issues === 1 ? "issue" : "issues"}</span>
      </h2>
      <p>{card.message}</p>
      <div className="row-actions">
        {card.actions.map((a) => (
          <button key={`${a.kind}:${a.company_id}`} type="button" className="secondary" disabled={disabled} onClick={() => onAction(a)}>
            {a.label}
          </button>
        ))}
      </div>
    </section>
  );
}
