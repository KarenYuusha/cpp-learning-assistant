import re
import tempfile
from pathlib import Path
from typing import List, Optional

from .array_ranges import INTEGER_EXPRESSION, declarations_at_loop, integer_value, writes_variable
from .exercise_knowledge_base import get_problem_by_id
from .interfaces import Analyzer
from .models import DiagnosticRequest, EvidenceInstance, SourceLocation
from .tooling import ToolRunner


class ClangASTAnalyzer(Analyzer):
    """AST-backed and source-pattern analyzer for C/C++ submissions.

    Design goals:
    - Keep the AST dump as a lightweight syntax/availability gate.
    - Prefer relation-aware heuristics over whole-file token scans.
    - Emit algorithm/context evidence where it improves downstream ranking.
    - Stay conservative: avoid strong bug evidence unless the source pattern is specific.
    """

    FOR_HEADER_RE = re.compile(
        r"for\s*\((?P<init>[^;]*);(?P<cond>[^;]*);(?P<step>[^)]*)\)",
        re.MULTILINE,
    )
    WHILE_HEADER_RE = re.compile(r"while\s*\((?P<cond>[^)]*)\)", re.MULTILINE)

    def __init__(self, runner: ToolRunner | None = None) -> None:
        self.runner = runner or ToolRunner(timeout_seconds=6.0)

    def _find_line(self, request: DiagnosticRequest, token: str) -> SourceLocation:
        for idx, line in enumerate(request.source_code.splitlines(), start=1):
            if token in line:
                return SourceLocation(request.file_path, idx, idx)
        return SourceLocation(request.file_path)

    def _line_from_offset(self, request: DiagnosticRequest, offset: int) -> SourceLocation:
        line_no = request.source_code.count("\n", 0, max(offset, 0)) + 1
        return SourceLocation(request.file_path, line_no, line_no)

    def _strip_comments(self, code: str) -> str:
        return re.sub(r"//.*", "", re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL))

    def _mask_comments_and_literals(self, source: str) -> str:
        # Ignore comments and literals without changing line or character offsets.
        return re.sub(
            r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
            lambda match: re.sub(r"[^\n]", " ", match.group()),
            source,
            flags=re.DOTALL,
        )

    def _normalize_code(self, code: str) -> str:
        return re.sub(r"\s+", " ", self._strip_comments(code)).strip()

    def _extract_balanced_block(self, code: str, open_brace_offset: int) -> str:
        if open_brace_offset < 0 or open_brace_offset >= len(code):
            return ""
        depth = 0
        body_chars: list[str] = []
        for ch in code[open_brace_offset:]:
            if ch == "{":
                depth += 1
                if depth == 1:
                    continue
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            if depth >= 1:
                body_chars.append(ch)
        return "".join(body_chars)

    def _extract_statement_or_block_after_header(self, code: str, header_end: int) -> str:
        idx = header_end
        while idx < len(code) and code[idx].isspace():
            idx += 1
        if idx < len(code) and code[idx] == "{":
            return self._extract_balanced_block(code, idx)
        semi = code.find(";", idx)
        if semi == -1:
            return code[idx:]
        return code[idx : semi + 1]

    def _extract_for_headers(self, code: str) -> list[tuple[int, re.Match[str]]]:
        return [(m.start(), m) for m in self.FOR_HEADER_RE.finditer(code)]

    def _extract_while_headers(self, code: str) -> list[tuple[int, re.Match[str]]]:
        return [(m.start(), m) for m in self.WHILE_HEADER_RE.finditer(code)]

    def _extract_control_variable(self, condition: str) -> Optional[str]:
        match = re.search(r"\b([A-Za-z_]\w*)\b\s*(?:<=|>=|<|>|!=|==)", condition)
        if match:
            return match.group(1)
        return None

    def _has_update_for_var(self, body: str, var_name: str) -> bool:
        v = re.escape(var_name)
        update_re = re.compile(
            rf"(?:\+\+\s*{v}|{v}\s*\+\+|--\s*{v}|{v}\s*--|{v}\s*(?:\+=|-=|\*=|/=|=))"
        )
        return bool(update_re.search(body))

    def _has_new_without_delete(self, code: str) -> bool:
        no_comment = self._strip_comments(code)
        return bool(re.search(r"\bnew\b", no_comment) and not re.search(r"\bdelete\b", no_comment))

    def _detect_loop_boundary_issues(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        if "ForStmt" not in ast:
            return []
        code = self._mask_comments_and_literals(request.source_code)
        exercise = get_problem_by_id(request.problem_id) if request.problem_id else None
        sample_length = None
        if exercise and len(request.test_cases) == 1:
            test = request.test_cases[0]
            if not test.input_data and test.expected_output.strip() == exercise.expected_output.strip():
                sample_length = exercise.sample_array_length
        vector_names = set(re.findall(r"\bstd\s*::\s*vector\s*<[^;=]+>\s*([A-Za-z_]\w*)", code))
        evidence = []
        for offset, header in self._extract_for_headers(code):
            initial = re.search(rf"\b([A-Za-z_]\w*)\s*=\s*({INTEGER_EXPRESSION})\s*$", header["init"])
            if not initial:
                continue
            variable, initial_value = initial.groups()
            var = re.escape(variable)
            increment = re.fullmatch(
                rf"\s*(?:\+\+\s*{var}|{var}\s*\+\+|{var}\s*\+=\s*([1-9]\d*))\s*", header["step"],
            )
            if not increment:
                continue
            step = int(increment[1] or "1")
            bound = re.fullmatch(
                rf"\s*{var}\s*(<=|<)\s*({INTEGER_EXPRESSION}|[A-Za-z_]\w*\s*\.\s*size\s*\(\s*\))\s*",
                header["cond"],
            )
            if not bound:
                continue
            operator, limit = bound.groups()
            body = self._extract_statement_or_block_after_header(code, header.end())
            subscript = re.compile(rf"\b([A-Za-z_]\w*)\s*\[\s*{var}\s*([+-]\s*\d+)?\s*\]")
            subscripts = subscript.findall(body)
            if not subscripts:
                continue

            leading_if = re.match(r"\s*if\s*\(([^()&|?]+)\)", body)
            early_exit = re.search(r"\b(?:break|return|goto|throw)\b", body)
            condition_indices = set(subscript.findall(leading_if[1])) if leading_if and not early_exit else set()
            constants, extents = declarations_at_loop(code[:offset], body)
            first = integer_value(initial_value, constants)
            last = integer_value(limit, constants)
            if last is None:
                size_call = re.fullmatch(r"([A-Za-z_]\w*)\s*\.\s*size\s*\(\s*\)", limit)
                if size_call:
                    # A size() query reads its container and does not modify it.
                    last = extents.get(size_call[1])
            if first is not None and last is not None:
                limit_inclusive = last - (operator == "<")
                if first > limit_inclusive:
                    continue
                last = limit_inclusive - (limit_inclusive - first) % step
            location = self._line_from_offset(request, offset)
            metadata = {"tool": "clang++ -ast-dump", "condition": header["cond"].strip()}
            guarded = bool(re.search(r"\b(?:if|else|switch|break|continue|return|for|while|goto|throw)\b|&&|\|\||\?", body))
            for name, index_shift in dict.fromkeys(subscripts):
                shift = int(re.sub(r"\s+", "", index_shift or "0"))
                extent = extents.get(name)
                if first is None or last is None or extent is None or writes_variable(body, variable):
                    evidence.append(EvidenceInstance(
                        "ev.loop.boundary.range_unknown", "ClangAST", 0.0,
                        "The accessed index range could not be compared with the container size.",
                        location, {**metadata, "array": name},
                    ))
                    continue

                smallest = first + shift
                largest = last + shift
                outside_storage = smallest < 0 or largest >= extent
                in_sample_sum = sample_length is not None and re.search(
                    rf"\+=\s*{re.escape(name)}\s*\[", body,
                )
                outside_task = in_sample_sum and largest >= sample_length
                if not outside_storage and not outside_task:
                    continue
                facts = {**metadata, "array": name, "index_min": smallest, "index_max": largest, "extent": extent}
                uncertain = guarded and (not outside_storage or (name, index_shift) not in condition_indices)
                if uncertain:
                    evidence_id = "ev.loop.boundary.range_unknown"
                    description = "A branch may affect which indices are actually accessed."
                elif outside_storage:
                    evidence_id = "ev.loop.boundary.vector_range" if name in vector_names else "ev.loop.boundary.array_range"
                    description = f"Indices {smallest} through {largest} reach outside {name}'s range 0 through {extent - 1}."
                else:
                    evidence_id = "ev.loop.boundary.task_range"
                    facts["task_length"] = sample_length
                    description = f"The sample asks for {sample_length} elements, but the loop reaches index {largest}."
                evidence.append(EvidenceInstance(evidence_id, "ClangAST", 0.0 if uncertain else 0.90, description, location, facts))

            if exercise and exercise.problem_id == "ex_array_sum" and first == 1 and not guarded:
                for name in dict.fromkeys(name for name, shift in subscripts if not shift):
                    array = re.escape(name)
                    if re.search(rf"\b{array}\s*\[\s*(?:0|{var}\s*-\s*\d+)\s*\]", code):
                        continue
                    evidence.append(EvidenceInstance(
                        "ev.array.index.skips_first", "ClangAST", 0.86,
                        f"The sum loop starts at 1 and indexes {name} directly, skipping {name}[0].",
                        location, {**metadata, "array": name, "index": variable},
                    ))
                    break
        return evidence

    def _detect_pointer_issues(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        operators = re.sub(
            r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""",
            lambda match: re.sub(r"[^\n]", " ", match.group()),
            request.source_code,
        )
        # AST dumps can include functions from headers. Require a matching
        # operator in the submission before using the corresponding AST node.
        arrow = re.search(r"\bMemberExpr[^\n]*\s->\w+", ast) and "->" in operators
        unary_star = re.search(r"\bUnaryOperator[^\n]*\bprefix '\*'", ast)
        dereference = unary_star and re.search(
            r"(?:^|[=(,;:{!&|?+/%<>]|\breturn\b)\s*(?P<star>\*)\s*[A-Za-z_(]",
            operators,
        )
        if not (arrow or dereference):
            return []
        if "nullptr" in operators or "NULL" in operators:
            return []
        return [EvidenceInstance(
            evidence_id="ev.pointer.null_check_missing",
            source="ClangAST",
            confidence=0.58,
            description="A pointer dereference or member access was found without an obvious null guard in the source text.",
            location=self._line_from_offset(request, operators.index("->") if arrow else dereference.start("star")),
            metadata={"tool": "clang++ -ast-dump"},
        )]

    def _detect_memory_issues(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        if not self._has_new_without_delete(request.source_code):
            return []
        return [EvidenceInstance(
            evidence_id="ev.memory.alloc_without_release",
            source="ClangAST",
            confidence=0.80,
            description="Code uses 'new' without a matching 'delete', suggesting a possible memory leak.",
            location=self._find_line(request, "new"),
            metadata={"tool": "clang++ -ast-dump"},
        )]

    def _detect_return_issues(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        code = self._mask_comments_and_literals(request.source_code)
        func_pattern = re.compile(
            r"(?:int|float|double|char|bool|long|short|unsigned|size_t|void\s*\*|std::\w+)\s+"
            r"(\w+)\s*\([^)]*\)\s*\{"
        )
        evidence = []
        for match in func_pattern.finditer(code):
            if match.group(1) == "main":
                continue
            body = self._extract_balanced_block(code, match.end() - 1)
            if not re.search(r"\breturn\b", body):
                evidence.append(EvidenceInstance(
                    evidence_id="ev.function.warn_nonvoid",
                    source="ClangAST",
                    confidence=0.82,
                    description="A non-void function body appears to lack a return statement on at least one path.",
                    location=self._line_from_offset(request, match.end() + len(body)),
                    metadata={"tool": "clang++ -ast-dump"},
                ))
        return evidence

    def _detect_while_progress_issues(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        evidence: List[EvidenceInstance] = []
        if "WhileStmt" not in ast:
            return evidence
        for offset, match in self._extract_while_headers(request.source_code):
            cond = match.group("cond").strip()
            control_var = self._extract_control_variable(cond)
            if not control_var:
                continue
            body = self._extract_statement_or_block_after_header(request.source_code, match.end())
            if not self._has_update_for_var(body, control_var):
                evidence.append(EvidenceInstance(
                    evidence_id="ev.loop.no_progress",
                    source="ClangAST",
                    confidence=0.75,
                    description=f"A while loop does not appear to update its control variable '{control_var}'.",
                    location=self._line_from_offset(request, offset),
                    metadata={"tool": "clang++ -ast-dump", "condition": cond, "control_var": control_var},
                ))
        return evidence

    def _detect_recursion_issues(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        no_comment = self._strip_comments(request.source_code)
        func_pattern = re.compile(
            r"(?:int|long\s+long|float|double|char|bool|long|short|unsigned|size_t|void\s*\*|std::\w+)\s+"
            r"(\w+)\s*\([^)]*\)\s*\{"
        )
        evidence: List[EvidenceInstance] = []
        for match in func_pattern.finditer(no_comment):
            func_name = match.group(1)
            if func_name == "main":
                continue
            body = self._extract_balanced_block(no_comment, match.end() - 1)
            if re.search(rf"\b{re.escape(func_name)}\s*\(", body) and not re.search(r"\b(if|switch)\b", body):
                evidence.append(EvidenceInstance(
                    evidence_id="ev.recursion.no_progress",
                    source="ClangAST",
                    confidence=0.78,
                    description=f"Function '{func_name}' calls itself recursively without an obvious base-case guard.",
                    location=self._find_line(request, func_name),
                    metadata={"tool": "clang++ -ast-dump"},
                ))
        return evidence

    def _detect_insertion_sort_pattern(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        if "WhileStmt" not in ast or "ArraySubscriptExpr" not in ast:
            return []
        code = self._normalize_code(request.source_code)
        signals = [
            re.search(r"for\s*\(\s*(?:int\s+)?\w+\s*=\s*1\s*;\s*\w+\s*<\s*\w+\s*;", code),
            re.search(r"(?:int|auto)\s+\w+\s*=\s*\w+\s*\[\s*\w+\s*\]\s*;", code),
            re.search(r"(?:int|auto)\s+\w+\s*=\s*\w+\s*-\s*1\s*;", code),
            re.search(r"while\s*\(\s*\w+\s*>=\s*0\s*&&\s*\w+\s*\[\s*\w+\s*\]\s*>\s*\w+\s*\)", code),
            re.search(r"\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*=\s*\w+\s*\[\s*\w+\s*\]\s*;", code),
            re.search(r"\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*=\s*\w+\s*;", code),
        ]
        if sum(bool(x) for x in signals) < 5:
            return []
        return [EvidenceInstance(
            evidence_id="ev.sort.insertion.pattern",
            source="ClangAST",
            confidence=0.88,
            description="Source matches the canonical insertion-sort pattern: key extraction, left scan, right shift, and key insertion.",
            location=self._find_line(request, "while"),
            metadata={"tool": "clang++ -ast-dump", "pattern": "insertion_sort"},
        )]

    def _detect_insertion_sort_bugs(self, request: DiagnosticRequest, ast: str) -> List[EvidenceInstance]:
        if "WhileStmt" not in ast:
            return []
        evidence: List[EvidenceInstance] = []
        code = self._normalize_code(request.source_code)
        if re.search(r"while\s*\(\s*\w+\s*>\s*0\s*&&", code):
            evidence.append(EvidenceInstance(
                evidence_id="ev.sort.insertion.missed_zero_index",
                source="ClangAST",
                confidence=0.84,
                description="Insertion-sort inner loop uses '> 0' instead of '>= 0', which can skip index 0.",
                location=self._find_line(request, "while"),
                metadata={"tool": "clang++ -ast-dump", "pattern": "j > 0"},
            ))
        wrong_insert_match = re.search(r"\w+\s*\[\s*\w+\s*\]\s*=\s*\w+\s*;", code)
        has_shift = re.search(r"\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*=\s*\w+\s*\[\s*\w+\s*\]\s*;", code)
        has_correct_insert = re.search(r"\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*=\s*\w+\s*;", code)
        if has_shift and wrong_insert_match and not has_correct_insert:
            evidence.append(EvidenceInstance(
                evidence_id="ev.sort.insertion.wrong_insert_position",
                source="ClangAST",
                confidence=0.80,
                description="Insertion sort appears to write the key back to a[j] instead of a[j + 1].",
                location=self._find_line(request, "key"),
                metadata={"tool": "clang++ -ast-dump", "pattern": "a[j] = key"},
            ))
        for offset, match in self._extract_while_headers(request.source_code):
            cond = match.group("cond").strip()
            if ">= 0" not in cond and ">0" not in cond.replace(" ", ""):
                continue
            control_var = self._extract_control_variable(cond)
            if not control_var:
                continue
            body = self._extract_statement_or_block_after_header(request.source_code, match.end())
            if re.search(r"\w+\s*\[.*\]\s*=\s*\w+\s*\[.*\]", body) and not self._has_update_for_var(body, control_var):
                evidence.append(EvidenceInstance(
                    evidence_id="ev.sort.insertion.missing_decrement",
                    source="ClangAST",
                    confidence=0.86,
                    description=f"Insertion-sort shift loop does not appear to decrement '{control_var}'.",
                    location=self._line_from_offset(request, offset),
                    metadata={"tool": "clang++ -ast-dump", "condition": cond, "control_var": control_var},
                ))
        return evidence

    def _detect_bubble_sort_pattern(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        code = self._normalize_code(request.source_code)
        signals = [
            re.search(r"for\s*\(\s*(?:int\s+)?\w+\s*=\s*0\s*;\s*\w+\s*<\s*\w+\s*-\s*1\s*;", code),
            re.search(r"for\s*\(\s*(?:int\s+)?\w+\s*=\s*0\s*;\s*\w+\s*<\s*\w+\s*-\s*1\s*-\s*\w+\s*;", code),
            re.search(r"if\s*\(\s*\w+\s*\[\s*\w+\s*\]\s*[<>]\s*\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*\)", code),
            re.search(r"\w+\s*\[\s*\w+\s*\]\s*=\s*\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*;", code),
            re.search(r"\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*=\s*\w+\s*;", code),
        ]
        if sum(bool(x) for x in signals) < 4:
            return []
        ev = [EvidenceInstance(
            evidence_id="ev.sort.bubble.pattern",
            source="ClangAST",
            confidence=0.84,
            description="Source matches a canonical bubble-sort pattern with adjacent comparisons and swaps.",
            location=self._find_line(request, "for"),
            metadata={"tool": "clang++ -ast-dump", "pattern": "bubble_sort"},
        )]
        if re.search(r"if\s*\(\s*\w+\s*\[\s*\w+\s*\]\s*<\s*\w+\s*\[\s*\w+\s*\+\s*1\s*\]\s*\)", code):
            ev.append(EvidenceInstance(
                evidence_id="ev.sort.bubble.wrong_order",
                source="ClangAST",
                confidence=0.82,
                description="Bubble sort swaps when the left element is smaller than the right one, which typically produces descending order.",
                location=self._find_line(request, "if"),
                metadata={"tool": "clang++ -ast-dump", "pattern": "descending_swap"},
            ))
        return ev

    def _detect_binary_search_pattern(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        code = self._normalize_code(request.source_code)
        signals = [
            re.search(r"while\s*\(\s*\w+\s*<=\s*\w+\s*\)", code),
            re.search(r"(?:int|auto)\s+\w+\s*=\s*\w+\s*\+\s*\(\s*\w+\s*-\s*\w+\s*\)\s*/\s*2\s*;", code),
            re.search(r"\w+\s*\[\s*\w+\s*\]\s*==\s*\w+", code),
            re.search(r"\w+\s*=\s*\w+\s*\+\s*1\s*;", code),
            re.search(r"\w+\s*=\s*\w+\s*-\s*1\s*;", code),
        ]
        if sum(bool(x) for x in signals) < 4:
            return []
        return [EvidenceInstance(
            evidence_id="ev.search.binary.pattern",
            source="ClangAST",
            confidence=0.84,
            description="Source matches an iterative binary-search pattern with low/high bounds and midpoint updates.",
            location=self._find_line(request, "while"),
            metadata={"tool": "clang++ -ast-dump", "pattern": "binary_search"},
        )]

    def analyze(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            src = workdir / request.file_path
            src.write_text(request.source_code, encoding="utf-8")
            command = ["clang++", "-std=c++23", "-Xclang", "-ast-dump", "-fsyntax-only", str(src)] + request.compiler_flags
            result = self.runner.run(command, cwd=workdir)
            evidence: List[EvidenceInstance] = []
            if not result.available:
                command = ["g++", "-std=c++23", "-fsyntax-only", str(src)] + request.compiler_flags
                result = self.runner.run(command, cwd=workdir)
            if not result.available or result.timed_out:
                return evidence
            if result.exit_code != 0:
                return [EvidenceInstance(
                    evidence_id="ev.compile.error",
                    source="ClangAST" if result.tool_name == "clang++" else result.tool_name,
                    confidence=0.99,
                    description="Compiler syntax check failed.",
                    location=SourceLocation(request.file_path),
                    metadata={"stderr": result.stderr[-2000:], "tool": result.tool_name},
                )]
            if result.tool_name != "clang++":
                return evidence
            ast = result.stdout + result.stderr
            evidence.extend(self._detect_loop_boundary_issues(request, ast))
            evidence.extend(self._detect_pointer_issues(request, ast))
            evidence.extend(self._detect_memory_issues(request))
            evidence.extend(self._detect_return_issues(request))
            evidence.extend(self._detect_while_progress_issues(request, ast))
            evidence.extend(self._detect_recursion_issues(request, ast))
            evidence.extend(self._detect_insertion_sort_pattern(request, ast))
            evidence.extend(self._detect_insertion_sort_bugs(request, ast))
            evidence.extend(self._detect_bubble_sort_pattern(request))
            evidence.extend(self._detect_binary_search_pattern(request))
            return evidence


class ClangStaticAnalyzer(Analyzer):
    STATIC_WARNING_MAP = [
        (re.compile(r"Dereference of null pointer|null dereference|member access within null pointer", re.I), "ev.pointer.clang_null", "Static analyzer reports a possible null dereference.", 0.96),
        (re.compile(r"Use of memory after it is freed|use-after-free", re.I), "ev.memory.release_then_use", "Static analyzer reports use after release.", 0.96),
        (re.compile(r"Potential leak|leak of", re.I), "ev.memory.static_leak", "Static analyzer reports a possible resource leak.", 0.92),
        (re.compile(r"Assigned value is garbage|uninitialized", re.I), "ev.uninitialized.value", "Static analyzer reports possible uninitialized value use.", 0.80),
        (re.compile(r"missing return|control reaches end|does not return", re.I), "ev.function.warn_nonvoid", "Compiler warns about missing return in non-void function.", 0.90),
    ]

    COMPILER_WARNING_MAP = [
        (re.compile(r"control reaches end of non-void function|non-void function does not return", re.I), "ev.function.warn_nonvoid", "Compiler warns about missing return in a non-void function.", 0.92),
        (re.compile(r"variable .* is uninitialized|uninitialized", re.I), "ev.uninitialized.value", "Compiler warns about possible uninitialized value use.", 0.78),
        (re.compile(r"array index .* is past the end|array index .* out of bounds", re.I), "ev.array.index.size_access", "Compiler warns about a possible out-of-bounds array index.", 0.88),
    ]

    def __init__(self, runner: ToolRunner | None = None) -> None:
        self.runner = runner or ToolRunner(timeout_seconds=10.0)

    def analyze(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            src = workdir / request.file_path
            src.write_text(request.source_code, encoding="utf-8")
            commands = [
                ("clang++ --analyze", ["clang++", "--analyze", "-std=c++23", str(src)] + request.compiler_flags, self.STATIC_WARNING_MAP),
                ("clang++ compiler warnings", ["clang++", "-std=c++23", "-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only", str(src)] + request.compiler_flags, self.COMPILER_WARNING_MAP),
            ]
            evidence: List[EvidenceInstance] = []
            seen: set[tuple[str, int, int]] = set()
            for tool_name, command, warning_map in commands:
                result = self.runner.run(command, cwd=workdir, timeout_seconds=10.0)
                if not result.available:
                    continue
                output = result.stdout + "\n" + result.stderr
                diagnostics = re.finditer(
                    r"^(.+?):(\d+):(\d+):\s+(?:warning|error):\s+([^\n]*)", output, re.MULTILINE,
                )
                for diagnostic in diagnostics:
                    file_name, line_no, column_no, message = diagnostic.groups()
                    if (workdir / file_name).resolve() != src.resolve():
                        continue
                    line, column = int(line_no), int(column_no)
                    location = SourceLocation(request.file_path, line, line, column, column)
                    for regex, evidence_id, description, confidence in warning_map:
                        key = (evidence_id, line, column)
                        if key in seen or not regex.search(message):
                            continue
                        seen.add(key)
                        evidence.append(EvidenceInstance(
                            evidence_id=evidence_id,
                            source="ClangStaticAnalyzer",
                            confidence=confidence,
                            description=description,
                            location=location,
                            metadata={"tool": tool_name, "raw": message},
                        ))
            return evidence


class ClangTidyAnalyzer(Analyzer):
    CHECKS = "-*,bugprone-*,cppcoreguidelines-*,clang-analyzer-*"

    def __init__(self, runner: ToolRunner | None = None) -> None:
        self.runner = runner or ToolRunner(timeout_seconds=10.0)

    def _parse_location(self, request: DiagnosticRequest, output: str) -> SourceLocation:
        match = re.search(r":(\d+):(\d+):\s+(?:warning|error):", output)
        if match:
            return SourceLocation(request.file_path, int(match.group(1)), int(match.group(1)), int(match.group(2)), int(match.group(2)))
        return SourceLocation(request.file_path)

    def analyze(self, request: DiagnosticRequest) -> List[EvidenceInstance]:
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            src = workdir / request.file_path
            src.write_text(request.source_code, encoding="utf-8")
            command = [
                "clang-tidy",
                str(src),
                f"-checks={self.CHECKS}",
                "--",
                "-std=c++23",
            ] + request.compiler_flags
            result = self.runner.run(command, cwd=workdir, timeout_seconds=10.0)
            if not result.available:
                return []
            output = result.stdout + result.stderr
            evidence: List[EvidenceInstance] = []
            if re.search(r"bugprone-[\w-]*use-after-move|use after move", output, re.I):
                evidence.append(EvidenceInstance("ev.move.use_after_move", "clang-tidy", 0.86, "clang-tidy reports possible use after move.", self._parse_location(request, output), {"raw": output[-2000:]}))
            if re.search(r"cppcoreguidelines-[\w-]*virtual[\w-]*destructor|virtual destructor", output, re.I):
                evidence.append(EvidenceInstance("ev.oop.delete_base_no_virtual", "clang-tidy", 0.88, "clang-tidy reports a polymorphic base class without virtual destructor.", self._parse_location(request, output), {"raw": output[-2000:]}))
            if re.search(r"bugprone-[\w-]*format|clang-diagnostic-format|format string|printf format", output, re.I):
                evidence.append(EvidenceInstance("ev.format.printf_type_mismatch", "clang-tidy", 0.82, "clang-tidy reports possible format string issue.", self._parse_location(request, output), {"raw": output[-2000:]}))
            return evidence
