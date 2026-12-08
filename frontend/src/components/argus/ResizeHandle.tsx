import { useRef, type KeyboardEvent, type PointerEvent } from "react";

/** A thin strip that moves a column edge: dragged with the pointer (`onDrag` gets the pixels moved since the last event and the strip itself)
 * or stepped with ArrowLeft / ArrowRight (`onStep` gets -1 or 1). */
export function ResizeHandle({ label, className, onDrag, onStep }: {
  label: string;
  className: string;
  onDrag: (dx: number, strip: HTMLElement) => void;
  onStep: (direction: -1 | 1) => void;
}) {
  const lastX = useRef(0);
  const down = (e: PointerEvent<HTMLButtonElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    lastX.current = e.clientX;
  };
  const move = (e: PointerEvent<HTMLButtonElement>) => {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
    onDrag(e.clientX - lastX.current, e.currentTarget);
    lastX.current = e.clientX;
  };
  const key = (e: KeyboardEvent) => {
    if (e.key === "ArrowLeft") onStep(-1);
    if (e.key === "ArrowRight") onStep(1);
  };
  return (
    <button type="button" className={`resize-handle ${className}`} aria-label={label} onPointerDown={down} onPointerMove={move} onKeyDown={key}>
      <span className="resize-grip" aria-hidden="true" />
    </button>
  );
}
