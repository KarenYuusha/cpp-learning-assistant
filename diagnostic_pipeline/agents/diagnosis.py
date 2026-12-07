from dataclasses import replace
import logging
import time
from typing import List

from neo4j.exceptions import DriverError, Neo4jError

from ..concept_graph import retrieve_concept_map
from ..evidence_builder import EvidenceBuilder
from ..exercise_knowledge_base import get_problem_by_id, find_matching_problems
from ..graph_repository import InMemoryGraphRepository
from ..interfaces import Analyzer, GraphRepository, LLMClient, SemanticAnalyzer
from ..llm_client import LLMError
from ..llm_semantic import BoundedLLMSemanticAnalyzer, EvidenceBoundFeedbackLLM, analyze_and_generate_feedback
from ..models import DiagnosticReport, DiagnosticRequest
from ..rag.context_builder import build_sources
from ..rag.graph_retriever import retrieve_facts
from ..ranking import BugRankingEngine
from .grading import AnalyzerRun, run_analyzer

logger = logging.getLogger("diagnostic_pipeline")


class DiagnosisAgent:
    def __init__(
        self,
        semantic_analyzer: SemanticAnalyzer | None = None,
        graph_repository: GraphRepository | None = None,
        feedback_llm: EvidenceBoundFeedbackLLM | None = None,
        llm_client: LLMClient | None = None,
        min_confidence: float = 0.45,
    ) -> None:
        self.llm_client = llm_client
        self.semantic_analyzer = (
            semantic_analyzer or BoundedLLMSemanticAnalyzer(llm_client=llm_client)
        ) if self.llm_client is not None else None
        self.graph_repository = graph_repository or InMemoryGraphRepository()
        self.feedback_llm = (
            feedback_llm or EvidenceBoundFeedbackLLM(llm_client=llm_client)
        ) if self.llm_client is not None else None
        # Merge semantic + feedback into ONE LLM call unless a caller injected a custom
        # analyzer/feedback component (then we honour the two-call path for compatibility).
        self._merged_llm = semantic_analyzer is None and feedback_llm is None
        self.evidence_builder = EvidenceBuilder()
        self.ranking_engine = BugRankingEngine()
        self.min_confidence = min_confidence

    def diagnose(
        self,
        request: DiagnosticRequest,
        analyzers: dict[int, Analyzer],
        graded_runs: dict[int, AnalyzerRun],
        *,
        scaffolding_level: int = 2,
    ) -> DiagnosticReport:

        matched_problems = find_matching_problems(request.problem_statement, top_n=3)
        problem_rules: List = []
        matched_problem_ids = []
        for p in matched_problems:
            matched_problem_ids.append(p.problem_id)
            problem_rules.extend(self.graph_repository.match_problem_rules(p.problem_id))
        selected = get_problem_by_id(request.problem_id) if request.problem_id else None
        if selected and selected.problem_id not in matched_problem_ids:
            matched_problems.insert(0, selected)
            problem_rules.extend(self.graph_repository.match_problem_rules(selected.problem_id))

        runs = dict(graded_runs)
        for index, analyzer in analyzers.items():
            runs[index] = run_analyzer(analyzer, request)

        ordered_runs = [runs[index] for index in sorted(runs)]
        grading = next((run.grading for run in reversed(ordered_runs) if run.grading is not None), None)
        evidence = self.evidence_builder.merge(run.evidence for run in ordered_runs)
        concepts = self.evidence_builder.infer_concepts(evidence)
        seeds = ["concept.c.array", *concepts] if selected and selected.category == "Mảng" else concepts
        evidence_ids = sorted({item.evidence_id for item in evidence})
        logger.info("pipeline.evidence", extra={"total_evidence": len(evidence), "distinct_ids": len(evidence_ids)})

        rule_hits = self.graph_repository.match_rules(evidence_ids, concepts)
        supported_bugs = {
            bug_id
            for hit in rule_hits if hit.matched_evidence_ids
            for bug_id in hit.bug_ids
        }
        for hit in problem_rules:
            supported = [bug_id for bug_id in hit.bug_ids if bug_id in supported_bugs]
            if supported:
                rule_hits.append(replace(hit, bug_ids=supported))
        logger.info("pipeline.rules", extra={"rule_hits": len(rule_hits)})

        ranked = self.ranking_engine.rank(rule_hits, evidence)
        top_bug = ranked[0] if ranked and ranked[0].score >= self.min_confidence else None
        candidate_bugs = [candidate.bug_id for candidate in ranked[:5]]
        concept_map = retrieve_concept_map(
            seeds, evidence=evidence,
            vector_out_of_range=bool(top_bug and top_bug.bug_id == "bug.vector_out_of_range"),
        )
        logger.info("pipeline.ranking", extra={"top_bug": top_bug.bug_id if top_bug else None, "score": top_bug.score if top_bug else None})

        # LLM steps run AFTER detection (top_bug) is complete and are used only for
        # narrative output. A flaky/malformed LLM response must not discard a valid
        # diagnosis, so failures degrade gracefully instead of aborting the pipeline.
        # Explanation/repair selection is graph-only and does not depend on the LLM,
        # so it runs first — that lets the merged path fold both LLM tasks into one call.
        explanation = None
        repair_plan = None
        if top_bug:
            rule_ids = [hit.rule_id for hit in top_bug.rule_hits]
            explanation = self.graph_repository.select_explanation(top_bug.bug_id, rule_ids, concepts)
            repair_plan = self.graph_repository.select_repair_plan(top_bug.bug_id, rule_ids, concepts)
            if repair_plan:
                repair_plan = self._attach_locations(repair_plan, top_bug.evidence)

        bug_id = top_bug.bug_id if top_bug else None
        feedback_evidence = top_bug.evidence if top_bug else evidence
        no_feedback = (
            f"Detected: {bug_id}" if top_bug else "No high-confidence bug detected."
        ) + " (LLM feedback unavailable.)"

        llm_feedback_status = "disabled"
        llm_feedback_error = None
        feedback_sources = []
        feedback_fallback = False
        if self.llm_client is None:
            semantic_notes = []
            feedback = f"Detected: {bug_id}" if top_bug else "No high-confidence bug detected."
        elif self._merged_llm:
            t0 = time.time()
            logger.info("llm.combined.start", extra={"candidates": candidate_bugs, "top_bug": bug_id})
            try:
                graph_args = (evidence_ids, seeds, [bug_id] if bug_id else [])
                try:
                    facts = retrieve_facts(self.graph_repository, *graph_args)
                except (DriverError, Neo4jError):
                    logger.warning("Graph retrieval for feedback fell back to ontology exports")
                    facts = retrieve_facts(InMemoryGraphRepository(), *graph_args)
                sources = build_sources(evidence, grading, facts)
                if not sources:
                    raise LLMError("Chưa có nguồn để giải thích kết quả.")
                semantic_notes, feedback, feedback_sources = analyze_and_generate_feedback(
                    self.llm_client, request, evidence, candidate_bugs, concepts,
                    bug_id, feedback_evidence, explanation, repair_plan,
                    grading=grading, sources=sources, scaffolding_level=scaffolding_level,
                )
                llm_feedback_status = "ok"
                logger.info("llm.combined.finish", extra={"duration_ms": int((time.time() - t0) * 1000), "notes": len(semantic_notes), "chars": len(feedback) if feedback else 0})
            except Exception as error:
                llm_feedback_status = "error"
                llm_feedback_error = str(error) if isinstance(error, LLMError) else "Không đọc được phản hồi JSON hợp lệ từ model."
                semantic_notes = []
                feedback_fallback = True
                if explanation and explanation.steps:
                    count = 1 if scaffolding_level < 3 else 3
                    feedback = "\n".join(step.text for step in explanation.steps[:count])
                elif feedback_evidence:
                    feedback = feedback_evidence[0].description
                else:
                    feedback = "Chưa có đủ bằng chứng để xác định nguyên nhân."
                logger.exception("llm.combined.error", extra={"duration_ms": int((time.time() - t0) * 1000)})
        else:
            t0 = time.time()
            logger.info("llm.semantic.start", extra={"candidates": candidate_bugs})
            try:
                semantic_notes = self.semantic_analyzer.analyze(request, evidence, candidate_bugs, concepts)
                logger.info("llm.semantic.finish", extra={"duration_ms": int((time.time() - t0) * 1000), "notes": len(semantic_notes)})
            except Exception:
                semantic_notes = []
                logger.exception("llm.semantic.error", extra={"duration_ms": int((time.time() - t0) * 1000)})

            t1 = time.time()
            logger.info("llm.feedback.start", extra={"top_bug": bug_id})
            try:
                feedback = self.feedback_llm.generate_feedback(
                    request, bug_id, feedback_evidence, explanation, repair_plan, semantic_notes,
                )
                llm_feedback_status = "ok"
                logger.info("llm.feedback.finish", extra={"duration_ms": int((time.time() - t1) * 1000), "chars": len(feedback) if feedback else 0})
            except Exception as error:
                llm_feedback_status = "error"
                llm_feedback_error = str(error) if isinstance(error, LLMError) else "Không đọc được phản hồi JSON hợp lệ từ model."
                feedback = no_feedback
                logger.exception("llm.feedback.error", extra={"duration_ms": int((time.time() - t1) * 1000)})

        return DiagnosticReport(
            top_bug=top_bug,
            alternatives=ranked[1:5],
            issues=self.ranking_engine.rank_issues(rule_hits, evidence, self.min_confidence),
            explanation=explanation,
            repair_plan=repair_plan,
            natural_language_feedback=feedback,
            evidence=evidence,
            semantic_notes=semantic_notes,
            matched_problems=matched_problems,
            grading=grading,
            concept_map=concept_map,
            feedback_sources=feedback_sources,
            feedback_fallback=feedback_fallback,
            debug={
                'analyzers': [run.debug for run in ordered_runs],
                'evidence_ids': evidence_ids,
                'concept_ids': concepts,
                'rule_hit_count': len(rule_hits),
                'matched_problems': [p.problem_id for p in matched_problems],
                'llm_feedback_status': llm_feedback_status,
                'llm_feedback_error': llm_feedback_error,
                'llm_client_type': self.llm_client.__class__.__name__,
            },
        )

    def _attach_locations(self, repair_plan, evidence):
        first_location = next((item.location for item in evidence if item.location and item.location.line_start), None)
        if first_location:
            for step in repair_plan.steps:
                if step.location is None:
                    step.location = first_location
        return repair_plan
