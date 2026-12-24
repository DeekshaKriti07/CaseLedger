import httpx
import pytest

from app import llm

REPLY = '{"answerable": false}'


@pytest.mark.parametrize("provider, body", [
    ("groq", {"choices": [{"message": {"content": REPLY}}]}),
    ("ollama", {"message": {"content": REPLY}}),
])
def test_provider_reads_reply(monkeypatch, provider, body):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent.update(url=url, model=json["model"])
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    assert llm.create_model().answer("q", [(1, "text")]).answerable is False
    assert sent["model"] == llm.DEFAULT_MODELS[provider]


def test_rejected_key_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "bad")
    monkeypatch.setattr(httpx, "post", lambda url, **_: httpx.Response(401, request=httpx.Request("POST", url)))
    with pytest.raises(llm.ModelUnavailable):
        llm.create_model().answer("q", [])
