import { SETUP_CHAIN, setupHref, type SetupStep } from "../../lib/argusFlow";

/** `Settings → Companies → Documents → Schema`: the current step is marked, earlier ones are green with a check, each is a link. */
export function SetupChain({ flowId, current }: { flowId: string; current: SetupStep }) {
  const at = SETUP_CHAIN.findIndex((c) => c.step === current);
  return (
    <nav className="setup-chain" aria-label="Setup steps">
      {SETUP_CHAIN.map((c, i) => (
        <span key={c.label} className="setup-chain-item">
          {i > 0 && <span aria-hidden="true"> → </span>}
          <a href={setupHref(flowId, c.step)} aria-current={i === at ? "step" : undefined} className={i < at ? "done" : undefined}>
            {c.label}{i < at && " ✓"}
          </a>
        </span>
      ))}
    </nav>
  );
}
