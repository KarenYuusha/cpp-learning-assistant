from dataclasses import dataclass, field
import json
import sqlite3


@dataclass(frozen=True)
class HintView:
    viewed_at: str
    bug_id: str | None
    level: int
    display_level: int


@dataclass(frozen=True)
class Submission:
    id: int
    learner: str
    exercise: str
    submitted_at: str
    status: str
    comparable: bool
    issues: list[list[str]]
    disappeared: list[str]
    hints: list[HintView] = field(default_factory=list)


def read_submissions(db: sqlite3.Connection, *, learner_id: str | None = None) -> list[Submission]:
    query = """
        SELECT s.id, s.learner_id, s.problem_id, s.submitted_at, s.status, s.comparable,
               s.issue_labels, s.disappeared_bug_ids, h.viewed_at, h.bug_id, h.level, h.display_level
        FROM learning_submissions s
        LEFT JOIN learning_hint_views h ON h.learning_submission_id = s.id
    """
    parameters = ()
    if learner_id is not None:
        query += " WHERE s.learner_id = ?"
        parameters = (learner_id,)
    query += " ORDER BY s.id, h.id"
    submissions: dict[int, Submission] = {}
    for row in db.execute(query, parameters):
        row_id, learner, exercise, date, status, comparable, issues, disappeared, viewed, bug, level, display_level = row
        if row_id not in submissions:
            submissions[row_id] = Submission(
                row_id, learner, exercise, date, status, bool(comparable), json.loads(issues), json.loads(disappeared),
            )
        if viewed is not None:
            submissions[row_id].hints.append(HintView(viewed, bug, level, display_level))
    return list(submissions.values())
