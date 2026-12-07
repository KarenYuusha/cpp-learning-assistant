from unittest.mock import Mock

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest


def test_rule_only_does_not_configure_or_call_llm(monkeypatch):
    client_factory = Mock(side_effect=AssertionError("LLM client factory called"))
    monkeypatch.setattr("diagnostic_pipeline.pipeline.build_llm_client_from_env", client_factory)
    analyzer = Mock()
    analyzer.analyze.return_value = []
    pipeline = DiagnosticPipeline(analyzers=[analyzer], enable_llm=False)

    report = pipeline.diagnose(
        DiagnosticRequest(problem_statement="Return zero.", source_code="int main() { return 0; }")
    )

    analyzer.analyze.assert_called_once()
    client_factory.assert_not_called()
    assert report.top_bug is None
    assert report.semantic_notes == []
