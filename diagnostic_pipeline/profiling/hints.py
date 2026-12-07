from dataclasses import dataclass

from ..models import DiagnosticIssue, DiagnosticReport, EvidenceInstance
from .policy import request_more_help, select_scaffolding


@dataclass(frozen=True)
class Hint:
    level: int
    text: str
    reason_codes: tuple[str, ...]


def build_hints(report: DiagnosticReport, mastery: float) -> list[Hint]:
    bug = report.top_bug
    if any(item.evidence_id == "ev.compile.error" for item in report.evidence):
        return _build_hints(_hint_messages(report.evidence, None), mastery)
    repair_step = None
    if report.repair_plan and report.repair_plan.steps:
        repair_step = min(report.repair_plan.steps, key=lambda step: step.order).description
    evidence = bug.evidence if bug and bug.evidence else report.evidence
    messages = _hint_messages(evidence, bug.bug_id if bug and bug.evidence else None, repair_step)
    return _build_hints(messages, mastery)


def build_issue_hints(issue: DiagnosticIssue, mastery: float) -> list[Hint]:
    return _build_hints(_hint_messages(issue.evidence, issue.bug_id), mastery)


def _build_hints(messages: tuple[str, str, str, str] | None, mastery: float) -> list[Hint]:
    if messages is None:
        return []

    decision = select_scaffolding(mastery)
    hints = []
    while True:
        hints.append(Hint(decision.level, messages[decision.level - 1], decision.reason_codes))
        if decision.level == len(messages):
            return hints
        decision = request_more_help(decision)


def _hint_messages(
    evidence_items: list[EvidenceInstance], bug_id: str | None, repair_step: str | None = None,
) -> tuple[str, str, str, str] | None:
    evidence_ids = {item.evidence_id for item in evidence_items}
    if "ev.compile.error" in evidence_ids:
        return (
            "Trình biên dịch báo lỗi đầu tiên ở đâu?",
            "Mở phần chi tiết chẩn đoán và tìm bằng chứng lỗi biên dịch.",
            "Đọc thông báo đầu tiên. Nếu có số dòng, đối chiếu vị trí đó với mã nguồn.",
            "Xử lý nguyên nhân được nêu trong thông báo đầu tiên, rồi biên dịch lại trước khi sửa lỗi tiếp theo.",
        )
    if bug_id == "bug.skipped_first_element" and "ev.array.index.skips_first" in evidence_ids:
        evidence = next(item for item in evidence_items if item.evidence_id == "ev.array.index.skips_first")
        array = evidence.metadata.get("array", "a")
        index = evidence.metadata.get("index", "i")
        return (
            f"Phần tử đầu tiên của {array} nằm ở chỉ số nào?",
            f"Ở lượt đầu, {index} bằng 1. Biểu thức {array}[{index}] đọc phần tử nào?",
            f"Vòng lặp đọc từ {array}[1], nên {array}[0] chưa được tính.",
            f"Nếu dùng trực tiếp {array}[{index}], hãy bắt đầu từ {index} = 0. Thử mảng chỉ có một phần tử.",
        )
    interval = next((item for item in evidence_items if item.evidence_id in {
        "ev.loop.boundary.array_range", "ev.loop.boundary.vector_range", "ev.loop.boundary.task_range",
    }), None)
    if interval:
        facts = interval.metadata
        array = facts["array"]
        count = facts.get("task_length", facts["extent"])
        required = "ca mẫu" if "task_length" in facts else f"{array}[...]"
        return (
            f"Chỉ số đầu và cuối cần truy cập cho {required} là bao nhiêu?",
            f"Thay giá trị của biến đếm ở lượt đầu và lượt cuối vào {array}[...].",
            f"Vòng lặp truy cập từ chỉ số {facts['index_min']} đến {facts['index_max']}. "
            f"Phạm vi cần dùng là từ 0 đến {count - 1}.",
            f"Chỉnh cận vòng lặp hoặc biểu thức chỉ số để {array}[...] chỉ truy cập từ 0 đến {count - 1}. "
            "Thử lại với dữ liệu chỉ có một phần tử.",
        )
    if bug_id in {"bug.off_by_one", "bug.array_out_of_bounds", "bug.vector_out_of_range"}:
        boundary = next(
            (item for item in evidence_items if item.evidence_id == "ev.loop.boundary.le_length"),
            None,
        )
        if boundary:
            line = boundary.location.line_start if boundary.location else None
            loop = f"vòng lặp ở dòng {line}" if line else "vòng lặp"
            return (
                f"Chỉ số cuối cùng hợp lệ trong {loop} là bao nhiêu?",
                f"Kiểm tra cận trên của {loop}. Điều gì xảy ra khi chỉ số bằng số phần tử?",
                "Với n phần tử, chỉ số hợp lệ từ 0 đến n - 1. Nếu i là chỉ số trong a[i], "
                "điều kiện i <= n cho phép đọc a[n] ngoài phạm vi cần duyệt.",
                "Nếu n là số phần tử và i duyệt a[i] từ 0, hãy dùng i < n để dừng trước a[n]. "
                "Thử lại với n = 1 và với bộ dữ liệu mẫu.",
            )
    if bug_id == "bug.missing_return" and "ev.function.warn_nonvoid" in evidence_ids:
        warning = next(item for item in evidence_items if item.evidence_id == "ev.function.warn_nonvoid")
        line = warning.location.line_start if warning.location else None
        location = f" ở dòng {line}" if line else ""
        return (
            f"Hàm kết thúc{location} phải trả về kiểu dữ liệu gì?",
            f"Khi chạy tới dấu đóng ngoặc của hàm{location}, nơi gọi nhận được giá trị nào?",
            "Tìm đường chạy tới cuối hàm mà chưa thực hiện return. Hàm có kiểu trả về cần trả về một giá trị.",
            "Thêm return với giá trị phù hợp trên đường chạy còn thiếu, rồi chạy ca kiểm thử đi qua nhánh đó.",
        )
    if bug_id and evidence_items:
        evidence = max(evidence_items, key=lambda item: item.confidence)
        line = evidence.location.line_start if evidence.location else None
        location = f" ở dòng {line}" if line else ""
        return (
            f"Bạn có thể tái hiện lỗi{location} bằng dữ liệu nhỏ nào?",
            f"Kiểm tra đoạn mã liên quan đến bằng chứng{location}.",
            evidence.description,
            repair_step or "Thử với dữ liệu nhỏ nhất có thể tái hiện dấu hiệu này.",
        )
    if "ev.runtime.wrong_output" in evidence_ids:
        return (
            "Output thực tế bắt đầu khác output kỳ vọng ở đâu?",
            "So sánh output thực tế và kỳ vọng của test chưa đạt.",
            "Dùng dữ liệu của test chưa đạt để tính tay và tìm bước đầu tiên cho giá trị khác.",
            "Theo dõi giá trị trung gian đến bước sai đầu tiên, sửa phép tính hoặc cách in ở đó rồi chạy lại test.",
        )
    return None
