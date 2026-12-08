import logging
import time

from .agents.diagnosis import DiagnosisAgent
from .agents.grading import GradingAgent
from .clang_analyzers import ClangASTAnalyzer, ClangStaticAnalyzer, ClangTidyAnalyzer
from .interfaces import Analyzer, GraphRepository, LLMClient, SemanticAnalyzer
from .llm_client import build_llm_client_from_env
from .llm_semantic import EvidenceBoundFeedbackLLM
from .local_sandbox import LocalSandboxRunner, SanitizerRunner
from .models import DiagnosticReport, DiagnosticRequest


logger = logging.getLogger("diagnostic_pipeline")


class DiagnosticPipeline:
    """Run grading once and pass the same evidence to diagnosis."""

    def __init__(
        self,
        analyzers: list[Analyzer] | None = None,
        semantic_analyzer: SemanticAnalyzer | None = None,
        graph_repository: GraphRepository | None = None,
        feedback_llm: EvidenceBoundFeedbackLLM | None = None,
        llm_client: LLMClient | None = None,
        min_confidence: float = 0.45,
        *,
        enable_llm: bool = True,
    ) -> None:
        if enable_llm:
            llm_client = llm_client or build_llm_client_from_env()
        if enable_llm and llm_client is None:
            raise RuntimeError(
                "Configure LLM_BACKEND and the provider, or use enable_llm=False for Rule-only."
            )
        self.analyzers = analyzers or [
            ClangASTAnalyzer(),
            ClangStaticAnalyzer(),
            ClangTidyAnalyzer(),
            LocalSandboxRunner(),
            SanitizerRunner(),
        ]
        self.grading_agent = GradingAgent()
        self.diagnosis_agent = DiagnosisAgent(
            semantic_analyzer=semantic_analyzer,
            graph_repository=graph_repository,
            feedback_llm=feedback_llm,
            llm_client=llm_client if enable_llm else None,
            min_confidence=min_confidence,
        )

    @property
    def llm_client(self) -> LLMClient | None:
        return self.diagnosis_agent.llm_client

    def diagnose(self, request: DiagnosticRequest, *, scaffolding_level: int = 2) -> DiagnosticReport:
        start = time.monotonic()
        logger.info("pipeline.start", extra={"problem_id": request.problem_id, "has_tests": bool(request.test_cases)})
        runners = {}
        analyzers = {}
        for index, analyzer in enumerate(self.analyzers):
            if type(analyzer) is LocalSandboxRunner:
                runners[index] = analyzer
            else:
                analyzers[index] = analyzer
        graded_runs = self.grading_agent.grade(request, runners)
        report = self.diagnosis_agent.diagnose(request, analyzers, graded_runs, scaffolding_level=scaffolding_level)
        logger.info("pipeline.finish", extra={
            "duration_ms": int((time.monotonic() - start) * 1000),
            "top_bug": report.top_bug.bug_id if report.top_bug else None,
        })
        return report
