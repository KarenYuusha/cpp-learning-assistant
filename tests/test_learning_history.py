import os
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from diagnostic_pipeline import DiagnosticPipeline
from diagnostic_pipeline.api import main
from diagnostic_pipeline.conversation import ConversationStore
from diagnostic_pipeline.profiling.profile import ProfileStore


@pytest.mark.skipif(os.name != "posix" or not shutil.which("clang++"), reason="requires POSIX and Clang")
def test_submission_and_hint_history_survives_restart_and_compares_the_same_sample(tmp_path, monkeypatch):
    database = tmp_path / "profiles.sqlite3"
    profiles = ProfileStore(database)
    monkeypatch.setattr(main, "profiles", profiles)
    monkeypatch.setattr(main, "conversations", ConversationStore())
    monkeypatch.setattr(main, "pipeline", DiagnosticPipeline(enable_llm=False))
    headers = {"X-Learner-ID": "history-learner"}
    history_url = "/exercises/ex_array_sum/history"
    wrong = """#include <cstdio>
int main() {
    int n = 5, a[6] = {1, 2, 3, 4, 5, 1}, sum = 0;
    for (int i = 0; i <= n; ++i) sum += a[i];
    std::printf("%d", sum);
}
"""
    client = TestClient(main.app)

    def submit(submission_id, code=wrong):
        result = client.post("/diagnose", json={
            "problem_statement": "Tính tổng n phần tử đầu của mảng", "source_code": code,
            "problem_id": "ex_array_sum", "enable_sanitizers": False, "learner_id": headers["X-Learner-ID"],
            "submission_id": submission_id, "test_cases": [{"expected_output": "15"}],
        })
        result.raise_for_status()
        return result.json()

    first = submit("draft")
    hint_view = {"conversation_id": first["conversation_id"], "issue_index": 0}
    first_level = first["issue_hints"][0][0]["level"]
    for _ in range(2):
        assert client.post("/hint-view", json={**hint_view, "hint_level": first_level}).status_code == 204
    reply = client.post("/follow-up", json={**hint_view, "question": "Gợi ý thêm", "hint_level": first_level})
    reply.raise_for_status()
    assert client.post("/hint-view", json={**hint_view, "hint_level": reply.json()["hint"]["level"]}).status_code == 204
    assert client.post("/hint-view", json={**hint_view, "issue_index": 99, "hint_level": 1}).status_code == 404
    assert profiles.get(headers["X-Learner-ID"]).attempts == 1

    submit("compile-failure", "int main() { return }")
    clean = submit("repaired", wrong.replace("i <= n", "i < n"))
    assert clean["mastery"]["attempts"] == 2
    assert submit("repaired", wrong.replace("i <= n", "i < n"))["mastery"]["attempts"] == 2

    profiles.close()
    monkeypatch.setattr(main, "profiles", ProfileStore(database))
    history = client.get(history_url, headers=headers)
    history.raise_for_status()
    assert history.headers["cache-control"] == "no-store"
    repaired, compile_failure, draft = history.json()["submissions"]
    assert repaired["status"] == "passed"
    assert repaired["disappeared_bug_ids"] == ["bug.off_by_one"]
    assert compile_failure["status"] == "compile_error"
    assert compile_failure["disappeared_bug_ids"] == []
    assert draft["bug_ids"] == ["bug.off_by_one"]
    assert [view["display_level"] for view in draft["hint_views"]] == [1, 2]
    assert {view["bug_id"] for view in draft["hint_views"]} == {"bug.off_by_one"}
    assert client.get(history_url, headers={"X-Learner-ID": "another"}).json() == {"submissions": []}
    assert client.get("/exercises/ex_array_max/history", headers=headers).json() == {"submissions": []}
    with sqlite3.connect(database) as connection:
        assert all("std::printf" not in str(line) for line in connection.iterdump())
