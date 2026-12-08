"""embed_model=gemini: gemini-embedding-001 (or a gateway's name for it) ranks hybrid retrieval's vector side."""

import logging
from pathlib import Path

import numpy as np
import pytest

from arp import compute_client
from arp.config import Settings
from arp.llm import factory
from arp.llm.gemini_client import GeminiClient
from arp.retrieval import embeddings
from arp.retrieval import select_evidence as se
from arp.retrieval.select_evidence import select_relevant_chunks
from arp.schemas.common import DocType, DocumentChunk


def _chunk(text, start=0):
    return DocumentChunk(doc_id="d1", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, text=text,
                         char_start=start, char_end=start + len(text))


CHUNKS = [_chunk(t, i * 100) for i, t in enumerate(["capex rose", "capex fell sharply", "unrelated words"])]


class _DictStore:
    def __init__(self):
        self.rows: dict[tuple[str, str], np.ndarray] = {}

    def lookup_embeddings(self, chunk_ids, model):
        return {c: self.rows[(c, model)] for c in chunk_ids if (c, model) in self.rows}

    def store_embeddings(self, vectors, model):
        self.rows.update({(c, model): v for c, v in vectors.items()})


class _LocalMiniLM:
    def embed(self, texts):
        return [np.eye(384, dtype=np.float32)[len(t) % 384] + 0.01 for t in texts]


class _FakeGemini:
    def __init__(self, dim=768, fail=False):
        self.calls: list[tuple[list[str], str, int]] = []
        self.dim, self.fail = dim, fail

    def embed(self, texts, *, task_type, dim):
        self.calls.append((list(texts), task_type, dim))
        if self.fail:
            raise RuntimeError("404 model not found")
        rng = np.random.default_rng(len(self.calls))
        return rng.random((len(texts), self.dim)).tolist()


@pytest.fixture
def gemini(monkeypatch):
    settings = Settings(gemini_api_key="k", gemini_embed_model="gemini-embedding-001-eu", gemini_embed_batch=2)  # gitleaks:allow
    fake = _FakeGemini()
    monkeypatch.setattr("arp.config.get_settings", lambda: settings)
    monkeypatch.setattr(factory, "build_gemini_embed_client", lambda s: fake)
    monkeypatch.setattr(se, "_gemini_embed_failed", False)
    monkeypatch.setattr(se, "_gemini_clients", {})
    monkeypatch.setattr(embeddings, "_get_model", lambda: _LocalMiniLM())
    monkeypatch.setattr(compute_client, "_warned", set())
    return settings, fake


def _rank(store=None):
    explain: dict = {}
    out = select_relevant_chunks(CHUNKS, ["capex"], max_chunks=3, hybrid_retrieval_enabled=True,
                                 content_store=store or _DictStore(), explain=explain, embed_model="gemini")
    return [c.chunk_id for c in out], explain


def test_defaults():
    s = Settings()
    assert (s.embed_model, s.gemini_embed_model, s.gemini_embed_dim, s.gemini_embed_batch) == ("minilm", "gemini-embedding-001", 768, 100)
    with pytest.raises(ValueError):
        Settings(gemini_embed_dim=4096)


def test_gemini_ranks_with_task_types_batches_and_dim(gemini):
    _, fake = gemini
    store = _DictStore()
    ids, explain = _rank(store)
    assert len(ids) == 3 and explain["embed_model"] == "gemini"
    assert [len(t) for t, _, _ in fake.calls] == [2, 1, 1]  # 3 chunks in batches of 2, then the query
    assert [k for _, k, _ in fake.calls] == ["RETRIEVAL_DOCUMENT", "RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]
    assert {d for _, _, d in fake.calls} == {768}
    assert {m for _, m in store.rows} == {"gemini-embedding-001-eu@768"}
    _rank(store)  # chunk vectors are cached; only the query is sent again
    assert [k for _, k, _ in fake.calls[3:]] == ["RETRIEVAL_QUERY"]


def test_failure_falls_back_to_minilm_once_per_process(gemini, caplog):
    _, fake = gemini
    fake.fail = True
    with caplog.at_level(logging.WARNING):
        _, explain = _rank()
        _, again = _rank()
    assert explain["embed_model"] == "embed" and again["embed_model"] == "embed"
    assert len(fake.calls) == 1
    assert "Gemini embedding with gemini-embedding-001-eu failed" in caplog.text
    assert "arp-models unavailable" not in caplog.text


def test_wrong_dim_falls_back(gemini):
    _, fake = gemini
    fake.dim = 3072
    assert _rank()[1]["embed_model"] == "embed"


def test_no_gemini_sign_in_falls_back(gemini, monkeypatch, caplog):
    monkeypatch.setattr("arp.config.get_settings", lambda: Settings(gemini_api_key=None))
    with caplog.at_level(logging.WARNING):
        assert _rank()[1]["embed_model"] == "embed"
    assert "no Gemini sign-in" in caplog.text


def test_client_sends_output_dimensionality(tmp_path: Path):
    client = GeminiClient(api_key="k", model="gemini-embedding-001-eu", cache_dir=tmp_path, cache_enabled=False)  # gitleaks:allow
    seen = {}

    class _Models:
        def embed_content(self, *, model, contents, config):
            seen.update(model=model, contents=contents, task=config.task_type, dim=config.output_dimensionality)

            class _E:
                values = [0.1, 0.2]
            return type("R", (), {"embeddings": [_E(), _E()]})()

    client._client = type("C", (), {"models": _Models()})()
    assert client.embed(["a", "b"], task_type="RETRIEVAL_DOCUMENT", dim=2) == [[0.1, 0.2], [0.1, 0.2]]
    assert seen == {"model": "gemini-embedding-001-eu", "contents": ["a", "b"], "task": "RETRIEVAL_DOCUMENT", "dim": 2}


def test_embed_client_uses_the_gateway_sign_in(tmp_path, monkeypatch):
    class Tok:
        token = "t"
    monkeypatch.setattr(factory, "load_token_provider", lambda spec: Tok())
    s = Settings(gemini_base_url="https://gw.example", gemini_token_provider="m:Tok", gemini_embed_model="gemini-embedding-001-eu",
                 cache_dir=tmp_path)
    c = factory.build_gemini_embed_client(s)
    assert c.model == "gemini-embedding-001-eu" and c._token_provider is not None and c._http.base_url == "https://gw.example"


def test_fallback_never_mixes_dimensions(gemini):
    """Chunks embedded with Gemini, then the query call fails: MiniLM ranks the field from its own rows only."""
    _, fake = gemini
    real = fake.embed

    def fail_on_query(texts, *, task_type, dim):
        if task_type == "RETRIEVAL_QUERY":
            raise RuntimeError("503")
        return real(texts, task_type=task_type, dim=dim)

    fake.embed = fail_on_query
    store = _DictStore()
    ids, explain = _rank(store)
    assert explain["embed_model"] == "embed" and len(ids) == 3
    dims = {(model, len(v)) for (_, model), v in store.rows.items()}
    assert ("gemini-embedding-001-eu@768", 768) in dims
    assert {d for m, d in dims if not m.startswith("gemini")} == {384}  # MiniLM's chunk and query rows


def test_a_failing_client_build_falls_back_to_minilm(gemini, monkeypatch, caplog):
    def broken(settings):
        raise RuntimeError("`gcloud` is not on PATH")

    monkeypatch.setattr(factory, "build_gemini_embed_client", broken)
    with caplog.at_level(logging.WARNING):
        assert _rank()[1]["embed_model"] == "embed"
    assert "gcloud" in caplog.text
