// Tier B worker (spec hardened-execution-sandbox, Phase 2.1): Python in Pyodide inside a Deno process that the proxy
// starts with no permission but reading the vendored Pyodide directory. It loads Pyodide and the 5 packages, says
// {"type":"ready"} on stdout, then reads one job line {harness, sdk, code} from stdin, runs it and writes one
// {"type":"result", ...} line. Tool calls go out as {"type":"call", op, args} lines and their answers come back as
// {"status", "body"} lines on stdin. The proxy discards the process after that one job.
// With the argument `check` it loads no packages and runs no code: it answers each {code} line with the pre-check's
// {ok, error}, so the proxy's /check needs no fresh interpreter per call.
import { createRequire } from "node:module";

import { loadPyodide } from "./pyodide/pyodide.mjs";

const PACKAGES = ["numpy", "pandas", "scipy", "statsmodels", "pydantic"];
const enc = new TextEncoder();
const dec = new TextDecoder();
let pending = new Uint8Array(0);

function send(msg: unknown): void {
  const bytes = enc.encode(JSON.stringify(msg) + "\n");
  for (let off = 0; off < bytes.length;) off += Deno.stdout.writeSync(bytes.subarray(off));
}

function readLine(): string {  // synchronous, so Python's tool calls block like ordinary function calls
  const chunk = new Uint8Array(65536);
  for (;;) {
    const nl = pending.indexOf(10);
    if (nl >= 0) {
      const line = dec.decode(pending.subarray(0, nl));
      pending = pending.slice(nl + 1);
      return line;
    }
    const n = Deno.stdin.readSync(chunk);
    if (n === null) throw new Error("stdin closed");
    const next = new Uint8Array(pending.length + n);
    next.set(pending);
    next.set(chunk.subarray(0, n), pending.length);
    pending = next;
  }
}

const indexURL = new URL("./pyodide/", import.meta.url).pathname;
// pyodide.asm.js is Emscripten's Node build: loaded from a local file (not `npm:`) it finds no CommonJS `require` or
// `__dirname`, so they are provided here (Node built-ins only; Deno's permissions still apply to every call).
const nodeRequire = createRequire(import.meta.url);
Object.assign(globalThis, {
  require(name: string) {
    if (/^(node:)?(child_process|ws)$/.test(name)) throw new Error(`module ${name} is not available in the sandbox`);
    return nodeRequire(name);
  },
  __dirname: indexURL.replace(/\/$/, ""),
  __filename: `${indexURL}pyodide.asm.js`,
});
const pyodide = await loadPyodide({ indexURL, packageCacheDir: indexURL, stdout: () => {}, stderr: () => {},
  env: { HOME: "/home/pyodide", _: "runner.ts" } });
if (Deno.args[0] === "check") {
  send({ type: "ready" });
  const harness = JSON.parse(readLine()).harness;
  pyodide.runPython(harness);
  const check = pyodide.globals.get("_arp_check");
  for (;;) send({ type: "check", ...JSON.parse(check(JSON.parse(readLine()).code)) });
}
await pyodide.loadPackage(PACKAGES, { messageCallback: () => {}, errorCallback: () => {} });
pyodide.runPython("import numpy, pandas, scipy.stats, pydantic");
send({ type: "ready" });

// FFI is refused by the permission set anyway; without the function, code cannot even try it.
Reflect.deleteProperty(Deno, "dlopen");
const job = JSON.parse(readLine());
pyodide.registerJsModule("_arp_bridge_js", {
  invoke(op: string, argsJson: string): string {
    send({ type: "call", op, args: JSON.parse(argsJson) });
    return readLine();
  },
});
pyodide.runPython(job.harness);
const out = await pyodide.globals.get("_arp_run")(job.sdk, job.code);
send({ type: "result", ...JSON.parse(out) });
