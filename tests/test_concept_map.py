import json
from unittest.mock import patch

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest
from diagnostic_pipeline.mock_llm import MockLLMClient
from diagnostic_pipeline.models import EvidenceInstance
from diagnostic_pipeline.rag.citations import validate_citations
from diagnostic_pipeline.rag.context_builder import FeedbackSource


def test_invalid_citations_are_removed_or_trigger_rule_fallback():
    import pytest

    sources = [
        FeedbackSource("EV-01", "grading.test.1", {}),
        FeedbackSource("KG-01", "concept.c.array | HAS_KNOWLEDGE_POINT | kp.c.array_bounds", {}),
    ]
    response = {"diagnosis": "Sai đầu ra [EV-01] [EV-99]", "next_repair_step": "Kiểm tra cận [KG-01]"}
    assert validate_citations(response, sources, 2) == sources
    assert "[EV-99]" not in response["diagnosis"]
    with pytest.raises(ValueError, match="verified citation"):
        validate_citations({"diagnosis": "Sai đầu ra [EV-99]"}, sources, 2)


class ArrayBoundaryAnalyzer:
    def analyze(self, request):
        return [EvidenceInstance(
            "ev.loop.boundary.le_length", "ClangAST", 0.9, "Inclusive loop bound",
        )]


def test_hybrid_uses_retrieved_graph_in_model_context():
    client = MockLLMClient()
    pipeline = DiagnosticPipeline(analyzers=[ArrayBoundaryAnalyzer()], llm_client=client)
    request = DiagnosticRequest("Sum array elements", "int main() {}", problem_id="ex_array_sum")
    with patch.object(client, "complete", wraps=client.complete) as create:
        report = pipeline.diagnose(request)

    nodes = {node.id: node for node in report.concept_map.nodes}
    assert "concept.c.array" in report.concept_map.focus_ids
    assert nodes["kp.c.array_bounds"].description
    assert any(
        (edge.source, edge.target, edge.relation)
        == ("concept.c.array", "kp.c.array_bounds", "HAS_KNOWLEDGE_POINT")
        for edge in report.concept_map.edges
    )
    assert all(edge.source in nodes and edge.target in nodes for edge in report.concept_map.edges)
    payload = json.loads(create.call_args.kwargs["prompt"])
    sources = payload["sources"]
    assert sources[0]["id"] == "EV-01"
    facts = [source["detail"] for source in sources if source["id"].startswith("KG-")]
    assert any(fact["subject"] == "concept.c.array" and fact["object"] == "kp.c.array_bounds" for fact in facts)
    assert not any("concept.c.free" in (fact["subject"], fact["object"]) for fact in facts)
    assert {source["id"] for source in report.feedback_sources} == {"EV-01", "KG-01"}


def test_raw_array_and_vector_prioritize_their_own_bounds():
    import pytest

    from diagnostic_pipeline.clang_analyzers import ClangASTAnalyzer
    from diagnostic_pipeline.tooling import ToolRunner

    if not ToolRunner().exists("clang++"):
        pytest.skip("requires Clang")

    pipeline = DiagnosticPipeline(analyzers=[ClangASTAnalyzer()], enable_llm=False)
    common = """
#include <vector>
int main() {
    int n = 2;
    int values[2] = {1, 2};
    std::vector<int> unused{1, 2};
    int sum = 0;
    for (int i = 0; i <= n; ++i) {
        sum += values[i];
    }
    return sum;
}
"""
    for source, expected in (
        (common, ("concept.c.array", "kp.c.array_bounds")),
        (common.replace("values[i]", "unused[i]"), ("concept.cpp.vector", "kp.cpp.vector_bounds")),
    ):
        request = DiagnosticRequest("Sum array elements", source, problem_id="ex_array_sum")
        report = pipeline.diagnose(request)
        assert report.top_bug is not None
        concept_map = report.concept_map
        assert [(edge.source, edge.target) for edge in concept_map.primary_edges] == [
            expected, ("concept.c.comparison", "concept.c.for"),
        ]
        assert set(concept_map.primary_edges) < set(concept_map.edges)
