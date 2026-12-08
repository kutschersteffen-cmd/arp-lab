// What the `deno` and `node` execution backends share (spec hardened-execution-sandbox, D11 and D12; Python only, spec
// agent-catalog-python-code-mode D4): Pyodide runs in a fresh process per execution (sandbox/py/tier_b.mjs, with the
// backend's command line), whose tool calls come back over its stdin/stdout to the run's relay.
// Interface shared by every backend: start(), dispatch(request), runtime(), stop().
import { openRun } from "../relay.mjs";

export { rssMb } from "../py/tier_b.mjs";

const API_URL = new URL(process.env.ARP_API_URL ?? "http://127.0.0.1:8000");
const RESULT_LIMIT = 262144; // a single run's result, 256 KB

// One backend: Python from `tierB` (null when `pythonProblem` turned it off). `pythonOff()` resolves to an error
// message while Python must not run (node: its network self-test failed), else null; `startPython(options)` starts
// the warm worker (node: its self-test first) and `stopPython()` ends it.
export function createLocalBackend({ name, pythonProblem, tierB, pythonOff = async () => null,
  startPython = () => tierB?.start(), stopPython = () => tierB?.stop() }) {
  async function runPython({ code, sdk, token, capabilities, max_result_bytes }) {
    if (!tierB) return { status: "failed", result: null, error: pythonProblem.message };
    const off = await pythonOff();
    if (off) return { status: "failed", result: null, error: off, warnings: [] };
    const checked = await tierB.check(code); // refused code does not use up the warm worker
    if (!checked.ok) return { status: "failed", result: null, error: checked.error, warnings: [] };
    const run = openRun({ token, capabilities }, API_URL);
    const out = await tierB.execute({ code, sdk, run });
    if (run.breach && out.status !== "timeout") {
      return { status: "failed", result: null, error: run.breach.error, breach: run.breach.breach, warnings: [] };
    }
    // A single run keeps a 256 KB result cap; a multi-turn turn asks for 2 MB (max_result_bytes), which the
    // harness already enforces ("output exceeds 2 MB").
    const turn = max_result_bytes === 2097152;
    if (!turn && out.status === "done" && Buffer.byteLength(JSON.stringify(out.result ?? null)) > RESULT_LIMIT) {
      return { status: "failed", result: null, error: "result exceeds 256 KB", warnings: [] };
    }
    return out;
  }

  // The Python pre-check (500 lines, parse, blocked imports); `ok` when Tier B is off, since execute then says why;
  // while pythonOff() names a reason, `ok=false` with it.
  async function checkPython(code) {
    if (!tierB) return { ok: true, error: null };
    const off = await pythonOff();
    return off ? { ok: false, error: off } : tierB.check(code);
  }

  async function pythonWarmReady() {  // tests: the warm Tier B process has loaded Pyodide and the packages
    return tierB ? tierB.warmReady() : false;
  }

  function start(options = {}) {
    startPython(options);
  }

  function runtime() {
    return { backend: name, tiers: tierB ? ["python"] : [], warm_python_pid: tierB?.warmPid() ?? null };
  }

  return { pythonProblem, start, dispatch: runPython, runtime, stop: stopPython, checkPython, pythonWarmReady };
}
