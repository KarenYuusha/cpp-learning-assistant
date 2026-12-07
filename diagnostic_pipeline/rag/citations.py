import re

from .context_builder import FeedbackSource


_REFERENCE = re.compile(r"\[((?:EV|KG)-[^\[\]\s]+)\]", re.IGNORECASE)
_FIELDS = ("diagnosis", "why_wrong", "consequence", "next_repair_step")


def validate_citations(payload: dict, sources: list[FeedbackSource], level: int) -> list[FeedbackSource]:
    valid = {source.id: source for source in sources}
    used = set()

    def clean(value):
        if not isinstance(value, str):
            raise ValueError("Feedback fields must be strings")
        refs = {ref for ref in _REFERENCE.findall(value) if ref in valid}
        text = _REFERENCE.sub(lambda match: match[0] if match[1] in valid else "", value).strip()
        if text and valid and not refs:
            raise ValueError("Feedback field is missing a verified citation")
        if level < 4 and ("```" in text or re.search(r"\bmain\s*\(", text)):
            raise ValueError("Feedback exceeds the current level of support")
        used.update(refs)
        return text

    for field in _FIELDS:
        if field in payload:
            payload[field] = clean(payload[field])
    payload["repair_actions"] = [text for item in payload.get("repair_actions", []) if (text := clean(item))]
    for note in payload.get("semantic_notes", []):
        note["claim"] = clean(note.get("claim", ""))
    groups = {key.split("-")[0] for key in valid}
    if groups - {key.split("-")[0] for key in used}:
        raise ValueError("Feedback does not cite the available observations and graph facts")
    return [source for source in sources if source.id in used]
