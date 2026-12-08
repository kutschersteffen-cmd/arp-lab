import { createContext, useCallback, useContext, useMemo, useState, type DragEvent, type HTMLAttributes, type ReactNode } from "react";
import type { MetricAt, RatingField } from "../../lib/ratingBoard";

/** What is being dragged on the board. */
export type Payload =
  | { kind: "field"; field: RatingField }
  | { kind: "metric"; at: MetricAt }
  | { kind: "rulekind"; type: "cap" | "notch" }
  | { kind: "rule"; index: number };

interface Ctx { drag: Payload | null; start: (p: Payload) => void; end: () => void; edit: boolean }
const DragCtx = createContext<Ctx>({ drag: null, start: () => {}, end: () => {}, edit: false });
export const useBoard = () => useContext(DragCtx);

/** The drag in flight, and whether the board can be edited at all (a ratified version and a viewer cannot). */
export function BoardProvider({ edit, children }: { edit: boolean; children: ReactNode }) {
  const [drag, setDrag] = useState<Payload | null>(null);
  const start = useCallback((p: Payload) => setDrag(p), []);
  const end = useCallback(() => setDrag(null), []);
  const value = useMemo(() => ({ drag, start, end, edit }), [drag, start, end, edit]);
  return <DragCtx.Provider value={value}>{children}</DragCtx.Provider>;
}

type Div = Omit<HTMLAttributes<HTMLDivElement>, "onDrop" | "onDragStart" | "onDragEnd">;

/** Draggable with the pointer; the same thing has a keyboard path elsewhere (the Move to… menus). */
export function Draggable({ payload, label, ...rest }: Div & { payload: Payload; label: string }) {
  const { start, end, edit } = useBoard();
  const onDragStart = (e: DragEvent<HTMLDivElement>) => {
    if (e.dataTransfer) {
      e.dataTransfer.setData("text/plain", label);
      e.dataTransfer.effectAllowed = "move";
    }
    start(payload);
  };
  return <div {...rest} draggable={edit} onDragStart={onDragStart} onDragEnd={end} />;
}

/** Takes a drop of the kinds `accept` names; `data-over` is set while an acceptable drag is above it. */
export function DropZone({ accept, onDrop, ...rest }: Div & { accept: (p: Payload) => boolean; onDrop: (p: Payload) => void }) {
  const { drag, end } = useBoard();
  const [over, setOver] = useState(false);
  const ok = drag !== null && accept(drag);
  return (
    <div
      {...rest}
      data-over={over && ok ? "" : undefined}
      data-droppable={ok ? "" : undefined}
      onDragOver={(e) => { if (ok) { e.preventDefault(); setOver(true); } }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (drag && ok) onDrop(drag);
        end();
      }}
    />
  );
}
