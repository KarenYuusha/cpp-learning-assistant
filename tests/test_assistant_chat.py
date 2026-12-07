import json

import pytest
from fastapi.testclient import TestClient

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.conversation import ConversationStore
from diagnostic_pipeline.graph_repository import InMemoryGraphRepository
from diagnostic_pipeline.profiling.profile import ProfileStore


class TestAssistant:
    __test__ = False
    model = "gemini-test"

    def __init__(self):
        self.turns = []

    def complete(self, *, instructions, prompt, max_output_tokens, response_schema=None):
        if "answer" not in (response_schema or {}).get("required", []):
            return json.dumps({"diagnosis": "Chẩn đoán ban đầu", "semantic_notes": []})
        data = json.loads(prompt)
        self.turns.append(data)
        return json.dumps({
            "kind": "analysis",
            "answer": "Bịa lỗi truy cập mảng." if "sai" in data["question"] else "Một lần duyệt mảng là O(n).",
            "findings": [1, 99],
        })


@pytest.fixture
def chat_client(monkeypatch):
    model = TestAssistant()
    repository = InMemoryGraphRepository()
    monkeypatch.setattr(main, "graph_repository", repository)
    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(graph_repository=repository, enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())
    monkeypatch.setattr(main, "conversations", ConversationStore())
    monkeypatch.setattr(main, "build_llm_client_from_env", lambda **_: model)
    return TestClient(main.app), model


def _diagnose(client, source="int main() {}", *, hybrid=True):
    payload = {
        "problem_statement": "Viết chương trình C++",
        "source_code": source,
        "enable_sanitizers": False,
    }
    if hybrid:
        payload["llm"] = {"backend": "gemini", "model": "gemini-test"}
    response = client.post("/diagnose", json=payload)
    response.raise_for_status()
    return response.json()


def _ask(client, result, question):
    return client.post("/assistant/chat", json={"conversation_id": result["conversation_id"], "question": question})


def test_assistant_chat_keeps_turns_for_the_submitted_source_and_isolates_new_submissions(chat_client):
    client, model = chat_client
    first = _diagnose(client)
    assert first["assistant_chat_available"]
    answer = _ask(client, first, "Độ phức tạp là gì?")
    answer.raise_for_status()
    assert answer.json()["answer"] == "Một lần duyệt mảng là O(n)."
    assert answer.json()["findings"] == []
    next_turn = _ask(client, first, "Có cách nào tối ưu hơn không?")
    next_turn.raise_for_status()
    assert model.turns[-1]["context"]["source_code"] == "int main() {}"
    assert model.turns[-1]["history"] == [{
        "question": "Độ phức tạp là gì?", "answer": answer.json()["answer"],
    }]
    second = _diagnose(client, "int main() { return 0; }")
    _ask(client, second, "Độ phức tạp?")
    assert model.turns[-1]["history"] == []
    assert model.turns[-1]["context"]["source_code"] == "int main() { return 0; }"


@pytest.mark.parametrize(("source", "bug"), [("int main() {}", None), ("int main() { return }", "bug.compile_error")])
def test_direct_diagnosis_question_uses_only_confirmed_findings(chat_client, source, bug):
    client, model = chat_client
    result = _diagnose(client, source)
    reply = _ask(client, result, "Tôi làm sai ở chỗ nào?")
    reply.raise_for_status()
    data = reply.json()
    assert "Bịa lỗi" not in data["answer"]
    assert [item["bug_id"] for item in data["findings"]] == ([bug] if bug else [])
    if not bug:
        assert "chưa xác định" in data["answer"].lower()
    assert bool(model.turns[-1]["context"]["findings"]) == bool(bug)


def test_rule_only_cannot_use_assistant_chat(chat_client):
    client, model = chat_client
    result = _diagnose(client, hybrid=False)
    assert not result["assistant_chat_available"]
    assert _ask(client, result, "Độ phức tạp?").status_code == 409
    assert model.turns == []
