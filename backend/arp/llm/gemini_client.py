"""LLMClient backed by Google's `google-genai` SDK, for `gemini-*` models.

Same contract as LangChainAnthropicClient: a schema-validated `output_model` instance, a bounded
validation-retry loop that shows the model its errors, SDK-level retries for transient errors, PNG
images ahead of the prompt, and the shared disk cache (keys include the model id, so Claude and Gemini
entries never collide). Structured output uses Gemini's JSON mode with the model's full JSON schema.

Caching: Gemini caches a shared request prefix of at least 4,096 tokens on its own (implicit caching);
the cached share comes back as `cached_content_token_count` and is reported as cache_read_tokens.
Explicit cache objects are not used (Gemini 4 Argon does not support them). Batch: no Gemini batch
client yet, so a batch run sends Gemini calls one by one (see llm/factory.py).

Thinking shares max_output_tokens with the answer. An answer cut off there (finish_reason MAX_TOKENS) is
resent with double the limit, up to _MAX_OUTPUT_CAP, instead of being treated as bad JSON; an answer the
API blocked raises at once. A schema Gemini rejects as too complex ("too many states") is sent again relaxed
(constraints dropped, every property required), then as plain JSON mode with the schema in the system prompt;
Pydantic validates the answer either way, and the level that worked is remembered per output model.
Extraction calls think at a low level; verifier clients keep the model default."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import importlib
import inspect
import json
import threading
import time
from pathlib import Path

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError
from pydantic_core import PydanticCustomError

from arp.llm.cache import DiskLLMCache
from arp.llm.langchain_client import _MAX_NETWORK_RETRIES, _drop_invalid_list_items, _format_validation_errors
from arp.platform.llm.base import LLMClient, LLMUsage, T

_MAX_OUTPUT_CAP = 65_536
# A call that runs past its timeout raises one of these (httpx for sync calls, aiohttp/asyncio for async ones). The SDK
# retries 408/429/5xx itself (_MAX_NETWORK_RETRIES); a timeout on the async generate path it does not, so _send does.
_TIMEOUTS: tuple[type[BaseException], ...] = (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError)


_CONSTRAINTS = ("maxItems", "minItems", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "pattern",
                "format", "default", "title")


def _relaxed(node):
    """A copy of a JSON schema without the constraints that blow up Gemini's decoder, every property required."""
    if isinstance(node, list):
        return [_relaxed(n) for n in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        if k in _CONSTRAINTS:
            continue
        if k in ("properties", "$defs"):
            out[k] = {name: _relaxed(sub) for name, sub in v.items()}
        else:
            out[k] = _relaxed(v)
    if isinstance(out.get("properties"), dict):
        out["required"] = list(out["properties"])
    return out


def _failure(model: type, msg: str) -> ValidationError:
    return ValidationError.from_exception_data(model.__name__, [{"type": PydanticCustomError("llm_output", msg), "loc": (), "input": None}])


@functools.lru_cache(maxsize=4)
def load_token_provider(spec: str | None) -> object | None:
    """`module:Name` from ARP_GEMINI_TOKEN_PROVIDER: a class is built once per process with no arguments, anything else
    is used as it is. The result must have a `token` attribute (a property is read again before every call)."""
    if not spec:
        return None
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"ARP_GEMINI_TOKEN_PROVIDER must look like module:Name, got {spec!r}.")
    try:
        found = getattr(importlib.import_module(module_name), attr)
    except (ImportError, AttributeError) as exc:
        raise ValueError(f"ARP_GEMINI_TOKEN_PROVIDER {spec!r} cannot be loaded: {exc}") from exc
    provider = found() if isinstance(found, type) else found
    # getattr_static: a `token` property is not run here (it may call gcloud, which can fail before the first call)
    if inspect.getattr_static(provider, "token", None) is None:
        raise ValueError(f"ARP_GEMINI_TOKEN_PROVIDER {spec!r} has no `token` attribute.")
    return provider


class _SharedToken:
    """The last token read from one provider and when. Shared by every GeminiClient built on that provider: the
    factory builds a client per request or agent step, so a cache inside each client would run the provider (for
    gcloud a subprocess, about a second) once per client instead of once per TTL."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.token: str | None = None
        self.at = 0.0


_shared_tokens: dict[int, tuple[object, _SharedToken]] = {}  # by id; the provider is kept so its id is never reused
_shared_tokens_lock = threading.Lock()


def _shared_token(provider: object) -> _SharedToken:
    with _shared_tokens_lock:
        return _shared_tokens.setdefault(id(provider), (provider, _SharedToken()))[1]


class GeminiClient(LLMClient):
    def __init__(
        self, api_key: str | None, model: str, cache_dir: Path, cache_enabled: bool = True, cache_refresh: bool = False,
        fallback_from: str = "", *, vertex_project: str | None = None, vertex_location: str = "global",
        thinking_level: str | None = None, base_url: str | None = None, token_provider: object | None = None,
        token_ttl: float = 0.0, timeout_s: float = 180.0, embed_timeout_s: float = 30.0, timeout_retries: int = 1,
    ) -> None:
        # Every call has a timeout (timeout_s for generate, embed_timeout_s for embed), so a hanging gateway cannot hold
        # a run forever; a call that times out is sent again up to timeout_retries times, then the timeout is raised.
        self._http = types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=_MAX_NETWORK_RETRIES + 1), base_url=base_url,
            api_version="v1beta" if base_url else None,  # a gateway serves Gemini's v1beta paths
            timeout=int(timeout_s * 1000),
        )
        # Embedding calls are sync (httpx), where the SDK's own retries (_MAX_NETWORK_RETRIES, backoff) cover timeouts as well
        # as 408/429/5xx, so a 429 burst does not end Gemini embeddings for the process; the worst case stays bounded.
        self._embed_http = self._http.model_copy(update={"timeout": int(embed_timeout_s * 1000)})
        self._timeout_retries = timeout_retries
        # A token provider stands in for the API key: its token goes in as api_key, and the SDK client is rebuilt when
        # it changes. The token is read again once it is `token_ttl` seconds old (0: before every call), and at once
        # after a 401/403, so an expiring OAuth token behind a gateway (gcloud: about an hour) is renewed mid-run.
        # The token and its age live in _SharedToken, one per provider, so new clients reuse it.
        self._token_provider = None if vertex_project else token_provider  # Vertex signs in on its own
        self._token_ttl = token_ttl
        self._shared = _shared_token(self._token_provider) if self._token_provider is not None else None
        self._clients: dict[str, genai.Client] = {}  # by token; earlier clients stay open for calls still in flight
        # Vertex AI signs in with Google application default credentials; an API key is not sent.
        if vertex_project:
            self._client = genai.Client(vertexai=True, project=vertex_project, location=vertex_location, http_options=self._http)
        elif token_provider is None:
            self._client = genai.Client(api_key=api_key, http_options=self._http)
        self.model = model
        self.fallback_from = fallback_from
        self.thinking_level = thinking_level  # "low", "medium", ...; None keeps the model's default
        self._schema_level: dict[str, int] = {}  # output model name -> 0 full schema, 1 relaxed, 2 schema in prompt
        self.cache = DiskLLMCache(cache_dir, enabled=cache_enabled, refresh=cache_refresh)

    def _sdk(self, fresh: bool = False) -> genai.Client:
        return self._client_for(None if not fresh else self._shared.token)[0]

    def _client_for(self, stale: str | None = None) -> tuple[genai.Client, str | None]:
        """The SDK client and the token it sends. With `stale` (a token the gateway refused), a new token is read unless
        another thread already replaced that one; one lock, so parallel refusals start one token read, not one each."""
        if self._token_provider is None:
            return self._client, None
        shared = self._shared
        with shared.lock:
            expired = shared.token is None or time.monotonic() - shared.at >= self._token_ttl
            if expired or (stale is not None and shared.token == stale):
                token = self._token_provider.token
                if not isinstance(token, str) or not token:
                    # never let the SDK fall back to GOOGLE_API_KEY from the environment and send that to the gateway
                    raise RuntimeError("ARP_GEMINI_TOKEN_PROVIDER returned no token.")
                shared.token, shared.at = token, time.monotonic()
            token = shared.token
            if token not in self._clients:
                # Earlier clients are kept, not closed: a call still in flight on one would be resent. A token lives
                # for an hour or so, so this holds a handful of idle clients per day.
                self._clients[token] = genai.Client(api_key=token, http_options=self._http)
            return self._clients[token], token

    def embed(self, texts: list[str], *, task_type: str, dim: int) -> list[list[float]]:
        """One embedding call: a vector of `dim` numbers per text, in input order (RETRIEVAL_DOCUMENT or RETRIEVAL_QUERY)."""
        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=dim, http_options=self._embed_http)
        client, used = self._client_for()
        try:
            result = client.models.embed_content(model=self.model, contents=texts, config=config)
        except errors.ClientError as exc:
            if not self._auth_refused(exc):
                raise
            client, _ = self._client_for(stale=used)
            result = client.models.embed_content(model=self.model, contents=texts, config=config)
        return [list(e.values or []) for e in result.embeddings or []]

    def _auth_refused(self, exc: errors.ClientError) -> bool:
        """The gateway refused the token (it may expire before the TTL ends), so the call is sent once more with a new one:
        401/403, or the 400 Google's API answers for an expired or invalid API key."""
        if self._token_provider is None:
            return False
        if exc.code in (401, 403):
            return True
        text = str(exc)
        lowered = text.lower()
        return exc.code == 400 and ("UNAUTHENTICATED" in text or "API_KEY_INVALID" in text or (
            "api key" in lowered and ("expired" in lowered or "invalid" in lowered)))

    async def _send(self, contents: list[types.Content], config: types.GenerateContentConfig) -> types.GenerateContentResponse:
        """One request; the seam tests replace. A refused token gets one resend with a new token, a timeout
        timeout_retries. The token is read in a worker thread, so a slow token provider does not stall the event loop."""
        stale, refreshed, timeouts = None, False, 0
        while True:
            client, used = await asyncio.to_thread(self._client_for, stale)
            try:
                return await client.aio.models.generate_content(model=self.model, contents=contents, config=config)
            except errors.ClientError as exc:
                if refreshed or not self._auth_refused(exc):
                    raise
                stale, refreshed = used, True
            except _TIMEOUTS:
                if timeouts >= self._timeout_retries:
                    raise
                timeouts += 1

    async def complete_structured(
        self,
        *,
        system: str,
        prompt: str,
        output_model: type[T],
        max_validation_retries: int = 2,
        temperature: float = 0.0,
        max_tokens: int = 8192,
        images: list[bytes] | None = None,
    ) -> tuple[T, LLMUsage]:
        schema = output_model.model_json_schema()
        prompt_version = hashlib.sha256(system.encode()).hexdigest()[:12]
        cache_key = self.cache.make_key(
            model=self.model, system=system, prompt=prompt, schema_name=output_model.__name__, schema_json=schema,
            temperature=temperature, image_hashes=[hashlib.sha256(b).hexdigest() for b in images] if images else None,
        )
        cached = self.cache.get(cache_key)
        if cached is not None:
            try:
                usage = LLMUsage(**{**cached["usage"], "cached": True, "provider": "google", "fallback_from": self.fallback_from})
                return output_model.model_validate(cached["result"]), usage
            except ValidationError:
                pass  # stale or corrupt entry: call the model

        def make_config(level: int, max_out: int) -> types.GenerateContentConfig:
            in_prompt = f"\n\nAnswer with one JSON object that matches this JSON schema:\n{json.dumps(schema)}" if level == 2 else ""
            return types.GenerateContentConfig(
                system_instruction=(system + in_prompt) or None,
                response_mime_type="application/json",
                response_json_schema=(schema, _relaxed(schema), None)[level],
                # temperature is not sent, as for Claude: Google advises the default for its reasoning models, and the
                # disk cache is what makes a run reproducible. It stays in the cache key and the LLMClient contract.
                max_output_tokens=max_out,
                thinking_config=types.ThinkingConfig(thinking_level=self.thinking_level.upper()) if self.thinking_level else None,
            )

        level = self._schema_level.get(output_model.__name__, 0)
        config = make_config(level, max_tokens)
        parts = [*(types.Part.from_bytes(data=b, mime_type="image/png") for b in images or []), types.Part.from_text(text=prompt)]
        contents = [types.Content(role="user", parts=parts)]
        totals = {"input": 0, "output": 0, "cached": 0}
        last_error: ValidationError | None = None

        for attempt in range(1, max_validation_retries + 2):
            while True:
                try:
                    response = await self._send(contents, config)
                    break
                except errors.ClientError as exc:
                    if exc.code != 400 or "too many states" not in str(exc) or level == 2:
                        raise
                    level += 1
                    self._schema_level[output_model.__name__] = level
                    config = make_config(level, config.max_output_tokens or max_tokens)
            u = response.usage_metadata
            if u is not None:
                totals["input"] += u.prompt_token_count or 0  # includes the cached share
                totals["output"] += (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)  # thinking is billed as output
                totals["cached"] += u.cached_content_token_count or 0
            text = response.text or ""
            candidates = getattr(response, "candidates", None) or []
            finish = candidates[0].finish_reason if candidates else None
            if finish == types.FinishReason.MAX_TOKENS:
                limit = config.max_output_tokens or max_tokens
                last_error = _failure(output_model, f"answer cut off at max_output_tokens={limit} (thinking counts toward it)")
                if limit >= _MAX_OUTPUT_CAP:
                    break
                config = config.model_copy(update={"max_output_tokens": min(limit * 2, _MAX_OUTPUT_CAP)})
                continue
            blocked = getattr(getattr(response, "prompt_feedback", None), "block_reason", None)
            if not text and (blocked or finish not in (None, types.FinishReason.STOP)):
                raise _failure(output_model, f"Gemini returned no answer: {blocked or finish}")
            dropped = 0
            try:
                raw = json.loads(text)
                instance = output_model.model_validate(raw)
            except json.JSONDecodeError:
                last_error = _failure(output_model, "no JSON returned")
                contents += [types.Content(role="model", parts=[types.Part.from_text(text=text)]),
                             types.Content(role="user", parts=[types.Part.from_text(text="Answer with one JSON object matching the schema. Try again.")])]
                continue
            except ValidationError as exc:
                instance, dropped = _drop_invalid_list_items(output_model, raw, exc) if isinstance(raw, dict) else (None, 0)
                if instance is None:
                    last_error = exc
                    contents += [
                        types.Content(role="model", parts=[types.Part.from_text(text=text)]),
                        types.Content(role="user", parts=[types.Part.from_text(text=(
                            f"Your JSON failed schema validation on these fields:\n{_format_validation_errors(exc)}\n\n"
                            "Return the whole JSON object again, fixing every field listed above and leaving every other "
                            "field exactly as it was."
                        ))]),
                    ]
                    continue

            usage = LLMUsage(
                input_tokens=totals["input"], output_tokens=totals["output"], cache_read_tokens=totals["cached"],
                attempts=attempt, model=self.model, prompt_version=prompt_version, provider="google", dropped_items=dropped,
                fallback_from=self.fallback_from,
            )
            self.cache.set(cache_key, {"result": instance.model_dump(mode="json"), "usage": usage.model_dump(exclude={"cached", "fallback_from"})})
            return instance, usage

        assert last_error is not None
        raise last_error

