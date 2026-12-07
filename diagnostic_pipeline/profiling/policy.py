from dataclasses import dataclass


@dataclass(frozen=True)
class ScaffoldingDecision:
    level: int
    reason_codes: tuple[str, ...]


def select_scaffolding(
    mastery: float,
    consecutive_bug_count: int = 0,
    pass_rate: float | None = None,
) -> ScaffoldingDecision:
    level = 4 - sum(mastery >= threshold for threshold in (0.25, 0.50, 0.75))
    reasons = ["concept_mastery"]
    if pass_rate is not None and pass_rate < 0.50:
        level = max(level, 3)
        reasons.append("low_test_pass_rate")
    if consecutive_bug_count >= 2:
        level = max(level, 4 if consecutive_bug_count >= 3 else 3)
        reasons.append("repeated_bug")
    return ScaffoldingDecision(level, tuple(reasons))


def request_more_help(decision: ScaffoldingDecision) -> ScaffoldingDecision:
    reasons = tuple(dict.fromkeys((*decision.reason_codes, "requested_more_help")))
    return ScaffoldingDecision(min(decision.level + 1, 4), reasons)


def calculate_mastery(
    score: float,
    *,
    passed: bool,
    prior_hint_level: int = 1,
    repeated_bug: bool = False,
) -> float:
    if passed:
        delta = 0.12 - 0.02 * (prior_hint_level - 1)
    else:
        delta = -0.11 if repeated_bug else -0.06
    return min(max(score + delta, 0.0), 1.0)
