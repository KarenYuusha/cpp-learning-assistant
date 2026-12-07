import os

import pytest

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.profiling.profile import ProfileStore
from diagnostic_pipeline.tooling import ToolRunner


ARRAY_SUM = """#include <cstdio>
int main() {
    int n = 5;
    int a[6] = {1, 2, 3, 4, 5, 1};
    int sum = 0;
    for (int i = 0; i <= n; ++i) {
        sum += a[i];
    }
    std::printf("%d", sum);
}
"""


def test_same_array_diagnosis_offers_different_hint_levels(monkeypatch):
    if os.name != "posix" or not ToolRunner().exists("clang++"):
        pytest.skip("requires POSIX and Clang")

    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())

    def submit(learner, submission, code=ARRAY_SUM, expected="15", problem_id="ex_array_sum"):
        payload = main.DiagnoseRequestPayload(
            problem_statement="Tính tổng n phần tử mảng",
            source_code=code,
            enable_sanitizers=False,
            problem_id=problem_id,
            learner_id=learner,
            submission_id=submission,
            test_cases=[main.TestCasePayload(expected_output=expected)],
        )
        return main.diagnose(payload).model_dump(mode="json")

    clean_code = ARRAY_SUM.replace("<= n", "< n")
    for index in range(3):
        clean = submit("hints-high", str(index), clean_code)
        submit("hints-low", str(index))
    assert clean["hints"] == []

    coincidental_pass = ARRAY_SUM.replace("3, 4, 5, 1", "3, 4, 4, 1")
    high = submit("hints-high", "compare", coincidental_pass)
    low = submit("hints-low", "compare", coincidental_pass)

    assert high["grading"] == low["grading"]
    assert high["grading"]["tests"][0]["status"] == "passed"
    assert high["top_bug"] == low["top_bug"]
    assert high["top_bug"] in {"bug.off_by_one", "bug.array_out_of_bounds"}
    assert (high["mastery"]["score"], high["mastery"]["attempts"]) == (0.86, 4)
    assert (low["mastery"]["score"], low["mastery"]["attempts"]) == (0.32, 4)
    assert [hint["level"] for hint in high["hints"]] == [1, 2, 3, 4]
    assert [hint["level"] for hint in low["hints"]] == [3, 4]
    assert high["hints"][0]["text"].endswith("?")
    assert "đến 5" in low["hints"][0]["text"]
    assert "đến 4" in low["hints"][0]["text"]
    assert low["hints"][0]["text"] == high["hints"][2]["text"]
    assert low["hints"][1]["reason_codes"] == ["concept_mastery", "requested_more_help"]

    wrong_output = submit("hints-high", "wrong-output", clean_code, "16")
    assert wrong_output["top_bug"] is None
    assert "output" in wrong_output["hints"][0]["text"].lower()
    assert wrong_output["mastery"] == high["mastery"]

    unprofiled = submit("hints-high", "unprofiled", problem_id=None)
    assert unprofiled["mastery"] is None
    assert unprofiled["issues"] == []
    assert unprofiled["hints"][0]["level"] == 2
    assert "output" in unprofiled["hints"][0]["text"].lower()

    two_issues = coincidental_pass + "\nint add_one(int x) { int y = x + 1; }\n"
    high = submit("hints-high", "two-issues", two_issues)
    low = submit("hints-low", "two-issues", two_issues)
    assert high["issues"] == low["issues"]
    assert len(high["issues"]) == 2
    assert [[hint["level"] for hint in chain] for chain in high["issue_hints"]] == [[1, 2, 3, 4]] * 2
    assert [[hint["level"] for hint in chain] for chain in low["issue_hints"]] == [[3, 4]] * 2
