"""backend/scripts/jupyter_models.py: the offline model cache of scripts/launch_jupyter.sh models|check."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import jupyter_models  # noqa: E402


def test_check_prints_one_line_per_model_and_fails_on_a_missing_one(monkeypatch, capsys):
    calls = []

    def load(key, *, offline):
        calls.append((key, offline))
        if key == "nli":
            raise OSError("not in the cache\nsecond line")

    monkeypatch.setattr(jupyter_models, "load", load)
    monkeypatch.delenv("ARP_LAUNCH_MODELS", raising=False)
    assert jupyter_models.main("check") == 1
    assert capsys.readouterr().out.splitlines() == [
        "ok model cache embed", "ok model cache rerank", "FAIL model cache nli: not in the cache",
        "ok model cache docling"]
    assert calls == [("embed", True), ("rerank", True), ("nli", True), ("docling", True)]


def test_fetch_downloads_the_models_named_in_the_setting(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(jupyter_models, "load", lambda key, *, offline: calls.append((key, offline)))
    monkeypatch.setenv("ARP_LAUNCH_MODELS", "gliner embed")
    assert jupyter_models.main("fetch") == 0
    assert calls == [("gliner", False), ("embed", False)]
    assert capsys.readouterr().out.splitlines() == ["ok model cache gliner", "ok model cache embed"]
