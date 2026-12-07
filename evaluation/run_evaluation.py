#!/usr/bin/env python3
"""Compare Rule-only, LLM-only and Hybrid on the same labeled C++ cases."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest, TestCase
from diagnostic_pipeline.llm_client import LLMConfigurationError, build_llm_client_from_env
from diagnostic_pipeline.llm_semantic import _max_output_tokens, _parse_json_object
from diagnostic_pipeline.mock_llm import MockLLMClient
from evaluation.benchmark_cases import BENCHMARK_CASES


REPORT_DIR = Path(__file__).parent / "results"
MODES = {"rule_only": "Rule-only", "llm_only": "LLM-only", "hybrid": "Hybrid"}


def _is_detected(case: dict, detected_bug: str | None) -> bool:
    if case["expected_bug"] is None:
        return detected_bug is None
    return detected_bug in {case["expected_bug"], *case.get("acceptable_bugs", [])}


def _rule_report(case: dict, pipeline: DiagnosticPipeline) -> dict:
    request = DiagnosticRequest(
        problem_statement=case["problem"],
        source_code=case["source_code"],
        test_cases=[TestCase(**test) for test in case["test_cases"]],
        problem_id=case.get("problem_id"),
    )
    report = pipeline.diagnose(request)
    return {
        "detected_bug": report.top_bug.bug_id if report.top_bug else None,
        "confidence": report.top_bug.score if report.top_bug else None,
        "feedback": report.natural_language_feedback[:500],
        "evidence_count": len(report.evidence),
        "model_feedback_available": report.debug.get("llm_feedback_status") == "ok",
        "grading_available": (
            report.grading is not None
            and report.grading.compile_status not in {"tool_unavailable", "execution_unavailable", "not_run"}
            and not any(test.status == "execution_unavailable" for test in report.grading.tests)
        ) if request.test_cases else None,
    }


def _ontology_bug_ids() -> list[str]:
    path = ROOT / "bugs" / "neo4j_bug_ontology_nodes.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return sorted(row["id"] for row in csv.DictReader(stream) if row["label"] == "ProgrammingBug")


def _llm_report(case: dict, client, bug_ids: list[str]) -> dict:
    payload = {
        "problem": case["problem"],
        "source_code": case["source_code"],
        "known_bug_ids": bug_ids,
        "sample_tests": [
            {"input": test.get("input_data", ""), "expected_output": test.get("expected_output", "")}
            for test in case["test_cases"]
        ],
    }
    response = client.complete(
        instructions=(
            "Analyze the supplied C++ program. Use a canonical ID from known_bug_ids when applicable. "
            'Return JSON with has_bug (boolean), bug_type (ID or null), and diagnosis (string).'
        ),
        prompt=json.dumps(payload, ensure_ascii=False),
        max_output_tokens=_max_output_tokens(),
    )
    parsed = _parse_json_object(response)
    bug_id = parsed.get("bug_type")
    has_bug = parsed.get("has_bug")
    diagnosis = parsed.get("diagnosis")
    if type(has_bug) is not bool or not isinstance(diagnosis, str):
        raise ValueError("Invalid LLM response schema")
    if not ((has_bug and isinstance(bug_id, str) and bug_id) or (not has_bug and bug_id is None)):
        raise ValueError("Inconsistent LLM bug label")
    return {"detected_bug": bug_id, "feedback": diagnosis[:500], "evidence_count": 0}


def evaluate(cases: list[dict], llm_client, *, backend: str) -> dict:
    rule_only = DiagnosticPipeline(enable_llm=False)
    hybrid = DiagnosticPipeline(llm_client=llm_client)
    bug_ids = _ontology_bug_ids()
    modes = {mode: [] for mode in MODES}
    for case in cases:
        for mode, results in modes.items():
            start = time.monotonic()
            try:
                if mode == "llm_only":
                    row = _llm_report(case, llm_client, bug_ids)
                else:
                    row = _rule_report(case, hybrid if mode == "hybrid" else rule_only)
                if mode == "llm_only" and backend == "mock":
                    row.update(status="mock_abstained", detected=None)
                else:
                    row.update(status="ok", detected=_is_detected(case, row["detected_bug"]))
            except Exception as exc:
                row = {"status": "error", "error": type(exc).__name__, "detected": None}
            results.append({
                "case_id": case["id"],
                "elapsed_seconds": round(time.monotonic() - start, 3),
                **row,
            })

    summary = {}
    for mode, results in modes.items():
        scored = sum(row["detected"] is not None for row in results)
        correct = sum(row["detected"] is True for row in results)
        summary[mode] = {
            "correct": correct,
            "scored": scored,
            "total": len(results),
            "errors": sum(row["status"] == "error" for row in results),
            "model_feedback_failures": sum(
                row.get("model_feedback_available") is False for row in results
            ) if mode == "hybrid" else 0,
            "accuracy": (
                correct / len(results)
                if results and not (mode == "llm_only" and backend == "mock") else None
            ),
            "scored_accuracy": correct / scored if scored else None,
            "grading_unavailable": sum(row.get("grading_available") is False for row in results),
            "mean_seconds": mean(row["elapsed_seconds"] for row in results) if results else None,
        }
    return {
        "backend": backend,
        "model": llm_client.model,
        "cases": {case["id"]: case["expected_bug"] for case in cases},
        "modes": modes,
        "summary": summary,
    }


def render_markdown(report: dict) -> str:
    lines = [
        "# C++ diagnosis benchmark", "",
        f"Backend: `{report['backend']}` · Model: `{report['model']}`", "",
        "| Mode | Accuracy (all cases) | Accuracy (scored) | Scored cases | Errors | Hybrid feedback failures | Grading unavailable | Mean time (s) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, title in MODES.items():
        row = report["summary"][mode]
        accuracy = f"{row['accuracy']:.1%}" if row["accuracy"] is not None else "N/A"
        elapsed = f"{row['mean_seconds']:.3f}" if row["mean_seconds"] is not None else "N/A"
        failures = row["model_feedback_failures"] if mode == "hybrid" else "—"
        scored = f"{row['scored_accuracy']:.1%}" if row["scored_accuracy"] is not None else "N/A"
        grading = row["grading_unavailable"] if mode != "llm_only" else "—"
        lines.append(
            f"| {title} | {accuracy} | {scored} | {row['scored']}/{row['total']} | "
            f"{row['errors']} | {failures} | {grading} | {elapsed} |"
        )
    lines.extend([
        "", "| Case | Expected | Rule-only | LLM-only | Hybrid |",
        "|---|---|---|---|---|",
    ])
    for index, (case_id, expected) in enumerate(report["cases"].items()):
        cells = [case_id, expected or "None"]
        for results in report["modes"].values():
            row = results[index]
            if row["status"] == "ok":
                cells.append(f"{row['detected_bug'] or 'None'} ({'✓' if row['detected'] else '✗'})")
            else:
                cells.append(row["status"])
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend([
        "", "Hybrid uses the same rule-based bug ranking as Rule-only.",
        "The model writes feedback, so these detection scores do not measure explanation quality.",
        "All modes receive the sample test specification. Only rule-based modes execute tests and collect evidence.",
        "The all-case accuracy counts errors as unsuccessful cases.",
    ])
    if report["backend"] == "mock":
        lines.append("Offline smoke test. The mock LLM abstains, so LLM-only accuracy is unavailable.")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("mock", "local", "gemini"), default="mock")
    parser.add_argument("--model", help="Model name (defaults to OLLAMA_MODEL or GEMINI_MODEL)")
    parser.add_argument("--case", action="append", choices=[case["id"] for case in BENCHMARK_CASES])
    parser.add_argument("--output-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args()
    if args.backend == "mock":
        client = MockLLMClient()
    else:
        try:
            client = build_llm_client_from_env(backend=args.backend, model=args.model)
        except LLMConfigurationError as error:
            parser.error(str(error))
        if client is None:
            parser.error("Specify --model or set OLLAMA_MODEL for Ollama Local.")

    cases = [case for case in BENCHMARK_CASES if not args.case or case["id"] in args.case]
    report = evaluate(cases, client, backend=args.backend)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    markdown = render_markdown(report)
    (args.output_dir / "evaluation_report.md").write_text(markdown, encoding="utf-8")
    (args.output_dir / "evaluation_results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    print(markdown)
    print(f"Reports: {args.output_dir}")
    if any(mode["errors"] or mode["model_feedback_failures"] for mode in report["summary"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
