import json

import httpx
import pytest

from diagnostic_pipeline.llm_client import DeepSeekClient, LLMError, build_llm_client_from_env


def test_deepseek_request_and_selection(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-secret")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"answer":"ok"}'}}]})

    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    client = build_llm_client_from_env(backend="deepseek", model="deepseek-flash")
    assert client.complete(instructions="JSON", prompt="test", max_output_tokens=100) == '{"answer":"ok"}'
    assert requests[0].headers["authorization"] == "Bearer test-secret"
    assert json.loads(requests[0].content)["response_format"] == {"type": "json_object"}
    assert "test-secret" not in repr(client)


def test_deepseek_rejects_failed_response(monkeypatch):
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(
        lambda request: httpx.Response(402, request=request)), **kwargs))
    with pytest.raises(LLMError, match="HTTP 402"):
        DeepSeekClient("deepseek-flash", 5, "secret").complete(instructions="", prompt="x", max_output_tokens=20)
