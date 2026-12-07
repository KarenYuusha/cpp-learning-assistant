from types import SimpleNamespace

from fastapi.testclient import TestClient

from diagnostic_pipeline.api import main
from diagnostic_pipeline.exercise_knowledge_base import get_problem_by_id
from diagnostic_pipeline.models import BugCandidate, EvidenceInstance, GradedTest, GradingResult
from diagnostic_pipeline.profiling.profile import ProfileStore


def result(status, *, compile_status="ok", bug=None):
    return SimpleNamespace(
        grading=GradingResult(compile_status, [GradedTest("sample", status, "15")]),
        top_bug=bug,
    )


def test_mastery_tracks_completed_attempts_once_per_learner():
    store = ProfileStore()
    skipped = store.record("learner", "compile-failed", result("not_run", compile_status="compile_error"))
    assert (skipped.score, skipped.attempts) == (0.50, 0)

    passed = result("passed")
    updated = store.record("learner", "first", passed)
    assert (updated.score, updated.attempts) == (0.62, 1)
    assert store.record("learner", "first", passed) == updated
    assert store.record("other", "first", result("wrong_output")).score == 0.50

    unknown = store.record("learner", "second", result("wrong_output"))
    assert (unknown.score, unknown.attempts) == (0.62, 2)


def test_mastery_lowers_when_failure_supports_array_diagnosis():
    evidence = EvidenceInstance("ev.array.index.size_access", "ClangAST", 0.9, "Array bounds")
    bug = BugCandidate("bug.array_out_of_bounds", 0.9, evidence=[evidence])
    profile = ProfileStore().record("learner", "first", result("wrong_output", bug=bug))
    assert (profile.score, profile.attempts) == (0.44, 1)


def test_passing_output_with_array_diagnosis_does_not_raise_mastery():
    evidence = EvidenceInstance("ev.array.index.size_access", "ClangAST", 0.9, "Array bounds")
    bug = BugCandidate("bug.array_out_of_bounds", 0.9, evidence=[evidence])
    profile = ProfileStore().record("learner", "first", result("passed", bug=bug))
    assert (profile.score, profile.attempts) == (0.50, 1)


def test_sqlite_mastery_survives_reopen_and_deduplicates_submissions(tmp_path):
    path = tmp_path / "state" / "mastery.sqlite3"
    first = ProfileStore(path)
    passed = result("passed")
    recorded = first.record("learner", "attempt-1", passed)
    first.close()

    second = ProfileStore(path)
    assert second.get("learner") == recorded
    assert second.record("learner", "attempt-1", passed) == recorded
    assert second.get("someone-else").attempts == 0
    assert second.record("learner", "attempt-2", passed).score == 0.74
    second.close()


def test_concurrent_sqlite_stores_count_one_submission(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "mastery.sqlite3"
    stores = [ProfileStore(path), ProfileStore(path)]
    barrier = Barrier(len(stores))

    def submit(store):
        barrier.wait(timeout=5)
        return store.record("learner", "same-submission", result("passed"))

    with ThreadPoolExecutor(max_workers=len(stores)) as executor:
        results = list(executor.map(submit, stores))
    assert [(profile.score, profile.attempts) for profile in results] == [(0.62, 1), (0.62, 1)]
    for store in stores:
        store.close()


def test_exercise_details_restore_saved_progress_for_its_topic_and_learner(tmp_path, monkeypatch):
    path = tmp_path / "mastery.sqlite3"
    store = ProfileStore(path)
    array = get_problem_by_id("ex_array_sum")
    loop = get_problem_by_id("ex_loop_factorial")
    store.record("learner", "array-1", result("passed"), array)
    expected = store.record("learner", "array-2", result("passed"), array)
    store.record("learner", "loop-1", result("passed"), loop)
    store.close()

    reopened = ProfileStore(path)
    monkeypatch.setattr(main, "profiles", reopened)
    with TestClient(main.app) as client:
        headers = {"X-Learner-ID": "learner"}
        array_response = client.get("/exercises/ex_array_max", headers=headers)
        assert array_response.headers.get("cache-control") == "no-store"
        assert array_response.json()["mastery"] == {
            "concept_id": expected.concept_id, "category": "Mảng", "score": 0.74, "attempts": 2,
        }
        loop_profile = client.get("/exercises/ex_loop_factorial", headers=headers).json()["mastery"]
        assert (loop_profile["category"], loop_profile["score"], loop_profile["attempts"]) == ("Vòng lặp", 0.62, 1)
        other = client.get("/exercises/ex_array_sum", headers={"X-Learner-ID": "other"}).json()
        assert other["mastery"]["attempts"] == 0
        assert "mastery" not in client.get("/exercises/ex_array_sum").json()
    reopened.close()
