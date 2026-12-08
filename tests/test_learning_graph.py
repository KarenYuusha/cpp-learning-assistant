from fastapi.testclient import TestClient

from diagnostic_pipeline.api import main
from diagnostic_pipeline.graph_repository import InMemoryGraphRepository
from diagnostic_pipeline.learning_graph import ConceptMastery, GraphSubmission


def test_mastery_is_per_concept_and_retries_do_not_count_twice():
    repository = InMemoryGraphRepository()
    concept = "algorithm.duyet_mang_tuan_tu"
    submission = GraphSubmission("same-id", "ex_array_sum", "passed", True, (concept,), mastery_passed=True)
    assert repository.get_student_profile("a") is None
    repository.save_submission("a", submission)
    repository.save_submission("a", submission)
    repository.save_submission("b", submission)
    repository.upsert_concept_mastery("a", ConceptMastery("concept.c.for", .8, 2))

    first = repository.get_student_profile("a")
    second = repository.get_student_profile("b")
    assert first.total_submissions == second.total_submissions == 1
    assert first.concept_mastery[concept] == ConceptMastery(concept, .62, 1)
    assert "concept.c.for" not in second.concept_mastery


def test_learning_subgraph_has_provenance_and_relevant_repair():
    repository = InMemoryGraphRepository()
    graph = repository.get_learning_subgraph([], [], ["bug.off_by_one"], limit=30)
    ids = {node.id for node in graph.nodes}
    assert 1 < len(ids) == len(graph.nodes) <= 30
    assert all(node.source_id for node in graph.nodes)
    assert all(edge.source in ids and edge.target in ids for edge in graph.edges)
    assert any(edge.source == "bug.off_by_one" and edge.relation == "REMEDIATED_BY"
               for edge in graph.edges)
    assert any(edge.relation == "RECOMMENDS" for edge in graph.edges)
    assert len(repository.get_learning_subgraph([], [], ["bug.off_by_one"], limit=2).nodes) <= 2
    assert repository.get_learning_subgraph([], [], []).nodes == []


def test_graph_profile_endpoint_scopes_the_learner_id(monkeypatch):
    repository = InMemoryGraphRepository()
    monkeypatch.setattr(main, "graph_repository", repository)
    client = TestClient(main.app)
    repository.upsert_concept_mastery(main.scoped_id("browser-a"), ConceptMastery("concept.c.for", .8, 2))
    endpoint = "/learner/graph-profile"
    response = client.get(endpoint, headers={"X-Learner-ID": "browser-a"})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["concept_mastery"]["concept.c.for"]["score"] == .8
    assert client.get(endpoint, headers={"X-Learner-ID": "browser-b"}).status_code == 404
