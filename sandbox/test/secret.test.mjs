// node --test: X-Sandbox-Secret on /check and /execute (spec agent-semantic-layer-ontology D16, AC-32).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const PORT = 8791;
let proc;

before(async () => {
  proc = spawn("node", ["server.mjs"], {
    cwd: fileURLToPath(new URL("..", import.meta.url)),
    env: { PATH: process.env.PATH, ARP_SANDBOX_PORT: String(PORT), ARP_SANDBOX_SHARED_SECRET: "s3" },
    stdio: "ignore",
  });
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(`http://127.0.0.1:${PORT}/health`)).ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("sandbox did not start");
});

after(() => proc.kill());

const post = (path, headers) => fetch(`http://127.0.0.1:${PORT}${path}`, {
  method: "POST", headers: { "content-type": "application/json", ...headers },
  body: JSON.stringify({ code: "RESULT = 1", tier: "js", token: "t", capabilities: [] }),
});

test("/execute needs the shared secret", async () => {
  assert.equal((await post("/execute", {})).status, 401);
  assert.equal((await post("/execute", { "x-sandbox-secret": "wrong" })).status, 401);
  const ok = await post("/execute", { "x-sandbox-secret": "s3" });
  assert.equal(ok.status, 200);
  assert.deepEqual(await ok.json(), { status: "failed", result: null, error: 'tier must be "python"' }); // past the secret
});

test("/check needs it too; /health does not", async () => {
  assert.equal((await post("/check", {})).status, 401);
  assert.equal((await post("/check", { "x-sandbox-secret": "s3" })).status, 200);
  assert.equal((await fetch(`http://127.0.0.1:${PORT}/health`)).status, 200);
});
