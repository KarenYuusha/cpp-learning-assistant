"""Offline stand-in used by tests and benchmark smoke runs."""


class MockLLMClient:
    model = "ke-uni-mock"

    def complete(
        self, *, instructions: str, prompt: str, max_output_tokens: int,
        response_schema: dict | None = None,
    ) -> str:
        if "semantic_notes" in instructions and "why_wrong" in instructions:
            return (
                '{"semantic_notes": [], "diagnosis": "[mock] see rule-based diagnosis", '
                '"why_wrong": "[mock]", "consequence": "[mock]", '
                '"next_repair_step": "[mock]", "repair_actions": []}'
            )
        if "semantic_notes" in instructions:
            return '{"semantic_notes": []}'
        if "why_wrong" in instructions:
            return (
                '{"diagnosis": "[mock] see rule-based diagnosis", "why_wrong": "[mock]", '
                '"consequence": "[mock]", "next_repair_step": "[mock]", "repair_actions": []}'
            )
        return '{"has_bug": false, "bug_type": null, "diagnosis": "[mock LLM] no diagnosis"}'
