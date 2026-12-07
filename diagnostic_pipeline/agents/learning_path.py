from dataclasses import dataclass

from ..exercise_knowledge_base import get_problem_by_id
from ..models import DiagnosticReport, ProblemKnowledge
from ..profiling.policy import select_scaffolding
from ..profiling.profile import MasteryProfile


@dataclass(frozen=True)
class LearningRecommendation:
    action: str
    concept_id: str
    problem_id: str
    title: str
    description: str


_ARRAY_PRACTICE = {
    "ex_array_sum": (
        "practice_array_sum", "Luyện thêm cách duyệt mảng",
        "Thử tính tổng mảng một phần tử và mảng có cả số âm. Tính tay để kiểm tra kết quả.",
    ),
    "ex_array_max": (
        "practice_array_max", "Luyện thêm cách tìm phần tử lớn nhất",
        "Thử mảng có toàn số âm hoặc có phần tử lớn nhất nằm ngay ở đầu mảng.",
    ),
    "ex_array_reverse": (
        "practice_array_reverse", "Luyện thêm cách đảo ngược mảng",
        "Thử mảng có số phần tử chẵn và lẻ. Kiểm tra vị trí của từng cặp phần tử sau khi đổi chỗ.",
    ),
}

_NEXT_ARRAY_EXERCISE = {
    "ex_array_sum": (
        "ex_array_max", "Dùng lại kỹ thuật duyệt mảng, rồi cập nhật phần tử lớn nhất tại mỗi lượt.",
    ),
    "ex_array_max": (
        "ex_array_reverse", "Dùng lại kỹ thuật duyệt mảng để đổi chỗ các phần tử từ hai đầu.",
    ),
}

_ARRAY_BOUNDARY_EVIDENCE = {
    "ev.loop.boundary.le_length", "ev.loop.boundary.starts_one", "ev.array.index.skips_first",
    "ev.array.index.size_access", "ev.array.bounds.crash", "ev.loop.boundary.array_range",
    "ev.loop.boundary.task_range",
}


class LearningPathAgent:
    def recommend(
        self,
        report: DiagnosticReport,
        exercise: ProblemKnowledge | None,
        mastery: MasteryProfile | None,
        *,
        is_sample: bool,
    ) -> LearningRecommendation | None:
        if not exercise or exercise.problem_id not in _ARRAY_PRACTICE:
            return None

        concept = "concept.c.array"
        current = exercise.problem_id
        grading = report.grading
        if (grading and grading.compile_status == "compile_error") or any(
            item.evidence_id == "ev.compile.error" for item in report.evidence
        ):
            return LearningRecommendation(
                "review_compiler_error", concept, current, "Xem lỗi biên dịch đầu tiên",
                "Đối chiếu thông báo lỗi với mã nguồn, rồi kiểm tra lại sau khi sửa.",
            )

        candidates = [(issue.bug_id, issue.evidence) for issue in report.issues]
        if not candidates and report.top_bug:
            candidates = [(report.top_bug.bug_id, report.top_bug.evidence)]

        for bug_id, evidence in candidates:
            evidence_ids = {item.evidence_id for item in evidence}
            if _ARRAY_BOUNDARY_EVIDENCE & evidence_ids:
                return LearningRecommendation(
                    "review_array_bounds", concept, current, "Ôn chỉ số và cận vòng lặp",
                    "Xác định chỉ số đầu và cuối hợp lệ, rồi kiểm tra lại bài với mảng có một phần tử.",
                )
            if current == "ex_array_max" and bug_id == "bug.uninitialized_value":
                return LearningRecommendation(
                    "review_array_max_initial_value", concept, current, "Ôn cách khởi tạo giá trị lớn nhất",
                    "Kiểm tra biến được cảnh báo trước lần đọc đầu tiên. Nếu biến lưu giá trị lớn nhất, thử lại với mảng toàn số âm.",
                )

        if candidates or report.top_bug:
            return LearningRecommendation(
                "review_diagnosis", concept, current, "Xem lại chẩn đoán",
                "Dùng bằng chứng của lượt này để kiểm tra đoạn mã liên quan trước khi luyện bài tiếp theo.",
            )

        if grading and any(test.status in {"timeout", "runtime_error"} for test in grading.tests):
            return LearningRecommendation(
                "review_runtime_failure", concept, current, "Kiểm tra lỗi khi chạy test",
                "Xem test bị lỗi hoặc hết thời gian, rồi theo dõi vòng lặp và chỉ số với dữ liệu của test đó.",
            )
        if grading and any(test.status == "wrong_output" for test in grading.tests):
            return LearningRecommendation(
                "review_test_output", concept, current, "Đối chiếu kết quả của test",
                "Tính kết quả bằng tay, rồi tìm bước đầu tiên khiến chương trình cho giá trị khác dự kiến.",
            )

        if not (
            is_sample and grading and grading.compile_status == "ok"
            and grading.tests and all(test.status == "passed" for test in grading.tests)
        ):
            return LearningRecommendation(
                "recheck_sample", concept, current, "Kiểm tra lại với test mẫu",
                "Chạy test mẫu của bài và xác nhận kết quả chấm trước khi chuyển bài.",
            )

        next_step = _NEXT_ARRAY_EXERCISE.get(current)
        if next_step and mastery and select_scaffolding(mastery.score).level == 1:
            problem_id, instruction = next_step
            next_exercise = get_problem_by_id(problem_id)
            if next_exercise:
                return LearningRecommendation(
                    "next_exercise", concept, next_exercise.problem_id, next_exercise.title, instruction,
                )

        action, title, description = _ARRAY_PRACTICE[current]
        return LearningRecommendation(action, concept, current, title, description)
