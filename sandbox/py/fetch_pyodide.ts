// `deno task fetch-pyodide` (spec hardened-execution-sandbox, Phase 1.2): vendors the pinned Pyodide into
// sandbox/py/pyodide/ with the wheels of numpy, pandas, scipy, statsmodels, pydantic and their dependencies, so a run
// never downloads anything. Needs network; e2e_stack.sh and the image build run it, the runner never does.
// Does nothing when pyodide/ already holds the pinned version.

const PACKAGES = ["numpy", "pandas", "scipy", "statsmodels", "pydantic"];
const CORE = ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "package.json"];
const OUT = "pyodide";
const TMP = ".fetch-pyodide";

type Lock = { packages: Record<string, { file_name: string; depends: string[] }> };

const pin: string = JSON.parse(await Deno.readTextFile("versions.json")).pyodide;

function norm(name: string): string {
  return name.toLowerCase().replace(/[-_.]+/g, "-");
}

export function closure(lock: Lock, roots: string[]): string[] {
  const byName = new Map(Object.keys(lock.packages).map((k) => [norm(k), k]));
  const seen = new Set<string>();
  const todo = [...roots];
  while (todo.length) {
    const key = byName.get(norm(todo.pop()!));
    if (key === undefined) throw new Error(`package not in pyodide-lock.json: ${todo}`);
    if (seen.has(key)) continue;
    seen.add(key);
    todo.push(...lock.packages[key].depends);
  }
  return [...seen].sort().map((k) => lock.packages[k].file_name);
}

async function installed(): Promise<boolean> {
  try {
    const version = JSON.parse(await Deno.readTextFile(`${OUT}/package.json`)).version;
    if (version !== pin) return false;
    const lock: Lock = JSON.parse(await Deno.readTextFile(`${OUT}/pyodide-lock.json`));
    for (const f of [...CORE, ...closure(lock, PACKAGES)]) await Deno.stat(`${OUT}/${f}`);
    return true;
  } catch {
    return false;
  }
}

if (import.meta.main) {
  if (await installed()) {
    console.log(`pyodide ${pin} already in sandbox/py/${OUT}`);
    Deno.exit(0);
  }
  await Deno.remove(TMP, { recursive: true }).catch(() => {});
  await Deno.mkdir(TMP, { recursive: true });
  const url = `https://github.com/pyodide/pyodide/releases/download/${pin}/pyodide-${pin}.tar.bz2`;
  console.log(`downloading ${url}`);
  const res = await fetch(url);
  if (!res.ok || !res.body) throw new Error(`${url} answered HTTP ${res.status}`);
  await res.body.pipeTo((await Deno.open(`${TMP}/pyodide.tar.bz2`, { write: true, create: true })).writable);
  // A clean env: Deno refuses to pass an inherited LD_LIBRARY_PATH (setup-python sets one) under a scoped --allow-run.
  const tar = await new Deno.Command("tar", {
    args: ["-xjf", "pyodide.tar.bz2"], cwd: TMP, clearEnv: true, env: { PATH: "/usr/bin:/bin" },
  }).output();
  if (!tar.success) throw new Error(`tar failed: ${new TextDecoder().decode(tar.stderr)}`);
  const lock: Lock = JSON.parse(await Deno.readTextFile(`${TMP}/pyodide/pyodide-lock.json`));
  await Deno.remove(OUT, { recursive: true }).catch(() => {});
  await Deno.mkdir(OUT);
  for (const f of [...CORE, ...closure(lock, PACKAGES)]) await Deno.copyFile(`${TMP}/pyodide/${f}`, `${OUT}/${f}`);
  // Deno loads pyodide.asm.js (Emscripten's CommonJS build) from a local file only when its package.json says so.
  const pkg = JSON.parse(await Deno.readTextFile(`${OUT}/package.json`));
  await Deno.writeTextFile(`${OUT}/package.json`, JSON.stringify({ ...pkg, type: "commonjs" }, null, 2));
  await Deno.remove(TMP, { recursive: true });
  console.log(`pyodide ${pin} vendored into sandbox/py/${OUT}`);
}
