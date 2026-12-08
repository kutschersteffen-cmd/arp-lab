import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { FlowAssist } from "../../types";

/** Ask ARP over the Results table: how many open values only need a yes (the server's own sentence), a button to
 *  show just those and one to ask about the results. Nothing shows while it loads, fails or has none. */
export function ReviewBar({ flowId, watch, onShow, onAsk }: {
  flowId: string;
  /** Read again when this changes (a decision was made). */
  watch: string;
  onShow: (keys: string[]) => void;
  onAsk: () => void;
}) {
  const [card, setCard] = useState<FlowAssist | null>(null);
  useEffect(() => {
    let live = true;
    api.flowAssist(flowId, 5).then((c) => live && setCard(c), () => live && setCard(null));
    return () => {
      live = false;
    };
  }, [flowId, watch]);
  if (!card || card.issues === 0) return null;
  return (
    <section className="card argus-ask argus-review-bar" aria-label="Ask ARP">
      <h2 className="argus-ask-head">Ask ARP</h2>
      <p>{card.message}</p>
      <div className="row-actions">
        <button type="button" className="secondary" onClick={() => onShow(card.quick_keys ?? [])}>Show the {card.issues}</button>
        <button type="button" className="secondary" onClick={onAsk}>Ask about these results</button>
      </div>
    </section>
  );
}
