"""Process-wide registry of the domain read adapters, filled by `arp.runtime.container.wire()`."""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

from arp.platform.semantic.ports import PORT_NAMES

_adapters: dict[str, Any] | None = None


def register_semantic_adapters(**adapters: Any) -> None:
    """Register adapters keyed by port name (see `ports.PORT_NAMES`); a later call adds or replaces ports."""
    global _adapters
    unknown = sorted(set(adapters) - set(PORT_NAMES))
    if unknown:
        raise ValueError(f"unknown semantic port(s): {', '.join(unknown)}")
    _adapters = {**(_adapters or {}), **adapters}


def adapters() -> MappingProxyType[str, Any]:
    """The registered adapters by port name; RuntimeError when `wire()` never ran."""
    if _adapters is None:
        raise RuntimeError("Semantic adapters not registered; call arp.runtime.container.wire() at startup.")
    return MappingProxyType(_adapters)


def get(port: str) -> Any:
    """The adapter for one port; RuntimeError when it is not registered (yet)."""
    try:
        return adapters()[port]
    except KeyError:
        raise RuntimeError(f"No semantic adapter registered for {port}.") from None
