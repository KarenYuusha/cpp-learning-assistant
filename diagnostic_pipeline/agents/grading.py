from dataclasses import dataclass
import logging
import os
import time
from typing import Any

from ..interfaces import Analyzer
from ..local_sandbox import LocalSandboxRunner, SanitizerRunner
from ..models import DiagnosticRequest, EvidenceInstance, GradingResult

logger = logging.getLogger("diagnostic_pipeline")


@dataclass(frozen=True)
class AnalyzerRun:
    evidence: list[EvidenceInstance]
    debug: dict[str, Any]
    grading: GradingResult | None = None


class GradingAgent:
    def grade(
        self, request: DiagnosticRequest, runners: dict[int, LocalSandboxRunner]
    ) -> dict[int, AnalyzerRun]:
        return {index: run_analyzer(runner, request) for index, runner in runners.items()}


def run_analyzer(analyzer: Analyzer, request: DiagnosticRequest) -> AnalyzerRun:
    name = type(analyzer).__name__
    if os.name != "posix" and isinstance(analyzer, (LocalSandboxRunner, SanitizerRunner)):
        return AnalyzerRun([], {
            "analyzer": name,
            "status": "skipped",
            "reason": "C/C++ execution with POSIX resource limits requires Linux or WSL.",
        })

    start = time.monotonic()
    logger.info("analyzer.start", extra={"analyzer": name})
    try:
        grading = None
        if type(analyzer) is LocalSandboxRunner:
            grading, evidence = analyzer.grade(request)
        else:
            evidence = analyzer.analyze(request)
    except Exception as exc:
        duration_ms = int((time.monotonic() - start) * 1000)
        logger.exception("analyzer.error", extra={"analyzer": name, "duration_ms": duration_ms})
        return AnalyzerRun([], {"analyzer": name, "error": str(exc), "duration_ms": duration_ms})

    duration_ms = int((time.monotonic() - start) * 1000)
    logger.info("analyzer.finish", extra={"analyzer": name, "evidence_count": len(evidence), "duration_ms": duration_ms})
    return AnalyzerRun(evidence, {
        "analyzer": name, "evidence_count": len(evidence), "duration_ms": duration_ms,
    }, grading)
