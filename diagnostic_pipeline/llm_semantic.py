import json
import logging
import os
import re
from dataclasses import asdict
from typing import Any, List

from .interfaces import FeedbackLLM, LLMClient, SemanticAnalyzer
from .models import DiagnosticRequest, EvidenceInstance, GradingResult, SemanticNote
from .prompt_builders import build_feedback_prompts, build_semantic_analysis_prompts
from .rag.citations import validate_citations
from .rag.context_builder import FeedbackSource

logger = logging.getLogger("diagnostic_pipeline.llm")


def _max_output_tokens() -> int:
    # The model only needs enough output for a short diagnostic JSON object.
    return int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "2000"))


def _parse_json_object(content: str) -> dict[str, Any]:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", content)
        if match:
            return json.loads(match.group(0))
        raise ValueError(f"Model response is not valid JSON: {content[:500]}")


def _notes_from_payload(payload: dict[str, Any]) -> List[SemanticNote]:
    notes: List[SemanticNote] = []
    for item in payload.get("semantic_notes", []):
        notes.append(
            SemanticNote(
                claim=str(item.get("claim", "")),
                confidence=float(item.get("confidence", 0.0)),
                supporting_lines=[
                    int(x) for x in item.get("supporting_lines", []) if isinstance(x, (int, float))
                ],
            )
        )
    return notes


def _feedback_text_from_payload(payload: dict[str, Any]) -> str:
    diagnosis = payload.get("diagnosis")
    if not isinstance(diagnosis, str) or not diagnosis.strip():
        raise ValueError("LLM feedback has no usable diagnosis")
    lines = [
        "Diagnosis: ", payload.get("diagnosis", ""), "\n",
        "Why this is wrong: ", payload.get("why_wrong", ""), "\n",
        "Consequence: ", payload.get("consequence", ""), "\n",
        "Next repair step: ", payload.get("next_repair_step", ""),
    ]
    actions = payload.get("repair_actions", [])
    if actions:
        lines.append("\nCandidate actions")
        lines.extend(f"\n- {action}" for action in actions)
    return "".join(lines)


def analyze_and_generate_feedback(
    llm_client: LLMClient,
    request: DiagnosticRequest,
    evidence: List[EvidenceInstance],
    candidate_bugs: List[str],
    concept_ids: List[str],
    bug_id,
    feedback_evidence: List[EvidenceInstance],
    explanation,
    repair_plan,
    *,
    knowledge_graph: dict | None = None,
    grading: GradingResult | None = None,
    sources: list[FeedbackSource] | None = None,
    scaffolding_level: int = 2,
) -> tuple[List[SemanticNote], str, list[dict]]:
    """Generate feedback in one model call and validate any citations before returning it.

    Merges the former semantic + feedback calls. `feedback_evidence` is the
    evidence set the feedback stage would have used (top_bug's evidence, or all
    evidence when there is no confident bug); it's unioned with the analysis
    evidence so the model sees both.
    """
    from .prompt_builders import build_combined_prompts

    merged_evidence = list({e.evidence_id: e for e in [*evidence, *feedback_evidence]}.values())
    system_prompt, user_prompt, response_schema = build_combined_prompts(
        request, bug_id, merged_evidence, candidate_bugs, concept_ids, explanation, repair_plan,
        knowledge_graph=knowledge_graph, grading=grading,
        sources=[asdict(source) for source in sources] if sources is not None else None,
        scaffolding_level=scaffolding_level,
    )
    response = llm_client.complete(
        instructions=system_prompt + "\nReturn JSON matching this schema:\n" + json.dumps(response_schema),
        prompt=user_prompt,
        max_output_tokens=_max_output_tokens(),
        response_schema=response_schema,
    )
    payload = _parse_json_object(response)
    cited = validate_citations(payload, sources, scaffolding_level) if sources is not None else []
    return _notes_from_payload(payload), _feedback_text_from_payload(payload), [asdict(source) for source in cited]


class BoundedLLMSemanticAnalyzer(SemanticAnalyzer):
    """Semantic analyzer backed by Ollama.

    This version intentionally removes the old project-specific LLMClient wrapper
    dependency and does not use heuristic fallback notes. If the LLM call fails,
    the exception is propagated to the caller so the pipeline can decide how to
    handle it.
    """

    def __init__(self, llm_client: LLMClient):
        if llm_client is None:
            raise ValueError("BoundedLLMSemanticAnalyzer requires a model client.")
        self.llm_client = llm_client

    def analyze(
        self,
        request: DiagnosticRequest,
        evidence: List[EvidenceInstance],
        candidate_bugs: List[str],
        concept_ids: List[str],
    ) -> List[SemanticNote]:
        system_prompt, user_prompt, schema_hint = build_semantic_analysis_prompts(
            request, evidence, candidate_bugs, concept_ids
        )
        response = self.llm_client.complete(
            instructions=system_prompt + "\nReturn strictly valid JSON that follows this schema hint:\n" + schema_hint,
            prompt=user_prompt,
            max_output_tokens=_max_output_tokens(),
        )
        payload = _parse_json_object(response)
        notes = _notes_from_payload(payload)
        logger.info(
            "llm.semantic.notes_generated",
            extra={"note_count": len(notes), "candidate_count": len(candidate_bugs)},
        )
        return notes


class EvidenceBoundFeedbackLLM(FeedbackLLM):
    """Feedback generator backed by Ollama.

    This version intentionally removes the old project-specific LLMClient wrapper
    dependency and does not use the legacy text fallback.
    """

    def __init__(self, llm_client: LLMClient):
        if llm_client is None:
            raise ValueError("EvidenceBoundFeedbackLLM requires a model client.")
        self.llm_client = llm_client

    def generate_feedback(self, request, bug_id, evidence, explanation, repair_plan, semantic_notes) -> str:
        system_prompt, user_prompt, schema_hint = build_feedback_prompts(
            request, bug_id, evidence, explanation, repair_plan, semantic_notes
        )
        response = self.llm_client.complete(
            instructions=system_prompt + "\nReturn strictly valid JSON that follows this schema hint:\n" + schema_hint,
            prompt=user_prompt,
            max_output_tokens=_max_output_tokens(),
        )
        payload = _parse_json_object(response)
        text = _feedback_text_from_payload(payload)
        logger.info(
            "llm.feedback.generated",
            extra={"chars": len(text), "has_bug": bug_id is not None},
        )
        return text
