import unittest
from tailoring.technical_evidence_linking_p3c2c1 import evaluate, project_witness, link_value

TEST = {"text":"Hands-on experience with test automation and CI/CD workflow"}
DURATION = {"text":"Min 1-2 years of full stack web app development experience"}
AGILE = {"text":"Experience with software development practices using Agile SCRUM or Kanban methodology"}
TEST_BULLET = "Created automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation."
CI_BULLET = "Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions; added Prometheus metrics, alerts, and Grafana dashboards."
DEPLOY = "Containerized and deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes, persistent storage, and Alembic migrations."
BUILD = "Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."

class TechnicalLinkTests(unittest.TestCase):
    def test_testing_is_partial_not_duration_or_agile(self):
        self.assertEqual(evaluate(TEST,TEST_BULLET)[0],"transferable")
        self.assertEqual(evaluate(DURATION,TEST_BULLET)[0],"none")
        self.assertEqual(evaluate(AGILE,TEST_BULLET)[0],"none")
    def test_fullstack_requires_actual_implementation(self):
        self.assertEqual(evaluate(DURATION,BUILD)[0],"transferable")
        self.assertEqual(evaluate(DURATION,DEPLOY)[0],"none")
        self.assertEqual(evaluate(DURATION,CI_BULLET)[0],"none")
    def test_ci_and_testing_are_distinct_from_agile(self):
        self.assertEqual(evaluate(TEST,CI_BULLET)[0],"direct")
        self.assertEqual(evaluate(AGILE,CI_BULLET)[0],"none")
        self.assertEqual(evaluate(TEST,"Configured GitHub Actions build pipelines.")[0],"transferable")
    def test_agile_explicit_and_negative(self):
        self.assertEqual(evaluate(AGILE,"Participated in Scrum sprint planning and retrospectives.")[0],"transferable")
        self.assertEqual(evaluate(AGILE,"Used React and FastAPI to build software.")[0],"none")
        self.assertEqual(evaluate(TEST,"Planned to create automated frontend tests.")[0],"none")
        self.assertEqual(evaluate(TEST,"CI/CD and automated testing",experience=False)[0],"none")
    def test_unrelated_and_additional_scope(self):
        self.assertIsNone(evaluate({"text":"Python programming"},TEST_BULLET))
        self.assertIsNone(evaluate({"text":"Test automation and CI/CD workflow and security governance"},TEST_BULLET))
    def test_project_witness_uses_literal_source_and_points(self):
        records=[{"source":"resume","kind":"bullet","text":TEST_BULLET,"evidence_id":"1"},
                 {"source":"evidence_library","kind":"bullet","text":CI_BULLET,"evidence_id":"2"},
                 {"source":"generated","kind":"bullet","text":BUILD,"evidence_id":"3"}]
        self.assertEqual(project_witness(TEST,records)[2]["evidence_id"],"2")
        self.assertEqual(project_witness(DURATION,records)[0],"none")
        self.assertEqual(link_value({"requirement_text":TEST["text"],"match_label":"direct"},TEST_BULLET),.55)

class IntegrationTests(unittest.TestCase):
    def test_actual_priority_builder_rejects_mislinked_testing(self):
        from tailoring.stable_tailoring_ranking import build_bullet_evidence_priorities
        matches = [
            {"requirement_id":"duration","requirement_text":DURATION["text"],"match_label":"transferable","importance":"core","coverage_points":20},
            {"requirement_id":"testing","requirement_text":TEST["text"],"match_label":"direct","importance":"core","coverage_points":36},
            {"requirement_id":"agile","requirement_text":AGILE["text"],"match_label":"direct","importance":"core","coverage_points":36},
        ]
        result = build_bullet_evidence_priorities(bullets=[TEST_BULLET,BUILD,DEPLOY,CI_BULLET],ranking_row={"requirement_matches":matches})
        self.assertEqual(result[0]["supported_requirement_ids"],["testing"])
        self.assertEqual(result[1]["supported_requirement_ids"],["duration"])
        self.assertEqual(result[2]["supported_requirement_ids"],[])
        self.assertEqual(result[3]["supported_requirement_ids"],["testing"])
        self.assertLess(result[0]["evidence_value"],result[3]["evidence_value"])

if __name__=="__main__": unittest.main()
