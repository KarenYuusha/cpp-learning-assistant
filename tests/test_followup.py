import os
import shutil
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.local_sandbox import LocalSandboxRunner
from diagnostic_pipeline.models import EvidenceInstance, SourceLocation
from diagnostic_pipeline.profiling.profile import ProfileStore


class BoundsAnalyzer:
    def analyze(self, request):
        return [EvidenceInstance("ev.loop.boundary.le_length", "ClangAST", 0.9, "Inclusive upper bound")]


def test_followup_reuses_one_diagnosis_and_does_not_write_mastery(monkeypatch):
    pipeline = DiagnosticPipeline(analyzers=[BoundsAnalyzer()], enable_llm=False)
    profiles = ProfileStore()
    monkeypatch.setattr(main, "pipeline", pipeline)
    monkeypatch.setattr(main, "profiles", profiles)

    with patch.object(pipeline, "diagnose", wraps=pipeline.diagnose) as diagnose:
        result = main.diagnose(main.DiagnoseRequestPayload(
            problem_statement="Tính tổng mảng", problem_id="ex_array_sum",
            source_code="int main() {}", learner_id="followup", submission_id="original",
        ))
        hint = main.follow_up(main.FollowUpRequest(
            conversation_id=result.conversation_id, question="Gợi ý thêm", hint_level=2,
        ))
        path = main.follow_up(main.FollowUpRequest(
            conversation_id=result.conversation_id, question="Luyện gì tiếp?",
        ))
        explanation = main.follow_up(main.FollowUpRequest(
            conversation_id=result.conversation_id, question="Vì sao lỗi?",
        ))
        assert diagnose.call_count == 1

    assert hint.hint.level == 3 and "a[n]" in hint.answer
    assert path.answer.startswith("Ôn chỉ số và cận vòng lặp")
    assert "Inclusive upper bound" in explanation.answer
    assert profiles.get("followup").attempts == 0


def test_unknown_conversation_returns_404():
    with pytest.raises(HTTPException) as error:
        main.follow_up(main.FollowUpRequest(
            conversation_id="00000000000000000000000000000000", question="Gợi ý thêm",
        ))
    assert error.value.status_code == 404


def test_explanation_prefers_confirmed_wrong_output_over_unrelated_pattern(monkeypatch):
    class MixedEvidenceAnalyzer:
        def analyze(self, request):
            return [
                EvidenceInstance("ev.sort.bubble.pattern", "ClangAST", 0.95, "Sorting pattern"),
                EvidenceInstance("ev.runtime.wrong_output", "LocalSandboxRunner", 0.68, "Unexpected output"),
            ]

    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(analyzers=[MixedEvidenceAnalyzer()], enable_llm=False))
    result = main.diagnose(main.DiagnoseRequestPayload(
        problem_statement="Tính tổng mảng", source_code="int main() {}", problem_id="ex_array_sum",
    ))
    assert result.top_bug is None
    reply = main.follow_up(main.FollowUpRequest(
        conversation_id=result.conversation_id, question="Vì sao lỗi?",
    ))
    assert "Unexpected output" in reply.answer
    assert "chưa xác định nguyên nhân" in reply.answer.lower()


@pytest.mark.skipif(os.name != "posix" or not shutil.which("clang++"), reason="requires POSIX and Clang")
def test_issue_hints_use_the_selected_location_and_leave_progress_unchanged(monkeypatch):
    class TwoIssues:
        def analyze(self, request):
            return [
                EvidenceInstance("ev.loop.boundary.le_length", "ClangAST", 0.9, "Loop boundary", SourceLocation("main.cpp", 4)),
                EvidenceInstance("ev.function.warn_nonvoid", "ClangAST", 0.9, "Missing return", SourceLocation("main.cpp", 12)),
            ]

    pipeline = DiagnosticPipeline(analyzers=[TwoIssues(), LocalSandboxRunner()], enable_llm=False)
    profiles = ProfileStore()
    monkeypatch.setattr(main, "pipeline", pipeline)
    monkeypatch.setattr(main, "profiles", profiles)
    with patch.object(pipeline, "diagnose", wraps=pipeline.diagnose) as diagnose:
        result = main.diagnose(main.DiagnoseRequestPayload(
            problem_statement="Tính tổng mảng", problem_id="ex_array_sum",
            source_code='#include <cstdio>\nint main() { std::printf("15"); }',
            learner_id="followup", submission_id="issues", enable_sanitizers=False,
            test_cases=[main.TestCasePayload(expected_output="15")],
        ))
        by_line = {issue.location.line_start: i for i, issue in enumerate(result.issues)}
        assert by_line.keys() == {4, 12}
        loop, missing_return = (result.issue_hints[by_line[line]] for line in (4, 12))
        assert [hint.level for hint in loop] == [2, 3, 4]
        assert [hint.level for hint in missing_return] == [2, 3, 4]
        assert "dòng 4" in loop[0].text
        assert "dòng 12" in missing_return[0].text
        assert "return" in missing_return[1].text

        for line, hints in [(12, missing_return), (4, loop), (12, missing_return)]:
            answer = main.follow_up(main.FollowUpRequest(
                conversation_id=result.conversation_id, question="Gợi ý thêm",
                hint_level=2, issue_index=by_line[line],
            ))
            assert answer.hint == hints[1]
        explanation = main.follow_up(main.FollowUpRequest(
            conversation_id=result.conversation_id, question="Vì sao lỗi?", issue_index=by_line[12],
        ))
        assert "dòng 12" in explanation.answer
        with pytest.raises(HTTPException) as error:
            main.follow_up(main.FollowUpRequest(
                conversation_id=result.conversation_id, question="Gợi ý thêm", issue_index=len(result.issues),
            ))
        assert error.value.status_code == 404
        assert diagnose.call_count == 1

    assert result.mastery.attempts == 1
    assert profiles.get("followup") == result.mastery
