"""Masks secrets in text before it is stored: API keys and bearer tokens in a prompt or an answer."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

MASK = "***"

_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),  # Anthropic API key
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),  # Google API key
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+"),  # an Authorization header value
]


def mask_secrets(text: str, literals: Iterable[str | None] = ()) -> str:
    """`text` with every known secret pattern, and every literal secret given (the configured keys), replaced by `***`."""
    for literal in literals:
        if literal:
            text = text.replace(literal, MASK)
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return text


def mask_value(value: Any, literals: Iterable[str | None] = ()) -> Any:
    """`value` (parsed JSON) with every string inside masked."""
    literals = tuple(literals)
    if isinstance(value, str):
        return mask_secrets(value, literals)
    if isinstance(value, list):
        return [mask_value(v, literals) for v in value]
    if isinstance(value, dict):
        return {k: mask_value(v, literals) for k, v in value.items()}
    return value
