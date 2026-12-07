import pytest

from diagnostic_pipeline.clang_analyzers import ClangASTAnalyzer
from diagnostic_pipeline.models import DiagnosticRequest


@pytest.mark.parametrize(
    ("source", "ast", "expected"),
    [
        ("int main() { int i = 2; return i * i; }", "BinaryOperator 'int' '*'", False),
        ("int main() { int i = 2; return i * i; }", "UnaryOperator 'int' lvalue prefix '*'", False),
        ("int read(int* p) { return *p; }", "UnaryOperator 'int' lvalue prefix '*'", True),
        ("int read(Node* p) { return p->data; }", "MemberExpr 'int' lvalue ->data", True),
    ],
)
def test_pointer_evidence_distinguishes_multiplication(source, ast, expected):
    request = DiagnosticRequest("Check the code.", source)
    evidence = ClangASTAnalyzer()._detect_pointer_issues(request, ast)
    assert bool(evidence) is expected


def test_hanoi_arrow_in_output_is_not_pointer_evidence():
    from diagnostic_pipeline.exercise_knowledge_base import get_problem_by_id

    exercise = get_problem_by_id("ex_rec_hanoi")
    request = DiagnosticRequest(exercise.description, exercise.correct_code)
    ast = "MemberExpr 'int' lvalue ->data\nStringLiteral 'const char[3]' lvalue \"->\""
    assert ClangASTAnalyzer()._detect_pointer_issues(request, ast) == []
