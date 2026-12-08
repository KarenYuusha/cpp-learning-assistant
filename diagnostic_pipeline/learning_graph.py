import csv
import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class GraphSubmission:
    submission_id: str
    problem_id: str | None
    status: str
    is_sample: bool
    concept_ids: tuple[str, ...]
    bugs: tuple[tuple[str, float], ...] = ()
    scaffolding_level: int | None = None
    mastery_passed: bool | None = None


@dataclass(frozen=True)
class ConceptMastery:
    concept_id: str
    score: float
    attempts: int


@dataclass(frozen=True)
class StudentProfile:
    student_id: str
    total_submissions: int
    concept_mastery: dict[str, ConceptMastery]


@dataclass(frozen=True)
class KGNode:
    id: str
    name: str
    kind: str
    source_id: str


@dataclass(frozen=True)
class KGEdge:
    source: str
    target: str
    relation: str


@dataclass(frozen=True)
class KGContext:
    nodes: list[KGNode] = field(default_factory=list)
    edges: list[KGEdge] = field(default_factory=list)


def scoped_id(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


RELATIONS = (
    "HAS_ALGORITHM", "HAS_KNOWLEDGE_POINT", "REMEDIATED_BY", "USES_EVIDENCE", "DETECTS_BUG", "RECOMMENDS",
    "APPLIES_TO_CONCEPT", "PREREQUISITE_OF", "CAUSED_BY_MISCONCEPTION", "HAS_SYMPTOM",
    "USES_ACTION", "RECOMMENDS_CONCEPT",
)
SECOND_HOP = {
    "USES_EVIDENCE": ["DETECTS_BUG", "APPLIES_TO_CONCEPT"],
    "REMEDIATED_BY": ["USES_ACTION", "RECOMMENDS", "RECOMMENDS_CONCEPT"],
}


def graph_anchors(evidence_ids, concept_ids, bug_ids) -> list[str]:
    return list(dict.fromkeys([*bug_ids[:8], *evidence_ids[:8], *concept_ids[:8]]))


def project_graph(anchors, nodes, edges, limit: int) -> KGContext:
    limit = max(0, min(limit, 30))
    priority = {relation: i for i, relation in enumerate(RELATIONS)}
    edges = sorted(set(edges), key=lambda edge: (priority[edge.relation], edge.source, edge.target))
    selected = dict.fromkeys(key for key in anchors if key in nodes)
    for edge in edges:
        if edge.source not in nodes or edge.target not in nodes:
            continue
        missing = [key for key in (edge.source, edge.target) if key not in selected]
        if len(selected) + len(set(missing)) <= limit:
            selected.update(dict.fromkeys(missing))
    selected = dict.fromkeys(list(selected)[:limit])
    return KGContext(
        [nodes[key] for key in selected],
        [edge for edge in edges if edge.source in selected and edge.target in selected],
    )


@lru_cache(maxsize=1)
def ontology_exports() -> tuple[dict[str, KGNode], set[KGEdge]]:
    root = Path(__file__).resolve().parents[1]
    datasets = {
        "concepts": "neo4j_latest_concepts",
        "bugs": "neo4j_bug_ontology",
        "diagnostic": "neo4j_diagnostic_rules",
        "repairs": "neo4j_repair_ontology",
        "explanation": "neo4j_explanation_feedback",
    }
    nodes: dict[str, KGNode] = {}
    edges: set[KGEdge] = set()
    bugs_by_template: dict[str, set[str]] = {}
    plans_by_template: dict[str, set[str]] = {}
    for directory, filename in datasets.items():
        node_file = root / directory / f"{filename}_nodes.csv"
        edge_file = root / directory / f"{filename}_relationships.csv"
        if node_file.is_file():
            with node_file.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    key = row["id"]
                    nodes[key] = KGNode(key, row["name"] or key, row["label"], key)
        if edge_file.is_file():
            with edge_file.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    source, target, relation = row["start_id"], row["end_id"], row["type"]
                    if relation == "REPAIRS_BUG":
                        edges.add(KGEdge(target, source, "REMEDIATED_BY"))
                    elif relation == "EXPLAINS_BUG":
                        bugs_by_template.setdefault(source, set()).add(target)
                    elif relation == "RECOMMENDS_PLAN":
                        plans_by_template.setdefault(source, set()).add(target)
                    elif relation in RELATIONS:
                        edges.add(KGEdge(source, target, relation))
    for template, bugs in bugs_by_template.items():
        for bug in bugs:
            for plan in plans_by_template.get(template, ()):
                edges.add(KGEdge(bug, plan, "REMEDIATED_BY"))
    return nodes, edges
