// Tier B worker for the `node` backend (spec hardened-execution-sandbox, Phase 1.3): the Node counterpart of runner.ts,
// with the same JSON-lines protocol on stdin/stdout. The proxy starts it through no_net.py (seccomp: no sockets, no
// signals at other processes) as `node --permission --allow-fs-read=<pyodide> --allow-fs-read=<this file>`, so it
// can read only the vendored Pyodide and itself, and spawns no process, thread, addon or WASI instance.
// Modes: none (one job), `check` (the pre-check loop), `selftest <port>` (proves the network filter; no Pyodide).
import fs from "node:fs";
import os from "node:os";
import { fileURLToPath } from "node:url";

const [mode, port] = process.argv.slice(2);

function send(msg) {
  const bytes = Buffer.from(JSON.stringify(msg) + "\n");
  for (let off = 0; off < bytes.length;) off += fs.writeSync(1, bytes, off);
}

if (mode === "selftest") {
  // Only {"selftest": "EPERM"} passes: the kernel refused the socket before any packet left.
  const net = await import("node:net");
  const sock = net.connect(Number(port), "127.0.0.1");
  const outcome = await new Promise((resolve) => {
    sock.on("connect", () => resolve("ok"));
    sock.on("error", (err) => resolve(err.code ?? err.name));
  });
  sock.destroy();
  send({ selftest: outcome });
  process.exit(0);
}

// Under Node 22 every loaded side module keeps its own copy of the wasm function table in V8's heap, so scipy and
// statsmodels (~380 MB of it) are loaded only when a run imports them; the warm worker stays near 340 MB.
const PACKAGES = ["numpy", "pandas", "pydantic"];
let pending = Buffer.alloc(0);
const chunk = Buffer.alloc(65536);
const pause = new Int32Array(new SharedArrayBuffer(4));

function readLine() {  // synchronous, so Python's tool calls block like ordinary function calls
  for (;;) {
    const nl = pending.indexOf(10);
    if (nl >= 0) {
      const line = pending.subarray(0, nl).toString("utf8");
      pending = pending.subarray(nl + 1);
      return line;
    }
    let n;
    try {
      n = fs.readSync(0, chunk, 0, chunk.length, null);
    } catch (err) {
      if (err.code !== "EAGAIN") throw err;
      Atomics.wait(pause, 0, 0, 5); // a non-blocking stdin: wait a moment and read again
      continue;
    }
    if (n === 0) throw new Error("stdin closed");
    pending = Buffer.concat([pending, chunk.subarray(0, n)]);
  }
}

// Pyodide's NODEFS.staticInit asks process.binding for "constants", which the permission model refuses; every other
// name stays refused.
process.binding = (name) => {
  if (name === "constants") return { fs: fs.constants, os: os.constants };
  const err = new Error(`process.binding("${name}") is not available in the sandbox`);
  err.code = "ERR_ACCESS_DENIED";
  throw err;
};

const indexURL = fileURLToPath(new URL("./pyodide/", import.meta.url));
const { loadPyodide } = await import("./pyodide/pyodide.mjs");
const pyodide = await loadPyodide({ indexURL, packageCacheDir: indexURL, stdout: () => {}, stderr: () => {},
  env: { HOME: "/home/pyodide", _: "runner.mjs" } });
if (mode === "check") {
  send({ type: "ready" });
  const harness = JSON.parse(readLine()).harness;
  pyodide.runPython(harness);
  const check = pyodide.globals.get("_arp_check");
  for (;;) send({ type: "check", ...JSON.parse(check(JSON.parse(readLine()).code)) });
}
await pyodide.loadPackage(PACKAGES, { messageCallback: () => {}, errorCallback: () => {} });
pyodide.runPython("import numpy, pandas, pydantic");
send({ type: "ready" });

const job = JSON.parse(readLine());
pyodide.registerJsModule("_arp_bridge_js", {
  invoke(op, argsJson) {
    send({ type: "call", op, args: JSON.parse(argsJson) });
    return readLine();
  },
});
pyodide.runPython(job.harness);
// A run that names scipy or statsmodels anywhere (an import statement or importlib) gets them loaded first.
const lazy = ["scipy", "statsmodels"].filter((name) => job.code.includes(name));
if (lazy.length) await pyodide.loadPackage(lazy, { messageCallback: () => {}, errorCallback: () => {} });
const out = await pyodide.globals.get("_arp_run")(job.sdk, job.code);
send({ type: "result", ...JSON.parse(out) });
process.exit(0);
