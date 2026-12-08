// node --test: Tier B, Python in Deno + Pyodide (spec hardened-execution-sandbox, Slice 2). Needs deno on PATH at the
// pinned version and the vendored Pyodide (`deno task fetch-pyodide` in sandbox/py; e2e_stack.sh up runs it).
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { chmodSync, mkdtempSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const SANDBOX = fileURLToPath(new URL("..", import.meta.url));
let api;
const seen = [];
let execute, check, backend;

before(async () => {
  api = createServer((req, res) => {
    let body = "";
    req.on("data", (d) => { body += d; });
    req.on("end", () => {
      seen.push({ url: req.url, auth: req.headers.authorization, body: JSON.parse(body) });
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify([{ company: "A", value: 1.5 }]));
    });
  });
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  process.env.ARP_API_URL = `http://127.0.0.1:${api.address().port}`;
  process.env.ARP_SANDBOX_PY_WALL_MS = "20000";
  ({ execute, check } = await import("../server.mjs"));
  backend = await import("../backends/deno.mjs");
  assert.equal(backend.pythonProblem, null, backend.pythonProblem?.message);
  await backend.start();
});

after(() => {
  backend.stop();
  api.close();
});

const python = (code, extra = {}) => execute({ code, tier: "python", token: "tok", capabilities: ["query_facts"], ...extra });

test("a tool call goes over the pipes to ARP with the token; NaN becomes null with a warning", async () => {
  seen.length = 0;
  const sdk = "import _bridge\ndef query_facts(args):\n    return _bridge.invoke_op('query_facts', args)\n";
  const out = await python(
    "import pandas as pd\nrows = am_sdk.query_facts({'metric_ids': ['m']})\n"
    + "RESULT = pd.DataFrame({'v': [rows[0]['value'], float('nan')]})", { sdk });
  assert.deepEqual(out, { status: "done", result: [{ v: 1.5 }, { v: null }], error: null,
    warnings: ["non_finite_values_coerced_to_null"] });
  assert.deepEqual(seen, [{ url: "/api/sandbox/tools/query_facts", auth: "Bearer tok", body: { metric_ids: ["m"] } }]);
});

test("an unlisted operation is refused at the proxy and fails the run with its breach", async () => {
  seen.length = 0;
  const out = await python("try:\n    _bridge.invoke_op('universe_build', {})\nexcept Exception:\n    pass\nRESULT = 1");
  assert.deepEqual(out, { status: "failed", result: null, error: "universe_build is not available in the sandbox",
    breach: "unlisted_operation:universe_build", warnings: [] });
  assert.equal(seen.length, 0);
});

test("the pre-check refuses blocked imports and reports parse errors; /check and /execute agree", async () => {
  assert.deepEqual(await check({ code: "import socket", tier: "python" }), { ok: false, error: "import of 'socket' is not allowed" });
  assert.match((await check({ code: "x = (", tier: "python" })).error, /^code does not parse: /);
  assert.deepEqual(await check({ code: "RESULT = 1", tier: "python" }), { ok: true, error: null });
  assert.deepEqual(await check({ code: "x = 1\n".repeat(501), tier: "python" }), { ok: false, error: "code exceeds 500 lines" });
  assert.equal((await python("import socket")).error, "import of 'socket' is not allowed");
});

test("a run's result is capped at 256 KB, a multi-turn turn's at 2 MB", async () => {
  const big = "RESULT = 'a' * 300000";
  assert.equal((await python(big)).error, "result exceeds 256 KB");
  assert.equal((await python(big, { max_result_bytes: 2097152 })).status, "done");
});

test("missing RESULT and output over 2 MB fail with their messages", async () => {
  assert.equal((await python("x = 1")).error, "code did not assign RESULT");
  assert.equal((await python("RESULT = 'x' * (3 * 2**20)")).error, "output exceeds 2 MB");
});

function childrenOf(pid) {
  try {
    return execFileSync("ps", ["-o", "pid=,comm=", "--ppid", String(pid)], { encoding: "utf8" }).trim().split("\n")
      .filter(Boolean).map((l) => l.trim().split(/\s+/));
  } catch {
    return [];
  }
}

async function waitFor(fn, ms = 60000) {
  for (const t0 = Date.now(); Date.now() - t0 < ms;) {
    const value = fn();
    if (value) return value;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("timed out");
}

test("stop() also ends a Python run in progress, so no worker outlives the proxy", async () => {
  const { createTierB } = await import("../py/tier_b.mjs");
  const before = new Set(childrenOf(process.pid).map(([pid]) => pid));
  const tierB = createTierB({ log: () => {} });
  const running = tierB.execute({ code: "while True: pass", sdk: "", run: { call: async () => ({ status: 200, body: null }) } });
  const ours = await waitFor(() => {
    const pids = childrenOf(process.pid).filter(([pid, comm]) => comm.startsWith("deno") && !before.has(pid));
    return pids.length ? pids : null;
  });
  await new Promise((r) => setTimeout(r, 2000)); // the run's worker is loading or running, not the warm one
  tierB.stop();
  assert.equal((await running).status, "failed");
  await waitFor(() => ours.every(([pid]) => { try { process.kill(Number(pid), 0); return false; } catch { return true; } }), 5000);
  assert.deepEqual(childrenOf(process.pid).filter(([pid, comm]) => comm.startsWith("deno") && !before.has(pid)), []);
});

test("a warm worker that dies while waiting is replaced, so a warm one is always there", async () => {
  const { createTierB } = await import("../py/tier_b.mjs");
  const logs = [];
  const tierB = createTierB({ log: (line) => logs.push(line) });
  try {
    tierB.start();
    const first = tierB.warmPid();
    process.kill(first, "SIGKILL");
    const second = await waitFor(() => { const pid = tierB.warmPid(); return pid && pid !== first ? pid : null; }, 15000);
    assert.ok(logs.some((l) => l.startsWith("tier python warm worker exited (SIGKILL)")), logs.join("\n"));
    assert.equal(await tierB.warmReady(), true);
    assert.equal(tierB.warmPid(), second);
  } finally {
    tierB.stop();
  }
});

function startProxy(env) {
  const child = spawn(process.execPath, ["server.mjs"], {
    cwd: SANDBOX, env: { PATH: process.env.PATH, ARP_SANDBOX_PORT: "0", ...env }, stdio: ["ignore", "pipe", "pipe"],
  });
  let out = "", err = "";
  child.stdout.on("data", (d) => { out += d; });
  child.stderr.on("data", (d) => { err += d; });
  const exited = new Promise((resolve) => child.on("exit", (code) => resolve({ code, out, err })));
  return { child, exited, output: () => ({ out, err }) };
}

test("AC-1: the Deno process gets only --allow-read on the vendored Pyodide, logged as `spawn tier=python argv=`", async () => {
  const proxy = startProxy({});
  try {
    const argv = JSON.parse(await waitFor(() => proxy.output().err.match(/spawn tier=python argv=(.*)/)?.[1]));
    assert.ok(argv.includes("--no-prompt") && argv.includes("--cached-only"));
    const reads = argv.filter((a) => a.startsWith("--allow-read="));
    assert.equal(reads.length, 1);
    assert.ok(reads[0].endsWith("sandbox/py/pyodide"));
    for (const flag of ["--allow-net", "--allow-env", "--allow-write", "--allow-run", "--allow-ffi", "--allow-sys",
      "--allow-import", "--allow-all", "-A"]) {
      assert.ok(!argv.some((a) => a === flag || a.startsWith(`${flag}=`)), flag);
    }
    assert.ok(!argv.some((a) => a.startsWith("--unstable")));
    const [pid] = await waitFor(() => childrenOf(proxy.child.pid).find(([, comm]) => comm.startsWith("deno")));
    assert.equal(execFileSync("cat", [`/proc/${pid}/environ`], { encoding: "utf8" }), "PATH=/usr/bin:/bin\0");
  } finally {
    proxy.child.kill("SIGTERM");
    await proxy.exited;
  }
});

test("AC-90: with ARP_SANDBOX_BACKEND unset the Tier B line stays the Deno one (no --permission, no no_net.py)", async () => {
  const proxy = startProxy({});
  try {
    const argv = JSON.parse(await waitFor(() => proxy.output().err.match(/spawn tier=python argv=(.*)/)?.[1]));
    assert.equal(argv[0], "run");
    assert.deepEqual(argv.filter((a) => a.startsWith("--allow-read=")).map((a) => a.endsWith("sandbox/py/pyodide")), [true]);
    assert.ok(!argv.includes("--permission"));
    assert.ok(!argv.some((a) => a.includes("no_net.py")));
  } finally {
    proxy.child.kill("SIGTERM");
    await proxy.exited;
  }
});

test("AC-62: the warm Tier B process stays at or under 768 MB RSS once loaded", async () => {
  assert.equal(await backend.pythonWarmReady(), true);
  const pid = backend.runtime().warm_python_pid;
  const kb = Number(execFileSync("cat", [`/proc/${pid}/status`], { encoding: "utf8" }).match(/^VmRSS:\s*(\d+) kB/m)[1]);
  assert.ok(kb / 1024 <= 768, `${kb / 1024} MB`);
});

test("AC-63: a deno version other than the pinned one stops the proxy before /health answers", async () => {
  const dir = mkdtempSync(join(tmpdir(), "arp-fake-deno-"));
  const fake = join(dir, "deno");
  writeFileSync(fake, "#!/bin/sh\necho 'deno 1.0.0 (stable, release, x86_64-unknown-linux-gnu)'\n");
  chmodSync(fake, 0o755);
  const out = await startProxy({ ARP_SANDBOX_DENO: fake }).exited;
  assert.equal(out.code, 1);
  assert.match(out.err, /deno 1\.0\.0 does not match the pinned .* \(sandbox\/py\/versions\.json\)/);
  assert.doesNotMatch(out.out, /sandbox listening/);
});
