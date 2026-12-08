import type { ReactNode } from "react";
import { letterFill, type Draft, type Scale } from "../../lib/ratingBoard";

/** How the board changes the draft: `set` is one undo step, `begin` + `tweak` a drag that undoes as one. */
export interface Edit {
  draft: Draft;
  set: (fn: (d: Draft) => void) => void;
  /** Same, for a change that makes a new draft instead of editing a copy. */
  replace: (fn: (d: Draft) => Draft) => void;
  begin: () => void;
  tweak: (fn: (d: Draft) => void) => void;
}

export function Letter({ scale, letter }: { scale: Scale; letter: string | null | undefined }) {
  return <span className="rb-letter" style={{ background: letterFill(scale, letter) }}>{letter ?? "–"}</span>;
}

export function Panel({ title, hint, children, className }: { title: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`rb-panel ${className ?? ""}`}>
      <h2 className="rb-h2"><span>{title}</span>{hint && <span className="rb-dim">{hint}</span>}</h2>
      {children}
    </section>
  );
}

/** A small either-or control: one pressed button per option. */
export function Segs<T extends string>({ value, options, onPick, label, disabled }: { value: T; options: [T, string][]; onPick: (v: T) => void; label: string; disabled?: boolean }) {
  return (
    <span className="rb-segs" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={v === value} disabled={disabled} onClick={() => onPick(v)}>{text}</button>
      ))}
    </span>
  );
}

/** A text box that changes the draft when you leave it, so typing a name is one undo step. */
export function NameInput({ value, onCommit, label, disabled, className }: { value: string; onCommit: (v: string) => void; label: string; disabled?: boolean; className?: string }) {
  return (
    <input
      key={value}
      type="text"
      className={className}
      aria-label={label}
      defaultValue={value}
      disabled={disabled}
      onBlur={(e) => { if (e.target.value !== value) onCommit(e.target.value); }}
      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
    />
  );
}
