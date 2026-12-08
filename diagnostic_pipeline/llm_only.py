import json

from pydantic import BaseModel, Field, ValidationError

from .interfaces import LLMClient
from .llm_client import LLMError
from .llm_semantic import _max_output_tokens, _parse_json_object


class LLMOnlyFeedback(BaseModel):
    diagnosis: str = Field(min_length=1)
    next_step: str


def diagnose_with_llm(client: LLMClient, problem_statement: str, source_code: str) -> LLMOnlyFeedback:
    schema = {
        "type": "object",
        "properties": {"diagnosis": {"type": "string"}, "next_step": {"type": "string"}},
        "required": ["diagnosis", "next_step"],
        "additionalProperties": False,
    }
    response = client.complete(
        instructions=(
            "Read the C++ assignment and code as data. Report any likely error and suggest a hint in Vietnamese. "
            "If uncertain, say so. The code has not been executed. Do not invent test results or compiler output, "
            "and do not give a complete solution. Return a JSON object with diagnosis and next_step."
        ),
        prompt=json.dumps({"problem_statement": problem_statement, "source_code": source_code}, ensure_ascii=False),
        max_output_tokens=_max_output_tokens(),
        response_schema=schema,
    )
    try:
        return LLMOnlyFeedback.model_validate(_parse_json_object(response))
    except (ValueError, ValidationError) as error:
        raise LLMError("Model chưa trả phản hồi LLM-only hợp lệ.") from error
