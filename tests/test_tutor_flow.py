import os
from unittest.mock import patch

import pytest

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest
from diagnostic_pipeline.api import main
from diagnostic_pipeline.exercise_knowledge_base import get_problem_by_id
from diagnostic_pipeline.local_sandbox import LocalSandboxRunner
from diagnostic_pipeline.models import EvidenceInstance
from diagnostic_pipeline.profiling.profile import ProfileStore
from diagnostic_pipeline.tooling import ToolRunner


ARRAY_SUM = get_problem_by_id("ex_array_sum")
CLEAN_CODE = ARRAY_SUM.correct_code.replace("#include <iostream>", "#include <cstdio>").replace(
    "std::cout << sum;", 'std::printf("%d", sum);'
)


@pytest.fixture
def submit_array_sum(monkeypatch):
    if os.name != "posix" or not ToolRunner().exists("clang++"):
        pytest.skip("requires POSIX and Clang")

    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())
    def submit(submission_id, *, code=CLEAN_CODE, expected="15", problem_id=ARRAY_SUM.problem_id):
        return main.diagnose(main.DiagnoseRequestPayload(
            problem_statement=get_problem_by_id(problem_id).description if problem_id else ARRAY_SUM.description,
            source_code=code,
            enable_sanitizers=False,
            problem_id=problem_id,
            learner_id="learner",
            submission_id=submission_id,
            test_cases=[main.TestCasePayload(expected_output=expected)],
        )).model_dump(mode="json")

    return submit


def test_array_boundary_diagnosis_reuses_one_grade_and_recommends_review(submit_array_sum):
    code = CLEAN_CODE.replace("i < n", "i <= n").replace(
        "a[5] = {1, 2, 3, 4, 5}", "a[6] = {1, 2, 3, 4, 4, 1}"
    )
    with patch.object(LocalSandboxRunner, "grade", autospec=True, side_effect=LocalSandboxRunner.grade) as grade:
        response = submit_array_sum("boundary", code=code)

    assert grade.call_count == 1
    assert response["grading"]["tests"][0]["status"] == "passed"
    assert response["top_bug"] in {"bug.off_by_one", "bug.array_out_of_bounds"}
    assert response["hints"][0]["level"] == 2
    assert response["learning_path"]["action"] == "review_array_bounds"
    assert response["learning_path"]["concept_id"] == "concept.c.array"
    assert response["learning_path"]["problem_id"] == "ex_array_sum"


def test_clean_sample_moves_to_next_exercise_after_mastery_threshold(submit_array_sum):
    first = submit_array_sum("first")
    assert first["mastery"]["score"] == 0.62
    assert first["learning_path"]["action"] == "practice_array_sum"

    submit_array_sum("second")
    third = submit_array_sum("third")
    assert third["mastery"]["score"] == 0.86
    assert third["learning_path"]["action"] == "next_exercise"
    assert third["learning_path"]["problem_id"] == "ex_array_max"

    custom = submit_array_sum("custom", expected="16")
    assert custom["learning_path"]["action"] == "review_test_output"
    assert custom["mastery"] == third["mastery"]
    assert submit_array_sum("unselected", problem_id=None)["learning_path"] is None


def test_compile_failure_recommends_compiler_diagnostics(submit_array_sum):
    result = submit_array_sum("compile-failure", code="int main() { return }")
    assert result["grading"]["compile_status"] == "compile_error"
    assert result["learning_path"]["action"] == "review_compiler_error"
    assert result["mastery"]["attempts"] == 0



def test_array_max_uses_relevant_secondary_issue_and_then_advances(submit_array_sum):
    for index in range(3):
        submit_array_sum(f"array-setup-{index}")
    exercise = get_problem_by_id("ex_array_max")
    code = exercise.correct_code.replace("#include <iostream>", "#include <cstdio>").replace(
        "std::cout << max;", 'std::printf("%d", max);'
    )
    # The sample happens to pass while the source contains two separate issues.
    flawed = code + """
void check_range() {
    int n = 5, a[5] = {1, 2, 3, 4, 5}, sum = 0;
    for (int i = 0; i <= n; ++i) sum += a[i];
}
int missing_return() {
}
"""
    review = submit_array_sum("max-review", problem_id=exercise.problem_id, code=flawed, expected="9")
    assert review["grading"]["tests"][0]["status"] == "passed"
    assert review["top_bug"] == "bug.missing_return"
    assert {issue["bug_id"] for issue in review["issues"]} == {"bug.missing_return", "bug.array_out_of_bounds"}
    assert review["learning_path"]["action"] == "review_array_bounds"
    assert review["learning_path"]["problem_id"] == exercise.problem_id

    clean = submit_array_sum("max-clean", problem_id=exercise.problem_id, code=code, expected="9")
    assert clean["learning_path"]["action"] == "next_exercise"
    assert clean["learning_path"]["problem_id"] == "ex_array_reverse"


def test_array_max_recommends_practice_when_sample_passes_below_threshold(submit_array_sum):
    exercise = get_problem_by_id("ex_array_max")
    clean = submit_array_sum("max-first", problem_id=exercise.problem_id, code=exercise.correct_code, expected="9")
    assert clean["learning_path"]["action"] == "practice_array_max"
    assert clean["learning_path"]["problem_id"] == exercise.problem_id



def test_last_array_exercise_recommends_additional_practice(submit_array_sum):
    for index in range(3):
        submit_array_sum(f"array-end-{index}")
    exercise = get_problem_by_id("ex_array_reverse")
    result = submit_array_sum(
        "reverse", problem_id=exercise.problem_id, code=exercise.correct_code, expected=exercise.expected_output,
    )
    assert result["grading"]["tests"][0]["status"] == "passed"
    assert result["learning_path"]["action"] == "practice_array_reverse"
    assert result["learning_path"]["problem_id"] == exercise.problem_id


@pytest.mark.skipif(os.name != "posix", reason="sandbox analyzers run only on POSIX")
def test_custom_sandbox_analyzer_keeps_its_analysis_override():
    class CustomSandboxAnalyzer(LocalSandboxRunner):
        def analyze(self, request):
            return [EvidenceInstance("ev.custom", "CustomSandbox", 1.0, request.problem_statement)]

        def grade(self, request):
            raise AssertionError("The custom analyzer does not grade submissions")

    pipeline = DiagnosticPipeline(analyzers=[CustomSandboxAnalyzer()], enable_llm=False)
    report = pipeline.diagnose(DiagnosticRequest("Custom submission", "int main() {}"))

    assert [item.evidence_id for item in report.evidence] == ["ev.custom"]
    assert report.grading is None
