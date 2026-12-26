import unittest
from tailoring.content_refinement_b239 import lead_detail_wording, compact_deployment_wording, representative_items, quality, representative_score
from tailoring.space_aware_marginal_b239g1 import activity
from tailoring.technical_evidence_linking_p3c2c1 import evaluate
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result

LEAD="Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."
DETAIL="Developed a full-stack IT service request tracker with JWT authentication, role-based access control, request workflows, comments, and admin-only internal notes."
DEPLOY="Containerized frontend and backend services with Docker, serving the production-style React application through Nginx; deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes, persistent storage, and Alembic migrations."
RAG="Built an end-to-end Python and Streamlit RAG assistant for PDF, TXT, and Markdown Q&A, generating source-grounded answers from retrieved document context."
SQLITE="Added SQLite-backed session history to persist document-specific questions, answers, and chat logs across user interactions."
def meta(t): return {"bullet_text":t,"supported_requirement_ids":["backend"]}
class ContentTests(unittest.TestCase):
    def test_compact_lead(self):
        self.assertEqual(lead_detail_wording(LEAD,DETAIL),"Developed JWT authentication, role-based access control, request workflows, comments, and admin-only internal notes.")
        self.assertIsNone(lead_detail_wording(LEAD,DETAIL.replace("tracker","different portal")))
    def test_compact_deploy(self):
        out=compact_deployment_wording(DEPLOY)
        self.assertEqual(out.count("Docker"),1)
        for term in ("Nginx","Kubernetes","Traefik Ingress","Alembic migrations","persistent storage","health/readiness probes"):
            self.assertIn(term,out)
        self.assertIsNone(compact_deployment_wording(DEPLOY.replace("using Docker and Kubernetes","using another Docker and Kubernetes")))
    def test_rag_exchange(self):
        row={"title":"Document RAG Q&A Assistant","draft_bullets":[SQLITE]}
        incoming={"text":RAG,"metadata":meta(RAG),"admission":"eligible","sources":["library"]}
        self.assertEqual(representative_items(row,[incoming],{SQLITE:meta(SQLITE)},set(),set()),[incoming])
        self.assertFalse(representative_items(row,[incoming],{SQLITE:meta(SQLITE)},{SQLITE},set()))
        self.assertFalse(representative_items(row,[incoming],{SQLITE:meta(SQLITE)},set(),{SQLITE}))
        self.assertFalse(representative_items(row,[incoming],{SQLITE:{**meta(SQLITE),"protect_during_fitting":True}},set(),set()))
        self.assertFalse(representative_items(row,[{**incoming,"metadata":{"bullet_text":RAG,"supported_requirement_ids":[]}}],{SQLITE:meta(SQLITE)},set(),set()))
    def test_skill_relevance(self):
        p={"recommended_projects":[{"title":"Game","draft_bullets":["Built a game."],"resume_header_tools":["Lua","ImGui","Python"]}]}
        a={"canonical_requirements":[{"requirement_id":"python-development","text":"Python development","score_eligible":True,"evidence_eligible":True}]}
        old={"skill_lines":[{"category":"Technical Skills","items":["Lua","ImGui","audio systems","UI implementation","game systems"]}]}
        # Build the relevant item through the production evidence/ranking path:
        # Profile & Evidence authenticates Python and the canonical JD match.
        new=build_deterministic_skills_result(
            raw_result={},
            resume_profile={"skills":{"languages":["Python"]}},
            evidence_items=[],
            stable_analysis=a,
        )
        self.assertEqual(new["deterministic_skill_ranking"][0]["skill_sources"],["resume.languages"])
        self.assertGreater(quality(p,new,a),quality(p,old,a))
        self.assertLess(quality(p,{"skill_lines":[]},a),quality(p,new,a))
    def test_rls_and_context(self):
        self.assertIn("authorization",activity("Implemented Row-Level Security policies for database-backed ticket access."))
        self.assertNotIn("authorization",activity("Created automated tests covering RLS policies."))
        self.assertEqual(evaluate({"text":"Min 1-2 years of full stack web app development experience"},DETAIL)[0],"transferable")
