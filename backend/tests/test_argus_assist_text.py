"""The Ask ARP paragraph: the model's text, or the template when the model cannot answer."""

import asyncio
import json

from arp.argus.assist_text import MAX_CHARS, assist_message
from arp.config import Settings


def _settings(tmp_path, standins=None):
    return Settings(anthropic_api_key="", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", standins_dir=standins)


def _ask(settings):
    return asyncio.run(assist_message(settings, {"issues": 1}, "TEMPLATE"))


def _standin(tmp_path, entry):
    (tmp_path / "model").mkdir()
    (tmp_path / "model" / "ArgusAssistText.json").write_text(json.dumps(entry))


def test_answer_comes_from_the_stand_in(tmp_path):
    _standin(tmp_path, {"output": {"message": "Check E.ON."}})
    assert _ask(_settings(tmp_path, tmp_path)) == "Check E.ON."


def test_missing_stand_in_gives_the_template(tmp_path):
    assert _ask(_settings(tmp_path, tmp_path)) == "TEMPLATE"


def test_model_error_gives_the_template(tmp_path):
    _standin(tmp_path, {"error": "boom"})
    assert _ask(_settings(tmp_path, tmp_path)) == "TEMPLATE"


def test_no_model_key_gives_the_template(tmp_path):
    assert _ask(_settings(tmp_path)) == "TEMPLATE"


def test_blank_message_gives_the_template_and_long_one_is_cut(tmp_path):
    _standin(tmp_path, {"output": {"message": "   "}})
    assert _ask(_settings(tmp_path, tmp_path)) == "TEMPLATE"
    _standin_long = {"output": {"message": "x" * 2000}}
    (tmp_path / "model" / "ArgusAssistText.json").write_text(json.dumps(_standin_long))
    assert len(_ask(_settings(tmp_path, tmp_path))) == MAX_CHARS
