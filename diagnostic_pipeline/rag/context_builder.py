from dataclasses import asdict, dataclass

from ..models import EvidenceInstance, GradingResult
from .graph_retriever import GraphFact


@dataclass(frozen=True)
class FeedbackSource:
    id: str
    source_id: str
    detail: dict


def build_sources(
    evidence: list[EvidenceInstance], grading: GradingResult | None, facts: list[GraphFact],
) -> list[FeedbackSource]:
    observations = []
    if grading:
        observations.append(("grading.compile", {"status": grading.compile_status}))
        for index, test in enumerate(grading.tests[:10], 1):
            observations.append((f"grading.test.{index}", {
                "name": test.name[:100], "status": test.status, "expected": test.expected_output[:200],
                "actual": test.actual_output[:200] if test.actual_output is not None else None,
            }))
    ordered = sorted(evidence, key=lambda item: item.source not in {"LocalSandboxRunner", "SanitizerRunner"})
    for item in ordered:
        detail = {"tool": item.source, "description": item.description[:350],
                  "line": item.location.line_start if item.location else None}
        for key in ("stderr", "stdout", "expected"):
            if isinstance(item.metadata.get(key), str):
                detail[key] = item.metadata[key][:250]
        observations.append((item.evidence_id, detail))
    return [
        FeedbackSource(f"EV-{index:02}", source_id, detail)
        for index, (source_id, detail) in enumerate(observations[:18], 1)
    ] + [
        FeedbackSource(f"KG-{index:02}", fact.source, asdict(fact))
        for index, fact in enumerate(facts[:30], 1)
    ]
