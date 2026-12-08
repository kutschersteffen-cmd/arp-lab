# Tier B execution harness (spec hardened-execution-sandbox, Phase 2.1), sent by the proxy over stdin and run inside
# Pyodide by runner.ts. The boundary is Deno's permission set, a fresh interpreter per run and the proxy's limits; the
# import check here is hygiene for friendly errors, never the wall.
import ast
import datetime
import inspect
import io
import json
import math
import sys
import traceback
import types

LINE_LIMIT = 500
STDOUT_LIMIT = 32 * 1024
OUTPUT_LIMIT = 2 * 1024 * 1024
BLOCKED_MODULES = {"ctypes", "cffi", "subprocess", "socket", "ssl", "http", "urllib", "requests", "httpx",
                   "multiprocessing", "js", "pyodide.ffi"}
BLOCKED_CALLS = {"os.system", "os.popen"}
FILENAME = "<exploration>"


def _blocked(name):
    parts = name.split(".")
    return any(".".join(parts[:i]) in BLOCKED_MODULES for i in range(1, len(parts) + 1))


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def check(code):
    """{ok, error}: the line limit, a parse, then the import and call blocklist."""
    if not isinstance(code, str):
        return {"ok": False, "error": "code must be a string"}
    if len(code.split("\n")) > LINE_LIMIT:
        return {"ok": False, "error": f"code exceeds {LINE_LIMIT} lines"}
    try:
        tree = compile(code, FILENAME, "exec", flags=ast.PyCF_ONLY_AST | ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    except SyntaxError as exc:
        return {"ok": False, "error": f"code does not parse: {exc.msg} (line {exc.lineno})"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
        for name in names:
            if _blocked(name):
                return {"ok": False, "error": f"import of '{name}' is not allowed"}
        if isinstance(node, ast.Call) and _dotted(node.func) in BLOCKED_CALLS:
            return {"ok": False, "error": f"call of '{_dotted(node.func)}' is not allowed"}
    return {"ok": True, "error": None}


class ToolError(Exception):
    """A tool call the proxy or ARP refused; the message is the route's `detail`."""


class _CappedStdout(io.TextIOBase):
    def __init__(self):
        self.parts, self.size = [], 0

    def write(self, s):
        room = STDOUT_LIMIT - self.size
        if room > 0:
            self.parts.append(s[:room])
            self.size += len(s[:room])
        return len(s)

    def text(self):
        return "".join(self.parts)


def _make_bridge():
    import _arp_bridge_js

    bridge = types.ModuleType("_bridge")

    def invoke_op(op_id, args=None):
        reply = json.loads(_arp_bridge_js.invoke(str(op_id), json.dumps(args if args is not None else {})))
        body = reply.get("body")
        if reply.get("status") == 200:
            return body
        detail = body.get("detail") or body.get("error") if isinstance(body, dict) else None
        raise ToolError(detail if isinstance(detail, str) else f"{op_id} failed with HTTP {reply.get('status')}")

    bridge.invoke_op = invoke_op
    bridge.ToolError = ToolError
    return bridge


class _Coercer:
    """The deterministic RESULT serializer: DataFrame -> records, Series -> dict, numpy scalars -> Python, dates ->
    ISO strings, NaN/Inf -> null (with a warning)."""

    def __init__(self):
        self.non_finite = False

    def __call__(self, value, path="RESULT"):
        if value is None or isinstance(value, (bool, str)):
            return value
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            if math.isfinite(value):
                return value
            self.non_finite = True
            return None
        if isinstance(value, (datetime.date, datetime.time)):
            if _is_nat(value):
                self.non_finite = True
                return None
            return value.isoformat()
        if isinstance(value, dict):
            return {str(k): self(v, f"{path}[{k!r}]") for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self(v, f"{path}[{i}]") for i, v in enumerate(value)]
        return self._library(value, path)

    def _library(self, value, path):
        pandas = sys.modules.get("pandas")
        numpy = sys.modules.get("numpy")
        if pandas is not None and isinstance(value, pandas.DataFrame):
            return self(value.to_dict(orient="records"), path)
        if pandas is not None and isinstance(value, pandas.Series):
            return self(value.to_dict(), path)
        if _is_nat(value):
            self.non_finite = True
            return None
        if numpy is not None and isinstance(value, numpy.generic):
            return self(value.item(), path)
        if numpy is not None and isinstance(value, numpy.ndarray):
            return self(value.tolist(), path)
        raise TypeError(f"{path} is a {type(value).__name__}, which has no JSON form")


def _is_nat(value):
    pandas = sys.modules.get("pandas")
    return pandas is not None and value is pandas.NaT


def _error(exc):
    """`<Class>: <message> (line n)`, the line taken from the user's code only, never host paths."""
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == FILENAME:
            line = frame.lineno
    if isinstance(exc, SyntaxError) and exc.filename == FILENAME:
        line = exc.lineno
    text = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    return f"{text} (line {line})" if line else text


def _out(status, result=None, error=None, error_type=None, warnings=(), stdout=""):
    return json.dumps({"status": status, "result": result, "error": error, "error_type": error_type,
                       "warnings": list(warnings), "stdout": stdout}, allow_nan=False)


async def _arp_run(sdk_source, code):
    checked = check(code)
    if not checked["ok"]:
        return _out("failed", error=checked["error"])
    bridge = _make_bridge()
    sys.modules["_bridge"] = bridge
    am_sdk = types.ModuleType("am_sdk")
    if sdk_source:
        exec(compile(sdk_source, "am_sdk.py", "exec"), am_sdk.__dict__)
    else:  # no generated SDK sent: every attribute is a call of that operation
        am_sdk.__getattr__ = lambda op_id: (lambda args=None, **kw: bridge.invoke_op(op_id, args if args is not None else kw))
    sys.modules["am_sdk"] = am_sdk
    namespace = {"__name__": "__main__", "am_sdk": am_sdk, "_bridge": bridge}
    stdout = _CappedStdout()
    sys.stdout = sys.stderr = stdout
    try:
        returned = eval(compile(code, FILENAME, "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT), namespace)
        if inspect.iscoroutine(returned):
            await returned
    except BaseException as exc:  # noqa: BLE001 - every failure of the user's code is reported, none escapes
        return _out("failed", error=_error(exc), error_type=type(exc).__name__, stdout=stdout.text())
    finally:
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
    if "RESULT" not in namespace:
        return _out("failed", error="code did not assign RESULT", stdout=stdout.text())
    coerce = _Coercer()
    try:
        result = coerce(namespace["RESULT"])
        charts = coerce(namespace["CHARTS"], "CHARTS") if "CHARTS" in namespace else None
    except (TypeError, RecursionError) as exc:
        return _out("failed", error=f"RESULT is not serializable: {exc}", stdout=stdout.text())
    if charts is not None and "://" in json.dumps(charts):
        return _out("failed", error="CHARTS may not contain external URLs", stdout=stdout.text())
    warnings = ["non_finite_values_coerced_to_null"] if coerce.non_finite else []
    if len(json.dumps(result, separators=(",", ":"), ensure_ascii=False).encode()) > OUTPUT_LIMIT:
        return _out("failed", error="output exceeds 2 MB", stdout=stdout.text())
    out = json.loads(_out("done", result=result, warnings=warnings, stdout=stdout.text()))
    if charts is not None:
        out["charts"] = charts
    return json.dumps(out, allow_nan=False)


def _arp_check(code):
    return json.dumps(check(code))
