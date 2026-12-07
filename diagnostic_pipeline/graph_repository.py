from dataclasses import asdict
from functools import lru_cache
from threading import Lock
from typing import List, Optional

from .exercise_knowledge_base import EXERCISES, find_matching_problems
from .interfaces import GraphRepository
from .learning_graph import (
    RELATIONS, SECOND_HOP, ConceptMastery, GraphSubmission, KGContext, KGEdge,
    KGNode, StudentProfile, graph_anchors, ontology_exports, project_graph, scoped_id,
)
from .models import (
    ExplanationSelection,
    ExplanationStep,
    ProblemKnowledge,
    RepairPlanSelection,
    RepairStep,
    RuleHit,
)
from .profiling.policy import calculate_mastery


class InMemoryGraphRepository(GraphRepository):
    def __init__(self):
        self._lock = Lock()
        self._submissions: dict[str, dict[str, GraphSubmission]] = {}
        self._mastery: dict[str, dict[str, ConceptMastery]] = {}

    def save_submission(self, student_id: str, submission: GraphSubmission) -> None:
        with self._lock:
            submissions = self._submissions.setdefault(student_id, {})
            if submission.submission_id in submissions:
                return
            submissions[submission.submission_id] = submission
            if submission.mastery_passed is not None:
                profile = self._mastery.setdefault(student_id, {})
                for concept_id in dict.fromkeys(submission.concept_ids):
                    if not self._is_concept(concept_id):
                        continue
                    prior = profile.get(concept_id, ConceptMastery(concept_id, 0.5, 0))
                    score = round(calculate_mastery(prior.score, passed=submission.mastery_passed), 2)
                    profile[concept_id] = ConceptMastery(concept_id, score, prior.attempts + 1)

    @classmethod
    def _is_concept(cls, concept_id: str) -> bool:
        nodes, _ = cls._learning_ontology()
        return concept_id in nodes and nodes[concept_id].kind == "ProgrammingConcept"

    def get_student_profile(self, student_id: str) -> StudentProfile | None:
        with self._lock:
            if student_id not in self._submissions and student_id not in self._mastery:
                return None
            return StudentProfile(
                student_id, len(self._submissions.get(student_id, {})),
                dict(self._mastery.get(student_id, {})),
            )

    def upsert_concept_mastery(self, student_id: str, mastery: ConceptMastery) -> None:
        if not self._is_concept(mastery.concept_id):
            return
        with self._lock:
            self._mastery.setdefault(student_id, {})[mastery.concept_id] = mastery

    @classmethod
    @lru_cache(maxsize=1)
    def _learning_ontology(cls) -> tuple[dict[str, KGNode], set[KGEdge]]:
        base_nodes, base_edges = ontology_exports()
        nodes, edges = base_nodes.copy(), base_edges.copy()
        plans_by_bug: dict[str, set[str]] = {}
        for edge in base_edges:
            if edge.relation == "REMEDIATED_BY":
                plans_by_bug.setdefault(edge.source, set()).add(edge.target)
        for exercise in EXERCISES:
            problem_id = exercise.problem_id
            rules = cls.PROBLEM_RULES[problem_id]
            algorithm_id = rules["algorithm"]
            nodes[problem_id] = KGNode(problem_id, exercise.title, "Problem", problem_id)
            nodes[algorithm_id] = KGNode(algorithm_id, exercise.algorithm, "ProgrammingConcept", algorithm_id)
            edges.add(KGEdge(problem_id, algorithm_id, "HAS_ALGORITHM"))
            for bug_id in rules["bugs"]:
                for plan_id in plans_by_bug.get(bug_id, ()):
                    edges.add(KGEdge(plan_id, problem_id, "RECOMMENDS"))
        return nodes, edges

    def get_learning_subgraph(
        self, evidence_ids: list[str], concept_ids: list[str], bug_ids: list[str], limit: int = 30,
    ) -> KGContext:
        anchors = graph_anchors(evidence_ids, concept_ids, bug_ids)
        nodes, edges = self._learning_ontology()
        anchor_set = set(anchors)
        direct = {edge for edge in edges if anchor_set.intersection((edge.source, edge.target))}
        follow: dict[str, set[str]] = {}
        for edge in direct:
            if edge.relation == "USES_EVIDENCE" and edge.target in anchor_set:
                follow.setdefault(edge.source, set()).update(SECOND_HOP[edge.relation])
            if edge.relation == "REMEDIATED_BY" and edge.source in anchor_set:
                follow.setdefault(edge.target, set()).update(SECOND_HOP[edge.relation])
        related = {edge for edge in edges if edge.relation in follow.get(edge.source, ())}
        return project_graph(anchors, nodes, direct | related, limit)

    RULES = {
        'ev.loop.boundary.array_range': [('rule.loop.array_range', ['bug.array_out_of_bounds'], 0.98)],
        'ev.loop.boundary.vector_range': [('rule.loop.vector_range', ['bug.vector_out_of_range'], 0.98)],
        'ev.loop.boundary.task_range': [('rule.loop.task_range', ['bug.off_by_one'], 0.93)],
        'ev.array.index.skips_first': [('rule.array.skipped_first_element', ['bug.skipped_first_element'], 0.90)],
        'ev.loop.boundary.le_length': [('rule.loop.off_by_one.leq_length', ['bug.off_by_one', 'bug.array_out_of_bounds'], 0.91)],
        'ev.cross.edge_only_failure': [('rule.meta.edge_case_boundary', ['bug.off_by_one', 'bug.array_out_of_bounds', 'bug.wrong_loop_condition'], 0.71)],
        'ev.array.index.size_access': [('rule.array.out_of_bounds.size_index', ['bug.array_out_of_bounds', 'bug.vector_out_of_range'], 0.90)],
        'ev.array.bounds.crash': [('rule.array.out_of_bounds.size_index', ['bug.array_out_of_bounds', 'bug.vector_out_of_range'], 0.96)],
        'ev.pointer.null_check_missing': [('rule.pointer.null_deref.ast', ['bug.null_dereference'], 0.83)],
        'ev.pointer.clang_null': [('rule.pointer.null_deref.clang', ['bug.null_dereference'], 0.97)],
        'ev.memory.release_then_use': [('rule.memory.use_after_free.flow', ['bug.use_after_free', 'bug.dangling_pointer'], 0.96)],
        'ev.memory.sanitizer_uaf': [('rule.memory.uaf.sanitizer', ['bug.use_after_free'], 0.99)],
        'ev.memory.sanitizer_leak': [('rule.memory.leak.sanitizer', ['bug.memory_leak'], 0.99)],
        'ev.memory.static_leak': [('rule.memory.leak.static', ['bug.memory_leak'], 0.93)],
        'ev.memory.alloc_without_release': [('rule.memory.leak.alloc_no_release', ['bug.memory_leak'], 0.87)],
        'ev.function.warn_nonvoid': [('rule.function.missing_return.compiler', ['bug.missing_return'], 0.98)],
        'ev.recursion.no_progress': [('rule.recursion.no_progress', ['bug.no_recursive_progress'], 0.93)],
        'ev.recursion.stack_overflow': [('rule.recursion.stack_overflow', ['bug.no_recursive_progress'], 0.97)],
        'ev.move.use_after_move': [('rule.move.use_after_move', ['bug.use_after_move'], 0.85)],
        'ev.oop.delete_base_no_virtual': [('rule.oop.delete_base_no_virtual', ['bug.missing_virtual_destructor'], 0.96)],
        'ev.format.printf_type_mismatch': [('rule.format.specifier_mismatch', ['bug.format_specifier_mismatch'], 0.95)],
        'ev.uninitialized.value': [('rule.memory.uninitialized', ['bug.uninitialized_value'], 0.85)],
        'ev.compile.error': [('rule.compile.error', ['bug.compile_error'], 0.99)],
        'ev.loop.no_progress': [('rule.loop.no_progress', ['bug.wrong_loop_condition', 'bug.infinite_loop'], 0.88)],
        'ev.loop.timeout': [('rule.loop.timeout', ['bug.infinite_loop', 'bug.wrong_loop_condition'], 0.90)],
        'ev.sort.insertion.missed_zero_index': [('rule.sort.insertion.off_by_one', ['bug.off_by_one', 'bug.wrong_loop_condition'], 0.88)],
        'ev.sort.insertion.wrong_insert_position': [('rule.sort.insertion.wrong_insert', ['bug.array_out_of_bounds', 'bug.wrong_loop_condition'], 0.78)],
        'ev.sort.insertion.missing_decrement': [('rule.sort.insertion.infinite_loop', ['bug.infinite_loop', 'bug.wrong_loop_condition'], 0.90)],
        'ev.sort.bubble.wrong_order': [('rule.sort.bubble.wrong_order', ['bug.wrong_loop_condition'], 0.72)],
    }

    PROBLEM_RULES = {
        'ex_array_sum': {'algorithm': 'algorithm.duyet_mang_tuan_tu', 'bugs': ['bug.off_by_one', 'bug.array_out_of_bounds']},
        'ex_array_max': {'algorithm': 'algorithm.duyet_mang_tim_max', 'bugs': ['bug.off_by_one', 'bug.uninitialized_value']},
        'ex_array_reverse': {'algorithm': 'algorithm.dao_nguoc_tai_cho', 'bugs': ['bug.off_by_one', 'bug.array_out_of_bounds']},
        'ex_loop_factorial': {'algorithm': 'algorithm.vong_lap_tich_luy', 'bugs': ['bug.off_by_one', 'bug.wrong_loop_condition']},
        'ex_loop_prime': {'algorithm': 'algorithm.kiem_tra_uoc_so', 'bugs': ['bug.wrong_loop_condition', 'bug.off_by_one']},
        'ex_loop_fibonacci': {'algorithm': 'algorithm.vong_lap_bo_nho_dem', 'bugs': ['bug.off_by_one', 'bug.uninitialized_value']},
        'ex_rec_factorial': {'algorithm': 'algorithm.de_quy_tuyen_tinh', 'bugs': ['bug.no_recursive_progress', 'bug.missing_return']},
        'ex_rec_fibonacci': {'algorithm': 'algorithm.de_quy_nhi_phan', 'bugs': ['bug.no_recursive_progress', 'bug.missing_return', 'bug.off_by_one']},
        'ex_rec_hanoi': {'algorithm': 'algorithm.de_quy_chia_de_tri', 'bugs': ['bug.no_recursive_progress', 'bug.wrong_loop_condition']},
        'ex_ds_linked_list': {'algorithm': 'algorithm.thao_tac_danh_sach_lien_ket', 'bugs': ['bug.null_dereference', 'bug.memory_leak', 'bug.dangling_pointer']},
        'ex_ds_stack_array': {'algorithm': 'algorithm.ngan_xep_lifo', 'bugs': ['bug.array_out_of_bounds', 'bug.off_by_one']},
        'ex_sort_bubble': {'algorithm': 'algorithm.bubble_sort', 'bugs': ['bug.off_by_one', 'bug.array_out_of_bounds', 'bug.wrong_loop_condition']},
        'ex_sort_selection': {'algorithm': 'algorithm.selection_sort', 'bugs': ['bug.off_by_one', 'bug.array_out_of_bounds']},
        'ex_sort_insertion': {'algorithm': 'algorithm.insertion_sort', 'bugs': ['bug.array_out_of_bounds', 'bug.off_by_one']},
        'ex_search_linear': {'algorithm': 'algorithm.tim_kiem_tuyen_tinh', 'bugs': ['bug.off_by_one', 'bug.wrong_loop_condition']},
        'ex_search_binary': {'algorithm': 'algorithm.tim_kiem_nhi_phan', 'bugs': ['bug.off_by_one', 'bug.wrong_loop_condition', 'bug.infinite_loop']},
    }

    def match_rules(self, evidence_ids: List[str], concept_ids: List[str]) -> List[RuleHit]:
        hits: List[RuleHit] = []
        for evidence_id in evidence_ids:
            for rule_id, bug_ids, confidence in self.RULES.get(evidence_id, []):
                hits.append(RuleHit(rule_id, bug_ids, [evidence_id], concept_ids[:4], confidence))
        return hits

    def match_problem_rules(self, problem_id: str) -> List[RuleHit]:
        info = self.PROBLEM_RULES.get(problem_id)
        if not info:
            return []
        return [
            RuleHit(
                rule_id=f'rule.problem.{info["algorithm"]}',
                bug_ids=info['bugs'],
                matched_evidence_ids=[],
                matched_concept_ids=[info['algorithm']],
                confidence=0.75,
            )
        ]

    def match_problems(self, statement: str, top_n: int = 3) -> List[ProblemKnowledge]:
        return find_matching_problems(statement, top_n)

    def select_explanation(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> Optional[ExplanationSelection]:
        return ExplanationSelection(
            template_id=f'expl.auto.{bug_id}',
            name=f'Explanation for {bug_id}',
            steps=[
                ExplanationStep('LocateEvidence', 'Locate the statement that produced the strongest diagnostic evidence.', 'locate'),
                ExplanationStep('ExplainSemanticMismatch', 'Explain how the observed behavior conflicts with the problem requirement.', 'concept'),
                ExplanationStep('ConnectRepair', 'Connect the diagnosis to the smallest safe source-code repair.', 'repair'),
            ],
        )

    def select_repair_plan(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> Optional[RepairPlanSelection]:
        plan_by_bug = {
            'bug.skipped_first_element': ('repair.include_first_element', 'IncludeFirstElement', ['Check whether the computation includes the element at index 0.', 'When indexing directly, start at index 0.', 'Try an input with one element.']),
            'bug.off_by_one': ('repair.boundary_validation', 'BoundaryValidation', ['Inspect the loop boundary and decide whether the upper bound should be exclusive.', 'Verify the valid index range for the accessed sequence.', 'Change the smallest condition or index expression and rerun the boundary test.']),
            'bug.array_out_of_bounds': ('repair.boundary_validation', 'BoundaryValidation', ['Locate the index expression that can exceed the sequence range.', 'Constrain the index to the valid range.', 'Rerun the smallest failing boundary case.']),
            'bug.vector_out_of_range': ('repair.boundary_validation', 'BoundaryValidation', ['Locate the vector access.', 'Verify size-based boundaries.', 'Use a safe boundary condition and rerun tests.']),
            'bug.null_dereference': ('repair.pointer_safety', 'PointerSafetyRepair', ['Locate the dereference.', 'Trace assignments to determine whether null is possible.', 'Add a guard or redesign ownership before dereference.']),
            'bug.use_after_free': ('repair.resource_lifecycle', 'ResourceLifecycleRepair', ['Trace the release operation.', 'Locate later access through the released handle.', 'Remove the later access or transfer ownership safely.']),
            'bug.memory_leak': ('repair.resource_lifecycle', 'ResourceLifecycleRepair', ['Locate the allocation site.', 'Find all exit paths from the owner scope.', 'Release exactly once or replace manual ownership with RAII.']),
            'bug.missing_return': ('repair.control_flow_completion', 'ControlFlowCompletionRepair', ['Find the non-void function path with no return.', 'Choose the correct value for that path.', 'Add the return without changing unrelated logic.']),
            'bug.no_recursive_progress': ('repair.recursion_progress', 'RecursionProgressRepair', ['Locate the recursive call.', 'Verify the argument changes toward the base case.', 'Rewrite the recursive call to reduce the problem size.']),
            'bug.use_after_move': ('repair.move_semantic_safety', 'MoveSemanticSafetyRepair', ['Locate the move operation.', 'Find later reads of the moved-from object.', 'Reinitialize the object or avoid depending on its old value.']),
            'bug.missing_virtual_destructor': ('repair.polymorphic_lifetime', 'PolymorphicLifetimeRepair', ['Locate deletion through a base pointer.', 'Check whether the base class is polymorphic.', 'Add a virtual destructor to the base class.']),
            'bug.format_specifier_mismatch': ('repair.format_type_safety', 'FormatTypeSafetyRepair', ['Locate the formatting call.', 'Match each placeholder to its argument type.', 'Correct the specifier or use type-safe formatting.']),
            'bug.wrong_loop_condition': ('repair.loop_condition', 'LoopConditionRepair', ['Identify the loop condition that causes incorrect iteration.', 'Determine the correct bound, comparator, or update.', 'Fix the condition and verify with test cases.']),
            'bug.infinite_loop': ('repair.infinite_loop', 'InfiniteLoopRepair', ['Locate the loop that does not terminate.', 'Check whether the loop variable is updated correctly.', 'Add or fix the update statement inside the loop.']),
            'bug.uninitialized_value': ('repair.initialize_variable', 'InitializeVariableRepair', ['Locate the variable read before initialization.', 'Assign a default value at declaration.', 'Verify the value is correct for all code paths.']),
            'bug.compile_error': ('repair.fix_syntax', 'FixSyntaxRepair', ['Read the compiler error message.', 'Fix the reported line.', 'Recompile and verify.']),
        }
        plan = plan_by_bug.get(bug_id)
        if not plan:
            return None
        plan_id, name, descriptions = plan
        steps = [RepairStep(f'step.auto.{idx}', f'Step{idx}', description, idx) for idx, description in enumerate(descriptions, start=1)]
        return RepairPlanSelection(plan_id, name, steps)


class Neo4jGraphRepository(GraphRepository):
    def __init__(self, driver, database: str = 'neo4j'):
        self.driver = driver
        self.database = database

    def _session(self):
        return self.driver.session(database=self.database)

    def save_submission(self, student_id: str, submission: GraphSubmission) -> None:
        def write(tx):
            # Serialize mastery updates for the same student within this transaction.
            tx.run("""
                MERGE (student:Student {student_id: $student})
                SET student._write_lock = true
                REMOVE student._write_lock
                """, student=student_id).consume()
            key = scoped_id(student_id, submission.submission_id)
            if tx.run(
                "MATCH (s:Submission {submission_id: $key}) RETURN s", key=key,
            ).single():
                return
            tx.run("""
                MATCH (student:Student {student_id: $student})
                CREATE (student)-[:MADE]->(sub:Submission {
                    submission_id: $key, client_submission_id: $client_id,
                    status: $status, is_sample: $sample, submitted_at: datetime()
                })
                FOREACH (_ IN CASE WHEN $level IS NULL THEN [] ELSE [1] END |
                    MERGE (level:ScaffoldingLevel {level: $level})
                    MERGE (sub)-[:HAS_SCAFFOLDING]->(level)
                )
                """, student=student_id, key=key, client_id=submission.submission_id,
                status=submission.status, sample=submission.is_sample,
                level=submission.scaffolding_level).consume()
            if submission.problem_id is not None:
                tx.run("""
                    MATCH (sub:Submission {submission_id: $key}), (problem:Problem {id: $problem})
                    MERGE (sub)-[:FOR_PROBLEM]->(problem)
                    """, key=key, problem=submission.problem_id).consume()
            tx.run("""
                MATCH (sub:Submission {submission_id: $key})
                UNWIND $bugs AS entry
                MATCH (bug:ProgrammingBug {id: entry[0]})
                MERGE (sub)-[link:EXHIBITS]->(bug)
                SET link.confidence = entry[1]
                """, key=key, bugs=[list(bug) for bug in submission.bugs]).consume()
            concepts = tx.run("""
                MATCH (sub:Submission {submission_id: $key})
                UNWIND $concepts AS id
                MATCH (concept:ProgrammingConcept {id: id})
                MERGE (sub)-[:ASSESSES]->(concept)
                RETURN DISTINCT concept.id AS id
                """, key=key, concepts=list(submission.concept_ids)).data()
            if submission.mastery_passed is None:
                return
            for row in concepts:
                concept_id = row["id"]
                mastery_id = scoped_id(student_id, concept_id)
                prior = tx.run("""
                    MATCH (m:MasteryEstimate {mastery_id: $key})
                    RETURN m.score AS score, m.attempts AS attempts
                    """, key=mastery_id).single()
                score = round(calculate_mastery(prior["score"] if prior else 0.5,
                                                passed=submission.mastery_passed), 2)
                self._write_mastery(tx, student_id, ConceptMastery(
                    concept_id, score, (prior["attempts"] if prior else 0) + 1,
                ))

        with self._session() as session:
            session.execute_write(write)

    @staticmethod
    def _write_mastery(tx, student_id: str, mastery: ConceptMastery) -> None:
        tx.run("""
            MATCH (concept:ProgrammingConcept {id: $concept_id})
            MERGE (student:Student {student_id: $student})
            SET student._write_lock = true
            REMOVE student._write_lock
            MERGE (m:MasteryEstimate {mastery_id: $key})
            SET m.score = $score, m.attempts = $attempts
            MERGE (student)-[:HAS_MASTERY]->(m)
            MERGE (m)-[:FOR_CONCEPT]->(concept)
            """, student=student_id, key=scoped_id(student_id, mastery.concept_id),
            **asdict(mastery)).consume()

    def upsert_concept_mastery(self, student_id: str, mastery: ConceptMastery) -> None:
        with self._session() as session:
            session.execute_write(self._write_mastery, student_id, mastery)

    def get_student_profile(self, student_id: str) -> StudentProfile | None:
        with self._session() as session:
            row = session.run("""
                MATCH (student:Student {student_id: $student})
                OPTIONAL MATCH (student)-[:MADE]->(sub:Submission)
                WITH student, count(sub) AS total
                OPTIONAL MATCH (student)-[:HAS_MASTERY]->(m:MasteryEstimate)-[:FOR_CONCEPT]->(c:ProgrammingConcept)
                RETURN total, collect(CASE WHEN m IS NOT NULL THEN
                    {concept_id: c.id, score: m.score, attempts: m.attempts} END) AS mastery
                """, student=student_id).single()
        if row is None:
            return None
        mastery = {item["concept_id"]: ConceptMastery(**item) for item in row["mastery"]}
        return StudentProfile(student_id, row["total"], mastery)

    def get_learning_subgraph(
        self, evidence_ids: list[str], concept_ids: list[str], bug_ids: list[str], limit: int = 30,
    ) -> KGContext:
        anchors = graph_anchors(evidence_ids, concept_ids, bug_ids)
        if not anchors or limit <= 0:
            return KGContext()
        query = """
            UNWIND $anchors AS id
            MATCH (anchor {id: id})
            OPTIONAL MATCH (anchor)-[link]-(neighbor)
            WHERE type(link) IN $relations AND neighbor.id IS NOT NULL
            OPTIONAL MATCH (neighbor)-[next]->(related)
            WHERE related.id IS NOT NULL AND (
                (type(link) = 'USES_EVIDENCE' AND anchor:EvidencePattern AND type(next) IN $rule_hop)
                OR (type(link) = 'REMEDIATED_BY' AND anchor:ProgrammingBug AND type(next) IN $plan_hop)
            )
            RETURN DISTINCT anchor, link, neighbor, next, related
            """
        nodes: dict[str, KGNode] = {}
        edges: set[KGEdge] = set()
        with self._session() as session:
            for row in session.run(query, anchors=anchors, relations=list(RELATIONS),
                                   rule_hop=SECOND_HOP["USES_EVIDENCE"], plan_hop=SECOND_HOP["REMEDIATED_BY"]):
                for key in ("anchor", "neighbor", "related"):
                    node = row[key]
                    if node is not None:
                        node_id = node["id"]
                        kind = "ProgrammingConcept" if "ProgrammingConcept" in node.labels else min(node.labels)
                        nodes[node_id] = KGNode(node_id, node.get("name") or node_id, kind, node_id)
                for key in ("link", "next"):
                    link = row[key]
                    if link is not None:
                        edges.add(KGEdge(link.start_node["id"], link.end_node["id"], link.type))
        return project_graph(anchors, nodes, edges, limit)

    def match_rules(self, evidence_ids: List[str], concept_ids: List[str]) -> List[RuleHit]:
        query = """
        MATCH (r:DiagnosticRule)-[:USES_EVIDENCE]->(e:EvidencePattern)
        WHERE e.id IN $evidence_ids
        MATCH (r)-[:DETECTS_BUG]->(b:ProgrammingBug)
        OPTIONAL MATCH (r)-[:APPLIES_TO_CONCEPT]->(c:ProgrammingConcept)
        WHERE c.id IN $concept_ids
        RETURN r.id AS rule_id,
               collect(DISTINCT b.id) AS bug_ids,
               collect(DISTINCT e.id) AS evidence_ids,
               collect(DISTINCT c.id) AS concept_ids,
               coalesce(r.confidenceBase, 0.7) AS confidence
        """
        with self._session() as session:
            records = session.run(query, evidence_ids=evidence_ids, concept_ids=concept_ids)
            hits = [RuleHit(record['rule_id'], list(record['bug_ids']), list(record['evidence_ids']), list(record['concept_ids']), float(record['confidence'])) for record in records]
        # Range diagnostics also work with databases seeded before these rules were introduced.
        local_evidence = {
            "ev.array.index.skips_first", "ev.loop.boundary.array_range",
            "ev.loop.boundary.vector_range", "ev.loop.boundary.task_range",
        }
        matched = {evidence_id for hit in hits for evidence_id in hit.matched_evidence_ids}
        missing = [evidence_id for evidence_id in evidence_ids if evidence_id in local_evidence - matched]
        hits.extend(InMemoryGraphRepository().match_rules(missing, concept_ids))
        return hits

    def match_problem_rules(self, problem_id: str) -> List[RuleHit]:
        query = """
        MATCH (p {id: $problem_id})
        OPTIONAL MATCH (p)-[algorithm_rel]->(algo)
        WHERE type(algorithm_rel) = 'HAS_ALGORITHM'
        WITH p, head(collect(DISTINCT algo.id)) AS algorithm_id
        OPTIONAL MATCH (p)-[bug_rel]->(bug)
        WHERE type(bug_rel) = 'HAS_COMMON_BUG'
        RETURN algorithm_id AS algorithm_id,
               [bug_id IN collect(DISTINCT bug.id) WHERE bug_id IS NOT NULL] AS bug_ids
        """
        with self._session() as session:
            record = session.run(query, problem_id=problem_id).single()
        if record and record['algorithm_id']:
            algorithm_id = record['algorithm_id']
            bug_ids = list(record['bug_ids'] or [])
            if bug_ids:
                return [RuleHit(f'rule.problem.{algorithm_id}', bug_ids, [], [algorithm_id], 0.75)]
        info = InMemoryGraphRepository.PROBLEM_RULES.get(problem_id)
        if not info:
            return []
        return [RuleHit(f'rule.problem.{info["algorithm"]}', list(info['bugs']), [], [info['algorithm']], 0.75)]

    def select_explanation(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> Optional[ExplanationSelection]:
        query = """
        MATCH (t:ExplanationTemplate)-[:EXPLAINS_BUG]->(:ProgrammingBug {id: $bug_id})
        OPTIONAL MATCH (t)-[:TRIGGERED_BY_RULE]->(r:DiagnosticRule)
        WHERE r.id IN $rule_ids
        OPTIONAL MATCH (t)-[:CONSISTS_OF_STEP]->(s:ExplanationStep)
        RETURN t.id AS template_id, t.name AS name,
               collect(DISTINCT {name: s.name, text: s.text, kind: s.stepKind}) AS steps,
               count(DISTINCT r) AS matched_rules
        ORDER BY matched_rules DESC
        LIMIT 1
        """
        with self._session() as session:
            record = session.run(query, bug_id=bug_id, rule_ids=rule_ids).single()
            if not record:
                return None
            steps = [ExplanationStep(x['name'] or 'Step', x['text'] or '', x['kind'] or 'repair') for x in record['steps'] if x.get('text')]
            return ExplanationSelection(record['template_id'], record['name'], steps)

    def select_repair_plan(self, bug_id: str, rule_ids: List[str], concept_ids: List[str]) -> Optional[RepairPlanSelection]:
        query = """
        MATCH (p:RepairPlan)-[:REPAIRS_BUG]->(:ProgrammingBug {id: $bug_id})
        OPTIONAL MATCH (p)-[cs:CONSISTS_OF_STEP]->(s:RepairStepTemplate)
        OPTIONAL MATCH (p)-[:USES_ACTION]->(a:RepairAction)
        OPTIONAL MATCH (p)-[:MUST_SATISFY]->(c:RepairConstraint)
        RETURN p.id AS plan_id, p.name AS name,
               collect(DISTINCT {id: s.id, name: s.name, description: s.description, order: coalesce(cs.order, s.defaultOrder)}) AS steps,
               collect(DISTINCT a.name) AS actions,
               collect(DISTINCT c.name) AS constraints
        LIMIT 1
        """
        with self._session() as session:
            record = session.run(query, bug_id=bug_id).single()
            if not record:
                return None
            steps = [RepairStep(x['id'], x['name'], x['description'], int(x['order'] or 999)) for x in record['steps'] if x.get('id')]
            return RepairPlanSelection(record['plan_id'], record['name'], steps, list(record['actions']), list(record['constraints']))
