CREATE CONSTRAINT student_id_unique IF NOT EXISTS
FOR (s:Student) REQUIRE s.student_id IS UNIQUE;
CREATE CONSTRAINT submission_id_unique IF NOT EXISTS
FOR (s:Submission) REQUIRE s.submission_id IS UNIQUE;
CREATE CONSTRAINT mastery_id_unique IF NOT EXISTS
FOR (m:MasteryEstimate) REQUIRE m.mastery_id IS UNIQUE;
CREATE CONSTRAINT scaffolding_level_unique IF NOT EXISTS
FOR (level:ScaffoldingLevel) REQUIRE level.level IS UNIQUE;

// Algorithms already in the exercise ontology are the concepts assessed by sample submissions.
MATCH (:Problem)-[:HAS_ALGORITHM]->(algorithm:Algorithm)
SET algorithm:ProgrammingConcept;

// Reuse existing repair and remediation plans as pedagogical actions.
MATCH (plan:RepairPlan)-[:REPAIRS_BUG]->(bug:ProgrammingBug)
MERGE (bug)-[:REMEDIATED_BY]->(plan);

MATCH (bug:ProgrammingBug)<-[:EXPLAINS_BUG]-(template:ExplanationTemplate)
      -[:RECOMMENDS_PLAN]->(plan:RemediationPlan)
MERGE (bug)-[:REMEDIATED_BY]->(plan);

MATCH (plan)<-[:REMEDIATED_BY]-(:ProgrammingBug)<-[:HAS_COMMON_BUG]-(problem:Problem)
MERGE (plan)-[:RECOMMENDS]->(problem);

UNWIND range(1, 4) AS level
MERGE (:ScaffoldingLevel {level: level});

UNWIND [
    {student: 'demo.beginner', id: 'demo.beginner.1', problem: 'ex_array_sum',
     status: 'wrong_output', bug: 'bug.off_by_one', confidence: 0.95, level: 3},
    {student: 'demo.beginner', id: 'demo.beginner.2', problem: 'ex_array_max',
     status: 'wrong_output', bug: 'bug.uninitialized_value', confidence: 0.90, level: 4},
    {student: 'demo.proficient', id: 'demo.proficient.1', problem: 'ex_array_sum',
     status: 'passed', bug: null, confidence: null, level: 1}
] AS row
MATCH (problem:Problem {id: row.problem})-[:HAS_ALGORITHM]->(concept:ProgrammingConcept)
MATCH (level:ScaffoldingLevel {level: row.level})
MERGE (student:Student {student_id: row.student})
SET student.demo = true
MERGE (sub:Submission {submission_id: row.id})
ON CREATE SET sub.status = row.status, sub.is_sample = true, sub.submitted_at = datetime()
MERGE (student)-[:MADE]->(sub)
MERGE (sub)-[:FOR_PROBLEM]->(problem)
MERGE (sub)-[:ASSESSES]->(concept)
MERGE (sub)-[:HAS_SCAFFOLDING]->(level)
WITH sub, row
MATCH (bug:ProgrammingBug {id: row.bug})
MERGE (sub)-[link:EXHIBITS]->(bug)
SET link.confidence = row.confidence;

UNWIND [
    {student: 'demo.beginner', problem: 'ex_array_sum', score: 0.30, attempts: 1},
    {student: 'demo.beginner', problem: 'ex_array_max', score: 0.24, attempts: 1},
    {student: 'demo.proficient', problem: 'ex_array_sum', score: 0.90, attempts: 1}
] AS row
MATCH (student:Student {student_id: row.student})
MATCH (:Problem {id: row.problem})-[:HAS_ALGORITHM]->(concept:ProgrammingConcept)
MERGE (m:MasteryEstimate {mastery_id: row.student + ':' + concept.id})
ON CREATE SET m.score = row.score, m.attempts = row.attempts
MERGE (student)-[:HAS_MASTERY]->(m)
MERGE (m)-[:FOR_CONCEPT]->(concept);
