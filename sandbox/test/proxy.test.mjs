// node --test: the Tool Proxy (spec hardened-execution-sandbox, Slice 1; agent-catalog-python-code-mode D4): backend
// names (AC-26), only tier "python" runs (the HTTP order, secret then tier then busy, is in secret.test.mjs and the e2e
// stack test), and the memory-limit notice.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const SANDBOX = fileURLToPath(new URL("..", import.meta.url));

function startProxy(env, flags = []) {
  const child = spawn(process.execPath, [...flags, "server.mjs"], {
    cwd: SANDBOX, env: { PATH: process.env.PATH, ARP_SANDBOX_PORT: "0", ...env }, stdio: ["ignore", "pipe", "pipe"],
  });
  let out = "", err = "";
  child.stdout.on("data", (d) => { out += d; });
  child.stderr.on("data", (d) => { err += d; });
  const exited = new Promise((resolve) => child.on("exit", (code) => resolve({ code, out, err })));
  return { child, exited, output: () => ({ out, err }) };
}

test("AC-26: the reserved and unbuilt backend names make the proxy exit non-zero with their message", async () => {
  const cf = await startProxy({ ARP_SANDBOX_BACKEND: "cloudflare-sandbox" }).exited;
  assert.notEqual(cf.code, 0);
  assert.match(cf.err, /sandbox backend cloudflare-sandbox is reserved; no decision to send data to a third party/);
  const gke = await startProxy({ ARP_SANDBOX_BACKEND: "gke-gvisor" }).exited;
  assert.notEqual(gke.code, 0);
  assert.match(gke.err, /sandbox backend gke-gvisor is not built yet; use deno/);
  const crj = await startProxy({ ARP_SANDBOX_BACKEND: "cloud-run-jobs" }).exited;
  assert.match(crj.err, /sandbox backend cloud-run-jobs is not built yet; use deno/);
});

test("check() and execute() refuse any tier but python without touching a backend", async () => {
  const { execute, check } = await import("../server.mjs");
  const wrong = 'tier must be "python"';
  for (const tier of [undefined, "js", "ruby"]) {
    assert.deepEqual(await execute({ code: "RESULT = 1", tier }), { status: "failed", result: null, error: wrong });
    assert.deepEqual(await check({ code: "RESULT = 1", tier }), { ok: false, error: wrong });
  }
});

test("without a VmRSS line the service starts and says the memory limit is off", async () => {
  // Preloaded into the service: its own process status has no VmRSS line, as on a system without /proc.
  const noRss = `import fs from "node:fs"; import { syncBuiltinESMExports } from "node:module"; const read = fs.readFileSync;
    fs.readFileSync = (p, ...r) => p === "/proc/self/status" ? "Name:\\tnode\\n" : read(p, ...r); syncBuiltinESMExports();`;
  const proxy = startProxy({}, ["--import", `data:text/javascript,${encodeURIComponent(noRss)}`]);
  for (const t0 = Date.now(); !proxy.output().out.includes("listening") && Date.now() - t0 < 10000;) {
    await new Promise((r) => setTimeout(r, 50));
  }
  proxy.child.kill();
  assert.match(proxy.output().out, /^sandbox listening on 127\.0\.0\.1:0/);
  assert.match(proxy.output().err, /memory limit off: cannot read process memory on this system, so ARP_SANDBOX_PY_MEMORY_MB is not enforced/);
});
