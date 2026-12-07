import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient

from diagnostic_pipeline.api import main
from diagnostic_pipeline.exercise_knowledge_base import get_problem_by_id
from diagnostic_pipeline.models import DiagnosticIssue, GradedTest, GradingResult
from diagnostic_pipeline.profiling.profile import ProfileStore
from evaluation.analyze_learning_history import analyze_database, render_markdown


def submission(status, *issues):
    compile_status = "compile_error" if status == "compile_error" else "ok"
    grading = GradingResult(compile_status, [GradedTest("sample", status, "15")])
    findings = [DiagnosticIssue(primary, 0.9, related, None, []) for primary, related in issues]
    return SimpleNamespace(grading=grading, issues=findings, top_bug=None)


def test_report_counts_two_submissions_hints_and_changed_findings(tmp_path):
    database = tmp_path / "learning.sqlite3"
    store = ProfileStore(database)
    exercise = get_problem_by_id("ex_array_sum")
    learner = "browser-id-private"
    _, draft = store.record_submission(
        learner, "draft", submission("wrong_output", ("bug.off_by_one", [])), exercise, is_sample=True,
    )
    store.record_hint_view(draft, 0, "bug.off_by_one", 2, 1)
    store.record_hint_view(draft, 0, "bug.off_by_one", 3, 2)
    store.record_hint_view(draft, 0, "bug.off_by_one", 3, 2)
    store.record_submission(learner, "repair", submission("passed"), exercise, is_sample=True)
    store.close()
    original = database.read_bytes()

    report = analyze_database(database)
    summary = report["exercises"]["ex_array_sum"]
    assert summary["submissions"] == 2
    assert summary["hint_views"] == 2
    assert summary["hint_depth_before_retry"] == {2: 1}
    assert summary["disappeared_bugs"] == {"bug.off_by_one": 1}
    skill = report["learners"][0]["skills"]["array_traversal"]
    assert skill["exercises_attempted"] == 1
    assert skill["exercises_passed_clean"] == 1
    assert skill["hint_views"] == 2
    assert skill["max_viewed_hint_level"] == 2
    assert skill["max_support_level"] == 3
    assert skill["next_exercise"] == "ex_array_max"
    assert learner not in render_markdown(report)
    assert database.read_bytes() == original


def test_report_keeps_aliases_and_separates_comparable_retries(tmp_path):
    database = tmp_path / "learning.sqlite3"
    store = ProfileStore(database)
    exercise = get_problem_by_id("ex_array_sum")
    learner = "same-learner"
    _, draft = store.record_submission(
        learner, "draft", submission("wrong_output", ("bug.array_out_of_bounds", ["bug.off_by_one"])),
        exercise, is_sample=True,
    )
    with sqlite3.connect(database) as db:
        db.execute("UPDATE learning_submissions SET submitted_at = '2026-12-07T08:00:00Z' WHERE id = ?", (draft,))
    _, error = store.record_submission(
        learner, "compile", submission("compile_error"), exercise, is_sample=True,
    )
    with sqlite3.connect(database) as db:
        db.execute("UPDATE learning_submissions SET submitted_at = '2026-12-07T09:00:00Z' WHERE id = ?", (error,))
    store.record_hint_view(draft, 0, "bug.array_out_of_bounds", 2, 1)
    with sqlite3.connect(database) as db:
        db.execute("UPDATE learning_hint_views SET viewed_at = '2026-12-07T10:00:00Z' WHERE learning_submission_id = ?", (draft,))
    store.record_submission(learner, "custom", submission("passed"), exercise, is_sample=False)
    store.record_submission(
        learner, "same-bug", submission("wrong_output", ("bug.off_by_one", [])), exercise, is_sample=True,
    )
    store.close()

    report = analyze_database(database)
    item = report["exercises"]["ex_array_sum"]
    assert item["submissions"] == 4
    assert item["comparable_samples"] == 2
    assert item["repeated_bugs"] == {"bug.array_out_of_bounds": 1}
    assert not item["disappeared_bugs"]
    assert item["hint_depth_before_retry"] == {0: 3}
    assert report["learners"][0]["skills"]["array_traversal"]["exercises_passed_clean"] == 0


def test_report_detects_older_database_without_creating_history(tmp_path):
    database = tmp_path / "old.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE mastery (score REAL NOT NULL)")
    original = database.read_bytes()
    report = analyze_database(database)
    assert not report["history_initialized"]
    assert "chưa có bảng lịch sử" in render_markdown(report)
    assert database.read_bytes() == original


def test_live_skill_profile_uses_the_current_browser_and_includes_unassessed_skills(monkeypatch):
    store = ProfileStore()
    monkeypatch.setattr(main, "profiles", store)
    exercise = get_problem_by_id("ex_array_sum")
    _, draft = store.record_submission(
        "browser-one", "one", submission("wrong_output", ("bug.off_by_one", [])), exercise, is_sample=True,
    )
    store.record_hint_view(draft, 0, "bug.off_by_one", 3, 1)
    store.record_submission("browser-one", "two", submission("passed"), exercise, is_sample=True)
    store.record_submission("browser-two", "other", submission("wrong_output"), exercise, is_sample=True)

    client = TestClient(main.app)
    result = client.get("/learner/skills", headers={"X-Learner-ID": "browser-one"})
    result.raise_for_status()
    assert result.headers["cache-control"] == "no-store"
    profile = result.json()
    assert profile["submissions"] == 2
    assert "browser-one" not in result.text and "browser-two" not in result.text
    traversal = profile["skills"]["array_traversal"]
    assert traversal["exercises_passed_clean"] == 1
    assert traversal["max_support_level"] == 3
    assert traversal["next_exercise_title"] == get_problem_by_id("ex_array_max").title
    assert profile["skills"]["array_reverse"]["exercises_attempted"] == 0

    empty = client.get("/learner/skills", headers={"X-Learner-ID": "empty-browser"})
    empty.raise_for_status()
    assert empty.json()["submissions"] == 0
    assert empty.json()["skills"]["array_traversal"]["exercises_attempted"] == 0
    assert client.get("/learner/skills").status_code == 422
