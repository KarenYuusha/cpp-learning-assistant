
import os
import re
from pathlib import Path
from typing import Annotated, Any, List, Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest, TestCase
from diagnostic_pipeline.assistant_chat import AssistantBusyError, AssistantChat, AssistantReply, AssistantReplyError
from diagnostic_pipeline.conversation import ConversationStore, FollowUpAnswer
from diagnostic_pipeline.models import ConceptMap, DiagnosticIssue, GradingResult
from diagnostic_pipeline.exercise_knowledge_base import EXERCISES, get_problem_by_id
from diagnostic_pipeline.graph_repository import InMemoryGraphRepository, Neo4jGraphRepository
from diagnostic_pipeline.llm_client import (
    GeminiEndpoint, LLMBackend, LLMConfigurationError, LLMError, OllamaEndpoint, build_llm_client_from_env,
)

from diagnostic_pipeline.agents.learning_path import LearningRecommendation
from diagnostic_pipeline.profiling.hints import Hint
from diagnostic_pipeline.profiling.profile import MasteryProfile, ProfileStore, SubmissionHistory
from diagnostic_pipeline.tutor import TutorOrchestrator

try:
    from neo4j import GraphDatabase
except Exception:
    GraphDatabase = None


class TestCasePayload(BaseModel):
    name: str = "sample"
    input_data: str = ""
    expected_output: str = ""
    timeout_seconds: float = Field(default=2.0, ge=0.1, le=30.0)


class LLMSelection(BaseModel):
    backend: LLMBackend
    model: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,199}$")


class LLMResult(LLMSelection):
    status: Literal["ok", "error"]


class DiagnoseRequestPayload(BaseModel):
    problem_statement: str = Field(..., min_length=1)
    source_code: str = Field(..., min_length=1)
    language: str = "cpp"
    file_path: str = "main.cpp"
    compiler_flags: List[str] = Field(default_factory=list)
    enable_sanitizers: bool = True
    test_cases: List[TestCasePayload] = Field(default_factory=list)
    problem_id: Optional[str] = None
    llm: LLMSelection | None = None
    learner_id: str | None = Field(default=None, min_length=1, max_length=128)
    submission_id: str | None = Field(default=None, min_length=1, max_length=128)


class DiagnoseResponsePayload(BaseModel):
    top_bug: Optional[str]
    confidence: Optional[float]
    feedback: str
    evidence: List[dict[str, Any]]
    semantic_notes: List[dict[str, Any]]
    repair_plan: Optional[dict[str, Any]]
    alternatives: List[dict[str, Any]]
    issues: list[DiagnosticIssue] = Field(default_factory=list)
    matched_problems: List[dict[str, Any]]
    debug: dict[str, Any]
    grading: GradingResult | None = None
    concept_map: ConceptMap | None = None
    mastery: MasteryProfile | None = None
    topic_suggestions: list[str] = Field(default_factory=list)
    hints: list[Hint] = Field(default_factory=list)
    issue_hints: list[list[Hint]] = Field(default_factory=list)
    learning_path: LearningRecommendation | None = None
    conversation_id: str
    history_tracked: bool = False
    assistant_chat_available: bool = False
    llm: LLMResult | None = None
    llm_error: str | None = None


class AssistantChatRequest(BaseModel):
    conversation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class HintViewRequest(BaseModel):
    conversation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    hint_level: int = Field(ge=1, le=4)
    issue_index: int | None = Field(default=None, ge=0)


class FollowUpRequest(BaseModel):
    conversation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    question: str = Field(min_length=1, max_length=500)
    hint_level: int = Field(default=0, ge=0, le=4)
    issue_index: int | None = Field(default=None, ge=0)


def build_graph_repository():
    if os.getenv("USE_NEO4J", "true").lower() not in {"1", "true", "yes"}:
        return InMemoryGraphRepository(), None
    if GraphDatabase is None:
        return InMemoryGraphRepository(), None
    try:
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "password")),
        )
        return Neo4jGraphRepository(driver=driver, database=os.getenv("NEO4J_DATABASE", "neo4j")), driver
    except Exception:
        return InMemoryGraphRepository(), None


graph_repository, neo4j_driver = build_graph_repository()
pipeline = DiagnosticPipeline(graph_repository=graph_repository, enable_llm=False)
profiles = ProfileStore(os.getenv("KE_UNI_PROFILE_DB") or None)
conversations = ConversationStore()

app = FastAPI(title="Diagnostic Pipeline API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ALLOW_ORIGINS", "*").split(","),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_path = Path(__file__).resolve().parents[1] / "static"
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(static_path / "index.html")


@app.get("/health")
def health() -> dict[str, Any]:
    gemini_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return {
        "status": "ok",
        "llm_mode": "per-request",
        "llm_configured": gemini_configured or bool(os.getenv("OLLAMA_LOCAL_URL", "").strip()),
        "gemini_configured": gemini_configured,
        "neo4j_mode": os.getenv("USE_NEO4J", "true"),
    }


@app.get("/llm/models/{backend}")
def llm_models(backend: LLMBackend) -> dict[str, list[str]]:
    try:
        endpoint = GeminiEndpoint.from_env() if backend == "gemini" else OllamaEndpoint.from_env()
        models = endpoint.list_models()
    except LLMConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    return {"models": models}


@app.get("/exercises")
def list_exercises() -> List[dict[str, Any]]:
    return [
        {
            "problem_id": ex.problem_id,
            "title": ex.title,
            "category": ex.category,
            "algorithm": ex.algorithm,
            "data_structures": ex.data_structures,
            "difficulty": ex.difficulty,
            "source": ex.source,
        }
        for ex in EXERCISES
    ]


@app.get("/exercises/{problem_id}")
def get_exercise(
    problem_id: str,
    response: Response,
    learner_id: Annotated[str | None, Header(alias="X-Learner-ID", min_length=1, max_length=128)] = None,
) -> Optional[dict[str, Any]]:
    ex = get_problem_by_id(problem_id)
    if not ex:
        return None
    details = {
        "problem_id": ex.problem_id,
        "title": ex.title,
        "description": ex.description,
        "category": ex.category,
        "algorithm": ex.algorithm,
        "data_structures": ex.data_structures,
        "difficulty": ex.difficulty,
        "common_bugs": ex.common_bugs,
        "correct_code": ex.correct_code,
        "expected_output": ex.expected_output,
        "source": ex.source,
    }
    response.headers["Vary"] = "X-Learner-ID"
    if learner_id:
        response.headers["Cache-Control"] = "no-store"
        details["mastery"] = profiles.get(learner_id, ex)
    return details


@app.get("/learner/skills")
def learner_skill_profile(
    response: Response,
    learner_id: Annotated[str, Header(alias="X-Learner-ID", min_length=1, max_length=128)],
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return profiles.skill_profile(learner_id)


@app.get("/exercises/{problem_id}/history")
def exercise_history(
    problem_id: str,
    response: Response,
    learner_id: Annotated[str, Header(alias="X-Learner-ID", min_length=1, max_length=128)],
) -> dict[str, list[SubmissionHistory]]:
    if not get_problem_by_id(problem_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy bài tập.")
    response.headers["Cache-Control"] = "no-store"
    return {"submissions": profiles.history(learner_id, problem_id)}


@app.post("/diagnose", response_model=DiagnoseResponsePayload)
def diagnose(payload: DiagnoseRequestPayload) -> DiagnoseResponsePayload:
    request = DiagnosticRequest(
        problem_statement=payload.problem_statement,
        source_code=payload.source_code,
        language=payload.language,
        file_path=payload.file_path,
        compiler_flags=payload.compiler_flags,
        enable_sanitizers=payload.enable_sanitizers,
        test_cases=[
            TestCase(
                name=item.name,
                input_data=item.input_data,
                expected_output=item.expected_output,
                timeout_seconds=item.timeout_seconds,
            )
            for item in payload.test_cases
        ],
        problem_id=payload.problem_id,
    )
    active_pipeline = pipeline
    llm_config_error = None
    model_client = None
    if payload.llm:
        try:
            model_client = build_llm_client_from_env(backend=payload.llm.backend, model=payload.llm.model)
        except LLMConfigurationError as error:
            llm_config_error = str(error)
        if model_client:
            active_pipeline = DiagnosticPipeline(graph_repository=graph_repository, llm_client=model_client)

    result = TutorOrchestrator(active_pipeline, profiles).diagnose(
        request, learner_id=payload.learner_id, submission_id=payload.submission_id,
    )
    report = result.report
    assistant = AssistantChat(model_client, request, report) if model_client else None
    topics = set()
    if not result.exercise:
        evidence_ids = {item.evidence_id for item in report.evidence}
        if evidence_ids & {"ev.sort.bubble.pattern", "ev.sort.insertion.pattern"} or re.search(
            r"\b(?:std::)?(?:stable_sort|sort)\s*\(", request.source_code
        ):
            topics.add("Sắp xếp")
        if "ev.search.binary.pattern" in evidence_ids or re.search(
            r"\b(?:std::)?(?:binary_search|lower_bound|upper_bound|find)\s*\(", request.source_code
        ):
            topics.add("Tìm kiếm")
        if re.search(r"\b(?:int|long|float|double|char|bool)\s+\w+\s*\[", request.source_code):
            topics.add("Mảng")
    return DiagnoseResponsePayload(
        top_bug=report.top_bug.bug_id if report.top_bug else None,
        confidence=report.top_bug.score if report.top_bug else None,
        feedback=report.natural_language_feedback,
        evidence=[
            {
                "evidence_id": e.evidence_id,
                "source": e.source,
                "confidence": e.confidence,
                "description": e.description,
                "location": e.location.__dict__ if e.location else None,
                "metadata": e.metadata,
            }
            for e in report.evidence
        ],
        semantic_notes=[note.__dict__ for note in report.semantic_notes],
        repair_plan=(
            {
                "plan_id": report.repair_plan.plan_id,
                "name": report.repair_plan.name,
                "steps": [step.__dict__ for step in report.repair_plan.steps],
                "actions": report.repair_plan.actions,
                "constraints": report.repair_plan.constraints,
            }
            if report.repair_plan else None
        ),
        alternatives=[{"bug_id": c.bug_id, "score": c.score} for c in report.alternatives],
        issues=report.issues,
        matched_problems=[
            {
                "problem_id": p.problem_id,
                "title": p.title,
                "category": p.category,
                "algorithm": p.algorithm,
                "data_structures": p.data_structures,
                "difficulty": p.difficulty,
                "source": p.source,
            }
            for p in report.matched_problems
        ],
        debug=report.debug,
        grading=report.grading,
        concept_map=report.concept_map,
        mastery=result.mastery,
        topic_suggestions=sorted(topics),
        hints=result.hints,
        issue_hints=result.issue_hints,
        learning_path=result.learning_path,
        conversation_id=conversations.start(result, assistant=assistant),
        assistant_chat_available=assistant is not None,
        history_tracked=result.history_id is not None,
        llm_error=llm_config_error or report.debug.get("llm_feedback_error"),
        llm=LLMResult(
            backend=payload.llm.backend,
            model=payload.llm.model,
            status="ok" if report.debug.get("llm_feedback_status") == "ok" else "error",
        ) if payload.llm else None,
    )


@app.post("/assistant/chat", response_model=AssistantReply)
def assistant_chat(payload: AssistantChatRequest) -> AssistantReply:
    conversation = conversations.get(payload.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Phiên chat đã hết. Hãy chẩn đoán lại với LLM.")
    if conversation.assistant is None:
        raise HTTPException(status_code=409, detail="Hãy chọn LLM và chẩn đoán trước khi chat.")
    try:
        return conversation.assistant.reply(payload.question)
    except AssistantBusyError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except (AssistantReplyError, LLMError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from None


@app.post("/follow-up", response_model=FollowUpAnswer)
def follow_up(payload: FollowUpRequest) -> FollowUpAnswer:
    conversation = conversations.get(payload.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Lượt chẩn đoán đã hết phiên. Hãy chấm lại bài.")
    if payload.issue_index is not None and payload.issue_index >= len(conversation.issues):
        raise HTTPException(status_code=404, detail="Không tìm thấy lỗi trong lượt chẩn đoán này.")
    return conversation.reply(payload.question, payload.hint_level, payload.issue_index)


@app.post("/hint-view", status_code=204)
def hint_view(payload: HintViewRequest) -> Response:
    conversation = conversations.get(payload.conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Lượt chẩn đoán đã hết phiên. Hãy chấm lại bài.")
    issue_index = payload.issue_index
    if issue_index is not None and issue_index >= len(conversation.issues):
        raise HTTPException(status_code=404, detail="Không tìm thấy lỗi trong lượt chẩn đoán này.")
    discussion = conversation.general if issue_index is None else conversation.issues[issue_index]
    for display_level, hint in enumerate(discussion.hints, 1):
        if hint.level == payload.hint_level:
            if conversation.history_id is not None:
                profiles.record_hint_view(
                    conversation.history_id, issue_index, discussion.bug_id, hint.level, display_level,
                )
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="Không tìm thấy mức gợi ý này.")


@app.on_event("shutdown")
def shutdown_event() -> None:
    if neo4j_driver is not None:
        neo4j_driver.close()
