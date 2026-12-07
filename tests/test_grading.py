from unittest.mock import patch

import pytest

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest
from diagnostic_pipeline.local_sandbox import LocalSandboxRunner
from diagnostic_pipeline.models import TestCase as SubmissionTest
from diagnostic_pipeline.tooling import ToolRunner


@pytest.mark.parametrize(
    ("expression", "compile_status", "test_status", "actual_output", "evidence_id"),
    [
        ("15", "ok", "passed", "15", None),
        ("16", "ok", "wrong_output", "16", "ev.runtime.wrong_output"),
        ("", "compile_error", "not_run", None, "ev.compile.error"),
    ],
)
def test_diagnose_uses_grading_from_one_run(
    expression, compile_status, test_status, actual_output, evidence_id
):
    import os

    tools = ToolRunner()
    if os.name != "posix" or not any(tools.exists(name) for name in ("clang++", "g++")):
        pytest.skip("requires POSIX and a C++ compiler")

    runner = LocalSandboxRunner(runner=tools)
    pipeline = DiagnosticPipeline(enable_llm=False, analyzers=[runner])
    request = DiagnosticRequest(
        problem_statement="Tính tổng các phần tử mảng",
        problem_id="ex_array_sum",
        source_code=f"#include <iostream>\nint main() {{ std::cout << {expression}; }}",
        test_cases=[SubmissionTest(name="sample", expected_output="15")],
    )
    with patch.object(runner, "_run_binary", wraps=runner._run_binary) as run_binary:
        report = pipeline.diagnose(request)

    assert run_binary.call_count == (0 if test_status == "not_run" else 1)
    assert report.grading.compile_status == compile_status
    assert report.grading.tests[0].status == test_status
    assert report.grading.tests[0].actual_output == actual_output
    assert [item.evidence_id for item in report.evidence] == ([evidence_id] if evidence_id else [])

    if test_status == "wrong_output":
        assert report.top_bug is None
        assert not report.alternatives
