from unittest.mock import patch

from diagnostic_pipeline.mock_llm import MockLLMClient
from evaluation.run_evaluation import evaluate, render_markdown


def test_mock_benchmark_runs_three_modes_and_reports_no_model_accuracy():
    case = {
        "id": "clean", "problem": "Return zero", "source_code": "int main() { return 0; }",
        "test_cases": [], "expected_bug": None,
    }
    client = MockLLMClient()
    with patch.object(client, "complete", wraps=client.complete) as create:
        report = evaluate([case], client, backend="mock")
    assert create.call_count == 2
    assert list(report["modes"]) == ["rule_only", "llm_only", "hybrid"]
    assert report["modes"]["rule_only"][0]["detected"] is True
    assert report["modes"]["hybrid"][0]["detected_bug"] is None
    assert report["modes"]["llm_only"][0]["status"] == "mock_abstained"
    assert report["summary"]["llm_only"]["scored"] == 0
    assert report["summary"]["llm_only"]["accuracy"] is None
    markdown = render_markdown(report)
    for title in ("Rule-only", "LLM-only", "Hybrid"):
        assert title in markdown
    assert "smoke test" in markdown


def test_benchmark_counts_model_errors_without_inflating_accuracy():
    case = {
        "id": "clean", "problem": "Return zero", "source_code": "int main() { return 0; }",
        "test_cases": [], "expected_bug": None,
    }
    second = dict(case, id="provider-error", problem="Fail this provider call")
    client = MockLLMClient()
    original = client.complete

    def respond(**kwargs):
        if "semantic_notes" in kwargs["instructions"] or "Fail this provider call" in kwargs["prompt"]:
            return "{}"
        return original(**kwargs)

    with patch.object(client, "complete", side_effect=respond):
        report = evaluate([case, second], client, backend="env")

    summary = report["summary"]
    assert summary["llm_only"]["accuracy"] == 0.5
    assert summary["llm_only"]["scored_accuracy"] == 1.0
    assert summary["llm_only"]["errors"] == 1
    assert summary["hybrid"]["model_feedback_failures"] == 2
