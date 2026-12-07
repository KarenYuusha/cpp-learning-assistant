import pytest

from diagnostic_pipeline.profiling.policy import (
    calculate_mastery,
    request_more_help,
    select_scaffolding,
)


@pytest.mark.parametrize(("mastery", "level"), [(0.85, 1), (0.60, 2), (0.35, 3), (0.10, 4)])
def test_mastery_sets_base_level(mastery, level):
    assert select_scaffolding(mastery, pass_rate=0.50).level == level


def test_low_pass_rate_and_repeated_bugs_raise_support_floor():
    assert select_scaffolding(0.85, pass_rate=0.25).level == 3
    assert select_scaffolding(0.85, consecutive_bug_count=2).level == 3
    assert select_scaffolding(0.85, consecutive_bug_count=3).level == 4


def test_request_more_help_caps_level():
    current = select_scaffolding(0.35)
    next_hint = request_more_help(current)
    assert next_hint.level == 4
    assert request_more_help(next_hint) == next_hint


def test_mastery_updates_use_prior_hints_and_repeated_bugs():
    assert calculate_mastery(0.5, passed=True, prior_hint_level=3) == pytest.approx(0.58)
    assert calculate_mastery(0.5, passed=False) == pytest.approx(0.44)
    assert calculate_mastery(0.5, passed=False, repeated_bug=True) == pytest.approx(0.39)
    assert calculate_mastery(0.97, passed=True) == 1
    assert calculate_mastery(0.02, passed=False) == 0
