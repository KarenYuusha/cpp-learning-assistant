from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import sqlite3
from threading import Lock

from ..evidence_builder import EvidenceBuilder
from ..models import DiagnosticReport, ProblemKnowledge
from .learning_history import HintView, read_submissions
from .policy import calculate_mastery
from .skills import learner_skills


@dataclass(frozen=True)
class MasteryProfile:
    concept_id: str = "concept.c.array"
    score: float = 0.50
    attempts: int = 0
    category: str = "Mảng"


@dataclass(frozen=True)
class SubmissionHistory:
    submission_id: str
    submitted_at: str
    status: str
    is_sample: bool
    bug_ids: list[str]
    disappeared_bug_ids: list[str]
    hint_views: list[HintView] = field(default_factory=list)


def _submission_status(report: DiagnosticReport) -> str:
    grading = report.grading
    if not grading:
        return "not_run"
    if grading.compile_status != "ok":
        return grading.compile_status
    statuses = {test.status for test in grading.tests}
    for status in ("runtime_error", "timeout", "wrong_output", "execution_unavailable", "not_run", "output_unchecked"):
        if status in statuses:
            return status
    return "passed" if statuses == {"passed"} else "not_run"


class ProfileStore:
    """Store learner progress and submission history in SQLite."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        path = str(db_path or ":memory:")
        if path != ":memory:":
            path = str(Path(path).expanduser())
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS mastery (
                learner_id TEXT NOT NULL,
                category TEXT NOT NULL,
                score REAL NOT NULL,
                attempts INTEGER NOT NULL,
                PRIMARY KEY (learner_id, category)
            );
            CREATE TABLE IF NOT EXISTS mastery_submissions (
                learner_id TEXT NOT NULL,
                submission_id TEXT NOT NULL,
                PRIMARY KEY (learner_id, submission_id)
            );
            CREATE TABLE IF NOT EXISTS learning_submissions (
                id INTEGER PRIMARY KEY,
                learner_id TEXT NOT NULL,
                submission_id TEXT NOT NULL,
                problem_id TEXT NOT NULL,
                submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                status TEXT NOT NULL,
                is_sample INTEGER NOT NULL,
                comparable INTEGER NOT NULL,
                issue_labels TEXT NOT NULL,
                disappeared_bug_ids TEXT NOT NULL,
                UNIQUE (learner_id, submission_id)
            );
            CREATE INDEX IF NOT EXISTS learning_submissions_by_exercise
                ON learning_submissions (learner_id, problem_id, id DESC);
            CREATE TABLE IF NOT EXISTS learning_hint_views (
                id INTEGER PRIMARY KEY,
                learning_submission_id INTEGER NOT NULL REFERENCES learning_submissions(id),
                issue_index INTEGER NOT NULL,
                bug_id TEXT,
                level INTEGER NOT NULL,
                display_level INTEGER NOT NULL,
                viewed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                UNIQUE (learning_submission_id, issue_index, level)
            );
        """)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def get(self, learner_id: str, exercise: ProblemKnowledge | None = None) -> MasteryProfile:
        with self._lock:
            return self._get_profile(learner_id, exercise)

    def _get_profile(self, learner_id: str, exercise: ProblemKnowledge | None) -> MasteryProfile:
        category = exercise.category if exercise else "Mảng"
        concept_id = exercise.category_key if exercise and category != "Mảng" else "concept.c.array"
        row = self._db.execute(
            "SELECT score, attempts FROM mastery WHERE learner_id = ? AND category = ?",
            (learner_id, category),
        ).fetchone()
        if row is None:
            return MasteryProfile(concept_id=concept_id, category=category)
        score, attempts = row
        return MasteryProfile(concept_id, score, attempts, category)

    def record(
        self, learner_id: str, submission_id: str, report: DiagnosticReport,
        exercise: ProblemKnowledge | None = None,
    ) -> MasteryProfile:
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            return self._record_mastery(learner_id, submission_id, report, exercise)

    def _record_mastery(
        self, learner_id: str, submission_id: str, report: DiagnosticReport,
        exercise: ProblemKnowledge | None,
    ) -> MasteryProfile:
        grading = report.grading
        if not grading or grading.compile_status != "ok":
            return self._get_profile(learner_id, exercise)
        statuses = {test.status for test in grading.tests}
        if not statuses or not statuses <= {"passed", "wrong_output", "timeout", "runtime_error"}:
            return self._get_profile(learner_id, exercise)

        profile = self._get_profile(learner_id, exercise)
        inserted = self._db.execute(
            "INSERT INTO mastery_submissions VALUES (?, ?) ON CONFLICT DO NOTHING",
            (learner_id, submission_id),
        )
        if not inserted.rowcount:
            return profile

        passed = statuses == {"passed"}
        bug = report.top_bug
        concepts = EvidenceBuilder().infer_concepts(bug.evidence) if bug else []
        has_related_diagnosis = profile.concept_id in concepts or bool(
            bug and bug.evidence and exercise and bug.bug_id in exercise.common_bugs
        )
        score = profile.score
        if passed and not has_related_diagnosis:
            score = round(calculate_mastery(score, passed=True), 2)
        elif not passed and has_related_diagnosis:
            score = round(calculate_mastery(score, passed=False), 2)

        profile = replace(profile, score=score, attempts=profile.attempts + 1)
        self._db.execute("""
            INSERT INTO mastery (learner_id, category, score, attempts)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (learner_id, category) DO UPDATE SET
                score = excluded.score, attempts = excluded.attempts
            """, (learner_id, profile.category, profile.score, profile.attempts))
        return profile


    def record_submission(
        self, learner_id: str, submission_id: str, report: DiagnosticReport, exercise: ProblemKnowledge,
        *, is_sample: bool,
    ) -> tuple[MasteryProfile, int | None]:
        status = _submission_status(report)
        comparable = is_sample and status in {"passed", "wrong_output"}
        labels = [[issue.bug_id, *issue.related_bug_ids] for issue in report.issues]
        if not labels and report.top_bug:
            labels = [[report.top_bug.bug_id]]
        snapshot = json.dumps(labels)
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            existing = self._db.execute("""
                SELECT id, problem_id, status, is_sample, issue_labels FROM learning_submissions
                WHERE learner_id = ? AND submission_id = ?
            """, (learner_id, submission_id)).fetchone()
            if existing:
                matches = existing[1:] == (exercise.problem_id, status, is_sample, snapshot)
                return self._get_profile(learner_id, exercise), existing[0] if matches else None

            disappeared = []
            if comparable:
                previous = self._db.execute("""
                    SELECT issue_labels FROM learning_submissions
                    WHERE learner_id = ? AND problem_id = ? AND comparable = 1
                    ORDER BY id DESC LIMIT 1
                """, (learner_id, exercise.problem_id)).fetchone()
                if previous:
                    current = {label for issue in labels for label in issue}
                    disappeared = list(dict.fromkeys(
                        issue[0] for issue in json.loads(previous[0]) if current.isdisjoint(issue)
                    ))
            cursor = self._db.execute("""
                INSERT INTO learning_submissions
                    (learner_id, submission_id, problem_id, status, is_sample, comparable, issue_labels, disappeared_bug_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (learner_id, submission_id, exercise.problem_id, status, is_sample, comparable,
                  snapshot, json.dumps(disappeared)))
            mastery = (
                self._record_mastery(learner_id, submission_id, report, exercise)
                if is_sample else self._get_profile(learner_id, exercise)
            )
            return mastery, cursor.lastrowid

    def record_hint_view(
        self, history_id: int, issue_index: int | None, bug_id: str | None, level: int, display_level: int,
    ) -> None:
        with self._lock, self._db:
            self._db.execute("""
                INSERT INTO learning_hint_views (learning_submission_id, issue_index, bug_id, level, display_level)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (learning_submission_id, issue_index, level) DO NOTHING
            """, (history_id, -1 if issue_index is None else issue_index, bug_id, level, display_level))

    def skill_profile(self, learner_id: str) -> dict:
        with self._lock:
            submissions = read_submissions(self._db, learner_id=learner_id)
        return {"submissions": len(submissions), "skills": learner_skills(submissions)}

    def history(self, learner_id: str, problem_id: str) -> list[SubmissionHistory]:
        with self._lock:
            rows = self._db.execute("""
                SELECT s.id, s.submission_id, s.submitted_at, s.status, s.is_sample, s.issue_labels,
                       s.disappeared_bug_ids, h.viewed_at, h.bug_id, h.level, h.display_level
                FROM (
                    SELECT * FROM learning_submissions WHERE learner_id = ? AND problem_id = ?
                    ORDER BY id DESC LIMIT 10
                ) s
                LEFT JOIN learning_hint_views h ON h.learning_submission_id = s.id
                ORDER BY s.id DESC, h.id
            """, (learner_id, problem_id)).fetchall()
        history: dict[int, SubmissionHistory] = {}
        for row_id, submission_id, added, status, sample, issues, disappeared, viewed_at, bug_id, level, display_level in rows:
            if row_id not in history:
                history[row_id] = SubmissionHistory(
                    submission_id, added, status, bool(sample),
                    list(dict.fromkeys(issue[0] for issue in json.loads(issues))), json.loads(disappeared),
                )
            if viewed_at:
                history[row_id].hint_views.append(HintView(viewed_at, bug_id, level, display_level))
        return list(history.values())
