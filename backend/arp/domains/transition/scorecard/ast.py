"""The safe conditional-rule AST (D5): nodes `{"op", "args"}`, leaves `{"ref"}` or `{"const"}`. No eval."""

from __future__ import annotations

from typing import Any

MAX_DEPTH = 8
_ARITY = {"not": (1, 1), "gt": (2, 2), "gte": (2, 2), "eq": (2, 2), "lte": (2, 2), "lt": (2, 2), "if": (3, 3),
          "and": (1, None), "or": (1, None)}
_COMPARE = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "eq": lambda a, b: a == b,
            "lte": lambda a, b: a <= b, "lt": lambda a, b: a < b}


def check(node: Any, depth: int = 1) -> None:
    """Raise ValueError unless `node` is a well-formed AST at most MAX_DEPTH levels deep."""
    if depth > MAX_DEPTH:
        raise ValueError(f"conditional AST is deeper than {MAX_DEPTH} levels")
    if not isinstance(node, dict):
        raise ValueError("conditional AST node must be an object")
    keys = set(node)
    if keys == {"ref"} and isinstance(node["ref"], str):
        return
    if keys == {"const"} and isinstance(node["const"], bool | int | float | str):
        return
    if keys != {"op", "args"}:
        raise ValueError(f"conditional AST node has keys {sorted(keys)}; allowed: op+args, ref, const")
    op, args = node["op"], node["args"]
    if op not in _ARITY or not isinstance(args, list):
        raise ValueError(f"conditional AST op {op!r} is not allowed")
    low, high = _ARITY[op]
    if len(args) < low or (high is not None and len(args) > high):
        raise ValueError(f"conditional AST op {op} takes {low}{'' if high == low else '+'} args")
    for arg in args:
        check(arg, depth + 1)


def missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().upper() == "N/A")


def number(value: Any) -> float | None:
    if isinstance(value, bool) or missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _compare(op: str, a: Any, b: Any) -> bool:
    if missing(a) or missing(b):
        return False
    x, y = number(a), number(b)
    if x is not None and y is not None:
        return _COMPARE[op](x, y)
    if op == "eq":
        return str(a).strip().upper() == str(b).strip().upper()
    return False


def evaluate(node: dict, values: dict[str, Any]) -> Any:
    """The node's value for one company; a missing ref is None and every comparison with it is false."""
    if "ref" in node:
        value = values.get(node["ref"])
        return None if missing(value) else value
    if "const" in node:
        return node["const"]
    op, args = node["op"], node["args"]
    if op == "if":
        return evaluate(args[1] if evaluate(args[0], values) else args[2], values)
    if op == "not":
        return not evaluate(args[0], values)
    if op == "and":
        return all(evaluate(a, values) for a in args)
    if op == "or":
        return any(evaluate(a, values) for a in args)
    return _compare(op, evaluate(args[0], values), evaluate(args[1], values))


def max_output(node: dict) -> float:
    """The largest number the node can yield, for `pct_of_max`: an `if` takes its larger branch, anything
    boolean or unknown counts as 1."""
    if "const" in node:
        n = number(node["const"])
        return n if n is not None else 1.0
    if node.get("op") == "if":
        return max(max_output(node["args"][1]), max_output(node["args"][2]))
    return 1.0
