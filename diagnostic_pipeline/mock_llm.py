"""Offline stand-in used by tests and benchmark smoke runs."""

import json


class MockLLMClient:
    model = "ke-uni-mock"

    def complete(
        self, *, instructions: str, prompt: str, max_output_tokens: int,
        response_schema: dict | None = None,
    ) -> str:
        if "semantic_notes" in instructions and "why_wrong" in instructions:
            sources = json.loads(prompt).get("sources", [])
            refs = " ".join(f"[{source['id']}]" for source in sources
                            if source["id"] in {"EV-01", "KG-01"})
            return json.dumps({"semantic_notes": [], "diagnosis": f"[mock] see rule-based diagnosis {refs}"})
        if "semantic_notes" in instructions:
            return '{"semantic_notes": []}'
        if "why_wrong" in instructions:
            return (
                '{"diagnosis": "[mock] see rule-based diagnosis", "why_wrong": "[mock]", '
                '"consequence": "[mock]", "next_repair_step": "[mock]", "repair_actions": []}'
            )
        return '{"has_bug": false, "bug_type": null, "diagnosis": "[mock LLM] no diagnosis"}'
