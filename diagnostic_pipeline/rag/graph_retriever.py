from dataclasses import dataclass

from ..interfaces import GraphRepository


@dataclass(frozen=True)
class GraphFact:
    subject: str
    relation: str
    object: str
    source: str
    subject_name: str
    object_name: str


_PRIORITY = {
    relation: index for index, relation in enumerate((
        "USES_EVIDENCE", "DETECTS_BUG", "APPLIES_TO_CONCEPT", "HAS_KNOWLEDGE_POINT",
        "PREREQUISITE_OF", "CAUSED_BY_MISCONCEPTION", "HAS_SYMPTOM",
        "REMEDIATED_BY", "USES_ACTION", "RECOMMENDS_CONCEPT", "RECOMMENDS", "HAS_ALGORITHM",
    ))
}


def retrieve_facts(repository: GraphRepository, evidence_ids, concept_ids, bug_ids) -> list[GraphFact]:
    graph = repository.get_learning_subgraph(evidence_ids, concept_ids, bug_ids)
    nodes = {node.id: node for node in graph.nodes}
    facts = {}
    for edge in graph.edges:
        subject, target = nodes[edge.source], nodes[edge.target]
        key = (subject.source_id, edge.relation, target.source_id)
        facts[key] = GraphFact(*key, " | ".join(key), subject.name[:100], target.name[:100])
    return sorted(facts.values(), key=lambda fact: (_PRIORITY.get(fact.relation, 99), fact.source))[:30]
