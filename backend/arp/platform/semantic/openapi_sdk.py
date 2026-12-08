"""The Code Mode SDK from FastAPI's OpenAPI schema (spec agent-semantic-layer-ontology, D14).

Every route tagged `agent-semantic` (with an explicit `operation_id`) becomes one `am_sdk.<operation_id>(args)`
function: `build_artifacts` returns the allowed paths and (spec hardened-execution-sandbox D3) `am_sdk.py`, the
operations as typed Python functions, the only code mode (spec agent-catalog-python-code-mode). The caller passes the
OpenAPI dict, so the platform never imports `arp.api`; the API registers its own `app.openapi` with
`register_openapi` at import, and `artifacts()` builds from it once."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

TAG = "agent-semantic"
_REF = "#/components/schemas/"

_provider: Callable[[], dict] | None = None
_cache: dict[str, Any] | None = None


def _ident(name: str) -> str:
    return re.sub(r"\W", "_", name)


def _body_ref(content: dict | None) -> str | None:
    ref = ((content or {}).get("application/json") or {}).get("schema", {}).get("$ref", "")
    return ref.rsplit("/", 1)[-1] if ref.startswith(_REF) else None


def operations(openapi: dict) -> list[dict]:
    """The `agent-semantic` operations, sorted by `operation_id`: {operation_id, path, request, response, summary}."""
    ops = []
    for path, item in openapi.get("paths", {}).items():
        for op in item.values():
            if not isinstance(op, dict) or TAG not in op.get("tags", ()):
                continue
            ok = op.get("responses", {}).get("200", {})
            ops.append({"operation_id": op["operationId"], "path": path,
                        "request": _body_ref(op.get("requestBody", {}).get("content")),
                        "response": _body_ref(ok.get("content")),
                        "summary": op.get("description") or op.get("summary") or ""})
    return sorted(ops, key=lambda o: o["operation_id"])


def build_artifacts(openapi: dict) -> dict[str, Any]:
    """`{"allowed_paths": [...], "am_sdk": "..."}` for the routes tagged `agent-semantic`."""
    return {"allowed_paths": sorted({o["path"] for o in operations(openapi)}), "am_sdk": build_am_sdk(openapi)}


_PY_PRIMITIVE = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None"}


def py_type(schema: dict, refs: list[str] | None = None) -> str:
    """A Python annotation for a JSON schema (the subset Pydantic and FastAPI write); `$ref`s become their TypedDict's
    name, appended to `refs` so the caller can declare them."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        if refs is not None and name not in refs:
            refs.append(name)
        return _ident(name)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(py_type(s, refs) for s in schema[key]))
    if len(schema.get("allOf", ())) == 1:
        return py_type(schema["allOf"][0], refs)
    if "enum" in schema or "const" in schema:
        return f"Literal[{', '.join(repr(v) for v in schema.get('enum', [schema.get('const')]))}]"
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(py_type({**schema, "type": k}, refs) for k in kind)
    if kind == "array":
        return f"list[{py_type(schema.get('items', {}), refs)}]"
    if kind == "object" and isinstance(schema.get("additionalProperties"), dict):
        return f"dict[str, {py_type(schema['additionalProperties'], refs)}]"
    if kind == "object":
        return "dict[str, Any]"
    return _PY_PRIMITIVE.get(kind, "Any")


def _py_declare(name: str, schema: dict, refs: list[str]) -> list[str]:
    """A functional-syntax TypedDict (field names need not be identifiers) with quoted annotations, so declaration
    order does not matter; a schema that is not an object becomes a quoted type alias."""
    if schema.get("type") != "object" or "properties" not in schema:
        return [f"{_ident(name)} = {py_type(schema, refs)!r}"]
    required = set(schema.get("required", []))
    lines = [f"{_ident(name)} = TypedDict({_ident(name)!r}, {{"]
    for field, sub in schema["properties"].items():
        kind = py_type(sub, refs)
        lines.append(f"    {field!r}: {(kind if field in required else f'NotRequired[{kind}]')!r},")
    return [*lines, "})"]


def build_am_sdk(openapi: dict) -> str:
    """`am_sdk.py`: one function per `agent-semantic` operation calling `_bridge.invoke_op(op_id, args)`,
    which the Deno runner turns into one JSON line to the proxy. Takes the arguments as a dict, keywords or both."""
    ops = operations(openapi)
    schemas = openapi.get("components", {}).get("schemas", {})
    refs: list[str] = list(dict.fromkeys(r for o in ops for r in (o["request"], o["response"]) if r))
    lines = ['"""ARP\'s semantic operations for sandbox code, generated from the agent-semantic OpenAPI routes."""',
             "from typing import Any, Literal, NotRequired, TypedDict", "", "import _bridge", ""]
    i = 0
    while i < len(refs):  # declaring a type can reference more schemas, appended to `refs`
        lines += _py_declare(refs[i], schemas.get(refs[i], {}), refs)
        i += 1
    for o in ops:
        args = repr(f"{_ident(o['request']) if o['request'] else 'dict[str, Any]'} | None")
        returns = repr(_ident(o["response"])) if o["response"] else "Any"
        doc = " ".join(o["summary"].split())
        lines += ["", "", f"def {o['operation_id']}(args: {args} = None, /, **kwargs: Any) -> {returns}:",
                  *([f"    {doc!r}"] if doc else []),
                  f"    return _bridge.invoke_op({o['operation_id']!r}, {{**(args or {{}}), **kwargs}})"]
    return "\n".join(lines) + "\n"


def register_openapi(provider: Callable[[], dict]) -> None:
    """The API's `app.openapi`; `artifacts()` calls it once, on first use."""
    global _provider, _cache
    _provider, _cache = provider, None


def artifacts() -> dict[str, Any]:
    """`build_artifacts` of the registered OpenAPI schema; RuntimeError when none is registered."""
    global _cache
    if _provider is None:
        raise RuntimeError("no OpenAPI schema registered: import arp.api.main (it calls openapi_sdk.register_openapi)")
    if _cache is None:
        _cache = build_artifacts(_provider())
    return _cache
