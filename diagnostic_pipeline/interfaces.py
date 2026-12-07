from abc import ABC, abstractmethod
from typing import List, Protocol

from .learning_graph import ConceptMastery, GraphSubmission, KGContext, StudentProfile

from .models import DiagnosticRequest, EvidenceInstance, ExplanationSelection, RepairPlanSelection, RuleHit, SemanticNote


class Analyzer(ABC):
    @abstractmethod
    def analyze(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        raise NotImplementedError


class SemanticAnalyzer(ABC):
    @abstractmethod
    def analyze(self, request: DiagnosticRequest, evidence: List[EvidenceInstance], candidate_bugs: List[str], concept_ids: List[str]) -> List[SemanticNote]:
        raise NotImplementedError


class GraphRepository(ABC):
    @abstractmethod
    def save_submission(self, student_id: str, submission: GraphSubmission) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_student_profile(self, student_id: str) -> StudentProfile | None:
        raise NotImplementedError

    @abstractmethod
    def upsert_concept_mastery(self, student_id: str, mastery: ConceptMastery) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_learning_subgraph(
        self, evidence_ids: list[str], concept_ids: list[str], bug_ids: list[str], limit: int = 30,
    ) -> KGContext:
        raise NotImplementedError

    @abstractmethod
    def match_rules(self, evidence_ids: List[str], concept_ids: List[str]) -> List[RuleHit]:
        raise NotImplementedError

    @abstractmethod
    def select_explanation(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> ExplanationSelection | None:
        raise NotImplementedError

    @abstractmethod
    def select_repair_plan(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> RepairPlanSelection | None:
        raise NotImplementedError


class LLMClient(Protocol):
    model: str

    def complete(
        self, *, instructions: str, prompt: str, max_output_tokens: int,
        response_schema: dict | None = None,
    ) -> str: ...


class FeedbackLLM(ABC):
    @abstractmethod
    def generate_feedback(self, request, bug_id, evidence, explanation, repair_plan, semantic_notes) -> str:
        raise NotImplementedError
