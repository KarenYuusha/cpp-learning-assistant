"""Read C++ Learning Assistant's SQLite learning history and report observed skill evidence."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import pairwise
import json
import os
from pathlib import Path
import sqlite3

from diagnostic_pipeline.exercise_knowledge_base import get_problem_by_id
from diagnostic_pipeline.profiling.learning_history import Submission, read_submissions
from diagnostic_pipeline.profiling.skills import learner_skills, rank_counts


def _read_submissions(database: Path) -> tuple[bool, list[Submission]]:
    with closing(sqlite3.connect(database.expanduser().resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "learning_submissions" not in tables:
            return False, []
        return True, read_submissions(db)


def _summarize(rows: list[Submission]) -> dict:
    attempts = defaultdict(list)
    frequent: Counter[str] = Counter()
    repeated: Counter[str] = Counter()
    disappeared: Counter[str] = Counter()
    hint_depth: Counter[int] = Counter()
    for row in rows:
        attempts[row.learner, row.exercise].append(row)
        frequent.update({issue[0] for issue in row.issues})
        if row.comparable:
            disappeared.update(row.disappeared)

    for submissions in attempts.values():
        for old, new in pairwise(submissions):
            hint_depth.update([max(
                (hint.display_level for hint in old.hints if hint.viewed_at <= new.submitted_at),
                default=0,
            )])
        for old, new in pairwise(row for row in submissions if row.comparable):
            current_labels = {label for issue in new.issues for label in issue}
            repeated.update({issue[0] for issue in old.issues if not current_labels.isdisjoint(issue)})

    return {
        "submissions": len(rows),
        "comparable_samples": sum(row.comparable for row in rows),
        "hint_views": sum(len(row.hints) for row in rows),
        "retries": sum(hint_depth.values()),
        "hint_depth_before_retry": dict(sorted(hint_depth.items())),
        "frequent_bugs": rank_counts(frequent),
        "repeated_bugs": rank_counts(repeated),
        "disappeared_bugs": rank_counts(disappeared),
    }


def analyze_database(database: Path) -> dict:
    initialized, rows = _read_submissions(database)
    by_exercise = defaultdict(list)
    by_topic = defaultdict(list)
    by_learner = defaultdict(list)
    for row in rows:
        exercise = get_problem_by_id(row.exercise)
        by_exercise[row.exercise].append(row)
        by_topic[exercise.category if exercise else "Khác"].append(row)
        by_learner[row.learner].append(row)

    return {
        "history_initialized": initialized,
        "summary": _summarize(rows),
        "topics": {category: _summarize(group) for category, group in sorted(by_topic.items())},
        "exercises": {problem_id: _summarize(group) for problem_id, group in sorted(by_exercise.items())},
        "learners": [
            {
                "profile": sha256(learner.encode()).hexdigest()[:12],
                "skills": learner_skills(group),
            }
            for learner, group in sorted(by_learner.items())
        ],
    }


def _counts(counts: dict) -> str:
    return ", ".join(f"{name} ({count})" for name, count in counts.items()) or "—"


def _title(problem_id: str) -> str:
    exercise = get_problem_by_id(problem_id)
    return exercise.title if exercise else "Bài không còn trong kho"


def _table_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", " ")


def render_markdown(report: dict) -> str:
    summary = report["summary"]
    lines = ["# Lịch sử học và hồ sơ năng lực C++ Learning Assistant", ""]
    if not summary["submissions"]:
        reason = "SQLite chưa có bảng lịch sử." if not report["history_initialized"] else "Chưa có lượt nộp được ghi."
        return "\n".join([*lines, reason, "Chọn một bài trong kho và chấm để bắt đầu thu thập dữ liệu.", ""])

    lines += [
        f"**{summary['submissions']} lượt nộp** và **{summary['hint_views']} lượt xem gợi ý** "
        f"từ **{len(report['learners'])} hồ sơ trình duyệt**.",
        "",
        "Các lượt có lỗi cùng loại được đếm một lần cho từng lượt nộp. So sánh lỗi lặp lại và lỗi "
        "không còn được phát hiện dùng hai lượt ca mẫu đối chiếu được của cùng bài và cùng hồ sơ.",
        "",
    ]
    for heading, groups in (("Theo chủ đề", report["topics"]), ("Theo bài", report["exercises"])):
        lines += [
            f"## {heading}", "",
            "| Nhóm | Lượt nộp | Ca mẫu đối chiếu được | Lượt xem gợi ý | Mức cao nhất trước lần nộp lại | Lỗi thường gặp | Lỗi lặp lại | Lỗi không còn được phát hiện |",
            "|---|---:|---:|---:|---|---|---|---|",
        ]
        for key, group in groups.items():
            label = key if heading == "Theo chủ đề" else _title(key)
            cells = [
                label, str(group["submissions"]), str(group["comparable_samples"]), str(group["hint_views"]),
                _counts({f"Mức {level}" if level else "Chưa ghi nhận xem": count
                         for level, count in group["hint_depth_before_retry"].items()}),
                _counts(group["frequent_bugs"]), _counts(group["repeated_bugs"]), _counts(group["disappeared_bugs"]),
            ]
            lines.append("| " + " | ".join(_table_cell(cell) for cell in cells) + " |")
        lines.append("")

    lines += [
        "## Hồ sơ năng lực theo kỹ năng", "",
        "Số bài đạt dựa trên lần chạy ca mẫu đối chiếu được gần nhất của từng bài. Ca đạt và không có "
        "chẩn đoán là bằng chứng trên ca đó. Số gợi ý chỉ tính các lượt gắn với loại lỗi của kỹ năng. "
        "Số Gợi ý trên giao diện bắt đầu từ 1 cho mỗi chuỗi. Mức hỗ trợ là độ sâu nội dung của gợi ý.", "",
    ]
    for learner in report["learners"]:
        lines += [
            f"### Hồ sơ {learner['profile']}", "",
            "| Kỹ năng | Bằng chứng | Gợi ý đã dùng | Bài tiếp theo |",
            "|---|---|---|---|",
        ]
        for skill in learner["skills"].values():
            attempted = skill["exercises_attempted"]
            assessed = skill["exercises_with_comparable_sample"]
            if not attempted:
                evidence = "Chưa có lượt nộp."
            elif not assessed:
                evidence = f"Đã nộp {attempted} bài. Chưa có ca mẫu đối chiếu được."
            else:
                evidence = f"Đạt ca mẫu và không có chẩn đoán ở {skill['exercises_passed_clean']}/{assessed} bài."
            if skill["related_bugs"]:
                evidence += " Lỗi liên quan · " + _counts(skill["related_bugs"]) + "."
            hints = "Chưa ghi nhận" if not skill["hint_views"] else (
                f"{skill['hint_views']} lượt, cao nhất Gợi ý {skill['max_viewed_hint_level']} trên giao diện "
                f"và mức hỗ trợ {skill['max_support_level']}/4"
            )
            next_step = _title(skill["next_exercise"]) + " · " + skill["practice"]
            lines.append("| " + " | ".join(_table_cell(cell) for cell in [skill["title"], evidence, hints, next_step]) + " |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    state_home = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(
        os.getenv("KE_UNI_PROFILE_DB") or state_home / "ke-uni" / "mastery.sqlite3",
    ), help="SQLite file used by C++ Learning Assistant")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    if not args.db.expanduser().is_file():
        parser.error(f"Không tìm thấy SQLite tại {args.db}. Chạy C++ Learning Assistant và nộp bài trước.")
    try:
        report = analyze_database(args.db)
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Không đọc được lịch sử SQLite · {error}")
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report), end="")


if __name__ == "__main__":
    main()
