import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { DeskScopeItem, OutputItem } from "../types";

/** `Pick a saved universe`: choosing one adds it to the scope as one chip, then the select shows its placeholder again.
 * Nothing shows when the saved universes cannot be listed. */
export function UniverseSelect({ scope, onChange }: { scope: DeskScopeItem[]; onChange: (scope: DeskScopeItem[]) => void }) {
  const [items, setItems] = useState<OutputItem[] | null>(null);

  useEffect(() => {
    api.listOutputs("universe").then((r) => setItems(r.outputs), () => setItems(null));
  }, []);

  if (!items) return null;
  return (
    <select className="desk-universe" aria-label="Pick a saved universe" value="" disabled={items.length === 0} onChange={(e) => {
      const o = items.find((x) => x.id === e.target.value);
      if (o && !scope.some((s) => s.kind === "universe" && s.ref === o.id)) onChange([...scope, { kind: "universe", ref: o.id, label: o.name }]);
    }}>
      <option value="">{items.length === 0 ? "No saved universe" : "+ Saved universe"}</option>
      {items.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
    </select>
  );
}
