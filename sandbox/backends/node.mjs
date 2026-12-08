// The `node` execution backend (spec hardened-execution-sandbox, D12 and Phase 1.3), for hosts with Node 22 and no
// Deno. Pyodide runs in a Node process under the permission model, started through py/no_net.py, whose seccomp
// filter is the network wall (Node's permission model has no network permission).
// Fail closed: Python starts only after a self-test proved, through the exact worker command line, that the kernel
// refuses a socket to the proxy's own port; otherwise it is off and every run fails with the reason.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { createTierB, findBinary, pins, pyodideProblem, PYODIDE_DIR } from "../py/tier_b.mjs";
import { createLocalBackend } from "./local.mjs";

export { rssMb } from "./local.mjs";

const PY = join(dirname(dirname(fileURLToPath(import.meta.url))), "py");
const RUNNER = join(PY, "runner.mjs");
const LAUNCHER = join(PY, "no_net.py");
const SELFTEST_MS = 10000;
const PYTHON_NAME = process.env.ARP_SANDBOX_PYTHON || "python3";
const PYTHON = findBinary(PYTHON_NAME); // resolved against the proxy's PATH once; the worker gets no PATH

// No other --allow-* flag, no --inspect*, --expose* or --experimental* flag.
export function nodeArgv(mode = []) {
  return [PYTHON ?? PYTHON_NAME, "-I", "-S", LAUNCHER, process.execPath, "--permission", `--allow-fs-read=${PYODIDE_DIR}`,
    `--allow-fs-read=${RUNNER}`, "--max-old-space-size=768", RUNNER, ...mode];
}

function command(mode) {
  const [file, ...args] = nodeArgv(mode ? [mode] : []);
  return { file, args, logged: [file, ...args], env: {} };
}

function parse(version) {
  return version.split(".").map(Number);
}

function below(a, b) {
  const [x, y] = [parse(a), parse(b)];
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) < (y[i] ?? 0);
  return false;
}

// A Node that differs from versions.json stops the proxy; a missing Pyodide or launcher Python only turns Python off.
function runtimeProblem() {
  const pin = pins();
  const found = process.versions.node;
  if (parse(found)[0] !== Number(pin.node) || below(found, pin.node_min)) {
    return { fatal: true,
      message: `node ${found} does not match the pinned ${pin.node} (>= ${pin.node_min}) (sandbox/py/versions.json)` };
  }
  const pyodide = pyodideProblem("node fetch_pyodide.mjs");
  if (pyodide) return pyodide;
  if (!PYTHON) return { fatal: false, message: `tier python off: ${PYTHON_NAME} is not on PATH (needed for the network filter)` };
  return null;
}

export const pythonProblem = runtimeProblem();
const tierB = pythonProblem ? null : createTierB({ command });

let gate = null; // promise of the self-test's outcome: null (passed) or the `tier python off: ...` message
let probe = null; // the self-test process while it runs
let stopped = false;

// One process with the worker's command line and `selftest <port>`: null when it printed {"selftest": "EPERM"}, else
// the reason (the launcher's stderr or the observed outcome).
function selftest(port) {
  return new Promise((resolve) => {
    const cwd = mkdtempSync(join(tmpdir(), "arp-py-"));
    const [file, ...args] = nodeArgv(["selftest", String(port)]);
    const child = spawn(file, args, { cwd, env: {}, stdio: ["ignore", "pipe", "pipe"] });
    probe = child;
    let out = "";
    let err = "";
    const done = (reason) => {
      clearTimeout(timer);
      child.kill("SIGKILL");
      rmSync(cwd, { recursive: true, force: true });
      if (probe === child) probe = null;
      resolve(reason);
    };
    const timer = setTimeout(() => done(`no self-test answer within ${SELFTEST_MS / 1000} s`), SELFTEST_MS);
    child.stdout.on("data", (d) => { out += d; });
    child.stderr.on("data", (d) => { err = (err + d).slice(-2000); });
    child.on("error", (e) => done(e.message));
    child.on("close", (code, signal) => {
      let answer;
      try {
        answer = JSON.parse(out.split("\n")[0]).selftest;
      } catch {
        answer = undefined;
      }
      if (answer === "EPERM") return done(null);
      if (answer !== undefined) return done(`self-test socket to 127.0.0.1:${port} answered ${answer}`);
      done(err.trim() || `launcher exit ${code ?? signal}`);
    });
  });
}

function startPython({ port = Number(process.env.ARP_SANDBOX_PORT ?? 8790) } = {}) {
  if (!tierB) return;
  stopped = false;
  gate = selftest(port).then((reason) => {
    if (stopped) return "tier python off: sandbox is stopping";
    if (reason) {
      const message = `tier python off: kernel network filter not in effect (${reason})`;
      console.error(message);
      return message;
    }
    tierB.start();
    tierB.warmReady().then((ready) => { if (ready && !stopped) console.error("tier python ready (backend=node)"); });
    return null;
  });
}

// Until the self-test has an outcome a Python run waits for it, at most SELFTEST_MS.
async function pythonOff() {
  if (!gate) return "tier python off: kernel network filter not in effect (the self-test has not run)";
  let timer;
  const slow = new Promise((resolve) => {
    timer = setTimeout(() => resolve("tier python off: kernel network filter not in effect (no self-test outcome within 10 s)"),
      SELFTEST_MS);
  });
  try {
    return await Promise.race([gate, slow]);
  } finally {
    clearTimeout(timer);
  }
}

function stopPython() {
  stopped = true;
  probe?.kill("SIGKILL");
  tierB?.stop();
}

export const { start, dispatch, runtime, stop, checkPython, pythonWarmReady } =
  createLocalBackend({ name: "node", pythonProblem, tierB, pythonOff, startPython, stopPython });
