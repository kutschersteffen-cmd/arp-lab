import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { ItemAssist } from "../../types";

/** Ask ARP on one open value's Detail page: the field's definition, the server's sentence with the decision it points to,
 *  a way to look at another passage or ask about the value, and a note that travels with the decision. */
export function ItemAskCard({ runId, itemKey, field, note, onNote, onOtherPassage, onAsk }: {
  runId: string;
  itemKey: string;
  /** The field's name, shown before its definition. */
  field: string;
  note: string;
  onNote: (text: string) => void;
  onOtherPassage: () => void;
  onAsk: () => void;
}) {
  const [card, setCard] = useState<ItemAssist | null>(null);
  useEffect(() => {
    let live = true;
    setCard(null);
    api.itemAssist(runId, itemKey).then((c) => live && setCard(c), () => live && setCard(null));
    return () => {
      live = false;
    };
  }, [runId, itemKey]);
  if (!card) return null;
  return (
    <section className="card argus-ask argus-item-ask" aria-label="Ask ARP">
      <h2 className="argus-ask-head">Ask ARP <span className="muted">suggests {card.suggestion}</span></h2>
      {card.definition && <p className="argus-item-definition"><span className="argus-kicker">FIELD DEFINITION · </span>{field} = {card.definition}</p>}
      <p>{card.message}</p>
      <div className="row-actions">
        <button type="button" className="secondary" onClick={onOtherPassage}>Use another passage</button>
        <button type="button" className="secondary" onClick={onAsk}>Ask about this value</button>
      </div>
      <input type="text" aria-label="Note for your decision" placeholder={'Note for your decision, e.g. "CCM only, adaptation not shown"'} value={note} onChange={(e) => onNote(e.target.value)} autoComplete="off" />
    </section>
  );
}
