"""Tests never reach a live model: any Bedrock client request fails loudly unless a test
replaces `bedrock.client` itself."""

import pytest

from api import bedrock


@pytest.fixture(autouse=True)
def no_live_bedrock(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a test tried to call live Bedrock")
    monkeypatch.setattr(bedrock, "client", refuse)
