from __future__ import annotations

import logging

from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.llm.batching_client import BatchingLLMClient
from arp.llm.fallback_client import FallbackLLMClient
from arp.llm.gemini_client import GeminiClient, load_token_provider
from arp.llm.langchain_client import LangChainAnthropicClient
from arp.platform.llm.base import LLMClient

log = logging.getLogger("arp.llm.fallback_client")


def batch_settings(settings: Settings, batch: bool) -> Settings:
    """`settings` for a batch run when `batch`, else `settings` itself."""
    if not batch:
        return settings
    return settings.model_copy(update={"llm_batch": True, "max_concurrent_llm_calls": settings.batch_concurrency})


def build_llm_client(
    settings: Settings, *, model: str | None = None, cache_refresh: bool | None = None, verifier: bool = False,
) -> LLMClient:
    if settings.standins_dir is not None:
        from arp.standins import StandInLLMClient

        return StandInLLMClient(settings.standins_dir)
    model = model or settings.llm_model
    refresh = settings.llm_cache_refresh if cache_refresh is None else cache_refresh
    vertex = dict(vertex_project=settings.gcp_project, vertex_location=settings.gcp_location) if settings.gemini_use_vertex else {}
    if settings.gemini_base_url or settings.gemini_token_provider:
        vertex["base_url"] = settings.gemini_base_url

    vertex |= _gemini_timeouts(settings)

    def provider() -> dict:  # loaded only when a Gemini client is built, so a broken setting leaves Claude runs alone
        if not settings.gemini_token_provider:
            return {}
        return {"token_provider": load_token_provider(settings.gemini_token_provider), "token_ttl": settings.gemini_token_ttl_seconds}
    if model.startswith("gemini-"):
        if not settings.gemini_available:
            raise NotConfigured(f"ARP_GEMINI_API_KEY is not set, and the run uses the Gemini model {model}.")
        # shortcut: no Gemini batch client, so a batch run sends Gemini calls one by one; add one if volume needs it
        return GeminiClient(
            api_key=settings.gemini_api_key, model=model, cache_dir=settings.cache_dir,
            cache_enabled=settings.llm_cache_enabled, cache_refresh=refresh, **vertex, **provider(),
            thinking_level=None if verifier else "low",
        )
    gemini_model = settings.gemini_fallback_verifier_model if verifier else settings.gemini_fallback_model
    independence = ""
    if verifier and settings.gemini_fallback_model == settings.gemini_fallback_verifier_model:
        independence = " The verifier now runs on the same Gemini model as the extractor: verifier independence is relaxed."
    warning = f"Claude model {model} is replaced by Gemini model {gemini_model}.{independence}"

    def gemini() -> GeminiClient:
        return GeminiClient(
            api_key=settings.gemini_api_key, model=gemini_model, cache_dir=settings.cache_dir,
            cache_enabled=settings.llm_cache_enabled, cache_refresh=refresh, fallback_from=model, **vertex, **provider(),
            thinking_level=None if verifier else "low",
        )

    if not settings.anthropic_api_key and settings.gemini_available:
        log.warning(warning)
        return gemini()
    if not settings.anthropic_api_key:
        raise NotConfigured(
            "ARP_ANTHROPIC_API_KEY is not set. Provide an Anthropic API key via environment variable "
            "or a .env file before running any agent pipeline."
        )
    kwargs = dict(
        api_key=settings.anthropic_api_key,
        model=model,
        cache_dir=settings.cache_dir,
        cache_enabled=settings.llm_cache_enabled,
        cache_refresh=refresh,
        prompt_cache_enabled=settings.llm_prompt_cache_enabled,
    )
    if settings.llm_batch:
        # A new client per call: batch waits and cancels follow the run that awaits them.
        primary: LLMClient = BatchingLLMClient(**kwargs, batch_log=settings.cache_dir / "llm_batches.jsonl")
    else:
        primary = LangChainAnthropicClient(**kwargs)
    return FallbackLLMClient(primary, gemini, warning) if settings.gemini_available else primary


def _gemini_timeouts(settings: Settings) -> dict:
    return dict(timeout_s=settings.gemini_timeout_seconds, embed_timeout_s=settings.gemini_embed_timeout_seconds,
                timeout_retries=settings.gemini_timeout_retries)


def build_gemini_embed_client(settings: Settings) -> GeminiClient:
    """A GeminiClient for settings.gemini_embed_model with the same sign-in as the Gemini LLM clients (key, Vertex or gateway)."""
    if not settings.gemini_available:
        raise NotConfigured("embed_model is gemini, but no Gemini sign-in is configured (ARP_GEMINI_API_KEY, Vertex or a gateway).")
    extra: dict = dict(vertex_project=settings.gcp_project, vertex_location=settings.gcp_location) if settings.gemini_use_vertex else {}
    if settings.gemini_base_url or settings.gemini_token_provider:
        extra["base_url"] = settings.gemini_base_url
    if settings.gemini_token_provider:
        extra["token_provider"] = load_token_provider(settings.gemini_token_provider)
        extra["token_ttl"] = settings.gemini_token_ttl_seconds
    extra |= _gemini_timeouts(settings)
    return GeminiClient(
        api_key=settings.gemini_api_key, model=settings.gemini_embed_model, cache_dir=settings.cache_dir, cache_enabled=False, **extra,
    )


def build_verifier_llm_client(settings: Settings) -> LLMClient:
    """A second client, deliberately on `llm_verifier_model` rather than
    `llm_model`, for every independent Verifier/Kritiker call (extraction,
    financials). Decorrelates errors: an extractor and a verifier running
    on identical weights can both miss the same class of mistake, which
    defeats the point of an "independent" verification pass. Shares the
    same disk cache directory as the extractor client -- cache keys already
    include the model id, so entries for the two models never collide."""
    return build_llm_client(
        settings, model=settings.llm_verifier_model, verifier=True,
        cache_refresh=settings.llm_cache_refresh or settings.llm_verifier_cache_refresh,
    )
