import unittest
from copy import deepcopy
from tailoring.technical_metadata_refresh_p3c2c2 import refresh_bullet, refresh_projects, scope_rows

DURATION={"requirement_id":"duration","text":"Min 1-2 years of full stack web app development experience","importance":"core"}
TEST={"requirement_id":"testing","text":"Hands-on experience with test automation and CI/CD workflow","importance":"core"}
AGILE={"requirement_id":"agile","text":"Experience with software development practices using Agile SCRUM or Kanban methodology","importance":"core"}
TEST_TEXT="Created automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation."
DEV="Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."
CI="Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions; added Prometheus metrics, alerts, and Grafana dashboards."
ANALYSIS={"canonical_requirements":[DURATION,TEST,AGILE]}

def old(text,i=0):
    return {"bullet_index":i,"bullet_text":text,"supported_requirement_ids":["duration"],
            "protected_requirement_ids":[],"evidence_value":36.,"unique_required_core_count":0,
            "protect_during_fitting":False,"evidence_priority":7}
class RefreshTests(unittest.TestCase):
    def test_actual_testing_bullet(self):
        meta=refresh_bullet(TEST_TEXT,old(TEST_TEXT),scope_rows(ANALYSIS))
        self.assertEqual(meta["supported_requirement_ids"],["testing"])
        self.assertEqual(meta["evidence_value"],19.8)
        self.assertEqual(meta["technical_metadata_refresh"]["links"]["testing"]["label"],"transferable")
        self.assertEqual(meta["technical_metadata_refresh"]["removed_stale_ids"],["duration"])
    def test_implementation_not_duration_direct(self):
        m=refresh_bullet(DEV,old(DEV),scope_rows(ANALYSIS))
        self.assertEqual(m["technical_metadata_refresh"]["links"]["duration"]["label"],"transferable")
        self.assertEqual(m["evidence_value"],19.8)
    def test_no_agile_or_duration_from_ci(self):
        m=refresh_bullet(CI,old(CI),scope_rows(ANALYSIS))
        self.assertEqual(m["supported_requirement_ids"],["testing"])
    def test_working_copy_only_and_protection(self):
        m=old(TEST_TEXT); m["protect_during_fitting"]=True
        projects={"recommended_projects":[{"draft_bullets":[TEST_TEXT,DEV],"bullet_evidence_priorities":[m,old(DEV,1)]}]}
        prior=deepcopy(projects)
        out=refresh_projects(projects,ANALYSIS)
        self.assertEqual(projects,prior)
        self.assertEqual(out["recommended_projects"][0]["bullet_evidence_priorities"][0]["protected_requirement_ids"],["testing"])
        self.assertTrue(out["recommended_projects"][0]["bullet_evidence_priorities"][0]["protect_during_fitting"])
    def test_unrelated_links_and_idempotence(self):
        m=old(TEST_TEXT); m.update(supported_requirement_ids=["duration","other"],protected_requirement_ids=["other"],evidence_value=48.)
        prior=[{"requirement_id":"duration","coverage_points":36.}]
        first=refresh_bullet(TEST_TEXT,m,scope_rows(ANALYSIS),prior)
        second=refresh_bullet(TEST_TEXT,first,scope_rows(ANALYSIS),prior)
        self.assertEqual(first["evidence_value"],31.8)
        self.assertEqual(first["evidence_value"],second["evidence_value"])
        self.assertIn("other",first["protected_requirement_ids"])
    def test_malformed_metadata_not_authorized(self):
        p={"recommended_projects":[{"draft_bullets":[TEST_TEXT],"bullet_evidence_priorities":[]}]}
        self.assertEqual(refresh_projects(p,ANALYSIS),p)
    def test_ineligible_scope(self):
        self.assertEqual(scope_rows({"canonical_requirements":[dict(TEST,score_eligible=False)]}),{})

    def test_rewritten_literal_reuses_coherent_residual(self):
        m=old(TEST_TEXT)
        m.update(supported_requirement_ids=["duration","other"], evidence_value=48.)
        prior=[{"requirement_id":"duration","coverage_points":36.}]
        first=refresh_bullet(TEST_TEXT,m,scope_rows(ANALYSIS),prior)
        changed=refresh_bullet("Documented project notes.",first,scope_rows(ANALYSIS))
        self.assertEqual(changed["evidence_value"],12.)
        self.assertEqual(changed["supported_requirement_ids"],["other"])
        self.assertEqual(changed["technical_metadata_refresh"]["literal_text"],"Documented project notes.")
        self.assertEqual(refresh_bullet("Documented project notes.",changed,scope_rows(ANALYSIS))["evidence_value"],12.)
