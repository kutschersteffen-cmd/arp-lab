// The proxy's side of a run's tool calls (spec hardened-execution-sandbox, Phase 1.1). A run holds the execution
// token; workers never see it and reach their run over their pipes.
// One execution's tool access: ops outside `capabilities` are refused here (and recorded as the run's breach) without
// reaching ARP; the rest are relayed to ARP's tool route with the token.
export function openRun({ token, capabilities }, apiUrl) {
  const allowed = new Set(Array.isArray(capabilities) ? capabilities : []);
  const run = {
    breach: null,
    async call(op, args) {
      if (!allowed.has(op)) {
        const breach = `unlisted_operation:${op}`;
        run.breach ??= { breach, error: `${op} is not available in the sandbox` };
        return { status: 403, body: { error: breach } };
      }
      try {
        const res = await fetch(new URL(`/api/sandbox/tools/${encodeURIComponent(op)}`, apiUrl), {
          method: "POST",
          headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
          body: JSON.stringify(args ?? {}),
        });
        return { status: res.status, body: await res.json().catch(() => null) };
      } catch (err) {
        return { status: 502, body: { detail: `ARP did not answer: ${err.message}` } };
      }
    },
  };
  return run;
}
