import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { api } from "../api/client";
import type { RunManifest, StewardshipFlow, StewardshipStage } from "../types";
import { REVIEWABLE_RUN_TYPES, decisionRunType, waitingCount } from "../lib/runs";
import { PROCESSES, stepHref, workspaceOfProcess, type Process, type Step } from "../lib/processes";
import { useToken } from "../lib/reviewer";
import { STATE_LABEL, flowTrack, openCount, processState, stepActivity, stepCount, stepRail, stepState, stepStatusLine, type Activity, type StepState } from "../lib/workspaceCard";
import { announce } from "../lib/announce";
import { previousMonth } from "../lib/holdings";
import { MAX_ZOOM, MIN_ZOOM, ZOOM_KEY, clampZoom, fitZoom, readStoredZoom, stepZoom, wheelZoom } from "../lib/flowZoom";

// The five workspace pages and the process bar. Workspaces and
// their processes live in lib/processes.ts; this file draws them and reads
// their live state from the runs list and the house stewardship flow.


/** StewardIQ pending outreach drafts shaped as the drafting stage so card/menu states settle cleanly. */
export function useHouseFlow(): { flow: StewardshipFlow | null; error: string | null } {
  const [flow, setFlow] = useState<StewardshipFlow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [token] = useToken(); // a new sign-in reloads the drafts
  useEffect(() => {
    setError(null);
    api.listDrafts().then(
      (r) => {
        const pending = r.drafts.filter((d) => d.status === "draft");
        setFlow({
          stream_id: "house",
          stream_name: "House programme",
          stages: [
            {
              id: "drafting",
              number: 1,
              title: "Drafting",
              layer: "house",
              summary: "",
              metrics: [],
              decisions: pending.map((d) => ({ kind: "outreach", draft_id: d.draft_id, decision: null })),
            },
          ],
        } as unknown as StewardshipFlow);
      },
      (err: Error) => setError(err.message),
    );
  }, [token]);
  return { flow, error };
}

/** Loads and the monthly run leave no run behind: their steps read the feed overview and the last monthly run.
 * Loaded once; null until both answer (or when one fails), which leaves those steps as they were: "No runs yet". */
export function useActivity(): Activity | null {
  const [activity, setActivity] = useState<Activity | null>(null);
  useEffect(() => {
    Promise.all([api.listFeeds(), api.lastMonthlyRun()]).then(
      ([f, lastRun]) => setActivity({ feeds: f.feeds, lastRun }),
      () => undefined,
    );
  }, []);
  return activity;
}

// The process a person is walking through, remembered for this browser tab
// only, so a step's screen can show where it sits and what comes next.
const WALK_KEY = "arp.processWalk";
type Walk = { id: string; step: number };

function readWalk(): Walk | null {
  try {
    return JSON.parse(sessionStorage.getItem(WALK_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function writeWalk(walk: Walk | null) {
  try {
    if (walk) sessionStorage.setItem(WALK_KEY, JSON.stringify(walk));
    else sessionStorage.removeItem(WALK_KEY);
  } catch {
    /* storage unavailable: the bar just won't show */
  }
}

function readZoom(): number {
  try {
    return readStoredZoom(localStorage.getItem(ZOOM_KEY));
  } catch {
    return 100;
  }
}

/** A flow's scroll window and its zoom (spec process-flow-viewer): buttons and keys keep the middle of the window
 * where it is, wheel and pinch the point under the pointer or between the fingers; the mouse drags the flow. */
function useFlowWindow() {
  const [ol, setOl] = useState<HTMLOListElement | null>(null);
  const olRef = useRef<HTMLOListElement | null>(null);
  const [zoom, setZoomState] = useState(readZoom);
  const zoomRef = useRef(zoom);
  const shownZoom = useRef(zoom); // the zoom the window is laid out at
  // The point to hold still across a zoom change: where it is in the window (px), and its share of the content measured
  // before the change. Shares, not the zoom ratio, because cards stretched to fill the window grow by less than it.
  const anchor = useRef<{ x: number; y: number; fx: number; fy: number } | null>(null);
  const bind = useCallback((el: HTMLOListElement | null) => {
    olRef.current = el;
    setOl(el);
  }, []);

  const setZoom = useCallback((next: number, x?: number, y?: number) => {
    const el = olRef.current;
    const z = clampZoom(next);
    if (z === zoomRef.current) return;
    if (z === shownZoom.current) anchor.current = null; // back to the laid-out zoom before a render: nothing to move
    else if (el) {
      const ax = x ?? el.clientWidth / 2;
      const ay = y ?? el.clientHeight / 2;
      const held = anchor.current; // several changes before one layout: its shares were measured on that layout
      anchor.current = { x: ax, y: ay, fx: held?.fx ?? (el.scrollLeft + ax) / el.scrollWidth, fy: held?.fy ?? (el.scrollTop + ay) / el.scrollHeight };
    }
    zoomRef.current = z;
    setZoomState(z);
    try {
      localStorage.setItem(ZOOM_KEY, String(Math.round(z)));
    } catch {
      /* storage unavailable: the zoom lasts for this visit */
    }
  }, []);

  useLayoutEffect(() => {
    const a = anchor.current;
    const el = olRef.current;
    anchor.current = null;
    shownZoom.current = zoom;
    if (!a || !el) return;
    el.scrollLeft = a.fx * el.scrollWidth - a.x;
    el.scrollTop = a.fy * el.scrollHeight - a.y;
  }, [zoom]);

  // Where the flow runs on past its window, an edge fades (data-more-start / data-more-end drive the CSS mask).
  useEffect(() => {
    if (!ol) return;
    const sync = () => {
      const more = ol.scrollWidth - ol.clientWidth > 1;
      ol.toggleAttribute("data-more-start", more && ol.scrollLeft > 1);
      ol.toggleAttribute("data-more-end", more && ol.scrollLeft < ol.scrollWidth - ol.clientWidth - 1);
    };
    sync();
    ol.addEventListener("scroll", sync, { passive: true });
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    watch?.observe(ol);
    return () => {
      ol.removeEventListener("scroll", sync);
      watch?.disconnect();
    };
  }, [ol, zoom]);

  // Ctrl or cmd + wheel and a two-finger pinch zoom the flow, never the page; both need a listener that may cancel.
  useEffect(() => {
    if (!ol) return;
    const local = (cx: number, cy: number) => {
      const r = ol.getBoundingClientRect();
      return [cx - r.left - ol.clientLeft, cy - r.top - ol.clientTop] as const;
    };
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setZoom(wheelZoom(zoomRef.current, e.deltaY), ...local(e.clientX, e.clientY));
    };
    // A pinch counts only fingers on the flow (a thumb resting elsewhere on the screen is not one of them).
    let pinch: { d: number; z: number } | null = null;
    const onFlow = (e: TouchEvent) => [...e.touches].filter((t) => ol.contains(t.target as Node));
    const span = (t: Touch[]) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    const onTouchStart = (e: TouchEvent) => {
      const t = onFlow(e);
      pinch = t.length === 2 ? { d: span(t), z: zoomRef.current } : null;
    };
    const onTouchMove = (e: TouchEvent) => {
      const t = onFlow(e);
      if (!pinch || t.length !== 2 || pinch.d === 0) return;
      e.preventDefault();
      setZoom(pinch.z * (span(t) / pinch.d), ...local((t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2));
    };
    const onTouchEnd = (e: TouchEvent) => {
      if (onFlow(e).length < 2) pinch = null;
    };
    ol.addEventListener("wheel", onWheel, { passive: false });
    ol.addEventListener("touchstart", onTouchStart, { passive: true });
    ol.addEventListener("touchmove", onTouchMove, { passive: false });
    ol.addEventListener("touchend", onTouchEnd);
    ol.addEventListener("touchcancel", onTouchEnd);
    return () => {
      ol.removeEventListener("wheel", onWheel);
      ol.removeEventListener("touchstart", onTouchStart);
      ol.removeEventListener("touchmove", onTouchMove);
      ol.removeEventListener("touchend", onTouchEnd);
      ol.removeEventListener("touchcancel", onTouchEnd);
    };
  }, [ol, setZoom]);

  // A mouse press that moves more than 5 px drags the flow, counted from the press; its release opens no step.
  const drag = useRef<{ id: number; x: number; y: number; left: number; top: number; on: boolean } | null>(null);
  const swallowClick = useRef(false);
  const onPointerDown = (e: React.PointerEvent<HTMLOListElement>) => {
    swallowClick.current = false;
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    const el = e.currentTarget;
    drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop, on: false };
  };
  const onPointerMove = (e: React.PointerEvent<HTMLOListElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const el = e.currentTarget;
    if ((e.buttons & 1) === 0) {
      // released where the window did not see it (outside it, or on its scrollbar): the drag is over
      drag.current = null;
      delete el.dataset.dragging;
      return;
    }
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.on) {
      if (Math.hypot(dx, dy) <= 5) return;
      d.on = true;
      el.setPointerCapture(e.pointerId);
      el.dataset.dragging = "";
      window.getSelection()?.removeAllRanges();
    }
    el.scrollLeft = d.left - dx;
    el.scrollTop = d.top - dy;
  };
  const onPointerEnd = (e: React.PointerEvent<HTMLOListElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    if (!d.on) return;
    delete e.currentTarget.dataset.dragging;
    swallowClick.current = true; // the click this release fires, if any, comes before this timer
    window.setTimeout(() => (swallowClick.current = false), 0);
  };
  const onClickCapture = (e: React.MouseEvent) => {
    if (!swallowClick.current) return;
    swallowClick.current = false;
    e.preventDefault();
    e.stopPropagation();
  };

  // +, = and - step the zoom, 0 resets it, while the focus is on the window or a step in it; with ctrl, cmd or alt
  // the key is the browser's. Left and right arrows scroll the focused window.
  const onKeyDown = (e: React.KeyboardEvent<HTMLOListElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const el = e.currentTarget;
    if (e.key === "+" || e.key === "=") setZoom(stepZoom(zoomRef.current, 1));
    else if (e.key === "-") setZoom(stepZoom(zoomRef.current, -1));
    else if (e.key === "0") setZoom(100);
    else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && e.target === el) el.scrollLeft += e.key === "ArrowRight" ? 40 : -40;
    else return;
    e.preventDefault();
  };

  // A step reached by keyboard is brought fully into the window (the browser's own focus scroll leaves a step that is
  // already partly in view where it is). Only the window scrolls, never the page.
  const onFocus = (e: React.FocusEvent<HTMLOListElement>) => {
    const el = e.currentTarget;
    const t = e.target as HTMLElement;
    if (t === el || !t.matches(":focus-visible")) return;
    const r = t.getBoundingClientRect();
    const o = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const left = o.left + el.clientLeft + parseFloat(cs.paddingLeft);
    const right = o.left + el.clientLeft + el.clientWidth - parseFloat(cs.paddingRight);
    if (r.left < left || r.width > right - left) el.scrollLeft -= left - r.left;
    else if (r.right > right) el.scrollLeft += r.right - right;
  };

  const fit = () => {
    const el = olRef.current;
    if (!el) return;
    const cs = getComputedStyle(el);
    const inner = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    setZoom(fitZoom(inner, el.children.length));
  };

  return {
    ol,
    zoom,
    setZoom,
    fit,
    windowProps: { ref: bind, tabIndex: 0, style: { "--fz": zoom / 100 } as React.CSSProperties, onKeyDown, onFocus, onPointerDown, onPointerMove, onPointerUp: onPointerEnd, onPointerCancel: onPointerEnd, onClickCapture },
  };
}

/** Scrolls the window sideways so step `i` sits in its middle, as far as the scroll range allows; never the page.
 * A card the middle leaves cut at the left edge is then moved out of view, or whole into view when step `i` has no
 * room to give, so the flow never opens on half a card and stays scrolled to the step. */
export function centreStep(ol: HTMLOListElement, i: number) {
  const li = ol.children[i];
  if (!li) return;
  const r = li.getBoundingClientRect();
  const o = ol.getBoundingClientRect();
  ol.scrollLeft += r.left + r.width / 2 - (o.left + ol.clientLeft + ol.clientWidth / 2);
  const cs = getComputedStyle(ol);
  const left = o.left + ol.clientLeft + parseFloat(cs.paddingLeft);
  const right = o.left + ol.clientLeft + ol.clientWidth - parseFloat(cs.paddingRight);
  const cut = [...ol.children].find((c) => {
    const b = c.getBoundingClientRect();
    return b.left < left - 1 && b.right > left + 1;
  });
  if (!cut) return;
  const b = cut.getBoundingClientRect();
  const target = li.getBoundingClientRect();
  const reveal = left - b.left; // scrolling left by this puts the cut card flush with the window's start
  const hide = b.right - left; // scrolling right by this puts the card after it there
  const gap = parseFloat(cs.columnGap) || 0;
  const roomRight = right - target.right;
  const roomLeft = target.left - left;
  if (roomLeft >= hide + gap) ol.scrollLeft += hide + gap;
  else if (roomRight >= reveal) ol.scrollLeft -= reveal;
}

/** The step a flow opens on: the first waiting on a person, else the first running, else the first failed; -1 if none. */
function attentionStep(states: StepState[]): number {
  for (const s of ["wait", "now", "failed"] as const) {
    const i = states.indexOf(s);
    if (i >= 0) return i;
  }
  return -1;
}

/** One process drawn as its steps in order: each card carries the step's live
 * state and what it hands on; a click opens its details panel under the flow. */
export function ProcessFlow({ p, runs, flow, activity, foldable = true, flowSettled = flow !== null, runsSettled = runs !== null }: { p: Process; runs: RunManifest[] | null; flow: StewardshipFlow | null; activity: Activity | null; foldable?: boolean; flowSettled?: boolean; runsSettled?: boolean }) {
  const state = runs ? processState(p, runs, flow, activity) : null;
  const [open, setOpen] = useState<number | null>(null);
  // While a panel is open the flow keeps the fold it had when the panel opened, so a poll never folds it away under the reader.
  const [openFolded, setOpenFolded] = useState(false);
  const folded = foldable && (open !== null ? openFolded : state === "idle");
  const toggle = (i: number) => {
    setOpenFolded(folded);
    setOpen(open === i ? null : i);
  };
  const views = p.steps.map((s) => stepView(s, runs, flow, activity));
  const { reached, runInto } = flowTrack(views.map((v) => v.state));
  const rail = stepRail(p, runs, flow, activity);
  const win = useFlowWindow();
  const shown = Math.round(win.zoom);
  // Once per mount, when the states are known: open on the step that needs attention. A folded flow waits for its
  // first unfold (until then it has no width); later polls never scroll it again.
  const [unfolds, setUnfolds] = useState(0);
  // The zoom bar only exists while the steps show: not inside a closed fold, and not while a foldable flow does not
  // know yet whether it folds (its runs have not answered or failed), so a hidden flow never shows a bar.
  const [foldOpen, setFoldOpen] = useState(false);
  useEffect(() => {
    if (!folded) setFoldOpen(false); // a fold that comes back starts closed
  }, [folded]);
  const barShown = folded ? foldOpen : !foldable || runsSettled; // runs that failed to load count as answered
  const attended = useRef(false);
  const statesKnown = runs !== null && (flowSettled || !p.steps.some((s) => s.stage));
  const attention = attentionStep(views.map((v) => v.state));
  useLayoutEffect(() => {
    if (attended.current || !statesKnown || !win.ol || win.ol.clientWidth === 0) return;
    attended.current = true;
    if (attention >= 0) centreStep(win.ol, attention);
  }, [statesKnown, attention, win.ol, unfolds]);
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Escape" || open === null) return;
    e.stopPropagation(); // Esc closes this panel only, not the Ask ARP panel listening on window
    setOpen(null);
    document.getElementById(`step-${p.id}-${open}`)?.focus();
  };
  const steps = (
    <div onKeyDown={onKeyDown}>
      {barShown && (
        <div className="hub-flow-zoom" data-flow-zoom-bar role="group" aria-label={`Zoom, ${p.title}`}>
          <button type="button" aria-label="Zoom out" disabled={shown <= MIN_ZOOM} onClick={() => win.setZoom(stepZoom(win.zoom, -1))}>
            −
          </button>
          <output data-flow-zoom aria-live="polite">{shown}%</output>
          <button type="button" aria-label="Zoom in" disabled={shown >= MAX_ZOOM} onClick={() => win.setZoom(stepZoom(win.zoom, 1))}>
            +
          </button>
          <button type="button" aria-label="Reset zoom" disabled={shown === 100} onClick={() => win.setZoom(100)}>
            Reset
          </button>
          <button type="button" aria-label="Fit to width" onClick={win.fit}>
            Fit
          </button>
        </div>
      )}
      {/* One segment per step (DESIGN.md, Status Rail); inside the fold, so a folded process shows none. */}
      <span className="hub-rail hub-step-rail" data-rail aria-hidden="true">
        {rail.map((seg, i) => (
          <span key={i} data-seg={seg} />
        ))}
      </span>
      <ol className="hub-flow" aria-label={`${p.title} steps`} {...win.windowProps}>
        {p.steps.map((s, i) => (
          <li key={`${s.tab}-${s.sub ?? ""}-${i}`} className={`hub-flow-item${i <= reached ? " reached" : ""}${runInto[i] ? " run-into" : ""}`}>
            <StepCard s={s} i={i} p={p} view={views[i]} count={views[i].state === "now" ? stepCount(s, runs) : null} open={open === i} onToggle={() => toggle(i)} />
          </li>
        ))}
      </ol>
      {open !== null && <StepPanel s={p.steps[open]} i={open} p={p} view={views[open]} />}
    </div>
  );
  return (
    <section className="hub-process" data-state={state ?? "unknown"} aria-labelledby={`process-${p.id}`}>
      <div className="section-heading">
        <h2 id={`process-${p.id}`}>{p.title}</h2>
        <span className="hub-process-meta">
          {state && (
            <span className="hub-process-state">
              <span className={`hub-mark hub-mark-${state}`} aria-hidden />
              <span className={`hub-status-${state}`}>{STATE_LABEL[state]}</span>
            </span>
          )}
          <span className="chip">{p.cadence}</span>
        </span>
      </div>
      <p className="help-text">
        <strong>Done when:</strong> {p.outcome}
      </p>
      {p.run && <RunProcess p={p} />}
      {/* A process nobody has run is folded away so the ones with activity stand out; one click opens it. */}
      {folded ? (
        <details
          className="hub-process-fold"
          onToggle={(e) => {
            const isOpen = e.currentTarget.open;
            setFoldOpen(isOpen);
            if (isOpen) setUnfolds((n) => n + 1);
          }}
        >
          {/* The click already renders the bar; the toggle event that confirms it comes a task later. */}
          <summary onClick={(e) => setFoldOpen(!(e.currentTarget.parentElement as HTMLDetailsElement).open)}>Show {p.steps.length} steps</summary>
          {steps}
        </details>
      ) : (
        steps
      )}
    </section>
  );
}

const EXTRACTION_HINT = "Pick the companies; Identify, Documents and Extract then follow on their own and stop wherever something is flagged.";
const MONTH_HINT = "Runs last month: alerts from the loaded holdings, ESG data and news, then stewardship triggers.";

type MonthResult = Awaited<ReturnType<typeof api.runMonth>>;

/** End to end where an engine exists. It never skips a person: Extraction stops wherever something is flagged, and a
 * blocked month says what it is missing. */
export function RunProcess({ p, compact = false }: { p: Process; compact?: boolean }) {
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<(MonthResult & { month: string }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (p.run === "extraction") {
    return (
      <p className="hub-run">
        <a className="button-link" href="#/argus/new" title={EXTRACTION_HINT} onClick={() => writeWalk({ id: p.id, step: 1 })}>
          {compact ? "Run" : "Run process"}
        </a>{" "}
        {!compact && <span className="muted">{EXTRACTION_HINT}</span>}
      </p>
    );
  }

  async function runMonth() {
    const month = previousMonth(new Date());
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      const r = await api.runMonth(month);
      setResult({ ...r, month });
      announce(r.status === "ran" ? `Month ${month} ran` : `Month ${month} is blocked`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="hub-run">
      <button title={MONTH_HINT} onClick={() => void runMonth()} disabled={running}>{running ? "Running…" : compact ? "Run" : "Run process"}</button>{" "}
      {!compact && <span className="muted">{MONTH_HINT}</span>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {result?.status === "ran" && (
        <p role="status">
          {result.month} ran: {result.alerts} new alerts, {result.triggers} triggers. <a href="#/portfolio-monitoring/monitoring">Open alerts →</a>
        </p>
      )}
      {result?.status === "blocked" && (
        <div role="status">
          <p>{result.month} is blocked:</p>
          <ul>{result.blocked_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          <a href="#/portfolio-monitoring/holdings">Load what is missing in Holdings Intake →</a>
        </div>
      )}
    </div>
  );
}

type StepView = { state: StepState; line: ReturnType<typeof stepStatusLine>; last: RunManifest | undefined; stage: StewardshipStage | undefined; fromRuns: boolean };

/** What a step shows, worked out once for its card and its details panel. */
export function stepView(s: Step, runs: RunManifest[] | null, flow: StewardshipFlow | null, activity: Activity | null): StepView {
  const state = stepState(s, runs, flow, activity);
  const mine = s.runTypes && runs ? runs.filter((r) => s.runTypes!.includes(decisionRunType(r))).sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)) : null;
  const last = mine?.[0];
  const waiting = mine && !s.reviewedElsewhere ? mine.reduce((n, r) => n + waitingCount(r), 0) : 0;
  const stage = s.stage ? flow?.stages.find((x) => x.id === s.stage) : undefined;
  const line = stepStatusLine(state, waiting, openCount(stage), last?.updated_at ?? stepActivity(s, activity)?.at ?? null);
  return { state, line, last, stage, fromRuns: waiting > 0 };
}

function StepCard({ s, i, p, view, count, open, onToggle }: { s: Step; i: number; p: Process; view: StepView; count: string | null; open: boolean; onToggle: () => void }) {
  const { state, line, last, stage } = view;
  if (s.planned) {
    return (
      <div className="hub-step hub-step-planned">
        <span className="hub-step-head">
          <span className="hub-step-num">{i + 1}</span>
          <span className="hub-step-title">{s.label}</span>
          <span className="chip">Planned</span>
        </span>
        <span className="hub-step-about">{s.does}</span>
      </div>
    );
  }
  return (
    <button type="button" id={`step-${p.id}-${i}`} className={`hub-step hub-step-${state}`} aria-expanded={open} aria-controls={`step-panel-${p.id}`} onClick={onToggle}>
      <span className="hub-step-head">
        <span className="hub-step-num">{i + 1}</span>
        <span className="hub-step-title">
          {s.label}
          {s.optional && <span className="muted"> (optional)</span>}
        </span>
      </span>
      {count && <span className="hub-step-count">{count}</span>}
      <span className={`hub-step-status hub-step-status-${line.tone}${line.tone === "wait" ? " hub-step-banner" : ""}`}>{line.text}</span>
      <span className="hub-step-about">{s.does}</span>
      {last && (
        <span className="hub-step-rows">
          <span>
            Last run<b>{last.status.replace(/_/g, " ")}</b>
          </span>
          <span>
            Updated<b>{new Date(last.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</b>
          </span>
        </span>
      )}
      {stage && stage.metrics.length > 0 && (
        <span className="hub-step-rows">
          {/* The same three the Steward Workflow stage card shows, so the
              number behind the "decisions open" banner is on screen. */}
          {stage.metrics.slice(0, 3).map((m) => (
            <span key={m.label}>
              {m.label}
              <b>{m.value}</b>
            </span>
          ))}
        </span>
      )}
      {s.handsOn && i < p.steps.length - 1 && (
        <span className={s.carried ? "hub-step-handoff" : "hub-step-handoff manual"} title={s.carried ? undefined : "Not passed on automatically: type it into the next step."}>
          Passes on: {s.handsOn}
          {!s.carried && " · re-entered by hand"}
        </span>
      )}
    </button>
  );
}

/** The open step's details, under its process's flow. Only its "Open" link leaves the page. */
function StepPanel({ s, i, p, view }: { s: Step; i: number; p: Process; view: StepView }) {
  const { state, line, last, fromRuns } = view;
  // Run counts the Review Queue holds go there; decisions and other runs are worked in the step's own screen.
  const nowHref = fromRuns && s.runTypes!.every((t) => REVIEWABLE_RUN_TYPES.has(t)) ? "#/review" : stepHref(s);
  return (
    <div className="hub-step-panel" role="region" id={`step-panel-${p.id}`} aria-label={`${s.label} details`}>
      <p className="meta">
        Step {i + 1} of {p.steps.length}
      </p>
      <h3>{s.label}</h3>
      <p>{s.does}</p>
      <dl>
        <dt>Status</dt>
        <dd>
          <span className={`hub-mark hub-mark-${state}`} aria-hidden />
          {STATE_LABEL[state]}
        </dd>
        <dt>Now</dt>
        <dd>{line.tone === "wait" ? <a href={nowHref}>{line.text}</a> : line.text}</dd>
        {last && (
          <>
            <dt>Latest run</dt>
            <dd>
              <code>{last.run_id}</code> · {last.status.replace(/_/g, " ")}
            </dd>
          </>
        )}
      </dl>
      <a className="button-link" href={stepHref(s)} onClick={() => writeWalk({ id: p.id, step: i })}>
        Open {s.label} →
      </a>
    </div>
  );
}

/** "Step 2 of 5" above a screen reached from a process, with the next step
 * one click away. Shows only while the current screen is a step of that
 * process, so wandering off hides it and coming back restores it. */
export function ProcessBar({ tab, sub }: { tab: string; sub?: string }) {
  const [, rerender] = useReducer((n: number) => n + 1, 0);
  const walk = readWalk();
  const process = PROCESSES.find((p) => p.id === walk?.id);
  if (!walk || !process) return null;
  const matches = (s: Step) => s.tab === tab && (!s.sub || !sub || s.sub === sub);
  const i = process.steps[walk.step] && matches(process.steps[walk.step]) ? walk.step : process.steps.findIndex(matches);
  if (i < 0) return null;
  const next = process.steps[i + 1];
  const w = workspaceOfProcess(process.id)!;
  return (
    <nav className="process-bar" aria-label="Process progress">
      <a href={`#/${w.id}`} className="process-bar-title">
        {w.name} · {process.title}
      </a>
      <span>
        Step {i + 1} of {process.steps.length}: <strong>{process.steps[i].label}</strong>
      </span>
      {next ? (
        <a href={stepHref(next)} className="process-bar-next" onClick={() => writeWalk({ id: process.id, step: i + 1 })}>
          Next: {next.label} →
        </a>
      ) : (
        <span className="muted">Last step</span>
      )}
      <button
        className="link-button"
        aria-label="Stop following this process"
        onClick={() => {
          writeWalk(null);
          rerender();
        }}
      >
        ✕
      </button>
    </nav>
  );
}
