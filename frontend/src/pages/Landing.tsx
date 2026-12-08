import { useState } from "react";
import { Orb } from "../components/Orb";
import { useRuns, useWaitingTotal } from "../lib/hubData";
import { PROMISES, pillText } from "../lib/landing";
import { ACTIVE_STATUSES } from "../lib/runs";
import { useMe } from "../lib/reviewer";
import { WORKSPACE_ICONS } from "../lib/workspaceIcons";

const WORKSPACES = [
  ["Argus", "#/argus", "argus"],
  ["R&D Lab", "#/rdLab", "rdlab"],
  ["StewardIQ", "#/stewardiq", "stewardiq"],
  ["Transition Intel", "#/transitionIntel", "transition"],
  ["Data Hub", "#/dataHub", "datahub"],
] as const;

/** ARP's front door: the promise, one way in, and the Orb, which assembles when the page opens. */
export function Landing() {
  // The Orb speaks while "Open ARP" is hovered or focused.
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const { runs } = useRuns();
  const waiting = useWaitingTotal();
  const running = runs && runs.filter((r) => ACTIVE_STATUSES.has(r.status)).length;
  const pill = pillText(running, waiting);
  // The loopback dev sign-in is called "dev"; "Signed in as dev" says nothing.
  const name = useMe()?.name.trim() ?? "";
  return (
    <div className="landing">
      <header className="landing-bar">
        <span className="landing-brand">
          <svg className="landing-mark" viewBox="0 0 206 62" role="img" aria-label="ARP">
            <path fill="currentColor" d="M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z" />
            <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
          </svg>
          <span className="landing-full">Agentic Research Platform</span>
        </span>
        {name && name !== "dev" && <span className="landing-user">Signed in as {name}</span>}
      </header>
      <main className="landing-main">
        <div className="landing-copy">
          {pill && (
            <p className="landing-pill">
              <i aria-hidden="true" />
              {pill}
            </p>
          )}
          <h1>Company research and stewardship at scale.</h1>
          <p>Leveraging expert judgement through Agents.</p>
          <div className="landing-actions">
            <a
              className="landing-open"
              href="#/home"
              onPointerEnter={() => setHover(true)}
              onPointerLeave={() => setHover(false)}
              onFocus={() => setFocus(true)}
              onBlur={() => setFocus(false)}
            >
              Open ARP <span>→</span>
            </a>
            <a className="landing-needs" href="#/review">
              Needs you
              {waiting !== null && Number.isInteger(waiting) && waiting > 0 && <> <span>{waiting}</span></>}
            </a>
          </div>
          <div className="landing-ws">
            {WORKSPACES.map(([label, href, icon]) => (
              <a key={href} href={href}>
                <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                  <path d={WORKSPACE_ICONS[icon].outline} />
                  <path className="hot" d={WORKSPACE_ICONS[icon].hot} />
                </svg>
                {label}
              </a>
            ))}
          </div>
        </div>
        <div className="landing-stage">
          <Orb place="landing" intro label speaking={hover || focus} />
        </div>
      </main>
      <footer className="landing-promises">
        {PROMISES.map(([n, title, line]) => (
          <div key={title}>
            <span className="landing-n">{n}</span>
            <b>{title}</b>
            <span className="landing-line">{line}</span>
          </div>
        ))}
      </footer>
    </div>
  );
}
