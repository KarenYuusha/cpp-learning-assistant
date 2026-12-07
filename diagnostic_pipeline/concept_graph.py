import csv
from functools import lru_cache
from pathlib import Path

from .models import ConceptEdge, ConceptMap, ConceptNode, EvidenceInstance


_DATA = Path(__file__).resolve().parents[1] / "concepts"
_RELATION_PRIORITY = {"HAS_KNOWLEDGE_POINT": 0, "PREREQUISITE_OF": 1, "BELONGS_TO": 2}


@lru_cache(maxsize=1)
def _ontology() -> tuple[dict[str, ConceptNode], list[ConceptEdge]]:
    try:
        with (_DATA / "neo4j_latest_concepts_nodes.csv").open(encoding="utf-8-sig", newline="") as stream:
            nodes = {
                row["id"]: ConceptNode(row["id"], row["name"], row["description"])
                for row in csv.DictReader(stream)
            }
        with (_DATA / "neo4j_latest_concepts_relationships.csv").open(encoding="utf-8-sig", newline="") as stream:
            edges = [
                ConceptEdge(row["start_id"], row["end_id"], row["type"])
                for row in csv.DictReader(stream)
                if row["type"] in _RELATION_PRIORITY and row["start_id"] in nodes and row["end_id"] in nodes
            ]
    except FileNotFoundError:
        # Standalone installations may omit the ontology exports.
        return {}, []
    return nodes, sorted(edges, key=lambda edge: _RELATION_PRIORITY[edge.relation])


def retrieve_concept_map(
    concept_ids: list[str], *, evidence: list[EvidenceInstance] | None = None,
    vector_out_of_range: bool = False,
) -> ConceptMap | None:
    evidence = evidence or []
    evidence_ids = {item.evidence_id for item in evidence}
    loop_boundary = bool(evidence_ids & {
        "ev.loop.boundary.le_length", "ev.loop.boundary.starts_one", "ev.array.index.skips_first",
        "ev.loop.boundary.array_range", "ev.loop.boundary.vector_range", "ev.loop.boundary.task_range",
    })
    array_boundary = bool(evidence_ids & {"ev.array.bounds.crash", "ev.array.index.size_access"})
    vector_boundary = vector_out_of_range or any(
        item.metadata.get("indexed_container") == "std::vector" for item in evidence
    )
    if vector_boundary:
        concept_ids = ["concept.cpp.vector", *concept_ids]
    if not concept_ids:
        return None
    nodes, edges = _ontology()
    focus = list(dict.fromkeys(concept_id for concept_id in concept_ids if concept_id in nodes))[:4]
    if not focus:
        return None

    selected_edges = {}
    for concept_id in focus:
        neighbors = [
            edge for edge in edges if concept_id in (edge.source, edge.target)
        ][:3]
        selected_edges.update(dict.fromkeys(neighbors))
    primary: list[ConceptEdge] = []
    if vector_boundary or loop_boundary or array_boundary:
        bounds = (
            ConceptEdge("concept.cpp.vector", "kp.cpp.vector_bounds", "HAS_KNOWLEDGE_POINT")
            if vector_boundary else ConceptEdge("concept.c.array", "kp.c.array_bounds", "HAS_KNOWLEDGE_POINT")
        )
        candidates = [bounds]
        if loop_boundary:
            candidates.append(ConceptEdge("concept.c.comparison", "concept.c.for", "PREREQUISITE_OF"))
        primary = [edge for edge in candidates if edge in edges]
        selected_edges.update(dict.fromkeys(primary))
    selected_ids = dict.fromkeys(focus)
    for edge in selected_edges:
        selected_ids.update(dict.fromkeys((edge.source, edge.target)))
    return ConceptMap(
        focus, [nodes[node_id] for node_id in selected_ids], list(selected_edges),
        primary or list(selected_edges)[:3],
    )
