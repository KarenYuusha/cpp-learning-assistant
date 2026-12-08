import json

import httpx
import pytest
from fastapi.testclient import TestClient

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.graph_repository import InMemoryGraphRepository
from diagnostic_pipeline.profiling.profile import ProfileStore

MODEL = "gemini-3.1-flash-lite"
KEY = "test-gemini-secret"
PAYLOAD = {
    "problem_statement": "Write a complete C++ statement",
    "source_code": "int main() { return }",
    "enable_sanitizers": False,
    "llm": {"backend": "gemini", "model": MODEL},
}


@pytest.fixture(autouse=True)
def in_memory_tutor(monkeypatch):
    repository = InMemoryGraphRepository()
    monkeypatch.setattr(main, "graph_repository", repository)
    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(graph_repository=repository, enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())


@pytest.mark.parametrize(("reason", "error"), [
    ("STOP", None),
    ("quota", "HTTP 429"),
    ("unauthorized", "HTTP 401"),
    ("invalid JSON", "Không đọc được phản hồi JSON"),
    ("MAX_TOKENS", "giới hạn"),
])
def test_gemini_model_listing_and_hybrid_fallback(monkeypatch, reason, error):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    requests = []

    def handle(request):
        requests.append(request)
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)
        if request.method == "GET":
            assert request.url.path == f"/v1beta/models/{MODEL}"
            return httpx.Response(200, json={
                "name": f"models/{MODEL}", "supportedGenerationMethods": ["generateContent"],
            })
        assert request.url.path == f"/v1beta/models/{MODEL}:generateContent"
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"]
        context = json.loads(body["contents"][0]["parts"][0]["text"])
        assert context["source_code"] == PAYLOAD["source_code"]
        config = body["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert "diagnosis" in config["responseJsonSchema"]["required"]
        if reason == "quota":
            return httpx.Response(429, json={"error": {"message": KEY}})
        if reason == "unauthorized":
            return httpx.Response(401, json={"error": {"message": KEY}})
        answer = "{ malformed" if reason == "invalid JSON" else json.dumps({
            "diagnosis": "Gemini test reply " + " ".join(
                f"[{source['id']}]" for source in context["sources"] if source["id"] in {"EV-01", "KG-01"}
            ), "semantic_notes": [],
        })
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP" if reason == "invalid JSON" else reason, "content": {"parts": [
                {"text": "private reasoning", "thought": True},
                {"text": answer},
            ]},
        }]})

    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    client = TestClient(main.app)
    assert client.get("/llm/models/gemini").json() == {"models": [MODEL]}
    assert client.get("/health").json()["gemini_configured"] is True
    response = client.post("/diagnose", json=PAYLOAD)
    response.raise_for_status()
    assert response.json()["top_bug"] == "bug.compile_error"
    assert response.json()["llm"]["status"] == ("error" if error else "ok")
    if error:
        assert error in response.json()["llm_error"]
    else:
        assert "Gemini test reply" in response.json()["feedback"]
    assert len(requests) == 2
    assert KEY not in response.text and "private reasoning" not in response.text


def test_missing_gemini_key_keeps_rule_result(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client = TestClient(main.app)
    assert client.get("/llm/models/gemini").status_code == 503
    result = client.post("/diagnose", json=PAYLOAD)
    result.raise_for_status()
    assert result.json()["top_bug"] == "bug.compile_error"
    assert result.json()["llm"]["status"] == "error"
    assert "GEMINI_API_KEY" in result.json()["llm_error"]


def test_gemini_rejects_models_outside_server_configuration(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-configured")
    result = TestClient(main.app).post("/diagnose", json=PAYLOAD)
    result.raise_for_status()
    assert result.json()["top_bug"] == "bug.compile_error"
    assert result.json()["llm"]["status"] == "error"
    assert "GEMINI_MODEL" in result.json()["llm_error"]
