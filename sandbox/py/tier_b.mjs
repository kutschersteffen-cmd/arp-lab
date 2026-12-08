// Tier B for the proxy (spec hardened-execution-sandbox, Phases 0 and 2.1): Python in Pyodide inside a Deno process
// with no permission but reading the vendored Pyodide. One process per run, discarded after it; one warm process
// waits with Pyodide and the packages loaded so a run does not pay the load time. The proxy enforces the wall time and
// the RSS limit on the process; tool calls arrive as JSON lines on its stdout and go to the run's relay.
import { execFileSync, spawn } from "node:child_process";
import { accessSync, constants, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
export const PYODIDE_DIR = join(here, "pyodide");
const RUNNER = join(here, "runner.ts");
const HARNESS = readFileSync(join(here, "harness.py"), "utf8");
const STDOUT_LIMIT = 4 << 20; // the harness caps RESULT at 2 MB; more on stdout is code writing to it directly
const READY_MS = 120000;
const RESPAWN_MS = 5000;

// Resolved against the proxy's PATH once: the worker itself gets no PATH to search.
export const DENO = resolveBinary(process.env.ARP_SANDBOX_DENO || "deno");
export const PY_WALL_MS = Number(process.env.ARP_SANDBOX_PY_WALL_MS ?? 60000);
export const PY_MEMORY_MB = Number(process.env.ARP_SANDBOX_PY_MEMORY_MB ?? 1024);

// No --allow-net/env/write/run/ffi/sys/import: the only permission is reading the vendored Pyodide.
export function denoArgs(mode) {
  return ["run", "--no-prompt", "--cached-only", "--no-config", `--allow-read=${PYODIDE_DIR}`, "--v8-flags=--max-old-space-size=256",
          RUNNER, ...(mode ? [mode] : [])];
}

function resolveBinary(name) {
  return name.includes("/") ? name : (findBinary(name) ?? name);
}

// The absolute path of an executable `name` (a path is checked as given), against the proxy's PATH; null if none.
export function findBinary(name) {
  for (const path of name.includes("/") ? [name] : (process.env.PATH ?? "").split(delimiter).map((d) => join(d || ".", name))) {
    try {
      accessSync(path, constants.X_OK);
      return path;
    } catch {
      // not here
    }
  }
  return null;
}

export function pins() {
  return JSON.parse(readFileSync(join(here, "versions.json"), "utf8"));
}

function found(read) {
  try {
    return read();
  } catch {
    return null;
  }
}

// Startup check: null when Tier B can run; {fatal, message} when a version differs from sandbox/py/versions.json
// (the proxy exits) or when deno or the vendored Pyodide is missing (Python is off).
export function runtimeProblem() {
  const pin = pins();
  const deno = found(() => execFileSync(DENO, ["--version"], { encoding: "utf8" }).match(/^deno (\S+)/m)?.[1] ?? "?");
  if (deno === null) return { fatal: false, message: `tier python off: ${DENO} is not on PATH (deno ${pin.deno} needed)` };
  if (deno !== pin.deno) {
    return { fatal: true, message: `deno ${deno} does not match the pinned ${pin.deno} (sandbox/py/versions.json)` };
  }
  return pyodideProblem("deno task fetch-pyodide");
}

// The vendored Pyodide: missing turns Python off (`fetch` names the command that vendors it), another version is fatal.
export function pyodideProblem(fetch) {
  const pin = pins();
  // The version is read from the vendored package.json: pyodide-lock.json's info.version is a dev string in 0.29.x.
  const pyodide = found(() => JSON.parse(readFileSync(join(PYODIDE_DIR, "package.json"), "utf8")).version);
  if (pyodide === null) {
    return { fatal: false, message: `tier python off: no vendored Pyodide; run \`${fetch}\` in sandbox/py` };
  }
  if (pyodide !== pin.pyodide) {
    return { fatal: true, message: `pyodide ${pyodide} does not match the pinned ${pin.pyodide} (sandbox/py/versions.json)` };
  }
  return null;
}

export function rssMb(pid) {  // Linux /proc, else `ps -o rss=`; null where neither answers
  try {
    const kb = readFileSync(`/proc/${pid}/status`, "utf8").match(/^VmRSS:\s*(\d+) kB/m);
    if (kb) return Number(kb[1]) / 1024;
  } catch {
    // not Linux, or the process is gone
  }
  const kb = found(() => Number(execFileSync("ps", ["-o", "rss=", "-p", String(pid)], { encoding: "utf8" }).trim()));
  return Number.isFinite(kb) && kb > 0 ? kb / 1024 : null;
}

// The `deno` backend's worker: {file, args, logged (the argv the spawn line shows), env}.
// PATH only (no secrets): without it Deno cannot resolve a command name and would fail before its permission check.
function denoCommand(mode) {
  const args = denoArgs(mode);
  return { file: DENO, args, logged: args, env: { PATH: "/usr/bin:/bin" } };
}

// One worker process: `next()` resolves to each JSON line it writes; `send` writes one. It stays in `live` until finished.
function spawnWorker(mode, log, live, command) {
  const cwd = mkdtempSync(join(tmpdir(), "arp-py-"));
  const { file, args, logged, env } = command(mode);
  if (!mode) log(`spawn tier=python argv=${JSON.stringify(logged)}`);
  const child = spawn(file, args, { cwd, env, stdio: ["pipe", "pipe", "pipe"] });
  const worker = { child, cwd, live, stderr: "", waiters: [], queue: [], done: false, size: 0 };
  live.add(worker);
  let buf = "";
  child.stderr.on("data", (d) => { worker.stderr = (worker.stderr + d).slice(-2000); });
  child.stdout.on("data", (d) => {
    worker.size += d.length;
    if (worker.size > STDOUT_LIMIT) return finish(worker, { type: "overflow" });
    buf += d;
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl);
      buf = buf.slice(nl + 1);
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        msg = { type: "garbled" };
      }
      deliver(worker, msg);
    }
  });
  child.stdin.on("error", () => {}); // a killed worker closes its pipe; the exit event reports it
  child.on("error", (err) => finish(worker, { type: "exit", error: err.message }));
  child.on("exit", (code, signal) => finish(worker, { type: "exit", error: `exit ${code ?? signal}` }));
  worker.send = (msg) => { if (!worker.done) child.stdin.write(`${JSON.stringify(msg)}\n`); };
  worker.next = () => new Promise((resolve) => {
    if (worker.queue.length) resolve(worker.queue.shift());
    else worker.waiters.push(resolve);
  });
  worker.ready = worker.next();
  return worker;
}

function deliver(worker, msg) {
  if (worker.waiters.length) worker.waiters.shift()(msg);
  else worker.queue.push(msg);
}

function finish(worker, msg) {
  if (worker.done) return;
  worker.done = true;
  worker.live.delete(worker);
  worker.child.kill("SIGKILL");
  rmSync(worker.cwd, { recursive: true, force: true });
  deliver(worker, msg);
  while (worker.waiters.length) worker.waiters.shift()(msg);
}

function failed(error) {
  return { status: "failed", result: null, error, warnings: [] };
}

// `command(mode)` builds the worker's command line (default: the `deno` backend's).
export function createTierB({ log = console.error, command = denoCommand } = {}) {
  let warm = null;
  let checker = null;
  let checks = Promise.resolve();
  let stopped = false;
  const live = new Set(); // every worker process not yet finished, running runs included: stop() ends all of them

  // A warm worker that dies while waiting (OOM killer, crash) is replaced, so one is always loading or ready; a
  // respawn waits at least RESPAWN_MS after the last one, so a worker that cannot start does not spin.
  let lastWarm = 0;
  function spawnWarm() {
    lastWarm = Date.now();
    const worker = spawnWorker(null, log, live, command);
    worker.child.on("exit", (code, signal) => {
      if (stopped || warm !== worker) return;
      log(`tier python warm worker exited (${code ?? signal}): ${worker.stderr.trim().slice(-500)}`);
      setTimeout(() => { if (!stopped && warm === worker) warm = spawnWarm(); },
        Math.max(0, lastWarm + RESPAWN_MS - Date.now())).unref();
    });
    return worker;
  }

  function take() {
    const worker = warm && !warm.done ? warm : spawnWorker(null, log, live, command);
    warm = stopped ? null : spawnWarm();
    return worker;
  }

  // `run.call(op, args)` -> {status, body}: the proxy's relay for this run, which holds the token.
  async function execute({ code, sdk, run }) {
    const worker = take();
    const ready = await Promise.race([worker.ready, new Promise((r) => setTimeout(() => r({ type: "slow" }), READY_MS).unref())]);
    if (ready.type !== "ready") {
      finish(worker, { type: "exit" });
      return failed(`sandbox error: the python worker did not start (${ready.error ?? ready.type}): ${worker.stderr.trim()}`);
    }
    let timer, watch;
    const limits = new Promise((resolve) => {
      timer = setTimeout(() => resolve({ status: "timeout", result: null, error: `execution exceeded ${PY_WALL_MS / 1000} s`, warnings: [] }), PY_WALL_MS);
      watch = setInterval(() => {
        if ((rssMb(worker.child.pid) ?? 0) > PY_MEMORY_MB) resolve(failed(`execution exceeded the ${PY_MEMORY_MB} MB memory limit`));
      }, 100);
    });
    const job = (async () => {
      worker.send({ harness: HARNESS, sdk: sdk ?? "", code });
      for (;;) {
        const msg = await worker.next();
        if (msg.type === "call") {
          const reply = await run.call(String(msg.op), msg.args ?? {}).catch((err) => ({ status: 502, body: { detail: err.message } }));
          worker.send({ status: reply.status, body: reply.body ?? null });
        } else if (msg.type === "result") {
          if (msg.error_type === "MemoryError") return failed(`execution exceeded the ${PY_MEMORY_MB} MB memory limit`);
          const { status, result, error, warnings } = msg;
          return status === "done" ? { status, result, error: null, warnings: warnings ?? [] } : failed(error || "code failed without a message");
        } else if (msg.type === "overflow") {
          return failed("output exceeds 2 MB");
        } else if (msg.type === "exit") {
          return failed(`sandbox error: the python worker stopped (${msg.error}): ${worker.stderr.trim()}`);
        }
      }
    })();
    try {
      return await Promise.race([limits, job]);
    } finally {
      clearTimeout(timer);
      clearInterval(watch);
      finish(worker, { type: "exit", error: "run over" });
    }
  }

  // The pre-check (500 lines, parse, blocked imports) in one long-lived process that runs no code: {ok, error}.
  function check(code) {
    const next = checks.then(async () => {
      if (!checker || checker.done) {
        checker = spawnWorker("check", log, live, command);
        if ((await checker.ready).type !== "ready") return { ok: true, error: null }; // execute checks again itself
        checker.send({ harness: HARNESS });
      }
      checker.send({ code });
      const out = await Promise.race([checker.next(), new Promise((r) => setTimeout(() => r({ type: "slow" }), 10000).unref())]);
      if (out.type !== "check") {
        finish(checker, { type: "exit" });
        return { ok: true, error: null };
      }
      return { ok: out.ok, error: out.error ?? null };
    });
    checks = next.catch(() => {});
    return next;
  }

  return {
    start() {
      stopped = false;
      warm ??= spawnWarm();
    },
    warmPid() { return warm && !warm.done ? warm.child.pid : null; },
    async warmReady() { return warm ? (await warm.ready).type === "ready" : false; },
    execute,
    check,
    stop() {
      stopped = true;
      for (const w of [...live]) finish(w, { type: "exit", error: "stopped" });
      warm = checker = null;
    },
  };
}
