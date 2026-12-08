"""One short paragraph for an Ask ARP card, written by the model from facts the server already computed.

Every number and button on the card comes from the facts, never from the paragraph. With no model key, no stand-in
file, or any model error, the caller's template text is the answer, so a card never fails because the model did."""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel

from arp.config import Settings
from arp.llm.factory import build_llm_client

logger = logging.getLogger(__name__)
MAX_CHARS = 600
_SYSTEM = (
    "You write one short paragraph (at most two sentences, plain words) for an analyst reviewing extracted values. "
    "Use only the facts you are given. Do not add numbers, names, buttons or advice that is not in them."
)


class ArgusAssistText(BaseModel):
    message: str


async def assist_message(settings: Settings, facts: dict, template: str) -> str:
    """The model's paragraph about `facts`, or `template` when the model cannot answer."""
    try:
        llm = build_llm_client(settings)
        out, _usage = await llm.complete_structured(
            system=_SYSTEM, prompt=json.dumps(facts, default=str, sort_keys=True), output_model=ArgusAssistText,
            max_tokens=300)
    except Exception as exc:  # noqa: BLE001 - not configured, no stand-in, timeout: the template stands in
        logger.info("assist text falls back to its template: %s", exc)
        return template
    message = out.message.strip()
    return message[:MAX_CHARS] if message else template
