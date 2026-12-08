import json
from unittest.mock import Mock

from fastapi.testclient import TestClient

from diagnostic_pipeline.api import main
from diagnostic_pipeline.llm_client import LLMError


def test_llm_only_uses_just_the_prompt_and_never_runs_the_tutor(monkeypatch):
    tutor = Mock(side_effect=AssertionError("LLM-only must not run the tutor"))
    monkeypatch.setattr(main, "TutorOrchestrator", tutor)
    model = Mock()
    model.complete.return_value = '{"diagnosis":"Cần kiểm tra cận","next_step":"Đọc điều kiện dừng"}'
    monkeypatch.setattr(main, "build_llm_client_from_env", lambda **_: model)
    client = TestClient(main.app)
    payload = {
        "mode": "llm_only", "problem_statement": "Tính tổng", "source_code": "int main() {}",
        "llm": {"backend": "deepseek", "model": "deepseek-flash"},
        "test_cases": [{"name": "private sample", "expected_output": "15"}],
        "learner_id": "test-learner", "submission_id": "test-submission",
    }
    response = client.post("/diagnose", json=payload)
    response.raise_for_status()
    result = response.json()
    assert result["mode"] == "llm_only"
    assert result["llm"]["status"] == "ok"
    assert result["grading"] is None and not result["evidence"] and not result["learning_graph"]["nodes"]
    assert not result["history_tracked"] and result["conversation_id"] is None
    assert json.loads(model.complete.call_args.kwargs["prompt"]) == {
        "problem_statement": "Tính tổng", "source_code": "int main() {}",
    }

    model.complete.side_effect = LLMError("Provider unavailable")
    failed = client.post("/diagnose", json=payload).json()
    assert failed["llm"]["status"] == "error"
    assert not failed["feedback_fallback"]
    tutor.assert_not_called()
