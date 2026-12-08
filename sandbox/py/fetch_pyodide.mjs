// `node fetch_pyodide.mjs` (spec hardened-execution-sandbox, Phase 1.3): what `deno task fetch-pyodide` does, for hosts
// without Deno. Vendors the pinned Pyodide into sandbox/py/pyodide/ with the wheels of numpy, pandas, scipy,
// statsmodels, pydantic and their dependencies. Does nothing when pyodide/ already holds the pinned version.
// ARP_PYODIDE_SOURCE (or the first argument, which no_net.py's empty environment cannot drop), a local .tar.bz2 path
// or an https:// URL (an Artifactory mirror), replaces the GitHub release URL; a local path makes no network
// request. Behind a proxy, download the tarball first and pass its path.
// No npm dependency; tar runs with stdio "ignore" (under no_net.py socketpair is refused, and Node's child pipes are
// socket pairs).
import { spawnSync } from "node:child_process";
import { copyFileSync, createWriteStream, existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

const PACKAGES = ["numpy", "pandas", "scipy", "statsmodels", "pydantic"];
const CORE = ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "package.json"];
const OUT = "pyodide";
const TMP = ".fetch-pyodide";

const pin = JSON.parse(readFileSync("versions.json", "utf8")).pyodide;
const readJson = (path) => JSON.parse(readFileSync(path, "utf8"));
const norm = (name) => name.toLowerCase().replace(/[-_.]+/g, "-");

export function closure(lock, roots) {
  const byName = new Map(Object.keys(lock.packages).map((k) => [norm(k), k]));
  const seen = new Set();
  const todo = [...roots];
  while (todo.length) {
    const name = todo.pop();
    const key = byName.get(norm(name));
    if (key === undefined) throw new Error(`package not in pyodide-lock.json: ${name}`);
    if (seen.has(key)) continue;
    seen.add(key);
    todo.push(...lock.packages[key].depends);
  }
  return [...seen].sort().map((k) => lock.packages[k].file_name);
}

function installed() {
  try {
    if (readJson(`${OUT}/package.json`).version !== pin) return false;
    for (const f of [...CORE, ...closure(readJson(`${OUT}/pyodide-lock.json`), PACKAGES)]) statSync(`${OUT}/${f}`);
    return true;
  } catch {
    return false;
  }
}

async function download(source, target) {
  if (!source.startsWith("https://")) {
    copyFileSync(resolve(source), target);
    return;
  }
  console.log(`downloading ${source}`);
  const res = await fetch(source);
  if (!res.ok || !res.body) throw new Error(`${source} answered HTTP ${res.status}`);
  await pipeline(Readable.fromWeb(res.body), createWriteStream(target));
}

if (installed()) {
  console.log(`pyodide ${pin} already in sandbox/py/${OUT}`);
  process.exit(0);
}
rmSync(TMP, { recursive: true, force: true });
mkdirSync(TMP, { recursive: true });
const source = process.argv[2] || process.env.ARP_PYODIDE_SOURCE
  || `https://github.com/pyodide/pyodide/releases/download/${pin}/pyodide-${pin}.tar.bz2`;
await download(source, `${TMP}/pyodide.tar.bz2`);
// The worker-free environment may have no PATH: name tar directly, and give it one for bzip2.
const tarBin = ["/usr/bin/tar", "/bin/tar"].find(existsSync) ?? "tar";
const tar = spawnSync(tarBin, ["-xjf", "pyodide.tar.bz2"], { cwd: TMP, stdio: "ignore", env: { PATH: "/usr/bin:/bin" } });
if (tar.status !== 0) throw new Error(`tar failed (${tar.error?.message ?? `exit ${tar.status ?? tar.signal}`})`);
const lock = readJson(`${TMP}/pyodide/pyodide-lock.json`);
rmSync(OUT, { recursive: true, force: true });
mkdirSync(OUT);
// copyFileSync follows a symlink, so the output holds regular files only.
for (const f of [...CORE, ...closure(lock, PACKAGES)]) copyFileSync(`${TMP}/pyodide/${f}`, `${OUT}/${f}`);
// Pyodide's pyodide.asm.js is Emscripten's CommonJS build; its package.json says so.
writeFileSync(`${OUT}/package.json`, JSON.stringify({ ...readJson(`${OUT}/package.json`), type: "commonjs" }, null, 2));
rmSync(TMP, { recursive: true, force: true });
console.log(`pyodide ${pin} vendored into sandbox/py/${OUT}`);
