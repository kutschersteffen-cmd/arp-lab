import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, type RefObject } from "react";

interface Props {
  value: number;
  min: number;
  max: number;
  label: string;
  /** One arrow press moves this far, Shift ten times as far. */
  step?: number;
  /** Dragging along a track: the track's element and the values at its left and right edge. */
  track?: RefObject<HTMLElement | null>;
  from?: number;
  to?: number;
  /** Dragging a number in place: this many pixels per unit. */
  pxPerUnit?: number;
  snap?: (v: number) => number;
  disabled?: boolean;
  /** Called once before the first change of a drag or key press, so the change can be undone as one step. */
  onBegin: () => void;
  onChange: (v: number) => void;
  className?: string;
  style?: CSSProperties;
  title?: string;
  children?: ReactNode;
}

/** A value that is dragged with the pointer or moved with the arrow keys: a weight divider, a threshold, a band boundary or a weight number. */
export function Slider(p: Props) {
  const drag = useRef<{ x: number; v: number; started: boolean } | null>(null);
  const clamp = (v: number) => Math.max(p.min, Math.min(p.max, v));

  const change = (v: number) => {
    const next = clamp(p.snap ? p.snap(v) : Math.round(v));
    if (next === p.value) return;
    if (!drag.current || !drag.current.started) {
      if (drag.current) drag.current.started = true;
      p.onBegin();
    }
    p.onChange(next);
  };

  const onKey = (e: KeyboardEvent) => {
    const dir = e.key === "ArrowRight" || e.key === "ArrowUp" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowDown" ? -1 : 0;
    if (!dir || p.disabled) return;
    e.preventDefault();
    change(p.value + dir * (p.step ?? 1) * (e.shiftKey ? 10 : 1));
  };

  const onDown = (e: PointerEvent<HTMLElement>) => {
    if (p.disabled || e.button > 0) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.focus();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, v: p.value, started: false };
  };

  const onMove = (e: PointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d) return;
    if (p.pxPerUnit) return change(d.v + Math.round((e.clientX - d.x) / p.pxPerUnit));
    const rect = p.track?.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    change((p.from ?? p.min) + frac * ((p.to ?? p.max) - (p.from ?? p.min)));
  };

  return (
    <span
      role="slider"
      tabIndex={p.disabled ? -1 : 0}
      aria-label={p.label}
      aria-valuenow={p.value}
      aria-valuemin={p.min}
      aria-valuemax={p.max}
      aria-disabled={p.disabled || undefined}
      title={p.title}
      className={p.className}
      style={p.style}
      onKeyDown={onKey}
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={() => (drag.current = null)}
      onPointerCancel={() => (drag.current = null)}
      onClick={(e) => e.stopPropagation()}
    >
      {p.children}
    </span>
  );
}
