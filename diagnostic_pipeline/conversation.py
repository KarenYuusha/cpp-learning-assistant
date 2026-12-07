from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from unicodedata import normalize
from uuid import uuid4

from .agents.learning_path import LearningRecommendation
from .assistant_chat import AssistantChat
from .models import EvidenceInstance
from .profiling.hints import Hint
from .tutor import TutorResult


@dataclass(frozen=True)
class FollowUpAnswer:
    answer: str
    hint: Hint | None = None


@dataclass(frozen=True)
class Discussion:
    explanation: str
    hints: tuple[Hint, ...]
    bug_id: str | None


@dataclass(frozen=True)
class Conversation:
    general: Discussion
    issues: tuple[Discussion, ...]
    recommendation: LearningRecommendation | None
    history_id: int | None = None
    assistant: AssistantChat | None = None

    def reply(self, question: str, hint_level: int, issue_index: int | None = None) -> FollowUpAnswer:
        discussion = self.general if issue_index is None else self.issues[issue_index]
        query = normalize("NFD", question.casefold().replace("đ", "d"))
        query = "".join(char for char in query if not "\u0300" <= char <= "\u036f")
        if any(term in query for term in ("goi y", "hint")):
            hint = next((item for item in discussion.hints if item.level > hint_level), None)
            if hint:
                return FollowUpAnswer(hint.text, hint)
            return FollowUpAnswer(
                "Bạn đã xem mức gợi ý cuối." if discussion.hints else "Lượt này chưa có gợi ý theo bằng chứng."
            )
        if any(term in query for term in ("luyen", "hoc tiep", "bai tiep", "lo trinh", "next")):
            if self.recommendation:
                return FollowUpAnswer(f"{self.recommendation.title}. {self.recommendation.description}")
            return FollowUpAnswer("Lượt này chưa có đề xuất lộ trình. Hãy chọn bài tính tổng mảng để thử.")
        if any(term in query for term in ("vi sao", "tai sao", "giai thich", "why")):
            return FollowUpAnswer(discussion.explanation)
        return FollowUpAnswer("Bạn có thể hỏi: Vì sao có lỗi? Gợi ý thêm? Luyện gì tiếp?")


class ConversationStore:
    def __init__(self) -> None:
        self._items: OrderedDict[str, Conversation] = OrderedDict()
        self._lock = Lock()

    def start(self, result: TutorResult, *, assistant: AssistantChat | None = None) -> str:
        report = result.report
        evidence = report.top_bug.evidence if report.top_bug else [
            item for item in report.evidence if item.evidence_id == "ev.runtime.wrong_output"
        ]
        explanation = _explain(evidence)
        if not report.top_bug and evidence:
            explanation += " Kết quả test cho thấy output sai, nhưng chưa xác định nguyên nhân."
        conversation = Conversation(
            general=Discussion(explanation, tuple(result.hints), report.top_bug.bug_id if report.top_bug else None),
            issues=tuple(
                Discussion(_explain(issue.evidence), tuple(hints), issue.bug_id)
                for issue, hints in zip(report.issues, result.issue_hints, strict=True)
            ),
            recommendation=result.learning_path,
            history_id=result.history_id,
            assistant=assistant,
        )
        key = uuid4().hex
        with self._lock:
            self._items[key] = conversation
            if len(self._items) > 512:
                self._items.popitem(last=False)
        return key

    def get(self, key: str) -> Conversation | None:
        with self._lock:
            return self._items.get(key)


def _explain(evidence: list[EvidenceInstance]) -> str:
    item = max(evidence, key=lambda entry: entry.confidence, default=None)
    if not item:
        return "Lượt này chưa có bằng chứng đủ để giải thích một lỗi cụ thể."
    line = item.location.line_start if item.location else None
    location = f" (dòng {line})" if line else ""
    return f"Bằng chứng từ {item.source}{location}. {item.description}"
