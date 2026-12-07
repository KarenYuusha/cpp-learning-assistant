#!/usr/bin/env python3
"""Compare Rule-only, LLM-only and Hybrid on the same labeled C++ cases."""

import argparse
import csv
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import mean, median
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diagnostic_pipeline import DiagnosticPipeline, DiagnosticRequest, TestCase
from diagnostic_pipeline.graph_repository import Neo4jGraphRepository
from diagnostic_pipeline.llm_client import LLMConfigurationError, build_llm_client_from_env
from diagnostic_pipeline.llm_semantic import _max_output_tokens, _parse_json_object
from diagnostic_pipeline.mock_llm import MockLLMClient
from evaluation.benchmark_cases import BENCHMARK_CASES
from evaluation.benchmark_100 import BENCHMARK_100


REPORT_DIR = Path(__file__).parent / "results"
MODES = {"rule_only": "Rule-only", "llm_only": "LLM-only", "hybrid": "Hybrid"}
SUITES = {"legacy": BENCHMARK_CASES, "100": BENCHMARK_100}
PROMPT_VERSION = "benchmark-llm-only-v2/hybrid-grounded-v1"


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
        "feedback": report.natural_language_feedback,
        "predicted_bugs": ([report.top_bug.bug_id] if report.top_bug else [])
        + [candidate.bug_id for candidate in report.alternatives[:2]],
        "feedback_sources": report.feedback_sources,
        "feedback_error": report.debug.get("llm_feedback_error"),
        "semantic_notes": [note.__dict__ for note in report.semantic_notes],
        "compile_status": report.grading.compile_status if report.grading else None,
        "test_statuses": [test.status for test in report.grading.tests] if report.grading else [],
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
    }
    response = client.complete(
        instructions=(
            "Analyze the supplied C++ program without running it. Classify using this shared output vocabulary: "
            + ", ".join(bug_ids)
            + '. If the issue has no matching label, use bug.other. '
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
    return {"detected_bug": bug_id, "feedback": diagnosis, "evidence_count": 0}


def evaluate(cases: list[dict], llm_client, *, backend: str, repository=None, workers: int = 1,
             on_result=None) -> dict:
    rule_only = DiagnosticPipeline(enable_llm=False, graph_repository=repository)
    hybrid = DiagnosticPipeline(llm_client=llm_client, graph_repository=repository)
    bug_ids = _ontology_bug_ids()

    def run(job):
        case, mode = job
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
        return mode, {
            "case_id": case["id"],
            "topic": case.get("topic"),
            "family": case.get("family"),
            "expected_bug": case["expected_bug"],
            "acceptable_bugs": case.get("acceptable_bugs", []),
            "elapsed_seconds": round(time.monotonic() - start, 3),
            **row,
        }

    modes = {mode: [] for mode in MODES}
    jobs = [(case, mode) for case in cases for mode in MODES]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for mode, row in pool.map(run, jobs):
            modes[mode].append(row)
            if on_result:
                on_result(mode, row)

    summary = {}
    for mode, results in modes.items():
        scored = sum(row["detected"] is not None for row in results)
        correct = sum(row["detected"] is True for row in results)
        clean = [row for row in results if row["expected_bug"] is None]
        buggy = [row for row in results if row["expected_bug"] is not None]
        durations = sorted(row["elapsed_seconds"] for row in results)
        available = mode != "llm_only" or backend != "mock"
        kg_count = sum(any(source["id"].startswith("KG-") for source in row.get("feedback_sources", []))
                       for row in results)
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
            "median_seconds": median(durations) if durations else None,
            "p95_seconds": durations[ceil(0.95 * len(durations)) - 1] if durations else None,
            "macro_f1": _macro_f1(results) if available and results else None,
            "top3_recall": (
                sum(not {row["expected_bug"], *row["acceptable_bugs"]}.isdisjoint(row.get("predicted_bugs", []))
                    for row in buggy) / len(buggy)
            ) if buggy and mode != "llm_only" else None,
            "false_positives": sum(row.get("detected_bug") is not None for row in clean
                                   if row["status"] == "ok") if available else None,
            "clean_cases_scored": sum(row["status"] == "ok" for row in clean) if available else None,
            "kg_citation_coverage": kg_count / len(results) if mode == "hybrid" and results else None,
        }
    return {
        "backend": backend,
        "model": llm_client.model,
        "prompt_version": PROMPT_VERSION,
        "workers": workers,
        "graph_backend": type(repository).__name__ if repository is not None else "InMemoryGraphRepository",
        "cases": {case["id"]: case["expected_bug"] for case in cases},
        "modes": modes,
        "summary": summary,
    }


def _macro_f1(results: list[dict]) -> float:
    def sample(row):
        expected = row["expected_bug"]
        if row["status"] != "ok":
            return expected, "<error>"
        return expected, expected if row["detected"] else row.get("detected_bug")

    pairs = [sample(row) for row in results]
    labels = {label for pair in pairs for label in pair} - {"<error>"}
    counts = Counter(pairs)
    support = Counter(expected for expected, _ in pairs)
    predictions = Counter(predicted for _, predicted in pairs)
    return mean(2 * counts[label, label] / (support[label] + predictions[label]) for label in labels)


def render_markdown(report: dict) -> str:
    lines = [
        "# C++ diagnosis benchmark", "",
        f"Backend: `{report['backend']}` · Model: `{report['model']}`", "",
        f"Graph: `{report['graph_backend']}` · Workers: {report['workers']} · Prompt: `{report['prompt_version']}`", "",
        "| Mode | Accuracy (all) | Macro F1 | Top-3 recall (faulty) | Scored cases | Errors | Hybrid feedback failures | Clean false positives | Median (s) | P95 (s) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    def fmt(value, spec):
        return format(value, spec) if value is not None else "—"

    for mode, title in MODES.items():
        row = report["summary"][mode]
        accuracy = f"{row['accuracy']:.1%}" if row["accuracy"] is not None else "N/A"
        failures = row["model_feedback_failures"] if mode == "hybrid" else "—"
        false_positives = (f"{row['false_positives']}/{row['clean_cases_scored']}"
                           if row["clean_cases_scored"] else "—")
        lines.append(
            f"| {title} | {accuracy} | {fmt(row['macro_f1'], '.3f')} | {fmt(row['top3_recall'], '.1%')} | "
            f"{row['scored']}/{row['total']} | {row['errors']} | {failures} | {false_positives} | "
            f"{fmt(row['median_seconds'], '.3f')} | {fmt(row['p95_seconds'], '.3f')} |"
        )
    coverage = report["summary"]["hybrid"]["kg_citation_coverage"]
    lines.extend(["", f"Hybrid responses containing a verified KG source ID: {fmt(coverage, '.1%')}. "
                 "This measures citation availability; semantic support requires manual review."])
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
        "LLM-only receives the problem and code, with a shared label vocabulary. Rule-only and Hybrid execute the same tests.",
        "For suites with generated variants, scores measure performance on families represented in the suite.",
        "Latency includes resource contention at the configured worker count.",
        "The all-case accuracy counts errors as unsuccessful cases.",
    ])
    if report["backend"] == "mock":
        lines.append("Offline smoke test. The mock LLM abstains, so LLM-only accuracy is unavailable.")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("mock", "local", "gemini", "deepseek"), default="mock")
    parser.add_argument("--model", help="Configured model for the selected backend")
    parser.add_argument("--suite", choices=SUITES, default="100")
    parser.add_argument("--case", action="append")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--neo4j", action="store_true", help="Read the seeded ontology through Neo4j")
    parser.add_argument("--strict", action="store_true", help="Exit nonzero if any run failed or used model fallback")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    suite = SUITES[args.suite]
    requested = set(args.case or [])
    unknown = requested - {case["id"] for case in suite}
    if unknown:
        parser.error("Unknown cases in suite: " + ", ".join(sorted(unknown)))
    if args.backend == "mock":
        client = MockLLMClient()
    else:
        try:
            client = build_llm_client_from_env(backend=args.backend, model=args.model)
        except LLMConfigurationError as error:
            parser.error(str(error))
        if client is None:
            parser.error("Specify --model or set OLLAMA_MODEL for Ollama Local.")

    cases = [case for case in suite if not requested or case["id"] in requested]
    output_dir = args.output_dir or REPORT_DIR / f"{args.backend}-{args.suite}"
    output_dir.mkdir(parents=True, exist_ok=True)
    driver = None
    repository = None
    if args.neo4j:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(
            os.environ["NEO4J_URI"],
            auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
        )
        repository = Neo4jGraphRepository(driver, database=os.getenv("NEO4J_DATABASE", "neo4j"))
    count = 0
    try:
        with (output_dir / "evaluation_results.jsonl").open("w", encoding="utf-8") as raw:
            def write_row(mode, row):
                nonlocal count
                raw.write(json.dumps({
                    **row, "mode": mode, "suite": args.suite, "prompt_version": PROMPT_VERSION,
                    "model": None if mode == "rule_only" else client.model,
                }, ensure_ascii=False) + "\n")
                raw.flush()
                count += 1
                if count % 15 == 0 or count == len(cases) * len(MODES):
                    print(f"Completed {count}/{len(cases) * len(MODES)} mode-case runs", flush=True)

            report = evaluate(cases, client, backend=args.backend, repository=repository,
                              workers=args.workers, on_result=write_row)
    finally:
        if driver is not None:
            driver.close()
    report["suite"] = args.suite
    markdown = render_markdown(report)
    (output_dir / "evaluation_report.md").write_text(markdown, encoding="utf-8")
    (output_dir / "evaluation_results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    print(markdown)
    print(f"Reports: {output_dir}")
    if args.strict and any(mode["errors"] or mode["model_feedback_failures"] for mode in report["summary"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
