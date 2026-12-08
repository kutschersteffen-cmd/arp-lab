// ARP sandbox service, the trusted Tool Proxy (specs agent-panel-code-mode Phase 4, hardened-execution-sandbox Phase 1).
// The backend calls it on ARP_SANDBOX_URL:
//   POST /check   {code, tier}                        -> {ok, error}
//   POST /execute {code, tier, token, capabilities}   -> {status: "done"|"failed"|"timeout", result, error[, breach]}
//   GET  /health                                      -> {ok: true}
// `tier` must be "python" (spec agent-catalog-python-code-mode D4). With ARP_SANDBOX_SHARED_SECRET set, /check and /execute need a matching
// X-Sandbox-Secret header (else 401). The proxy keeps the execution token; workers run in the backend named by
// ARP_SANDBOX_BACKEND (default deno; or node, for hosts without Deno; sandbox/backends/<name>.mjs) and reach tools only through the proxy.
import { createHash, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";

const isMain = process.argv[1] === fileURLToPath(import.meta.url);
const BACKEND = process.env.ARP_SANDBOX_BACKEND || "deno";
const REFUSED = {
  "gke-gvisor": "sandbox backend gke-gvisor is not built yet; use deno",
  "cloud-run-jobs": "sandbox backend cloud-run-jobs is not built yet; use deno",
  "cloudflare-sandbox": "sandbox backend cloudflare-sandbox is reserved; no decision to send data to a third party",
};
const refusal = ["deno", "node"].includes(BACKEND) ? null : (REFUSED[BACKEND] ?? `unknown sandbox backend ${BACKEND}; use deno`);
if (refusal && isMain) {
  console.error(refusal);
  process.exit(1);
}
if (refusal) throw new Error(refusal);
const backend = await import(`./backends/${BACKEND}.mjs`);

const BODY_LIMIT = 1 << 20;
const MAX_PARALLEL = process.env.ARP_SANDBOX_MAX_PARALLEL || "4";
if (!/^[1-9][0-9]*$/.test(MAX_PARALLEL)) {
  console.error("ARP_SANDBOX_MAX_PARALLEL must be a whole number of at least 1");
  process.exit(1);
}
let running = 0; // /execute requests in progress
const SECRET = process.env.ARP_SANDBOX_SHARED_SECRET || "";

function digest(value) {
  return createHash("sha256").update(String(value)).digest();
}

// Constant time: both sides are hashed to the same length before the compare.
export function secretMatches(header, secret = SECRET) {
  if (!secret) return true;
  return typeof header === "string" && timingSafeEqual(digest(header), digest(secret));
}

const WRONG_TIER = 'tier must be "python"';

export async function check({ code, tier } = {}) {
  return tier === "python" ? backend.checkPython(code) : { ok: false, error: WRONG_TIER };
}

export async function execute(request = {}) {
  return request.tier === "python" ? backend.dispatch(request) : { status: "failed", result: null, error: WRONG_TIER };
}

async function readJson(req) {
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > BODY_LIMIT) throw new Error("body too large");
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}

function send(res, status, body) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
}

export function createSandboxServer() {
  return createServer(async (req, res) => {
    try {
      if (req.method === "GET" && req.url === "/health") return send(res, 200, { ok: true });
      if (req.method !== "POST" || !["/check", "/execute"].includes(req.url)) return send(res, 404, { detail: "not found" });
      if (!secretMatches(req.headers["x-sandbox-secret"])) {
        for await (const _ of req); // read and discard the body
        return send(res, 401, { detail: "missing or wrong X-Sandbox-Secret" });
      }
      const body = (await readJson(req)) ?? {};
      if (req.url === "/check") return send(res, 200, await check(body));
      if (body.tier !== "python") return send(res, 200, await execute(body)); // before the busy check: nothing runs
      if (running >= Number(MAX_PARALLEL)) {
        return send(res, 429, { detail: `sandbox busy: ${MAX_PARALLEL} of ${MAX_PARALLEL} executions running` });
      }
      running++;
      try {
        return send(res, 200, await execute(body));
      } finally {
        running--;
      }
    } catch (err) {
      return send(res, 400, { detail: err.message });
    }
  });
}

if (isMain && backend.pythonProblem?.fatal) {  // before /health answers
  console.error(backend.pythonProblem.message);
  process.exit(1);
}
if (isMain && backend.pythonProblem) console.error(backend.pythonProblem.message);

if (isMain) {
  const port = Number(process.env.ARP_SANDBOX_PORT ?? 8790);
  const host = process.env.ARP_SANDBOX_HOST || "127.0.0.1";
  if (backend.rssMb("self") === null) {
    console.error("memory limit off: cannot read process memory on this system, so ARP_SANDBOX_PY_MEMORY_MB is not enforced");
  }
  const shutdown = () => {  // e2e_stack.sh down: no worker outlives the proxy
    backend.stop();
    process.exit(0);
  };
  process.on("SIGTERM", shutdown);
  process.on("SIGINT", shutdown);
  const server = createSandboxServer().listen(port, host, () => {
    console.log(`sandbox listening on ${host}:${port}`);
    // The warm workers (node: after its network self-test against this port); a failure shows up again in a run.
    backend.start({ port: server.address().port });
  });
}
