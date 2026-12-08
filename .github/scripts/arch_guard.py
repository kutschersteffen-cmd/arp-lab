"""Architecture & import-graph guard for backend/arp/.

Enforces two invariants with a shrinking allowlist (.github/arch_allowlist.json)
that reaches zero by PR 5 of the modular-monolith refactoring:

1. Strict layer DAG & domain isolation:
   - Entrypoints (api, cli, worker, __main__) -> anything, except worker -> api
   - runtime -> domains / platform / core / legacy (never entrypoints)
   - domains / legacy -> platform / core / legacy (never entrypoints or runtime)
   - platform -> platform / core (never domains, legacy, runtime, entrypoints)
   - core -> core only
   - domains.<A> -> domains.<B> ONLY via domains.<B>.public (never internals)

2. Domain isolation for legacy packages (LEGACY_DOMAINS below):
   - Every top-level legacy package is mapped to one bounded context or to the
     shared kernel; an unmapped package fails the guard.
   - A package of domain A (or of the shared kernel) importing a package of domain B is a cross-domain
     edge. It must go through arp.domains.<B>.public. The edges that already
     existed are listed in .github/arch_domain_baseline.json, a ratchet that
     only shrinks: a new edge fails, and so does a fixed edge still listed
     (prune it with --prune-domain-baseline). --strict does not waive it.

3. No new circular dependencies:
   - Neither at the module level nor at the logical package level (Tarjan SCCs).

4. No new imports of compatibility shims:
   - Each file in .github/arch_shims/<shim>.txt names a shim module, its canonical
     module(s) and the files that still import it. Any other file under backend/
     (arp, tests, scripts, migrations) that imports the shim, or names it in a string
     such as a mock.patch target, fails. This baseline applies in --strict too; it
     only shrinks, and --strict also fails on entries that no longer import the shim.

Any violation already present in the allowlist is permitted temporarily so the
guard can land immediately; ANY new violation fails CI. Deleting or fixing
allowlisted edges always passes and reports how many entries can be pruned.

Usage:
    python3 .github/scripts/arch_guard.py                   # check against allowlist
    python3 .github/scripts/arch_guard.py --strict          # demand zero violations
    python3 .github/scripts/arch_guard.py --update-allowlist
    python3 .github/scripts/arch_guard.py --prune-domain-baseline
    python3 .github/scripts/arch_guard.py --selftest
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACKAGE_ROOT = REPO_ROOT / "backend" / "arp"
DEFAULT_ALLOWLIST = REPO_ROOT / ".github" / "arch_allowlist.json"
DEFAULT_DOMAIN_BASELINE = REPO_ROOT / ".github" / "arch_domain_baseline.json"
DEFAULT_SHIM_DIR = REPO_ROOT / ".github" / "arch_shims"
SHIM_SCAN_DIRS = ("arp", "tests", "scripts", "migrations")

ENTRYPOINT_SUBPACKAGES = frozenset({"api", "cli", "worker", "__main__"})

# Legacy top-level package (or module) -> bounded context, or SHARED for the
# shared kernel any domain may import. Keep in sync with arp.domains.DOMAINS and
# docs/adr/0002-legacy-packages-mapped-to-domains.md.
SHARED = "shared"
LEGACY_DOMAINS: dict[str, str] = {
    # argus: document extraction, review and XBRL facts
    "argus": "argus",
    "checks": "argus",
    "extraction": "argus",
    "planning": "argus",
    "presets": "argus",
    "review": "argus",
    "universe_workbench": "argus",
    "walkthrough": "argus",
    "xbrl_pipeline": "argus",
    # rd_lab: theme research, emerging themes, research desk
    "agents": "rd_lab",
    "company_graph": "rd_lab",
    "emerging_themes": "rd_lab",
    "research": "rd_lab",
    "research_desk": "rd_lab",
    "risk_view": "rd_lab",
    "text_clustering": "rd_lab",
    "themes": "rd_lab",
    "universe_narrow": "rd_lab",
    # stewardiq: stewardship, RFPs
    "refine": "stewardiq",
    "rfp": "stewardiq",
    "stewardship": "stewardiq",
    # transition: transition barrier, alignment and plan data
    "transition_alignment": "transition",
    "transition_barrier": "transition",
    "transition_data": "transition",
    "transition_plan": "transition",
    # data_hub: holdings, portfolios, published facts, data search
    "catalog": "data_hub",
    "holdings": "data_hub",
    "portfolio": "data_hub",
    "publish": "data_hub",
    "showcase": "data_hub",
    "smart_search": "data_hub",
    # shared kernel: infrastructure and cross-cutting features
    "agent": SHARED,
    "analyst": SHARED,
    "agent_board": SHARED,
    "analyst": SHARED,
    "ask": SHARED,
    "compute": SHARED,
    "compute_client": SHARED,
    "config": SHARED,
    "data": SHARED,
    "db": SHARED,
    "discovery": SHARED,
    "errors": SHARED,
    "golden_set": SHARED,
    "grounding": SHARED,
    "ingestion": SHARED,
    "job_runtime": SHARED,
    "llm": SHARED,
    "models": SHARED,
    "net_safety": SHARED,
    "normalise": SHARED,
    "orchestration": SHARED,
    "preflight": SHARED,
    "reporting": SHARED,
    "retention": SHARED,
    "retrieval": SHARED,
    "scale": SHARED,
    "schemas": SHARED,
    "standins": SHARED,
    "storage": SHARED,
    "universe": SHARED,
}


@dataclass(frozen=True)
class AnalysisResult:
    module_count: int
    layer_violations: list[str]
    cross_domain_edges: list[str]
    unmapped_packages: list[str]
    module_cycle_edges: list[str]
    package_cycle_edges: list[str]
    module_scc_sizes: list[int]
    package_scc_sizes: list[int]


def discover_modules(package_root: Path) -> dict[str, tuple[Path, bool]]:
    """Map dotted module name -> (file_path, is_package_init)."""
    mods: dict[str, tuple[Path, bool]] = {}
    base = package_root.parent
    for path in sorted(package_root.rglob("*.py")):
        rel = path.relative_to(base).with_suffix("")
        parts = list(rel.parts)
        is_pkg = parts[-1] == "__init__"
        if is_pkg:
            parts = parts[:-1]
        mod = ".".join(parts)
        mods[mod] = (path, is_pkg)
    return mods


def _from_import_targets(
    node: ast.ImportFrom,
    pkg_parts: list[str],
    known_mods: dict[str, tuple[Path, bool]],
    root_pkg: str,
) -> set[str]:
    prefix = f"{root_pkg}."
    if node.level > 0:
        trim = node.level - 1
        if trim > len(pkg_parts):
            return set()
        base = pkg_parts[: len(pkg_parts) - trim]
        if node.module:
            base = base + node.module.split(".")
        module_name = ".".join(base)
    else:
        module_name = node.module or ""

    if not (module_name == root_pkg or module_name.startswith(prefix)):
        return set()

    targets = {module_name}
    for alias in node.names:
        if alias.name != "*":
            cand = f"{module_name}.{alias.name}"
            if cand in known_mods:
                targets.add(cand)
    return targets


def _resolve_known_module(target: str, known_mods: dict[str, tuple[Path, bool]]) -> str:
    cur = target
    while cur and cur not in known_mods:
        cur = cur.rsplit(".", 1)[0] if "." in cur else ""
    return cur


def extract_imports(
    mod: str,
    path: Path,
    is_pkg: bool,
    known_mods: dict[str, tuple[Path, bool]],
    root_pkg: str,
) -> set[str]:
    """Return resolved internal module names imported by `mod`."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    pkg_parts = mod.split(".") if is_pkg else mod.split(".")[:-1]
    raw_targets: set[str] = set()
    prefix = f"{root_pkg}."

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == root_pkg or alias.name.startswith(prefix):
                    raw_targets.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            raw_targets |= _from_import_targets(node, pkg_parts, known_mods, root_pkg)

    resolved: set[str] = set()
    for target in raw_targets:
        known = _resolve_known_module(target, known_mods)
        if known and known != mod:
            resolved.add(known)
    return resolved


def layer_of(mod: str) -> tuple[str, str | None]:
    """Classify a module into (layer, domain_name_or_none)."""
    parts = mod.split(".")
    if len(parts) == 1:
        return ("root", None)
    if parts[1] in ENTRYPOINT_SUBPACKAGES:
        return ("entrypoint", None)
    if parts[1] == "runtime":
        return ("runtime", None)
    if parts[1] == "core":
        return ("core", None)
    if parts[1] == "platform":
        return ("platform", None)
    if parts[1] == "domains":
        domain = parts[2] if len(parts) >= 3 else None
        return ("domain", domain)
    return ("legacy", None)


def domain_of(mod: str, legacy_domains: dict[str, str]) -> str | None:
    """Bounded context owning `mod`: arp.domains.<x> or a mapped legacy package; None if shared."""
    layer, domain = layer_of(mod)
    if layer == "domain":
        return domain
    if layer == "legacy":
        owner = legacy_domains.get(mod.split(".")[1])
        return None if owner in (None, SHARED) else owner
    return None


def check_cross_domain_edge(src: str, dst: str, legacy_domains: dict[str, str]) -> bool:
    """True if `src -> dst` reaches into a domain's legacy package from another domain or the shared kernel.

    Not via domains.<B>.public. The shared kernel (legacy packages mapped to SHARED) is the base layer,
    so it must not import any domain's legacy package either.
    """
    src_domain = domain_of(src, legacy_domains)
    if src_domain is None and layer_of(src)[0] == "legacy" and legacy_domains.get(src.split(".")[1]) == SHARED:
        src_domain = SHARED
    dst_domain = domain_of(dst, legacy_domains)
    if src_domain is None or dst_domain is None or src_domain == dst_domain:
        return False
    if layer_of(dst)[0] == "domain":
        parts = dst.split(".")
        return len(parts) > 3 and parts[3] != "public"
    return layer_of(dst)[0] == "legacy"


def package_key(mod: str) -> str:
    """Logical package grouping for package-level cycle detection."""
    parts = mod.split(".")
    if len(parts) >= 3 and parts[1] in ("domains", "platform"):
        return ".".join(parts[:3])
    if len(parts) >= 2:
        return ".".join(parts[:2])
    return mod


def check_layer_edge(src: str, dst: str) -> str | None:
    """Return a violation rule name if `src -> dst` breaks the layer DAG, else None."""
    src_layer, src_domain = layer_of(src)
    dst_layer, dst_domain = layer_of(dst)

    if src.split(".")[:2] == ["arp", "worker"] and dst.split(".")[:2] == ["arp", "api"]:
        return "worker_cannot_import_api"
    if src_layer in ("entrypoint", "root") or dst_layer == "root":
        return None
    if dst_layer == "entrypoint":
        return "no_upward_to_entrypoint"
    if dst_layer == "runtime" and src_layer != "runtime":
        return "no_upward_to_runtime"
    if src_layer == "core" and dst_layer != "core":
        return "core_must_be_leaf"
    if src_layer == "platform" and dst_layer not in ("platform", "core"):
        return "platform_cannot_import_domain"
    if (
        src_layer == "domain"
        and dst_layer == "domain"
        and src_domain is not None
        and dst_domain is not None
        and src_domain != dst_domain
    ):
        parts = dst.split(".")
        # Only `arp.domains.<B>` or `arp.domains.<B>.public(.<...>)` is allowed.
        if len(parts) > 3 and parts[3] != "public":
            return "domain_internal_import"
    return None


def tarjan_sccs(graph: dict[str, set[str]]) -> list[list[str]]:
    """Iterative Tarjan strongly-connected components with size > 1."""
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    all_nodes = sorted(set(graph.keys()) | {w for vs in graph.values() for w in vs})
    for start in all_nodes:
        if start in indices:
            continue
        call_stack: list[tuple[str, list[str], int]] = [(start, sorted(graph.get(start, ())), 0)]
        indices[start] = lowlink[start] = index
        index += 1
        stack.append(start)
        on_stack.add(start)

        while call_stack:
            v, neighbors, ni = call_stack[-1]
            if ni < len(neighbors):
                call_stack[-1] = (v, neighbors, ni + 1)
                w = neighbors[ni]
                if w not in indices:
                    indices[w] = lowlink[w] = index
                    index += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, sorted(graph.get(w, ())), 0))
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], indices[w])
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[v])
                if lowlink[v] == indices[v]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    if len(comp) > 1:
                        sccs.append(sorted(comp))

    sccs.sort(key=lambda c: (-len(c), c[0]))
    return sccs


def analyze(package_root: Path, legacy_domains: dict[str, str] | None = None) -> AnalysisResult:
    legacy_domains = LEGACY_DOMAINS if legacy_domains is None else legacy_domains
    root_pkg = package_root.name
    mods = discover_modules(package_root)
    adj: dict[str, set[str]] = {
        mod: extract_imports(mod, path, is_pkg, mods, root_pkg)
        for mod, (path, is_pkg) in mods.items()
    }

    layer_violations: list[str] = []
    for src in sorted(adj):
        for dst in sorted(adj[src]):
            rule = check_layer_edge(src, dst)
            if rule is not None:
                layer_violations.append(f"{rule}: {src} -> {dst}")

    cross_domain_edges = [
        f"{src} -> {dst}"
        for src in sorted(adj)
        for dst in sorted(adj[src])
        if check_cross_domain_edge(src, dst, legacy_domains)
    ]
    unmapped_packages = sorted(
        {mod.split(".")[1] for mod in mods if layer_of(mod)[0] == "legacy"} - set(legacy_domains)
    )

    mod_sccs = tarjan_sccs(adj)
    mod_cycle_edges: list[str] = []
    for comp in mod_sccs:
        members = set(comp)
        for src in comp:
            for dst in sorted(adj.get(src, ())):
                if dst in members:
                    mod_cycle_edges.append(f"{src} -> {dst}")

    pkg_adj: dict[str, set[str]] = defaultdict(set)
    for src, dsts in adj.items():
        ps = package_key(src)
        for dst in dsts:
            pd = package_key(dst)
            if ps != pd:
                pkg_adj[ps].add(pd)

    pkg_sccs = tarjan_sccs(pkg_adj)
    pkg_cycle_edges: list[str] = []
    for comp in pkg_sccs:
        members = set(comp)
        for src in comp:
            for dst in sorted(pkg_adj.get(src, ())):
                if dst in members:
                    pkg_cycle_edges.append(f"{src} -> {dst}")

    return AnalysisResult(
        module_count=len(mods),
        layer_violations=sorted(set(layer_violations)),
        cross_domain_edges=cross_domain_edges,
        unmapped_packages=unmapped_packages,
        module_cycle_edges=sorted(set(mod_cycle_edges)),
        package_cycle_edges=sorted(set(pkg_cycle_edges)),
        module_scc_sizes=[len(c) for c in mod_sccs],
        package_scc_sizes=[len(c) for c in pkg_sccs],
    )


def load_allowlist(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {"layer_violations": [], "module_cycle_edges": [], "package_cycle_edges": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "layer_violations": list(data.get("layer_violations", [])),
        "module_cycle_edges": list(data.get("module_cycle_edges", [])),
        "package_cycle_edges": list(data.get("package_cycle_edges", [])),
    }


def write_allowlist(path: Path, result: AnalysisResult) -> None:
    payload = {
        "_comment": (
            "Shrinking baseline of pre-existing architecture & cycle violations. "
            "Do not add new entries manually; shrink with "
            "`python3 .github/scripts/arch_guard.py --update-allowlist` as PRs 2-5 clean them up."
        ),
        "layer_violations": result.layer_violations,
        "module_cycle_edges": result.module_cycle_edges,
        "package_cycle_edges": result.package_cycle_edges,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def load_domain_baseline(path: Path) -> list[str]:
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get("cross_domain_edges", []))


def write_domain_baseline(path: Path, edges: list[str]) -> None:
    payload = {
        "_comment": (
            "Cross-domain imports between legacy packages that existed when the domain map "
            "(LEGACY_DOMAINS in .github/scripts/arch_guard.py) landed. A ratchet: it only shrinks. "
            "Route a new cross-domain call through arp.domains.<B>.public instead of adding it here; "
            "after removing an edge run `python3 .github/scripts/arch_guard.py --prune-domain-baseline`. "
            "See docs/adr/0002-legacy-packages-mapped-to-domains.md."
        ),
        "cross_domain_edges": sorted(edges),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def check_domain_baseline(result: AnalysisResult, baseline: list[str]) -> tuple[list[str], list[str]]:
    """Return (new_edges, stale_baseline_entries)."""
    current, allowed = set(result.cross_domain_edges), set(baseline)
    return sorted(current - allowed), sorted(allowed - current)


def check_against_allowlist(
    result: AnalysisResult,
    allowlist: dict[str, list[str]],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Return (new_violations, resolved_allowlist_entries) per category."""
    current = {
        "layer_violations": set(result.layer_violations),
        "module_cycle_edges": set(result.module_cycle_edges),
        "package_cycle_edges": set(result.package_cycle_edges),
    }
    new_bad: dict[str, list[str]] = {}
    resolved: dict[str, list[str]] = {}
    for key, cur_set in current.items():
        allowed = set(allowlist.get(key, []))
        new_bad[key] = sorted(cur_set - allowed)
        resolved[key] = sorted(allowed - cur_set)
    return new_bad, resolved


@dataclass(frozen=True)
class ShimSpec:
    canonical: str
    importers: frozenset[str]


def load_shims(shim_dir: Path) -> dict[str, ShimSpec]:
    """Read `<shim>.txt` files: a `canonical: <module>` line, then one importer per line."""
    shims: dict[str, ShimSpec] = {}
    if not shim_dir.is_dir():
        return shims
    for path in sorted(shim_dir.glob("*.txt")):
        canonical = ""
        importers: set[str] = set()
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("canonical:"):
                canonical = line.split(":", 1)[1].strip()
            else:
                importers.add(line)
        shims[path.stem] = ShimSpec(canonical, frozenset(importers))
    return shims


def write_shim_baseline(shim_dir: Path, shim: str, spec: ShimSpec) -> None:
    lines = [f"canonical: {spec.canonical}", *sorted(spec.importers)]
    (shim_dir / f"{shim}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _referenced_modules(tree: ast.AST, pkg_parts: list[str]) -> set[str]:
    """Dotted names a file imports or names in a string (e.g. a mock.patch target)."""
    refs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            refs.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                trim = node.level - 1
                if trim > len(pkg_parts):
                    continue
                base = ".".join(pkg_parts[: len(pkg_parts) - trim] + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            refs.add(base)
            refs.update(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("arp."):
            refs.add(node.value)
    return refs


def find_shim_users(backend_root: Path, shims: dict[str, ShimSpec]) -> dict[str, set[str]]:
    """Map shim module -> importer ids (`arp.x.y`, `tests.test_z`) that reference it."""
    users: dict[str, set[str]] = {shim: set() for shim in shims}
    for top in SHIM_SCAN_DIRS:
        top_dir = backend_root / top
        if not top_dir.is_dir():
            continue
        for path in sorted(top_dir.rglob("*.py")):
            rel = path.relative_to(backend_root).with_suffix("")
            parts = list(rel.parts)
            is_pkg = parts[-1] == "__init__"
            if is_pkg:
                parts = parts[:-1]
            importer = ".".join(parts)
            if importer in shims:
                continue
            pkg_parts = parts if is_pkg else parts[:-1]
            refs = _referenced_modules(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)), pkg_parts)
            for shim in shims:
                if any(ref == shim or ref.startswith(f"{shim}.") for ref in refs):
                    users[shim].add(importer)
    return users


def check_shims(backend_root: Path, shim_dir: Path) -> tuple[list[str], list[str]]:
    """Return (new shim imports, baseline entries that no longer import their shim)."""
    shims = load_shims(shim_dir)
    users = find_shim_users(backend_root, shims)
    new_bad: list[str] = []
    stale: list[str] = []
    for shim, spec in sorted(shims.items()):
        new_bad += [f"shim_import: {u} -> {shim} (use {spec.canonical})" for u in sorted(users[shim] - spec.importers)]
        stale += [f"{shim}: {u}" for u in sorted(spec.importers - users[shim])]
        shim_file = backend_root / Path(*shim.split("."))
        if not shim_file.with_suffix(".py").exists() and not (shim_file / "__init__.py").exists():
            stale.append(f"{shim}: shim module is gone, delete {shim_dir.name}/{shim}.txt")
    return new_bad, stale


def prune_shim_baselines(backend_root: Path, shim_dir: Path) -> int:
    """Drop baseline entries that no longer import their shim. Never adds any."""
    shims = load_shims(shim_dir)
    users = find_shim_users(backend_root, shims)
    pruned = 0
    for shim, spec in shims.items():
        kept = spec.importers & users[shim]
        if kept != spec.importers:
            pruned += len(spec.importers - kept)
            write_shim_baseline(shim_dir, shim, ShimSpec(spec.canonical, frozenset(kept)))
    return pruned


def _write_tree(base: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base / "arp"


def selftest() -> None:
    # 1. Clean modular-monolith DAG passes with zero violations.
    with tempfile.TemporaryDirectory() as d:
        root = _write_tree(
            Path(d),
            {
                "arp/__init__.py": "",
                "arp/core/__init__.py": "",
                "arp/core/errors.py": "class AppError(Exception): pass\n",
                "arp/platform/__init__.py": "",
                "arp/platform/db.py": "from arp.core.errors import AppError\n",
                "arp/domains/__init__.py": "",
                "arp/domains/alpha/__init__.py": "",
                "arp/domains/alpha/public.py": "from arp.domains.alpha.service import run\n",
                "arp/domains/alpha/service.py": "from arp.platform.db import AppError\n",
                "arp/domains/beta/__init__.py": "",
                "arp/domains/beta/service.py": "from arp.domains.alpha.public import run\n",
                "arp/runtime/__init__.py": "",
                "arp/runtime/container.py": "from arp.domains.beta.service import run\n",
                "arp/api/__init__.py": "",
                "arp/api/main.py": "from arp.runtime.container import run\n",
            },
        )
        res = analyze(root)
        assert not res.layer_violations, res.layer_violations
        assert not res.module_cycle_edges, res.module_cycle_edges
        assert not res.package_cycle_edges, res.package_cycle_edges

    # 2. Layer & domain isolation violations are caught (including relative imports).
    with tempfile.TemporaryDirectory() as d:
        root = _write_tree(
            Path(d),
            {
                "arp/__init__.py": "",
                "arp/api/__init__.py": "",
                "arp/api/deps.py": "",
                "arp/runtime/__init__.py": "",
                "arp/runtime/container.py": "from arp.api import deps\n",
                "arp/core/__init__.py": "",
                "arp/core/errors.py": "from arp.platform import db\n",
                "arp/platform/__init__.py": "",
                "arp/platform/db.py": "from arp.domains.alpha import service\n",
                "arp/domains/__init__.py": "",
                "arp/domains/alpha/__init__.py": "",
                "arp/domains/alpha/service.py": "from ...api import deps\nfrom arp.runtime import container\n",
                "arp/domains/beta/__init__.py": "",
                "arp/domains/beta/service.py": "from arp.domains.alpha.service import deps\n",
                "arp/worker/__init__.py": "",
                "arp/worker/main.py": "from arp.api import deps\n",
            },
        )
        res = analyze(root)
        rules = {v.split(":")[0] for v in res.layer_violations}
        assert rules == {
            "worker_cannot_import_api",
            "no_upward_to_entrypoint",
            "no_upward_to_runtime",
            "core_must_be_leaf",
            "platform_cannot_import_domain",
            "domain_internal_import",
        }, res.layer_violations

    # 3. Module and package cycles are caught, and shrinking allowlist works.
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        root = _write_tree(
            base,
            {
                "arp/__init__.py": "",
                "arp/pkg_a/__init__.py": "",
                "arp/pkg_a/one.py": "from arp.pkg_b import two\n",
                "arp/pkg_b/__init__.py": "",
                "arp/pkg_b/two.py": "from arp.pkg_a import one\n",
            },
        )
        res = analyze(root)
        assert res.module_cycle_edges == ["arp.pkg_a.one -> arp.pkg_b.two", "arp.pkg_b.two -> arp.pkg_a.one"], res
        assert res.package_cycle_edges == ["arp.pkg_a -> arp.pkg_b", "arp.pkg_b -> arp.pkg_a"], res

        allow_path = base / "allow.json"
        write_allowlist(allow_path, res)
        new_bad, resolved = check_against_allowlist(res, load_allowlist(allow_path))
        assert not any(new_bad.values()), new_bad
        assert not any(resolved.values()), resolved

        # Breaking the cycle passes and reports resolved allowlist entries.
        (root / "pkg_b" / "two.py").write_text("x = 1\n", encoding="utf-8")
        res2 = analyze(root)
        new_bad2, resolved2 = check_against_allowlist(res2, load_allowlist(allow_path))
        assert not any(new_bad2.values()), new_bad2
        assert len(resolved2["module_cycle_edges"]) == 2, resolved2

        # Introducing a new upward import fails even with old allowlist.
        (root / "api").mkdir()
        (root / "api" / "__init__.py").write_text("", encoding="utf-8")
        (root / "pkg_a" / "one.py").write_text("import arp.api\n", encoding="utf-8")
        res3 = analyze(root)
        new_bad3, _ = check_against_allowlist(res3, load_allowlist(allow_path))
        assert new_bad3["layer_violations"] == ["no_upward_to_entrypoint: arp.pkg_a.one -> arp.api"], new_bad3

    # 4. Legacy packages mapped to domains: cross-domain edges, unmapped packages, baseline ratchet.
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        root = _write_tree(
            base,
            {
                "arp/__init__.py": "",
                "arp/db/__init__.py": "",
                "arp/reader/__init__.py": "from arp.db import x\n",
                "arp/research/__init__.py": "",
                "arp/research/run.py": "from arp.extraction import pipeline\nfrom arp.db import x\n",
                "arp/extraction/__init__.py": "",
                "arp/extraction/pipeline.py": "from ..research import run\nfrom arp.domains.rd_lab.public import go\n",
                "arp/domains/__init__.py": "",
                "arp/domains/rd_lab/__init__.py": "",
                "arp/domains/rd_lab/public.py": "from arp.research.run import go\n",
                "arp/domains/argus/__init__.py": "",
                "arp/domains/argus/public.py": "from arp.research import run\n",
            },
        )
        mapping = {"db": SHARED, "research": "rd_lab", "extraction": "argus"}
        res = analyze(root, mapping)
        assert res.cross_domain_edges == [
            "arp.domains.argus.public -> arp.research",
            "arp.domains.argus.public -> arp.research.run",
            "arp.extraction.pipeline -> arp.research",
            "arp.extraction.pipeline -> arp.research.run",
            "arp.research.run -> arp.extraction",
            "arp.research.run -> arp.extraction.pipeline",
        ], res.cross_domain_edges
        assert res.unmapped_packages == ["reader"], res.unmapped_packages
        assert not res.layer_violations, res.layer_violations

        baseline_path = base / "baseline.json"
        write_domain_baseline(baseline_path, res.cross_domain_edges)
        assert check_domain_baseline(res, load_domain_baseline(baseline_path)) == ([], [])

        # Removing an edge leaves a stale entry; pruning drops it and never adds.
        (root / "research" / "run.py").write_text("from arp.db import x\n", encoding="utf-8")
        res2 = analyze(root, mapping)
        new2, stale2 = check_domain_baseline(res2, load_domain_baseline(baseline_path))
        assert new2 == [] and stale2 == res.cross_domain_edges[4:], (new2, stale2)
        assert main(["--root", str(root), "--domain-baseline", str(baseline_path), "--prune-domain-baseline"]) == 0
        assert load_domain_baseline(baseline_path) == res.cross_domain_edges[:4]

        # The shared kernel may not import a domain's legacy package either.
        (root / "db" / "__init__.py").write_text("from arp.research import run\n", encoding="utf-8")
        shared_edges = analyze(root, mapping).cross_domain_edges
        assert set(shared_edges) - set(res.cross_domain_edges) == {"arp.db -> arp.research", "arp.db -> arp.research.run"}, shared_edges
        # ... nor a domain's internals, while its public facade stays allowed.
        (root / "db" / "__init__.py").write_text("from arp.domains.argus import secret\nfrom arp.domains.argus.public import ok\n", encoding="utf-8")
        (root / "domains" / "argus" / "secret.py").write_text("", encoding="utf-8")
        internal = set(analyze(root, mapping).cross_domain_edges) - set(res.cross_domain_edges)
        assert internal == {"arp.db -> arp.domains.argus.secret"}, internal
        (root / "domains" / "argus" / "secret.py").unlink()
        (root / "db" / "__init__.py").write_text("", encoding="utf-8")

        # On the real map (LEGACY_DOMAINS), --strict passes on the baseline and fails on a new edge.
        (root / "reader" / "__init__.py").unlink()
        (root / "reader").rmdir()
        (root / "extraction" / "pipeline.py").write_text("f = 1\n", encoding="utf-8")
        args = [
            "--root", str(root), "--domain-baseline", str(baseline_path),
            "--allowlist", str(base / "none.json"), "--shims", str(base / "no_shims"),
        ]
        assert main([*args, "--prune-domain-baseline"]) == 0
        assert load_domain_baseline(baseline_path) == res.cross_domain_edges[:2]
        assert main([*args, "--strict"]) == 0
        (root / "research" / "run.py").write_text("from arp.extraction.pipeline import f\n", encoding="utf-8")
        new3, stale3 = check_domain_baseline(analyze(root), load_domain_baseline(baseline_path))
        assert new3 == ["arp.research.run -> arp.extraction.pipeline"] and not stale3, (new3, stale3)
        assert main([*args, "--strict"]) == 1

    # 5. Shim imports: baseline users pass, new users (incl. patch strings) fail, stale entries show.
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        _write_tree(
            base,
            {
                "arp/__init__.py": "",
                "arp/core/__init__.py": "",
                "arp/core/errors.py": "class AppError(Exception): pass\n",
                "arp/errors.py": "from arp.core.errors import AppError\n",
                "arp/old_user.py": "from arp.errors import AppError\n",
                "arp/gone_user.py": "from arp.core.errors import AppError\n",
                "arp/new_user.py": "from arp import errors\n",
                "arp/sub/__init__.py": "",
                "arp/sub/rel_user.py": "from ..errors import AppError\n",
                "tests/test_x.py": "PATCH = 'arp.errors.AppError'\n",
                "tests/test_ok.py": "import arp.core.errors\n",
            },
        )
        shim_dir = base / "shims"
        shim_dir.mkdir()
        (shim_dir / "arp.errors.txt").write_text("canonical: arp.core.errors\narp.old_user\narp.gone_user\n", encoding="utf-8")
        new_bad, stale = check_shims(base, shim_dir)
        assert new_bad == [
            "shim_import: arp.new_user -> arp.errors (use arp.core.errors)",
            "shim_import: arp.sub.rel_user -> arp.errors (use arp.core.errors)",
            "shim_import: tests.test_x -> arp.errors (use arp.core.errors)",
        ], new_bad
        assert stale == ["arp.errors: arp.gone_user"], stale
        assert prune_shim_baselines(base, shim_dir) == 1
        assert load_shims(shim_dir)["arp.errors"].importers == {"arp.old_user"}
        (base / "arp" / "errors.py").unlink()
        _, stale2 = check_shims(base, shim_dir)
        assert stale2[-1] == "arp.errors: shim module is gone, delete shims/arp.errors.txt", stale2

    print("arch_guard selftest ok")


def report_domain_isolation(result: AnalysisResult, baseline: list[str]) -> bool:
    """Print the domain-isolation findings; True if any of them fails the guard."""
    new_edges, stale_edges = check_domain_baseline(result, baseline)
    print(
        f"arch_guard domain isolation: {len(result.cross_domain_edges)} cross-domain edge(s) "
        "between legacy packages, all must be in the baseline."
    )
    failed = False
    if result.unmapped_packages:
        failed = True
        print(
            "\nFAIL: legacy package(s) missing from LEGACY_DOMAINS in .github/scripts/arch_guard.py "
            "(map each to a domain or SHARED):"
        )
        for name in result.unmapped_packages:
            print(f"  arp.{name}")
    if new_edges:
        failed = True
        print(
            f"\nFAIL: {len(new_edges)} new cross-domain import(s). "
            "Call the other domain through arp.domains.<domain>.public instead:"
        )
        for edge in new_edges:
            print(f"  {edge}")
    if stale_edges:
        failed = True
        print(
            f"\nFAIL: {len(stale_edges)} baseline edge(s) no longer exist. Shrink the baseline with "
            "`python3 .github/scripts/arch_guard.py --prune-domain-baseline`:"
        )
        for edge in stale_edges:
            print(f"  {edge}")
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enforce arp architecture DAG and prevent new import cycles.")
    parser.add_argument("--root", type=Path, default=DEFAULT_PACKAGE_ROOT, help="Path to backend/arp")
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST, help="Path to arch_allowlist.json")
    parser.add_argument("--shims", type=Path, default=DEFAULT_SHIM_DIR, help="Directory of <shim>.txt baselines")
    parser.add_argument("--strict", action="store_true", help="Ignore allowlist and fail on any violation")
    parser.add_argument("--update-allowlist", action="store_true", help="Write current violations to allowlist file")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-tests and exit")
    parser.add_argument(
        "--domain-baseline", type=Path, default=DEFAULT_DOMAIN_BASELINE, help="Path to arch_domain_baseline.json"
    )
    parser.add_argument(
        "--prune-domain-baseline",
        action="store_true",
        help="Drop fixed edges from the cross-domain baseline (never adds edges)",
    )
    args = parser.parse_args(argv)

    if args.selftest:
        selftest()
        return 0

    result = analyze(args.root)
    if args.prune_domain_baseline:
        baseline = load_domain_baseline(args.domain_baseline)
        kept = sorted(set(baseline) & set(result.cross_domain_edges))
        write_domain_baseline(args.domain_baseline, kept)
        print(f"Pruned {args.domain_baseline}: {len(baseline) - len(kept)} removed, {len(kept)} left.")
        return 0
    backend_root = args.root.parent
    if args.update_allowlist:
        write_allowlist(args.allowlist, result)
        pruned = prune_shim_baselines(backend_root, args.shims)
        print(
            f"Updated {args.allowlist}: "
            f"{len(result.layer_violations)} layer violations, "
            f"{len(result.module_cycle_edges)} module cycle edges, "
            f"{len(result.package_cycle_edges)} package cycle edges. "
            f"Pruned {pruned} shim baseline entries."
        )
        return 0

    allowlist = (
        {"layer_violations": [], "module_cycle_edges": [], "package_cycle_edges": []}
        if args.strict
        else load_allowlist(args.allowlist)
    )
    new_bad, resolved = check_against_allowlist(result, allowlist)

    print(
        f"arch_guard scanned {result.module_count} modules: "
        f"{len(result.layer_violations)} layer violations, "
        f"{len(result.module_cycle_edges)} module cycle edges (SCCs={result.module_scc_sizes}), "
        f"{len(result.package_cycle_edges)} package cycle edges (SCCs={result.package_scc_sizes})."
    )

    total_resolved = sum(len(v) for v in resolved.values())
    if total_resolved:
        print(
            f"Progress: {total_resolved} allowlisted violation(s) have been fixed! "
            "Run `python3 .github/scripts/arch_guard.py --update-allowlist` to shrink the baseline."
        )

    shim_bad, shim_stale = check_shims(backend_root, args.shims)
    if shim_bad:
        new_bad["shim_imports"] = shim_bad
    if shim_stale:
        print(f"\nShim baseline has {len(shim_stale)} stale entry(ies); run with --update-allowlist to prune:")
        for item in shim_stale:
            print(f"  {item}")
        if args.strict:
            new_bad["stale_shim_baseline"] = shim_stale

    domain_failed = report_domain_isolation(result, load_domain_baseline(args.domain_baseline))

    total_new = sum(len(v) for v in new_bad.values())
    if total_new:
        print(f"\nFAIL: {total_new} new architecture violation(s) introduced:")
        for category, items in new_bad.items():
            if not items:
                continue
            print(f"\n[{category}] ({len(items)} new):")
            for item in items[:50]:
                print(f"  {item}")
            if len(items) > 50:
                print(f"  ... and {len(items) - 50} more")
        return 1
    if domain_failed:
        return 1

    print("arch_guard ok (no new violations).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
