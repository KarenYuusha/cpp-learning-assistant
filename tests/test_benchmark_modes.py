from unittest.mock import patch
from collections import Counter

from diagnostic_pipeline.mock_llm import MockLLMClient
from evaluation.benchmark_100 import BENCHMARK_100
from evaluation.run_evaluation import evaluate, render_markdown


def test_100_case_suite_has_balanced_topics_and_unique_cases():
    assert len({case["id"] for case in BENCHMARK_100}) == len(BENCHMARK_100) == 100
    assert len({case["source_code"] for case in BENCHMARK_100}) == 100
    assert sorted(Counter(case["topic"] for case in BENCHMARK_100).values()) == [25] * 4
    assert sorted(Counter(case["topic"] for case in BENCHMARK_100 if case["is_correct"]).values()) == [10] * 4
    assert all(case["test_cases"] and "@" not in case["source_code"] for case in BENCHMARK_100)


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
