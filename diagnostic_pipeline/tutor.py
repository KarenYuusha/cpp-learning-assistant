from dataclasses import dataclass

from .agents.learning_path import LearningPathAgent, LearningRecommendation
from .exercise_knowledge_base import get_problem_by_id
from .models import DiagnosticReport, DiagnosticRequest, ProblemKnowledge
from .pipeline import DiagnosticPipeline
from .profiling.hints import Hint, build_hints, build_issue_hints
from .profiling.policy import select_scaffolding
from .profiling.profile import MasteryProfile, ProfileStore


@dataclass(frozen=True)
class TutorResult:
    report: DiagnosticReport
    exercise: ProblemKnowledge | None
    mastery: MasteryProfile | None
    hints: list[Hint]
    issue_hints: list[list[Hint]]
    learning_path: LearningRecommendation | None
    history_id: int | None = None
    is_sample: bool = False


class TutorOrchestrator:
    def __init__(self, pipeline: DiagnosticPipeline, profiles: ProfileStore) -> None:
        self.pipeline = pipeline
        self.profiles = profiles
        self.learning_path_agent = LearningPathAgent()

    def diagnose(
        self,
        request: DiagnosticRequest,
        *,
        learner_id: str | None = None,
        submission_id: str | None = None,
    ) -> TutorResult:
        exercise = get_problem_by_id(request.problem_id) if request.problem_id else None
        prior_mastery = self.profiles.get(learner_id, exercise) if exercise and learner_id else None
        initial_score = prior_mastery.score if prior_mastery else MasteryProfile().score
        report = self.pipeline.diagnose(request, scaffolding_level=select_scaffolding(initial_score).level)
        is_sample = bool(
            exercise
            and len(request.test_cases) == 1
            and not request.test_cases[0].input_data
            and request.test_cases[0].expected_output.strip() == exercise.expected_output.strip()
        )
        mastery = prior_mastery
        history_id = None
        if exercise and learner_id and submission_id:
            mastery, history_id = self.profiles.record_submission(
                learner_id, submission_id, report, exercise, is_sample=is_sample,
            )

        return TutorResult(
            report=report,
            exercise=exercise,
            mastery=mastery,
            hints=build_hints(report, initial_score),
            issue_hints=[build_issue_hints(issue, initial_score) for issue in report.issues],
            history_id=history_id,
            is_sample=is_sample,
            learning_path=self.learning_path_agent.recommend(report, exercise, mastery, is_sample=is_sample),
        )
