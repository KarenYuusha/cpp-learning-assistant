import shutil

import pytest
from fastapi.testclient import TestClient

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest, TestCase as SubmissionTest
from diagnostic_pipeline.api import main
from diagnostic_pipeline.models import EvidenceInstance, SourceLocation
from diagnostic_pipeline.profiling.hints import build_issue_hints
from diagnostic_pipeline.profiling.profile import ProfileStore


class IssueEvidenceAnalyzer:
    def __init__(self, evidence):
        self.evidence = evidence

    def analyze(self, request):
        return self.evidence


def finding(evidence_id, line=None):
    return EvidenceInstance(evidence_id, "ClangAST", 0.90, evidence_id, SourceLocation("main.cpp", line))


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
def test_api_groups_one_boundary_error_and_a_separate_missing_return(monkeypatch):
    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(enable_llm=False))
    monkeypatch.setattr(main, "profiles", ProfileStore())
    code = """#include <cstdio>
int main() {
    int n = 5, a[6] = {1, 2, 3, 4, 5, 1}, sum = 0;
    for (int i = 0; i <= n; ++i) {
        sum += a[i];
    }
    std::printf("%d", sum);
}

int add_one(int value) {
    int result = value + 1;
}
"""
    with TestClient(main.app) as client:
        def diagnose(source):
            response = client.post("/diagnose", json={
                "problem_statement": "Tính tổng n phần tử đầu của mảng",
                                "problem_id": "ex_array_sum", "source_code": source, "enable_sanitizers": False,
                "test_cases": [{"expected_output": "15"}],
            })
            response.raise_for_status()
            return response.json()

        data = diagnose(code)
        fixed_boundary = code.replace("i <= n", "i < n")
        remaining = diagnose(fixed_boundary)["issues"]
        assert [issue["bug_id"] for issue in remaining] == ["bug.missing_return"]
        assert diagnose(fixed_boundary.replace("int result = ", "return "))["issues"] == []
    assert len(data["issues"]) == 2
    by_line = {issue["location"]["line_start"]: issue for issue in data["issues"]}
    assert set(by_line) == {4, 12}
    assert by_line[4]["bug_id"] == "bug.off_by_one"
    assert {item["evidence_id"] for item in by_line[4]["evidence"]} == {"ev.loop.boundary.task_range"}
    assert by_line[12]["bug_id"] == "bug.missing_return"
    assert {item["evidence_id"] for item in by_line[12]["evidence"]} == {"ev.function.warn_nonvoid"}
    assert by_line[12]["evidence"][0]["source"] == "ClangStaticAnalyzer"
    for line, issue in by_line.items():
        assert all(item["location"]["line_start"] == line for item in issue["evidence"])


def test_distinct_sites_and_distinct_evidence_on_the_same_line_remain_separate():
    analyzer = IssueEvidenceAnalyzer([
        finding("ev.loop.boundary.le_length", 4),
        finding("ev.array.index.size_access", 4),
        finding("ev.loop.boundary.le_length", 9),
        finding("ev.function.warn_nonvoid", 9),
        finding("ev.array.bounds.crash"),
    ])
    report = DiagnosticPipeline(analyzers=[analyzer], enable_llm=False).diagnose(
        DiagnosticRequest("Sum numbers", "int main() {}")
    )
    assert len(report.issues) == 3
    locations = {(issue.location.line_start, frozenset([issue.bug_id, *issue.related_bug_ids])) for issue in report.issues}
    assert (4, frozenset({"bug.off_by_one", "bug.array_out_of_bounds", "bug.vector_out_of_range"})) in locations
    assert (9, frozenset({"bug.off_by_one", "bug.array_out_of_bounds"})) in locations
    assert (9, frozenset({"bug.missing_return"})) in locations
    assert all(item.location.line_start == issue.location.line_start for issue in report.issues for item in issue.evidence)


def test_evidence_without_a_line_does_not_get_a_synthetic_location():
    analyzer = IssueEvidenceAnalyzer([finding("ev.loop.timeout"), finding("ev.runtime.wrong_output")])
    report = DiagnosticPipeline(analyzers=[analyzer], enable_llm=False).diagnose(
        DiagnosticRequest("Print a number", "int main() {}")
    )
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.location is None
    assert {issue.bug_id, *issue.related_bug_ids} == {"bug.infinite_loop", "bug.wrong_loop_condition"}
    assert [item.evidence_id for item in issue.evidence] == ["ev.loop.timeout"]


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
@pytest.mark.parametrize(("start", "condition", "index", "expected"), [
    (1, "<= n", "i", {"bug.skipped_first_element", "bug.off_by_one"}),
    (0, "<= n", "i", {"bug.off_by_one"}),
    (1, "< n", "i", {"bug.skipped_first_element"}),
    (0, "< n", "i", set()),
    (1, "<= n", "i - 1", set()),
    (0, "<= n - 1", "i", set()),
])
def test_full_array_traversal_reports_only_the_faulty_bounds(start, condition, index, expected):
    code = f"""#include <cstdio>
int main() {{
    int n = 5, a[6] = {{1, 2, 3, 4, 5, 1}}, sum = 0;
    for (int i = {start}; i {condition}; ++i) {{
        sum += a[{index}];
    }}
    std::printf("%d", sum);
}}
"""
    report = DiagnosticPipeline(enable_llm=False).diagnose(DiagnosticRequest(
        "Tính tổng n phần tử đầu của mảng", code, problem_id="ex_array_sum", enable_sanitizers=False,
        test_cases=[SubmissionTest(name="sample", expected_output="15")],
    ))
    assert {issue.bug_id for issue in report.issues} == expected
    assert all(issue.location.line_start == 4 for issue in report.issues)
    if len(expected) == 2:
        assert report.grading.tests[0].status == "passed"
        hints = {issue.bug_id: build_issue_hints(issue, 0.35)[0].text for issue in report.issues}
        assert "a[0]" in hints["bug.skipped_first_element"]
        assert "đến 5" in hints["bug.off_by_one"] and "đến 4" in hints["bug.off_by_one"]


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
def test_starting_at_one_is_valid_when_sum_already_includes_first_element():
    code = """
int main() {
    int n = 3, a[3] = {1, 2, 3};
    int sum = a[0];
    for (int i = 1; i < n; ++i) sum += a[i];
}
"""
    report = DiagnosticPipeline(enable_llm=False).diagnose(DiagnosticRequest(
        "Tính tổng n phần tử đầu của mảng", code, problem_id="ex_array_sum", enable_sanitizers=False,
    ))
    assert not report.issues


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
@pytest.mark.parametrize(("declarations", "start", "bound", "index", "bug", "question"), [
    ("int last = 4, a[5] = {};", 0, "<= last", "i", None, False),
    ("int n = 5, a[5] = {};", 0, "<= n", "i", "bug.array_out_of_bounds", False),
    ("int n = 5, a[5] = {};", 1, "<= n", "i - 1", None, False),
    ("int n = 5, a[5] = {};", 0, "< n", "i + 1", "bug.array_out_of_bounds", False),
    ("int n = 5, a[5] = {}; const int end = n - 1;", 0, "<= end", "i", None, False),
    ("int a[] = {1,2,3,4,5};", 0, "<= 4", "i", None, False),
    ("int a[] = {1,2,3,4,5};", 0, "<= 5", "i", "bug.array_out_of_bounds", False),
    ("int a[5] = {}; int upper; std::scanf(\"%d\", &upper);", 0, "<= upper", "i", None, True),
    ("int n = 5, a[5] = {}; --n;", 0, "<= n", "i", None, True),
    ("int n = 5, a[5] = {}; { int n = 4; }", 0, "<= n", "i", None, True),
])
def test_array_bound_uses_the_proven_index_interval(declarations, start, bound, index, bug, question):
    code = f"""#include <cstdio>
void scan() {{
    {declarations}
    int sum = 0;
    for (int i = {start}; i {bound}; ++i) sum += a[{index}];
    std::printf("%d", sum);
}}
"""
    report = DiagnosticPipeline(enable_llm=False).diagnose(DiagnosticRequest(
        "Duyệt các phần tử cần thiết", code, enable_sanitizers=False,
    ))
    assert [issue.bug_id for issue in report.issues] == ([bug] if bug else [])
    evidence = {item.evidence_id for item in report.evidence}
    assert ("ev.loop.boundary.range_unknown" in evidence) is question


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
@pytest.mark.parametrize(("start", "expected"), [(0, []), (1, ["bug.array_out_of_bounds"])])
def test_range_uses_the_last_index_reachable_by_the_step(start, expected):
    source = f"""
void scan() {{
    int a[5] = {{}}, sum = 0;
    for (int i = {start}; i <= 5; i += 2) sum += a[i];
}}
"""
    report = DiagnosticPipeline(enable_llm=False).diagnose(DiagnosticRequest("Duyệt mảng", source))
    assert [issue.bug_id for issue in report.issues] == expected


@pytest.mark.skipif(shutil.which("clang++") is None, reason="requires Clang")
@pytest.mark.parametrize(("body", "expected"), [
    ("if (a[j] > a[j + 1]) sum += a[j];", ["bug.array_out_of_bounds"]),
    ("if (j + 1 < n) sum += a[j + 1];", []),
    ("if (a[j] > a[j + 1]) return;", []),
])
def test_unguarded_condition_access_and_guarded_body_access(body, expected):
    source = f"""
void sort() {{
    int n = 5, a[5] = {{1,2,3,4,5}}, sum = 0;
    for (int j = 0; j <= n - 1; ++j) {body}
}}
"""
    report = DiagnosticPipeline(enable_llm=False).diagnose(DiagnosticRequest("Duyệt mảng", source))
    assert [issue.bug_id for issue in report.issues] == expected
