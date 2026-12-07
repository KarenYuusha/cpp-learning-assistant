from collections import defaultdict
from typing import Dict, List, Set

from .models import BugCandidate, DiagnosticIssue, EvidenceInstance, RuleHit, SourceLocation


SOURCE_WEIGHT = {
    'SanitizerRunner': 1.00,
    'ClangStaticAnalyzer': 0.94,
    'clang-tidy': 0.82,
    'ClangAST': 0.76,
    'LocalSandboxRunner': 0.72,
}

GENERIC_EVIDENCE: Set[str] = {'ev.compile.error', 'ev.function.warn_nonvoid'}


def _is_specific_evidence(evidence: List[EvidenceInstance]) -> bool:
    return any(e.evidence_id not in GENERIC_EVIDENCE for e in evidence)


class BugRankingEngine:
    def rank(self, rule_hits: List[RuleHit], evidence: List[EvidenceInstance]) -> List[BugCandidate]:
        evidence_by_id: Dict[str, List[EvidenceInstance]] = defaultdict(list)
        for item in evidence:
            evidence_by_id[item.evidence_id].append(item)
        bug_hits: Dict[str, List[RuleHit]] = defaultdict(list)
        for hit in rule_hits:
            for bug_id in hit.bug_ids:
                bug_hits[bug_id].append(hit)
        candidates: List[BugCandidate] = []
        for bug_id, hits in bug_hits.items():
            collected: List[EvidenceInstance] = []
            evidence_strength = 0.0
            for hit in hits:
                for eid in hit.matched_evidence_ids:
                    instances = evidence_by_id.get(eid, [])
                    collected.extend(instances)
                    for item in instances:
                        evidence_strength += item.confidence * SOURCE_WEIGHT.get(item.source, 0.65)
            evidence_strength = min(1.0, evidence_strength)
            rule_score = max((h.confidence for h in hits), default=0.0)
            concept_bonus = 0.04 if any(h.matched_concept_ids for h in hits) else 0.0
            multi_source_bonus = 0.04 if len({e.source for e in collected}) > 1 else 0.0
            penalty = 0.0
            if bug_id == 'bug.compile_error' and _is_specific_evidence(evidence):
                penalty = 0.30
            score = min(1.0, 0.50 * rule_score + 0.42 * evidence_strength + concept_bonus + multi_source_bonus - penalty)
            candidates.append(BugCandidate(bug_id, round(max(0.0, score), 4), hits, collected))
        return sorted(candidates, key=lambda x: x.score, reverse=True)

    def rank_issues(
        self, rule_hits: list[RuleHit], evidence: list[EvidenceInstance], min_confidence: float,
    ) -> list[DiagnosticIssue]:
        evidence_by_site: dict[tuple[str | None, int | None], list[EvidenceInstance]] = defaultdict(list)
        for item in evidence:
            location = item.location
            site = (location.file_path, location.line_start) if location and location.line_start else (None, None)
            evidence_by_site[site].append(item)

        located = []
        unlocated = []
        for (file_path, line), site_evidence in evidence_by_site.items():
            evidence_ids = {item.evidence_id for item in site_evidence}
            site_hits = [hit for hit in rule_hits if evidence_ids.intersection(hit.matched_evidence_ids)]
            candidates = [
                candidate for candidate in self.rank(site_hits, site_evidence)
                if candidate.evidence and candidate.score >= min_confidence
            ]
            for group in self._group_candidates(candidates):
                primary, *related = sorted(group, key=lambda candidate: candidate.score, reverse=True)
                supporting_ids = {item.evidence_id for candidate in group for item in candidate.evidence}
                issue = DiagnosticIssue(
                    bug_id=primary.bug_id,
                    score=primary.score,
                    related_bug_ids=[candidate.bug_id for candidate in related],
                    location=SourceLocation(file_path, line, line) if file_path and line else None,
                    evidence=[item for item in site_evidence if item.evidence_id in supporting_ids],
                )
                (located if issue.location else unlocated).append(issue)

        # Unlocated evidence cannot identify an extra occurrence of an already located bug.
        located_ids = {bug_id for issue in located for bug_id in [issue.bug_id, *issue.related_bug_ids]}
        issues = located + [
            issue for issue in unlocated
            if located_ids.isdisjoint([issue.bug_id, *issue.related_bug_ids])
        ]
        return sorted(issues, key=lambda issue: issue.score, reverse=True)

    @staticmethod
    def _group_candidates(candidates: list[BugCandidate]) -> list[list[BugCandidate]]:
        groups: list[tuple[set[str], list[BugCandidate]]] = []
        for candidate in candidates:
            evidence_ids = {item.evidence_id for item in candidate.evidence}
            overlapping = [group for group in groups if evidence_ids & group[0]]
            members = [candidate]
            for group in overlapping:
                groups.remove(group)
                evidence_ids.update(group[0])
                members.extend(group[1])
            groups.append((evidence_ids, members))
        return [members for _, members in groups]
