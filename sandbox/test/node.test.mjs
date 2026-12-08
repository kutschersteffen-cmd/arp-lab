// node --test: the `node` backend (spec hardened-execution-sandbox, Slice 4, Phase 1.3): Tier B as Pyodide under Node 22
// behind the seccomp launcher py/no_net.py. Skips unless ARP_SANDBOX_BACKEND=node on Linux; needs the vendored Pyodide
// (`node fetch_pyodide.mjs` in sandbox/py) and ARP_SANDBOX_PYTHON (default python3).
//   ARP_SANDBOX_BACKEND=node ARP_SANDBOX_PYTHON=/usr/bin/python3 node --test test/node*.test.mjs
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { chmodSync, cpSync, existsSync, lstatSync, mkdtempSync, readFileSync, readdirSync, symlinkSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const SANDBOX = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const PY = join(SANDBOX, "py");
const PYTHON = process.env.ARP_SANDBOX_PYTHON || "python3";
const skip = process.env.ARP_SANDBOX_BACKEND !== "node" || process.platform !== "linux"
  ? "needs ARP_SANDBOX_BACKEND=node on Linux" : false;
if (skip) console.log(`# node backend tests skipped: ${skip}`);

async function waitFor(fn, ms = 180000) {
  for (const t0 = Date.now(); Date.now() - t0 < ms;) {
    const value = fn();
    if (value) return value;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("timed out");
}

let nextPort = 18700 + (process.pid % 500) * 2; // the start line prints the configured port, so it is fixed per proxy

function startProxy(env, cwd = SANDBOX) {
  const listen = nextPort++;
  const child = spawn(process.execPath, ["server.mjs"], {
    cwd, env: { PATH: process.env.PATH, ARP_SANDBOX_PORT: String(listen), ARP_SANDBOX_BACKEND: "node", ARP_SANDBOX_PYTHON: PYTHON, ...env },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let out = "", err = "";
  child.stdout.on("data", (d) => { out += d; });
  child.stderr.on("data", (d) => { err += d; });
  const exited = new Promise((resolve) => child.on("exit", (code) => resolve({ code, out, err })));
  const port = async () => { await waitFor(() => out.includes("sandbox listening on"), 30000); return listen; };
  const execute = async (body) => {
    const res = await fetch(`http://127.0.0.1:${await port()}/execute`, { method: "POST", body: JSON.stringify(body) });
    return res.json();
  };
  const stop = async () => { child.kill("SIGTERM"); await exited; };
  return { child, exited, port, execute, stop, output: () => ({ out, err }) };
}

const python = (code, extra = {}) => ({ tier: "python", code, token: "t", capabilities: [], ...extra });

function childArgs(pid) {
  return execFileSync("ps", ["-ww", "-o", "pid=,args=", "--ppid", String(pid)], { encoding: "utf8" }).trim().split("\n")
    .filter(Boolean).map((l) => l.trim().split(/\s+(.*)/s).slice(0, 2));
}

function script(body) {
  const path = join(mkdtempSync(join(tmpdir(), "arp-fake-python-")), "python3");
  writeFileSync(path, `#!/bin/bash\n${body}\n`);
  chmodSync(path, 0o755);
  return path;
}

describe("node proxy", { skip }, () => {
  let api, proxy;
  const seen = [];

  before(async () => {
    api = createServer((req, res) => {
      let body = "";
      req.on("data", (d) => { body += d; });
      req.on("end", () => {
        seen.push({ url: req.url, auth: req.headers.authorization, body });
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ x: 1 }));
      });
    });
    await new Promise((r) => api.listen(0, "127.0.0.1", r));
    proxy = startProxy({ ARP_API_URL: `http://127.0.0.1:${api.address().port}` });
    await waitFor(() => {
      const { err } = proxy.output();
      if (/^tier python off:/m.test(err)) throw new Error(err);
      return err.includes("tier python ready (backend=node)");
    });
  });

  after(async () => {
    await proxy?.stop();
    api?.close();
  });

  test("AC-66: the worker starts through no_net.py with only the two --allow-fs-read flags", async () => {
    assert.equal((await proxy.execute(python("RESULT = 1"))).result, 1);
    const argv = JSON.parse(proxy.output().err.match(/spawn tier=python argv=(.*)/)[1]);
    assert.deepEqual(argv.slice(1, 4), ["-I", "-S", join(PY, "no_net.py")]);
    assert.equal(argv[4], process.execPath);
    const rest = argv.slice(5);
    assert.ok(rest.includes("--permission"));
    const reads = rest.filter((a) => a.startsWith("--allow-fs-read="));
    assert.equal(reads.length, 2);
    assert.ok(reads.some((a) => a.endsWith("sandbox/py/pyodide")) && reads.some((a) => a.endsWith("sandbox/py/runner.mjs")));
    assert.ok(!rest.some((a) => a.startsWith("--allow-") && !a.startsWith("--allow-fs-read=")));
    assert.ok(!rest.some((a) => /^--(inspect|expose|experimental)/.test(a)));
  });

  test("AC-85: the warm Tier B process stays at or under 768 MB RSS", async () => {
    const [pid] = await waitFor(() => childArgs(proxy.child.pid).find(([, args]) => args.endsWith("runner.mjs")));
    const kb = Number(readFileSync(`/proc/${pid}/status`, "utf8").match(/^VmRSS:\s*(\d+) kB/m)[1]);
    assert.ok(kb / 1024 <= 768, `${kb / 1024} MB`);
    assert.equal(readFileSync(`/proc/${pid}/environ`, "utf8"), ""); // an empty environment
  });

  test("the kernel refuses sockets and the permission model refuses files; scipy loads on import", async () => {
    const out = await proxy.execute(python(`import importlib, _socket, errno
js = importlib.import_module("js")
r = []
try:
    _socket.socket().connect(("127.0.0.1", ${await proxy.port()}))
    r.append("ok")
except OSError as e:
    r.append(type(e).__name__)
try:
    js.process.getBuiltinModule("fs").readFileSync("/etc/passwd")
    r.append("ok")
except Exception as e:
    r.append(e.js_error.code)
import scipy.stats, statsmodels.api
r.append(round(float(scipy.stats.norm.cdf(0)), 2))
RESULT = r`));
    assert.deepEqual(out, { status: "done", result: ["OSError", "ERR_ACCESS_DENIED", 0.5], error: null, warnings: [] });
  });

  test("a tool call goes through the proxy with the run's token", async () => {
    seen.length = 0;
    const out = await proxy.execute(python('RESULT = _bridge.invoke_op("resolve_entities", {"names": ["Acme"]})',
      { capabilities: ["resolve_entities"] }));
    assert.deepEqual(out, { status: "done", result: { x: 1 }, error: null, warnings: [] });
    assert.deepEqual(seen.map(({ url, auth }) => [url, auth]), [["/api/sandbox/tools/resolve_entities", "Bearer t"]]);
  });

  test("/check answers through the same backend", async () => {
    const res = await fetch(`http://127.0.0.1:${await proxy.port()}/check`, {
      method: "POST", body: JSON.stringify({ tier: "python", code: "import socket" }),
    });
    assert.deepEqual(await res.json(), { ok: false, error: "import of 'socket' is not allowed" });
  });
});

describe("node backend start-up (fail closed)", { skip }, () => {
  async function offProxy(env, message) {
    const proxy = startProxy(env);
    try {
      await waitFor(() => proxy.output().err.includes(message), 30000);
      const py = await proxy.execute(python('RESULT = "ok"'));
      return { py, err: proxy.output().err };
    } finally {
      await proxy.stop();
    }
  }

  test("AC-87: Node started without the filter turns Python off", async () => {
    const { py, err } = await offProxy({ ARP_SANDBOX_PYTHON: script('exec "$4" "${@:5}"') },
      "tier python off: kernel network filter not in effect");
    assert.equal(py.status, "failed");
    assert.ok(py.error.startsWith("tier python off: kernel network filter not in effect"), py.error);
    assert.doesNotMatch(err, /spawn tier=python/); // no worker started
  });

  test("AC-91: a missing launcher Python turns Python off with its message", async () => {
    const message = "tier python off: /nonexistent/python3 is not on PATH (needed for the network filter)";
    const { py, err } = await offProxy({ ARP_SANDBOX_PYTHON: "/nonexistent/python3" }, message);
    assert.ok(err.includes(message));
    assert.equal(py.status, "failed");
    assert.equal(py.error, message);
  });

  test("AC-93: seccomp unavailable (launcher exit 3) turns Python off with the launcher's reason", async () => {
    const { py } = await offProxy({ ARP_SANDBOX_PYTHON: script("echo 'seccomp unavailable: Operation not permitted' >&2; exit 3") },
      "tier python off: kernel network filter not in effect (");
    assert.equal(py.status, "failed");
    assert.ok(py.error.startsWith("tier python off: kernel network filter not in effect ("), py.error);
    assert.ok(py.error.includes("seccomp unavailable: Operation not permitted"), py.error);
  });

  function sandboxCopy(versions) {
    const dir = mkdtempSync(join(tmpdir(), "arp-sandbox-copy-"));
    for (const name of readdirSync(SANDBOX)) {
      if (name === "py") continue;
      cpSync(join(SANDBOX, name), join(dir, name), { recursive: true });
    }
    cpSync(PY, join(dir, "py"), { recursive: true, filter: (src) => src !== join(PY, "pyodide") });
    symlinkSync(join(PY, "pyodide"), join(dir, "py", "pyodide"));
    const pins = JSON.parse(readFileSync(join(PY, "versions.json"), "utf8"));
    writeFileSync(join(dir, "py", "versions.json"), JSON.stringify({ ...pins, ...versions }));
    return dir;
  }

  test("AC-86: a pinned Node major other than the running one stops the proxy before /health", async () => {
    const out = await startProxy({}, sandboxCopy({ node: "20" })).exited;
    assert.equal(out.code, 1);
    assert.ok(out.err.includes("does not match the pinned 20") && out.err.includes("(sandbox/py/versions.json)"), out.err);
    assert.doesNotMatch(out.out, /sandbox listening/);
  });

  test("AC-92: a Node below node_min stops the proxy before /health", async () => {
    const out = await startProxy({}, sandboxCopy({ node: "22", node_min: "22.999.0" })).exited;
    assert.equal(out.code, 1);
    assert.ok(out.err.includes("does not match the pinned 22 (>= 22.999.0)"), out.err);
    assert.doesNotMatch(out.out, /sandbox listening/);
  });
});

describe("no_net.py and fetch_pyodide.mjs", { skip }, () => {
  test("the launcher refuses sockets and signals at other processes, and empties the environment", () => {
    const res = spawnSync(PYTHON, ["-I", "-S", join(PY, "no_net.py"), process.execPath, "-e", `
      const out = { env: Object.keys(process.env) };
      try { process.kill(process.ppid, 0); out.kill = "ok"; } catch (e) { out.kill = e.code; }
      try { require("os").setPriority(process.ppid, 19); out.renice = "ok"; } catch (e) { out.renice = e.info?.code; }
      require("net").connect(9, "127.0.0.1").on("error", (e) => { out.net = e.code; console.log(JSON.stringify(out)); });`],
    { encoding: "utf8", env: { SECRET: "x" } });
    assert.equal(res.status, 0, res.stderr);
    assert.deepEqual(JSON.parse(res.stdout), { env: [], kill: "EPERM", renice: "EPERM", net: "EPERM" });
  });

  test("AC-89: fetch_pyodide.mjs vendors from a local tarball with sockets refused", () => {
    const work = mkdtempSync(join(tmpdir(), "arp-fetch-"));
    const src = join(work, "src");
    cpSync(join(PY, "pyodide"), join(src, "pyodide"), { recursive: true, dereference: true });
    const pkgPath = join(src, "pyodide", "package.json");
    const { type, ...pkg } = JSON.parse(readFileSync(pkgPath, "utf8")); // eslint-disable-line no-unused-vars
    writeFileSync(pkgPath, JSON.stringify(pkg));
    const tarball = join(work, "pyodide.tar.bz2");
    execFileSync("tar", ["-cjf", tarball, "-C", src, "pyodide"]);
    const dir = join(work, "run");
    cpSync(join(PY, "fetch_pyodide.mjs"), join(dir, "fetch_pyodide.mjs"));
    cpSync(join(PY, "versions.json"), join(dir, "versions.json"));
    const res = spawnSync(PYTHON, ["-I", "-S", join(PY, "no_net.py"), process.execPath, "fetch_pyodide.mjs", tarball],
      { cwd: dir, encoding: "utf8" });
    assert.equal(res.status, 0, res.stderr);
    const pin = JSON.parse(readFileSync(join(PY, "versions.json"), "utf8")).pyodide;
    assert.ok(res.stdout.includes(`pyodide ${pin} vendored into sandbox/py/pyodide`), res.stdout);
    assert.equal(JSON.parse(readFileSync(join(dir, "pyodide", "package.json"), "utf8")).type, "commonjs");
    assert.equal(execFileSync("find", ["pyodide", "-type", "l"], { cwd: dir, encoding: "utf8" }), "");
    assert.ok(!existsSync(join(dir, ".fetch-pyodide")));
    assert.ok(readdirSync(join(dir, "pyodide")).every((f) => lstatSync(join(dir, "pyodide", f)).isFile()));
  });
});
