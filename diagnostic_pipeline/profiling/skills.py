from collections import Counter
from dataclasses import dataclass

from ..exercise_knowledge_base import get_problem_by_id
from .learning_history import Submission


@dataclass(frozen=True)
class Skill:
    title: str
    exercises: tuple[str, ...]
    bug_ids: frozenset[str]
    practice: str


_ARRAY_BOUNDS = frozenset({"bug.off_by_one", "bug.array_out_of_bounds", "bug.skipped_first_element"})
_LOOP_CONTROL = frozenset({"bug.off_by_one", "bug.wrong_loop_condition", "bug.infinite_loop"})
_SKILLS = {
    "array_traversal": Skill(
        "Duyệt đúng phạm vi mảng", ("ex_array_sum", "ex_array_max", "ex_array_reverse"), _ARRAY_BOUNDS,
        "Thử mảng một phần tử và đối chiếu chỉ số đầu, cuối.",
    ),
    "array_max": Skill(
        "Khởi tạo và cập nhật giá trị lớn nhất", ("ex_array_max",), frozenset({"bug.uninitialized_value"}),
        "Thử mảng toàn số âm và mảng có phần tử lớn nhất ở đầu.",
    ),
    "array_reverse": Skill(
        "Đổi chỗ để đảo ngược mảng", ("ex_array_reverse",), _ARRAY_BOUNDS,
        "Thử mảng có số phần tử chẵn và lẻ.",
    ),
    "loop_control": Skill(
        "Điều khiển vòng lặp", ("ex_loop_factorial", "ex_loop_prime", "ex_loop_fibonacci"), _LOOP_CONTROL,
        "Thử dữ liệu biên và theo dõi biến điều khiển qua từng lượt.",
    ),
    "recursion": Skill(
        "Điều kiện dừng và giá trị trả về trong đệ quy",
        ("ex_rec_factorial", "ex_rec_fibonacci", "ex_rec_hanoi"),
        frozenset({"bug.no_recursive_progress", "bug.missing_return"}),
        "Kiểm tra riêng ca cơ sở và ca cần gọi đệ quy.",
    ),
    "memory_lifecycle": Skill(
        "Sử dụng và giải phóng vùng nhớ động", ("ex_ds_linked_list",),
        frozenset({"bug.memory_leak", "bug.use_after_free", "bug.dangling_pointer", "bug.null_dereference"}),
        "Kiểm tra danh sách rỗng và trình tự giải phóng từng nút.",
    ),
    "sorting_bounds": Skill(
        "Kiểm soát cận khi sắp xếp", ("ex_sort_bubble", "ex_sort_selection", "ex_sort_insertion"),
        _ARRAY_BOUNDS | _LOOP_CONTROL,
        "Thử mảng đã sắp xếp và mảng đảo ngược.",
    ),
    "search_bounds": Skill(
        "Kiểm soát phạm vi tìm kiếm", ("ex_search_linear", "ex_search_binary"), _ARRAY_BOUNDS | _LOOP_CONTROL,
        "Thử khóa ở hai đầu và khóa không có trong mảng.",
    ),
}


def rank_counts(counts: Counter[str]) -> dict[str, int]:
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _skill_evidence(skill: Skill, rows: list[Submission]) -> dict:
    attempts = [row for row in rows if row.exercise in skill.exercises]
    latest = {row.exercise: row for row in attempts if row.comparable}
    clean = {exercise for exercise, row in latest.items() if row.status == "passed" and not row.issues}
    related = Counter()
    for row in attempts:
        labels = {next((label for label in issue if label in skill.bug_ids), None) for issue in row.issues}
        related.update(label for label in labels if label)
    hints = [hint for row in attempts for hint in row.hints if hint.bug_id in skill.bug_ids]
    next_exercise = next(
        (exercise for exercise in skill.exercises if exercise in latest and exercise not in clean),
        next((exercise for exercise in skill.exercises if exercise not in latest), skill.exercises[-1]),
    )
    next_problem = get_problem_by_id(next_exercise)
    return {
        "title": skill.title,
        "exercises_attempted": len({row.exercise for row in attempts}),
        "exercises_with_comparable_sample": len(latest),
        "exercises_passed_clean": len(clean),
        "related_bugs": rank_counts(related),
        "hint_views": len(hints),
        "max_viewed_hint_level": max((hint.display_level for hint in hints), default=0),
        "max_support_level": max((hint.level for hint in hints), default=0),
        "next_exercise": next_exercise,
        "next_exercise_title": next_problem.title if next_problem else next_exercise,
        "practice": skill.practice,
    }


def learner_skills(rows: list[Submission]) -> dict:
    return {key: _skill_evidence(skill, rows) for key, skill in _SKILLS.items()}
