# Sandbox deployment

How the exploration sandbox (`sandbox/`) is built and run. Specs: `docs/superpowers/specs/2026-11-28-hardened-execution-sandbox.md`, and
`2026-12-05-agent-catalog-python-code-mode.md`, after which code mode is Python only (no JavaScript, no `workerd`).
No step needs a Docker daemon, Docker Compose or `/var/run/docker.sock`.

## Pieces

- **The proxy**, `sandbox/server.mjs` (Node 22, trusted). Listens on `127.0.0.1:8790` (`ARP_SANDBOX_PORT`,
  `ARP_SANDBOX_HOST`), answers `POST /check`, `POST /execute` and `GET /health`, and needs `X-Sandbox-Secret` equal to
  `ARP_SANDBOX_SHARED_SECRET` on the first two. It holds each run's execution token, checks every tool call against the
  run's operation list and relays allowed calls to `ARP_API_URL` (default `http://127.0.0.1:8000`) at
  `/api/sandbox/tools/<op_id>` with the token.
- **The backend**, `sandbox/backends/<ARP_SANDBOX_BACKEND>.mjs`, which runs the workers. Its interface is `start()`,
  `dispatch(request)`, `runtime()`, `stop()`. Built: `deno` (the default) and `node` (no Deno, see below).
- **Python (`tier="python"`, the only tier)**: Pyodide inside one Deno process per run (`sandbox/py/runner.ts`, Python part
  `sandbox/py/harness.py`, Node side `sandbox/py/tier_b.mjs`), started as
  `deno run --no-prompt --cached-only --allow-read=<repo>/sandbox/py/pyodide --v8-flags=--max-old-space-size=256
  sandbox/py/runner.ts` in an empty temporary directory. Its environment holds only `PATH=/usr/bin:/bin` (no secret;
  without it Deno cannot resolve a command name and fails before its permission check). No network, env, write, run,
  FFI or sys permission, and `Deno.dlopen` is removed before user code runs. The proxy sends `harness.py`, the
  generated `am_sdk.py` (the `/execute` body's `sdk`) and the code as one JSON line on stdin; each
  `_bridge.invoke_op(op, args)` / `am_sdk.<op>(...)` call comes back as a JSON line on stdout, goes through the proxy's
  relay (it refuses operations outside the run's list) and is answered on stdin. The code assigns its answer to `RESULT` (DataFrame to records, numpy to
  Python, dates to ISO strings, NaN/Inf to `null` with the warning `non_finite_values_coerced_to_null`), at most 2 MB
  (`output exceeds 2 MB`) and, for a single run, 256 KB (`result exceeds 256 KB`); stdout is kept up to 32 KB.
  A pre-check refuses more than 500 lines, code that does not parse, and imports of `ctypes`, `cffi`, `subprocess`,
  `socket`, `ssl`, `http`, `urllib`, `requests`, `httpx`, `multiprocessing`, `js`, `pyodide.ffi` and calls of
  `os.system`/`os.popen` (`import of '<module>' is not allowed`); it is hygiene, the permission set is the boundary.
  The proxy keeps one warm process with Pyodide and the 5 packages loaded (about 650-700 MB RSS); a run takes it and a
  new one starts. `/check` with `tier="python"` runs the pre-check in a long-lived process that runs no code.

`/check` and `/execute` answer any other `tier`, or none, with HTTP 200 and `tier must be "python"` (`{status: "failed",
error}` and `{ok: false, error}`), after the secret check and before the busy check. The proxy logs each worker start to
stderr as `spawn tier=<tier> argv=<json>`. On `SIGTERM` or `SIGINT` it stops its
workers and exits 0.

## Backend names

| `ARP_SANDBOX_BACKEND` | Result |
|---|---|
| `deno` (default) | Built: Deno + Pyodide, as child processes of the proxy. |
| `node` | Built: Pyodide under Node 22 behind a seccomp launcher. See "Backend `node` (no Deno)". |
| `gke-gvisor` | Exits 1: `sandbox backend gke-gvisor is not built yet; use deno`. Planned: GKE Sandbox (`runtimeClassName: gvisor`) for native or heavy packages. |
| `cloud-run-jobs` | Exits 1: `sandbox backend cloud-run-jobs is not built yet; use deno`. Planned: one Cloud Run job per run. |
| `cloudflare-sandbox` | Exits 1: `sandbox backend cloudflare-sandbox is reserved; no decision to send data to a third party`. |

The optional production backends get their own spec.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `ARP_SANDBOX_MAX_PARALLEL` | 4 | Concurrent `/execute` requests; more get HTTP 429. |
| `ARP_SANDBOX_PY_WALL_MS` | 60000 | Wall time of a run, then `SIGKILL` and `execution exceeded <n> s`. |
| `ARP_SANDBOX_PY_MEMORY_MB` | 1024 | RSS limit of a run, read every 100 ms (`/proc/<pid>/status`, else `ps -o rss=`), then `SIGKILL` and `execution exceeded the <n> MB memory limit`; a `MemoryError` reads the same. |
| `ARP_SANDBOX_DENO` | `deno` on `PATH` | Path to `deno`. |
| `ARP_SANDBOX_PYTHON` | `python3` on `PATH` | Backend `node`: the Python that runs the `no_net.py` launcher. |
| `ARP_SANDBOX_SHARED_SECRET` | none | Required by the API with `ARP_AUTH_MODE=local`; the API sends it as `X-Sandbox-Secret`. |

## Running it locally

`bash backend/scripts/e2e_stack.sh up` needs `deno` 2.x on `PATH` (else it exits 1 with
`deno 2.x is required for the sandbox (ARP_SANDBOX_BACKEND=deno)`), runs `deno task fetch-pyodide`, then starts the proxy with a fresh random secret (written to
`$TMPDIR/arp-e2e/sandbox_secret`, reused by `restart-api`), and `down` stops it and its workers. By hand:

```
(cd sandbox/py && deno task fetch-pyodide)   # once; needs network, about 400 MB download, 45 MB kept
cd sandbox && ARP_SANDBOX_SHARED_SECRET=... node server.mjs   # no npm install: the proxy has no npm dependencies
```

Without `deno` on `PATH`, or without the vendored Pyodide, the proxy still starts; it logs `tier python off: ...` and
answers every run with that message.

## Backend `node` (no Deno)

For hosts that have Node 22 but no Deno (spec Phase 1.3, D12). Set `ARP_SANDBOX_BACKEND=node` for the proxy;
everything except the worker process is the same as `deno`.

**Requirements:** Linux on x86_64 or aarch64 with seccomp (no root needed), Node 22 at or above 22.13.1
(`node` and `node_min` in `sandbox/py/versions.json`; another major or an older 22.x stops the proxy with
`node <found> does not match the pinned 22 (>= 22.13.1) (sandbox/py/versions.json)`), and `python3`
(`ARP_SANDBOX_PYTHON`, default `python3`, resolved on `PATH` at startup).

**Worker:** `<python> -I -S sandbox/py/no_net.py <node> --permission --allow-fs-read=<repo>/sandbox/py/pyodide
--allow-fs-read=<repo>/sandbox/py/runner.mjs --max-old-space-size=768 sandbox/py/runner.mjs`, started with an empty
environment. Node's permission model refuses file writes, reads outside those two paths, child processes, worker
threads, addons, WASI and the inspector, but it has no network permission. `no_net.py` (stdlib `ctypes`) therefore
installs a seccomp filter first that answers `EPERM` to `socket`, `socketpair`, `io_uring_setup` and to signals or
tracing aimed at other processes, then `execve`s Node with an empty environment. The warm worker preloads `numpy`,
`pandas` and `pydantic` (about 340-420 MB RSS); a run whose code names `scipy` or `statsmodels` gets them loaded first
(a few seconds, up to about 900 MB), since under Node 22 each loaded side module keeps its own copy of the wasm
function table in V8's heap.

**Fail closed:** at start the proxy runs the worker command line once as `runner.mjs selftest <port>`, which tries a
socket to the proxy's own port. Only `EPERM` turns Tier B on (`tier python ready (backend=node)` once the warm worker
is loaded). Otherwise, or when `python3` is missing, Python is off and runs answer
`tier python off: kernel network filter not in effect (<reason>)` or
`tier python off: <python> is not on PATH (needed for the network filter)`.

**Vendoring Pyodide without Deno:** `node fetch_pyodide.mjs` in `sandbox/py` does what `deno task fetch-pyodide` does.
To use a mirror, give the tarball (the release's `pyodide-0.29.3.tar.bz2`, top-level `pyodide/`) as the first
argument or in `ARP_PYODIDE_SOURCE`: a local path makes no network request, an `https://` URL (Artifactory) is
downloaded with Node's `fetch`, which does not use `HTTPS_PROXY`; behind a proxy download it first:

```
(cd sandbox/py && node fetch_pyodide.mjs /path/to/pyodide-0.29.3.tar.bz2)
cd sandbox && ARP_SANDBOX_BACKEND=node ARP_SANDBOX_SHARED_SECRET=... node server.mjs
```

`ARP_SANDBOX_BACKEND=node bash backend/scripts/e2e_stack.sh up` needs no `deno`: it vendors Pyodide with
`node fetch_pyodide.mjs` (passing `ARP_PYODIDE_SOURCE` on) and starts the proxy with the `node` backend, passing
`ARP_SANDBOX_PYTHON` through when it is set. Tests: `ARP_SANDBOX_BACKEND=node ARP_SANDBOX_PYTHON=/usr/bin/python3
node --test test/node*.test.mjs` in `sandbox/`; under plain `npm test` they skip. `npm test` also needs `deno` and the vendored Pyodide for `test/python.test.mjs`.

## Building the image with BuildKit

`sandbox/Dockerfile` (Node 22, Deno from `denoland/deno:bin-<pin>`, and Pyodide vendored at build time)
builds with BuildKit alone:

```
docker buildx build -t arp-sandbox sandbox/          # buildx with a remote or container-less builder
buildctl build --frontend dockerfile.v0 --local context=sandbox --local dockerfile=sandbox \
  --output type=image,name=arp-sandbox                # plain buildkitd
```

Running the image needs a container runtime only where it is deployed (for example GKE or Cloud Run); dev and CI run
the proxy directly as above. `docker-compose.yml` keeps its `sandbox` service for hosts that do have Docker.

## Pins

`sandbox/py/versions.json` pins Deno `2.5.6` and Pyodide `0.29.3` (its lock has `statsmodels`). At startup the proxy
compares `deno --version` and the vendored `sandbox/py/pyodide/package.json` with them and exits 1 before `/health`
answers on a mismatch: `deno <found> does not match the pinned <pin> (sandbox/py/versions.json)`, or the same for
`pyodide`. The Pyodide version is read from `package.json` because `pyodide-lock.json`'s `info.version` reads
`0.28.0.dev0` in the 0.29.3 release. `deno task fetch-pyodide` (`sandbox/py/fetch_pyodide.ts`) downloads the pinned
release from GitHub and keeps only the core files and the wheels of `numpy`, `pandas`, `scipy`, `statsmodels`,
`pydantic` and their dependencies, and marks the vendored `package.json` `"type": "commonjs"` so Deno can load
`pyodide.asm.js` from a local file. To move a pin, change `versions.json`, the `deno-version` of `denoland/setup-deno`
in `.github/workflows/ci.yml` and `holdout.yml`, and the `denoland/deno:bin-<pin>` stage in `sandbox/Dockerfile`.
