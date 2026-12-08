import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { useRuns } from "../lib/hubData";
import { ARGUS_RUN_TYPES, label as runLabel } from "../lib/argusStart";
import { WORKSPACES } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { useMe, useReviewer } from "../lib/reviewer";
import { ACTIVE_STATUSES } from "../lib/runs";
import { SIDEBAR_ORDER, currentHref, sidebarGroupsFor, sidebarWorkspace, type SidebarLink } from "../lib/sidebar";
import { useTheme } from "../lib/theme";
import { ReviewerField } from "./ReviewerField";
import { SignedInAs } from "./SignedInAs";
import { WorkspaceIcon } from "./WorkspaceIcon";

const mac = /Mac|iPhone|iPad/.test(navigator.userAgent);

// The pixel "ARP" lockup, as the landing page draws it.
const LOCKUP =
  "M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z";

// 16 px line icons by href; every other screen gets the list icon.
const ICONS: Record<string, string> = {
  "#/home": "M2 7.5 8 2.5l6 5M3.5 6.5v7h9v-7",
  "#/review": "M2 9h3.5l1 1.5h3L11 9h3M2 9l1.5-5.5h9L14 9v4.5H2z",
  "#/argus": "M2.5 2.5h4v4h-4zM9.5 2.5h4v4h-4zM2.5 9.5h4v4h-4zM9.5 9.5h4v4h-4z",
  "#/argus/new": "M8 3v10M3 8h10",
  "#/argus/monitor": "M1.5 8h3l2-4.5 3 9 2-4.5h3",
  "#/argus/review": "M3 8.5l3.2 3L13 4.5",
  "#/argus/inspector": "M2.5 2.5v11h11M5 10l2.5-3 2 2L13 5",
  "#/argus/desk": "M2.5 3h11v7.5H8l-3 2.5v-2.5H2.5z",
  "#/argus/ledger": "M3.5 2h9v12h-9zM6 5.5h4M6 8h4M6 10.5h2.5",
  "#/argus/ratings": "M8 2.2l1.8 3.7 4 .6-2.9 2.8.7 4L8 11.4l-3.6 1.9.7-4-2.9-2.8 4-.6z",
  // StewardIQ
  "#/portfolioMonitor": "M2.5 5.5h11v8h-11zM6 5.5v-2h4v2M2.5 9h11",
  "#/triage": "M2.5 3h11l-4.2 5v4.5l-2.6 1V8z",
  "#/selection": "M2.5 4.5l1.2 1.2 2-2.2M2.5 10.5l1.2 1.2 2-2.2M8 5h5.5M8 11h5.5",
  "#/issuerWarRoom": "M8 2 3 4v3.8c0 3 2 5 5 6.2 3-1.2 5-3.2 5-6.2V4z",
  "#/stewardship/mandates": "M8 2.5 2.5 5.5 8 8.5l5.5-3zM2.5 8.5 8 11.5l5.5-3",
  "#/stewardship/reporting": "M2.5 3h11v8h-11zM8 11v2.5M5.5 13.5h5M5 8.5 7 6.5l1.5 1.5L11 5.5",
  "#/stewardship/workbench": "M2.5 4h7M2.5 8h5M2.5 12h3M12 3.5v9M10 10.5l2 2 2-2",
  "#/stewardship/drafting": "M2.5 13.5l.7-3L10.5 3.2a1.4 1.4 0 0 1 2 0l.3.3a1.4 1.4 0 0 1 0 2L5.5 12.8zM9.3 4.5l2.2 2.2",
  "#/engagement": "M2.5 4h11v8h-11zM2.5 4.5 8 9l5.5-4.5",
  "#/rfp": "M4 2h5.5L12.5 5v9H4zM9.5 2v3h3M6 8h4M6 10.5h4",
  // Transition Intel
  "#/transition/plans": "M4 14V2.5M4 3h8l-1.8 2.7L12 8.4H4",
  "#/transition/pathways": "M8 14V8.5M8 8.5 3.5 4M8 8.5 12.5 4M3.5 7.5V4H7M9 4h3.5v3.5",
  "#/transition/indicators": "M2.5 13.5h11M4.5 13.5V8.5M8 13.5V3.5M11.5 13.5V6.5",
  "#/transition/evidence": "M2.5 3h7M2.5 6.5h4M2.5 10h3M10 7.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12.2 12l2 2",
  "#/transition/scorecard": "M2.5 11.5a5.5 5.5 0 0 1 11 0M8 11.5 10.5 7M2.5 11.5h1.5M12 11.5h1.5",
  "#/transition/assessments": "M2 13.5h12M2.5 13.5V9h3.5v4.5M6 13.5V4h4v9.5M10 13.5V7.5h3.5v6",
  "#/transition/schemas": "M6 2.5c-1.5 0-2 .7-2 2V6c0 1-.6 2-1.5 2 .9 0 1.5 1 1.5 2v1.5c0 1.3.5 2 2 2M10 2.5c1.5 0 2 .7 2 2V6c0 1 .6 2 1.5 2-.9 0-1.5 1-1.5 2v1.5c0 1.3-.5 2-2 2",
  "#/portfolio-monitoring": "M4 11V7a4 4 0 0 1 8 0v4l1 1.5H3zM6.5 14h3",
  "#/transitionBarrier": "M2.5 3.5h11v9h-11zM2.5 6.5h11M2.5 9.5h11M8 3.5v3M5.5 6.5v3M10.5 6.5v3M8 9.5v3",
  "#/argus/new/transition_plan": "M3 12.5 7 8.5l2.5 2.5 4-5M10 6h3.5v3.5",
  // R&D Lab
  "#/designStrategy": "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM2.5 8h11M8 2.5c-2 1.8-2 9.2 0 11M8 2.5c2 1.8 2 9.2 0 11",
  "#/themes": "M6 2.5 5 13.5M11 2.5l-1 11M2.5 6h11M2 10h11",
  "#/emergingThemes": "M8 2.5a5.5 5.5 0 1 0 5.5 5.5M8 5.5a2.5 2.5 0 1 0 2.5 2.5M8 8l4-4",
  "#/theme": "M2.5 4h4M9 2.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM10.5 4h3M2.5 8h1M5 6.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM6.5 8h7M2.5 12h6.5M10.5 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM12 12h1.5",
  "#/taxonomy": "M6 2.5h4v3H6zM1.5 10.5h4v3h-4zM10.5 10.5h4v3h-4zM8 5.5v2.5M3.5 10.5V8h9v2.5",
  "#/valueChain": "M1.5 4.5h4v7h-4zM10.5 4.5h4v7h-4zM5.5 8h5M9 6.5 10.5 8 9 9.5",
  // Data Hub
  "#/feeds": "M3 3.5a9.5 9.5 0 0 1 9.5 9.5M3 7.5a5.5 5.5 0 0 1 5.5 5.5M3.5 12.5h.01",
  "#/issues": "M8 2.5 14 13H2zM8 6.5v3M8 11.2v.01",
  "#/smartSearch": "M8 2.5 9.3 6.7 13.5 8 9.3 9.3 8 13.5 6.7 9.3 2.5 8 6.7 6.7z",
  "#/outputs": "M8 10V2.5M5 5.5l3-3 3 3M3 10v3.5h10V10",
  "#/securityMaster": "M3 4.5c0-1 2.2-2 5-2s5 1 5 2-2.2 2-5 2-5-1-5-2zM3 4.5v7c0 1 2.2 2 5 2s5-1 5-2v-7M3 8c0 1 2.2 2 5 2s5-1 5-2",
  "#/library": "M2.5 2.5h3v11h-3zM6.5 2.5h3v11h-3zM10.2 3.6l2.8-.8 1.7 10.1-2.8.8z",
  "#/search": "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM10.5 10.5 14 14",
};
const OVERVIEW = ICONS["#/argus"];
const LIST = "M3 4h10M3 8h10M3 12h6";

function LineIcon({ d }: { d: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

/** One sidebar link. Its name shows as a tooltip when the sidebar is compact; a count sits at the right (a dot when compact). */
function Row({ href, label, icon, count, tone = "ink", current }: { href: string; label: string; icon: ReactNode; count?: number | null; tone?: "ink" | "amber"; current: boolean }) {
  return (
    <div className="app-row">
      <a href={href} aria-current={current ? "page" : undefined}>
        {icon}
        <span className="app-row-label">{label}</span>
        {count ? <span className={`app-count app-count-${tone}`}>{count}</span> : null}
      </a>
      <span role="tooltip" className="app-tip">{label}</span>
    </div>
  );
}

/** The sun (shown in dark, offers light) or the moon (shown in light, offers dark). */
export function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const toLight = theme === "dark";
  return (
    <button type="button" className="app-theme" aria-label={toLight ? "Switch to light theme" : "Switch to dark theme"} onClick={toggle}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" aria-hidden="true">
        {toLight ? (
          <>
            <circle cx="8" cy="8" r="3" />
            <path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1" />
          </>
        ) : (
          <path d="M13.5 9.6A5.7 5.7 0 0 1 6.4 2.5a5.7 5.7 0 1 0 7.1 7.1Z" />
        )}
      </svg>
    </button>
  );
}

/** The app's navigation: one sidebar (240 px; icons only from 1279 px down; a drawer behind a phone bar at 640 px and less).
 * `hash` is the current address (`#/...`), `needsYou` the total of `GET /api/waiting` (null when unknown). */
export function AppSidebar({ hash, needsYou, onSearch }: { hash: string; needsYou: number | null; onSearch: () => void }) {
  const me = useMe();
  const [reviewer, setReviewer] = useReviewer();
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);

  const { runs } = useRuns();
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) }).data ?? [];
  const openIn = (runTypes: readonly string[]) => items.filter((i) => runTypes.includes(i.run_type)).length;

  const current = sidebarWorkspace(hash);
  const groups = sidebarGroupsFor(current);
  const others = SIDEBAR_ORDER.filter((id) => id !== current.id).map((id) => WORKSPACES.find((w) => w.id === id)!);
  const start: SidebarLink[] = [["#/home", "Home"], ["#/review", "Needs you"]];
  const all: SidebarLink[] = [...start, ...groups.flatMap((g) => g.links), ...others.map((w): SidebarLink => [`#/${w.id}`, w.short ?? w.name])];
  const here = currentHref(hash, all.map(([href]) => href));
  const hereLabel = all.find(([href]) => href === here)?.[1];

  const argusRunning = (runs ?? []).filter((r) => r.run_type === "extraction" && ACTIVE_STATUSES.has(r.status)).length;
  const running = (runs ?? []).filter((r) => r.status === "running").sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  const newest = running[0];
  const done = newest && newest.company_count > 0 ? Math.floor((100 * (newest.completed_count + newest.failed_count)) / newest.company_count) : null;
  const linkCount = (href: string) => (href === "#/argus/monitor" ? argusRunning : href === "#/argus/review" ? openIn(ARGUS_RUN_TYPES) : null);

  // The phone's drawer. Closing it, however it closes, puts focus back on its button.
  const [open, setOpen] = useState(false);
  const navRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    menuRef.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    navRef.current?.querySelector<HTMLElement>("a")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  useEffect(() => {
    const off = () => setOpen(false);
    window.addEventListener("hashchange", off);
    return () => window.removeEventListener("hashchange", off);
  }, []);

  // The selection indicator sits under the current row and slides to the next one.
  const [top, setTop] = useState<number | null>(null);
  useLayoutEffect(() => {
    const place = () => {
      const nav = navRef.current;
      const row = nav?.querySelector<HTMLElement>('a[aria-current="page"]');
      setTop(nav && row && row.offsetParent ? row.getBoundingClientRect().top - nav.getBoundingClientRect().top + nav.scrollTop : null);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  });

  const icon = (href: string) => <LineIcon d={ICONS[href] ?? (href === `#/${current.id}` ? OVERVIEW : LIST)} />;

  return (
    <>
      <header className="app-phonebar">
        <button ref={menuRef} type="button" className="app-phonebar-menu" aria-label="Open navigation" aria-expanded={open} aria-controls="app-sidebar" onClick={() => setOpen(true)}>
          <LineIcon d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11" />
        </button>
        <span className="app-phonebar-where">
          {current.short ?? current.name}
          {hereLabel && <span> / {hereLabel}</span>}
        </span>
      </header>
      {open && <div className="app-scrim" onClick={close} aria-hidden="true" />}
      <nav id="app-sidebar" ref={navRef} className={open ? "app-sidebar app-sidebar-open" : "app-sidebar"} aria-label="Main" role={open ? "dialog" : undefined} aria-modal={open || undefined} onClick={(e) => (e.target as HTMLElement).closest("a") && open && close()}>
        {top !== null && <span className="app-sidebar-indicator" aria-hidden="true" style={{ top }} />}
        <div className="app-head">
          <a className="app-brand" href="#/home">
            <svg viewBox="0 0 206 62" role="img" aria-label="ARP">
              <path fill="currentColor" d={LOCKUP} />
              <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
            </svg>
          </a>
          <button type="button" className="app-search" aria-label="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}>
            <kbd aria-hidden="true">{mac ? "⌘K" : "Ctrl K"}</kbd>
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" aria-hidden="true">
              <circle cx="7" cy="7" r="4.5" />
              <path d="M10.5 10.5 14 14" />
            </svg>
          </button>
        </div>
        <Row href="#/home" label="Home" icon={icon("#/home")} current={here === "#/home"} />
        <Row href="#/review" label="Needs you" icon={icon("#/review")} count={needsYou} tone="amber" current={here === "#/review"} />
        {groups.map((g) => (
          <div key={g.title} className="app-group">
            <p className="app-gt">{g.title}</p>
            {g.links.map(([href, label]) => (
              <Row key={href} href={href} label={label} icon={icon(href)} count={linkCount(href)} current={here === href} />
            ))}
          </div>
        ))}
        <div className="app-group">
          <p className="app-gt">Workspaces</p>
          {others.map((w) => (
            <Row key={w.id} href={`#/${w.id}`} label={w.short ?? w.name} icon={<WorkspaceIcon id={w.id} hot={openIn(w.runTypes) > 0} />} count={openIn(w.runTypes)} tone="amber" current={here === `#/${w.id}`} />
          ))}
        </div>
        <div className="app-foot">
          {newest && (
            <a className="app-run" href={newest.run_type === "extraction" ? `#/argus/monitor/${newest.run_id}` : `#/history/${newest.run_id}`}>
              <span className="app-run-line">
                <span>{running.length} {running.length === 1 ? "run" : "runs"} · {runLabel(newest)}</span>
                {done !== null && <span>{done} %</span>}
              </span>
              <span className="app-run-bar" aria-hidden="true">
                <i style={{ width: `${done ?? 0}%` }} />
              </span>
            </a>
          )}
          <div className="app-account">
            {!me && <ReviewerField hint={false} />}
            <SignedInAs />
            <ThemeToggle />
          </div>
        </div>
      </nav>
    </>
  );
}
