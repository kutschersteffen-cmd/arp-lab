"""Gateway sign-in: token as api_key, api_version v1beta, token reused for a TTL and
read again after it or after a 401/403 (LLM and embedding calls alike)."""

import json
import os
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import pytest
from google.genai import types
from pydantic import BaseModel

from arp.config import Settings
from arp.llm import factory, gemini_client
from arp.llm.gemini_client import _TIMEOUTS, GeminiClient
from arp.platform.llm.gcloud_token import GcloudTokenProvider


class Answer(BaseModel):
    value: int


class _Gateway(BaseHTTPRequestHandler):
    seen: list[tuple[str, str | None]] = []
    refuse: set[str] = set()  # tokens answered with 401
    refuse_400: set[str] = set()  # tokens answered with Google's 400 for an expired API key
    bad_request: set[str] = set()  # tokens answered with an ordinary 400

    def do_POST(self):  # noqa: N802 - http.server's name
        self.rfile.read(int(self.headers["Content-Length"]))
        key = self.headers.get("x-goog-api-key")
        _Gateway.seen.append((self.path, key))
        if key in _Gateway.refuse:
            status, body = 401, {"error": {"code": 401, "message": "token expired", "status": "UNAUTHENTICATED"}}
        elif key in _Gateway.refuse_400:
            status, body = 400, {"error": {"code": 400, "message": "API key expired. Please renew the API key.",
                                           "status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}
        elif key in _Gateway.bad_request:
            status, body = 400, {"error": {"code": 400, "message": "Invalid JSON payload", "status": "INVALID_ARGUMENT"}}
        elif self.path.endswith(":batchEmbedContents"):
            status, body = 200, {"embeddings": [{"values": [0.5, 0.5]}]}
        else:
            status, body = 200, {
                "candidates": [{"content": {"role": "model", "parts": [{"text": '{"value": 7}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3},
            }
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.fixture
def gateway():
    _Gateway.seen, _Gateway.refuse, _Gateway.refuse_400, _Gateway.bad_request = [], set(), set(), set()
    server = HTTPServer(("127.0.0.1", 0), _Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


class _Counting:
    def __init__(self):
        self.reads = 0

    @property
    def token(self):
        self.reads += 1
        return f"tok-{self.reads}"


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(gemini_client.time, "monotonic", lambda: now["t"])
    return now


def _client(tmp_path, gateway, provider, model="gemini-3.8-flash-eu", ttl=2700):
    return GeminiClient(api_key=None, model=model, cache_dir=tmp_path, cache_enabled=False, base_url=gateway,
                        token_provider=provider, token_ttl=ttl)


async def test_token_is_the_api_key_on_v1beta_and_reused_until_the_ttl(tmp_path, gateway, clock):
    provider = _Counting()
    client = _client(tmp_path, gateway, provider)
    for _ in range(3):
        assert (await client.complete_structured(system="s", prompt="p", output_model=Answer))[0].value == 7
    clock["t"] += 2699
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    clock["t"] += 2
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert [k for _, k in _Gateway.seen] == ["tok-1"] * 4 + ["tok-2"]
    assert provider.reads == 2
    assert all(p.startswith("/v1beta/models/gemini-3.8-flash-eu:generateContent") for p, _ in _Gateway.seen)


async def test_clients_on_one_provider_share_the_token_until_the_ttl(tmp_path, gateway, clock):
    provider = _Counting()
    for _ in range(3):  # the factory builds a new client per request
        client = _client(tmp_path, gateway, provider)
        await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert provider.reads == 1
    clock["t"] += 2701
    await _client(tmp_path, gateway, provider).complete_structured(system="s", prompt="p", output_model=Answer)
    assert [k for _, k in _Gateway.seen] == ["tok-1"] * 3 + ["tok-2"]
    assert provider.reads == 2


async def test_a_refusal_seen_by_one_client_renews_the_token_for_the_next_client(tmp_path, gateway, clock):
    provider = _Counting()
    await _client(tmp_path, gateway, provider).complete_structured(system="s", prompt="p", output_model=Answer)
    _Gateway.refuse = {"tok-1"}
    await _client(tmp_path, gateway, provider).complete_structured(system="s", prompt="p", output_model=Answer)
    await _client(tmp_path, gateway, provider).complete_structured(system="s", prompt="p", output_model=Answer)
    assert [k for _, k in _Gateway.seen] == ["tok-1", "tok-1", "tok-2", "tok-2"]
    assert provider.reads == 2


async def test_two_providers_do_not_share_a_token(tmp_path, gateway, clock):
    first, second = _Counting(), _Counting()
    await _client(tmp_path, gateway, first).complete_structured(system="s", prompt="p", output_model=Answer)
    await _client(tmp_path, gateway, second).complete_structured(system="s", prompt="p", output_model=Answer)
    assert (first.reads, second.reads) == (1, 1)


async def test_a_401_reads_a_new_token_and_resends_once(tmp_path, gateway, clock):
    provider = _Counting()
    client = _client(tmp_path, gateway, provider)
    await client.complete_structured(system="s", prompt="p", output_model=Answer)
    _Gateway.refuse = {"tok-1"}  # revoked early, inside the TTL
    assert (await client.complete_structured(system="s", prompt="p", output_model=Answer))[0].value == 7
    assert [k for _, k in _Gateway.seen] == ["tok-1", "tok-1", "tok-2"]


async def test_a_401_with_the_new_token_too_is_raised(tmp_path, gateway, clock):
    client = _client(tmp_path, gateway, _Counting())
    _Gateway.refuse = {"tok-1", "tok-2"}
    with pytest.raises(gemini_client.errors.ClientError):
        await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert len(_Gateway.seen) == 2


def test_embeddings_refresh_the_same_way(tmp_path, gateway, clock):
    provider = _Counting()
    client = _client(tmp_path, gateway, provider, model="gemini-embedding-001-eu")
    assert client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=2) == [[0.5, 0.5]]
    _Gateway.refuse = {"tok-1"}
    assert client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=2) == [[0.5, 0.5]]
    clock["t"] += 2701
    client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=2)
    assert [k for _, k in _Gateway.seen] == ["tok-1", "tok-1", "tok-2", "tok-3"]
    assert all(p == "/v1beta/models/gemini-embedding-001-eu:batchEmbedContents" for p, _ in _Gateway.seen)


def test_factory_passes_the_ttl_to_llm_and_embedding_clients(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "load_token_provider", lambda spec: _Counting())
    s = Settings(anthropic_api_key=None, gemini_api_key=None, cache_dir=tmp_path, gemini_base_url="https://gateway.invalid",
                 gemini_token_provider="arp.platform.llm.gcloud_token:GcloudTokenProvider", llm_model="gemini-3.8-flash-eu")
    assert s.gemini_token_ttl_seconds == 300
    llm, emb = factory.build_llm_client(s), factory.build_gemini_embed_client(s)
    for c in (llm, emb):
        assert c._token_ttl == 300 and c._http.api_version == "v1beta" and c._http.base_url == "https://gateway.invalid"


def _fake_gcloud(tmp_path, body):
    exe = tmp_path / "gcloud"
    exe.write_text(f"#!/bin/sh\n{body}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def test_gcloud_provider_returns_the_printed_token(tmp_path, monkeypatch):
    _fake_gcloud(tmp_path, '[ "$1 $2" = "auth print-access-token" ] && echo "ya29.abc"')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    assert GcloudTokenProvider().token == "ya29.abc"


def test_gcloud_provider_fails_clearly(tmp_path, monkeypatch):
    _fake_gcloud(tmp_path, 'echo "not signed in" >&2; exit 1')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    with pytest.raises(RuntimeError, match="exit code 1: not signed in"):
        _ = GcloudTokenProvider().token
    with pytest.raises(RuntimeError, match="not on PATH"):
        _ = GcloudTokenProvider(command="no-such-gcloud").token


def test_gcloud_provider_loads_from_the_setting():
    from arp.llm.gemini_client import load_token_provider

    load_token_provider.cache_clear()
    assert isinstance(load_token_provider("arp.platform.llm.gcloud_token:GcloudTokenProvider"), GcloudTokenProvider)


def test_loading_the_provider_does_not_read_the_token(tmp_path, monkeypatch):
    """A signed-out or failing gcloud must not break loading (the token is read at the first call, where a failing
    embedding client falls back to MiniLM)."""
    from arp.llm.gemini_client import load_token_provider

    _fake_gcloud(tmp_path, 'echo "not signed in" >&2; exit 1')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    load_token_provider.cache_clear()
    provider = load_token_provider("arp.platform.llm.gcloud_token:GcloudTokenProvider")
    with pytest.raises(RuntimeError, match="not signed in"):
        _ = provider.token
    load_token_provider.cache_clear()


class _Slow(BaseHTTPRequestHandler):
    """Answers like _Gateway, but the first `hang` requests sleep past the client's timeout."""

    seen: list[str] = []
    hang = 0

    def do_POST(self):  # noqa: N802 - http.server's name
        self.rfile.read(int(self.headers["Content-Length"]))
        _Slow.seen.append(self.path)
        if len(_Slow.seen) <= _Slow.hang:
            time.sleep(1.0)
        body = {"embeddings": [{"values": [1.0]}]} if self.path.endswith("batchEmbedContents") else {
            "candidates": [{"content": {"role": "model", "parts": [{"text": '{"value": 7}'}]}, "finishReason": "STOP"}]}
        raw = json.dumps(body).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError:  # the client gave up on this request
            pass

    def log_message(self, *args):
        pass


@pytest.fixture
def slow():
    _Slow.seen, _Slow.hang = [], 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _timed(tmp_path, url, retries=1, model="gemini-3.8-flash-eu"):
    return GeminiClient(api_key=None, model=model, cache_dir=tmp_path, cache_enabled=False, base_url=url,
                        token_provider=_Counting(), token_ttl=2700, timeout_s=0.3, embed_timeout_s=0.3, timeout_retries=retries)


async def test_a_hanging_generate_call_times_out_and_is_sent_again(tmp_path, slow):
    _Slow.hang = 1
    answer, _ = await _timed(tmp_path, slow).complete_structured(system="s", prompt="p", output_model=Answer)
    assert answer.value == 7 and len(_Slow.seen) == 2


async def test_generate_timeouts_are_bounded(tmp_path, slow):
    _Slow.hang = 10
    started = time.monotonic()
    with pytest.raises(_TIMEOUTS):
        await _timed(tmp_path, slow, retries=1).complete_structured(system="s", prompt="p", output_model=Answer)
    assert len(_Slow.seen) <= 10 and time.monotonic() - started < 8


def test_a_hanging_embed_call_times_out_and_is_bounded(tmp_path, slow):
    _Slow.hang = 1
    client = _timed(tmp_path, slow, model="gemini-embedding-001-eu")
    assert client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=1) == [[1.0]]
    assert _Slow.seen[-1] == "/v1beta/models/gemini-embedding-001-eu:batchEmbedContents"
    _Slow.seen, _Slow.hang = [], 100
    client._embed_http.retry_options = types.HttpRetryOptions(attempts=5, initial_delay=0.01, max_delay=0.05)  # fast backoff
    started = time.monotonic()
    with pytest.raises(_TIMEOUTS):
        client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=1)
    assert len(_Slow.seen) == 5 and time.monotonic() - started < 8  # the SDK's attempts, then raised


def test_factory_passes_the_timeouts(tmp_path, monkeypatch):
    monkeypatch.setattr(factory, "load_token_provider", lambda spec: _Counting())
    s = Settings(anthropic_api_key=None, gemini_api_key=None, cache_dir=tmp_path, gemini_base_url="https://gateway.invalid",
                 gemini_token_provider="m:P", llm_model="gemini-3.8-flash-eu", gemini_timeout_seconds=90)
    assert (Settings().gemini_timeout_seconds, Settings().gemini_embed_timeout_seconds, Settings().gemini_timeout_retries) == (180, 30, 1)
    for c in (factory.build_llm_client(s), factory.build_gemini_embed_client(s)):
        assert c._http.timeout == 90_000 and c._embed_http.timeout == 30_000 and c._timeout_retries == 1
        assert c._embed_http.retry_options.attempts == 5 and c._embed_http.base_url == "https://gateway.invalid"


async def test_googles_400_for_an_expired_key_also_reads_a_new_token(tmp_path, gateway, clock):
    client = _client(tmp_path, gateway, _Counting())
    _Gateway.refuse_400 = {"tok-1"}
    assert (await client.complete_structured(system="s", prompt="p", output_model=Answer))[0].value == 7
    assert [k for _, k in _Gateway.seen] == ["tok-1", "tok-2"]


async def test_an_ordinary_400_is_not_a_token_refusal(tmp_path, gateway, clock):
    provider = _Counting()
    client = _client(tmp_path, gateway, provider)
    _Gateway.bad_request = {"tok-1"}
    with pytest.raises(gemini_client.errors.ClientError):
        await client.complete_structured(system="s", prompt="p", output_model=Answer)
    assert provider.reads == 1


def test_parallel_refusals_read_one_new_token(tmp_path, gateway, clock):
    from concurrent.futures import ThreadPoolExecutor

    provider = _Counting()
    client = _client(tmp_path, gateway, provider, model="gemini-embedding-001-eu")
    client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=2)
    _Gateway.refuse = {"tok-1"}
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: client.embed(["a"], task_type="RETRIEVAL_DOCUMENT", dim=2), range(8)))
    assert results == [[[0.5, 0.5]]] * 8
    assert provider.reads == 2  # tok-1, then one replacement for all eight refusals


def test_gcloud_provider_never_waits_for_input(tmp_path, monkeypatch):
    _fake_gcloud(tmp_path, 'read answer && echo "tok-$answer" || { echo "reauth needed" >&2; exit 1; }')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    with pytest.raises(RuntimeError, match="reauth needed"):
        _ = GcloudTokenProvider().token


def test_gcloud_provider_timeout_is_a_clear_error(tmp_path, monkeypatch):
    import subprocess

    _fake_gcloud(tmp_path, "echo x")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    def hang(*a, **kw):
        raise subprocess.TimeoutExpired(cmd="gcloud", timeout=20)

    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(RuntimeError, match="did not answer within 20 s"):
        _ = GcloudTokenProvider().token
