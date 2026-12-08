"""Deterministic, zero-LLM semantic layer: ontology, trust tiers, metric catalog and the adapter registry
(spec agent-semantic-layer-ontology, D18). Imports only `arp.platform.*` and `arp.core.*`; store adapters live
in the owning domains and are registered by `arp.runtime.container.wire()`."""
