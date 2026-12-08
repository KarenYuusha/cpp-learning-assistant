import json

import httpx
import pytest
from fastapi.testclient import TestClient

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.graph_repository import InMemoryGraphRepository
from diagnostic_pipeline.profiling.profile import ProfileStore


@pytest.fixture(autouse=True)
def rule_only_baseline(monkeypatch):
    repository = InMemoryGraphRepository()
    monkeypatch.setattr(main, "graph_repository", repository)
    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(graph_repository=repository, enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())


@pytest.fixture
def ollama_requests(monkeypatch):
    monkeypatch.setenv("OLLAMA_LOCAL_URL", "http://127.0.0.1:11434")
    requests = []

    def transport(request):
        body = json.loads(request.content) if request.content else None
        requests.append((request, body))
        if request.url.path == "/api/tags":
            names = ["local-coder:small", "standard:latest", "remote:cloud", "proxy-cloud:latest"]
            return httpx.Response(200, json={"models": [{"name": name} for name in names]})
        assert request.url.path == "/api/chat"
        sources = json.loads(body["messages"][-1]["content"]).get("sources", [])
        refs = " ".join(f"[{source['id']}]" for source in sources if source["id"] in {"EV-01", "KG-01"})
        result = {"diagnosis": f"Ollama test reply {refs}", "semantic_notes": []}
        return httpx.Response(200, json={"message": {"content": json.dumps(result)}})

    client = httpx.Client
    monkeypatch.setattr("diagnostic_pipeline.llm_client.httpx.Client", lambda **kw: client(transport=httpx.MockTransport(transport), **kw))
    return requests


def test_model_choices_and_per_submission_ollama_routing(ollama_requests):
    client = TestClient(main.app)
    assert client.get("/llm/models/local").json() == {"models": ["local-coder:small", "standard:latest"]}

    payload = {"problem_statement": "Return zero", "source_code": "int main() {}", "enable_sanitizers": False}
    result = client.post("/diagnose", json=dict(payload, llm={"backend": "local", "model": "local-coder:small"}))
    result.raise_for_status()
    assert result.json()["llm"] == {"backend": "local", "model": "local-coder:small", "status": "ok"}
    assert "Ollama test reply" in result.json()["feedback"]

    result = client.post("/diagnose", json=payload)
    result.raise_for_status()
    assert result.json()["llm"] is None
    chat = [(request, body) for request, body in ollama_requests if request.url.path == "/api/chat"]
    assert len(chat) == 1
    request, body = chat[0]
    assert request.url.host == "127.0.0.1" and "authorization" not in request.headers
    assert body["model"] == "local-coder:small" and body["format"]["type"] == "object"
    assert body["stream"] is False and body["think"] is False


def test_other_backends_are_rejected():
    client = TestClient(main.app)
    assert client.get("/llm/models/openai").status_code == 422
    assert client.get("/llm/models/cloud").status_code == 422


def test_local_selection_does_not_forward_cloud_proxy_models(ollama_requests):
    result = TestClient(main.app).post("/diagnose", json={
        "problem_statement": "Return zero", "source_code": "int main() {}",
        "enable_sanitizers": False, "llm": {"backend": "local", "model": "remote:cloud"},
    })
    result.raise_for_status()
    assert result.json()["llm"]["status"] == "error"
    assert not any(request.url.path == "/api/chat" for request, _ in ollama_requests)


def test_local_model_can_use_an_installed_latest_tag(ollama_requests):
    client = TestClient(main.app)
    assert client.get("/health").json()["llm_configured"] is True
    result = client.post("/diagnose", json={
        "problem_statement": "Return zero", "source_code": "int main() {}",
        "enable_sanitizers": False, "llm": {"backend": "local", "model": "standard"},
    })
    result.raise_for_status()
    assert result.json()["llm"]["status"] == "ok"
    assert ollama_requests[-1][1]["model"] == "standard:latest"


def test_default_wsl_local_endpoint_uses_windows_loopback_when_unreachable(monkeypatch):
    import subprocess
    from types import SimpleNamespace

    from diagnostic_pipeline.llm_client import OllamaClient, OllamaEndpoint

    monkeypatch.delenv("OLLAMA_LOCAL_URL", raising=False)
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    original = httpx.Client

    def unavailable(request):
        raise httpx.ConnectError("connection refused", request=request)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(
        transport=httpx.MockTransport(unavailable), **kwargs,
    ))
    invocations = []

    def windows_curl(args, **kwargs):
        invocations.append((args, kwargs))
        if args[-1].endswith("/api/chat"):
            return SimpleNamespace(returncode=0, stdout=b'{"message":{"content":"local reply"}}\n200')
        return SimpleNamespace(returncode=0, stdout=b'{"models":[{"name":"desktop:latest"}]}\n200')

    monkeypatch.setattr(subprocess, "run", windows_curl)
    assert OllamaEndpoint.from_env("local").list_models() == ["desktop:latest"]
    assert invocations[0][0][-1] == "http://127.0.0.1:11434/api/tags"
    assert invocations[0][1]["input"] is None

    client = OllamaClient(OllamaEndpoint.from_env("local"), "desktop:latest")
    assert client.complete(instructions="Reply", prompt="Test", max_output_tokens=8) == "local reply"
    args, call = invocations[-1]
    assert args[-1] == "http://127.0.0.1:11434/api/chat"
    assert "--data-binary" in args
    assert json.loads(call["input"])["model"] == "desktop:latest"
    assert "--noproxy" in args and "Authorization" not in " ".join(args)

    monkeypatch.setenv("OLLAMA_LOCAL_URL", "http://127.0.0.1:14434")
    with pytest.raises(RuntimeError, match="Không kết nối"):
        OllamaEndpoint.from_env("local").list_models()
    assert len(invocations) == 3


def test_hybrid_requests_structured_feedback_and_includes_grading_facts(ollama_requests):
    from diagnostic_pipeline.llm_client import OllamaClient, OllamaEndpoint
    from diagnostic_pipeline.llm_semantic import analyze_and_generate_feedback
    from diagnostic_pipeline.models import DiagnosticRequest, GradedTest, GradingResult

    client = OllamaClient(OllamaEndpoint.from_env("local"), "local-coder:small")
    grading = GradingResult("ok", [GradedTest("user_test", "wrong_output", "15", "16")])
    analyze_and_generate_feedback(
        client, DiagnosticRequest("Tính tổng mảng", "int main() {}"),
        [], [], [], None, [], None, None, grading=grading,
    )

    _, request = ollama_requests[-1]
    schema = request["format"]
    assert schema["type"] == "object"
    assert {"diagnosis", "why_wrong", "consequence", "next_repair_step"} <= set(schema["required"])
    data = json.loads(request["messages"][1]["content"])
    assert data["grading"]["tests"] == [{
        "name": "user_test", "status": "wrong_output",
        "expected_output": "15", "actual_output": "16",
    }]


def test_loop_boundary_heuristic_is_not_presented_as_proven_memory_overflow(ollama_requests):
    from diagnostic_pipeline.llm_client import OllamaClient, OllamaEndpoint
    from diagnostic_pipeline.llm_semantic import analyze_and_generate_feedback
    from diagnostic_pipeline.models import DiagnosticRequest, EvidenceInstance

    client = OllamaClient(OllamaEndpoint.from_env("local"), "local-coder:small")
    evidence = [EvidenceInstance("ev.loop.boundary.le_length", "ClangAST", 0.82, "Inclusive upper bound.")]
    analyze_and_generate_feedback(
        client, DiagnosticRequest("Tính tổng mảng", "int main() {}"),
        evidence, ["bug.array_out_of_bounds", "bug.off_by_one"], [],
        "bug.array_out_of_bounds", evidence, None, None,
    )
    _, request = ollama_requests[-1]
    data = json.loads(request["messages"][1]["content"])
    assert data["bug_id"] == "bug.off_by_one"
    assert data["candidate_bugs"] == ["bug.off_by_one"]
