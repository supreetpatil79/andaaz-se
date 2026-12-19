"""Offline integration tests run the FFmpeg and Bedrock adapters against a fake client."""
import io
import json

import pytest

from api import bedrock, live_check, store
from .test_reliability import make_video


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "probe.db")
    return make_video(tmp_path / "sample file.mp4", audio="sine=frequency=440:sample_rate=16000")


class Client:
    def invoke_model(self, modelId, body):
        assert modelId == bedrock.SPEECH_MODEL
        assert json.loads(body)["messages"][0]["content"][0]["input_audio"]["data"]
        return {"body": io.BytesIO(json.dumps({"choices": [{"message": {"content": "गाजर"}}],
                                               "usage": {"prompt_tokens": 1000}}).encode())}

    def converse(self, modelId, messages, **kwargs):
        if modelId == bedrock.VISION_MODEL:
            parts = messages[0]["content"]
            assert parts[1]["image"]["source"]["bytes"]
            result = {"frames": [{"id": parts[0]["text"].split()[1].rstrip(":"), "visibility": 0.8}]}
        else:
            assert modelId == bedrock.TEXT_MODEL
            result = {"items": [{"id": "u000", "en": "carrot"}]}
        return {"output": {"message": {"content": [{"text": json.dumps(result)}]}}}


def test_no_cache_reuse_or_private_output_but_preserve_spend(sample, monkeypatch):
    monkeypatch.setattr(bedrock, "client", Client)
    store.cache_put("existing", {"kept": True})
    for _ in range(2):
        assert live_check.check(sample).live_calls() == 3
    assert bedrock.spent_today() > 0
    assert store.cache_get("existing") == {"kept": True}
    with store.db() as c:
        assert c.execute("select count(*) from cache").fetchone()[0] == 1


def test_optional_translation_failure_fails_the_check(sample, monkeypatch):
    monkeypatch.setattr(bedrock, "client", Client)
    monkeypatch.setattr(live_check.meaning, "translate", lambda *_: {})
    with pytest.raises(live_check.CheckFailed, match="Nova Lite"):
        live_check.check(sample)


def test_spend_limit_applies_to_probe(sample, monkeypatch):
    monkeypatch.setattr(bedrock, "MAX_DAILY_USD", 0)
    with pytest.raises(bedrock.BudgetExceeded):
        live_check.check(sample)
