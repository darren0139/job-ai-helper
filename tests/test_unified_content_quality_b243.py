import unittest
from tailoring.unified_content_quality_b243 import audit,quality,regression,migration_compaction,representative,redundant_skill,initial_skill_order
from tailoring.content_refinement_b239 import lead_detail_wording,representative_items

LEAD="Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."
DETAIL="Developed a full-stack IT service request tracker with JWT authentication, role-based access control, request workflows, comments, and admin-only internal notes."
DEPLOY="Containerized and deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes, persistent storage, and Alembic migrations."
MIGRATION="Implemented Alembic migrations for version-controlled PostgreSQL schema changes and automated migrations before startup across Docker Compose, Kubernetes, and Render."
RAG="Built an end-to-end Python and Streamlit RAG assistant for PDF, TXT, and Markdown Q&A, generating source-grounded answers from retrieved document context."
SQLITE="Added SQLite-backed session history to persist document-specific questions, answers, and chat logs across user interactions."
TESTING="Created automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation."
SCOPE={"canonical_requirements":[{"text":"Python, React, Docker and Kubernetes development","score_eligible":True}]}
def project(ts):
    return {"recommended_projects":[{"title":"IT Service Request Tracker","draft_bullets":ts,"resume_header_tools":["Python","Lua","ImGui"]}]}
def skills(ts):
    return {"skill_lines":[{"items":ts}],"deterministic_skill_ranking":[{"skill":"Lua","jd_relevance":3,"selected_project_support":True,"matched_requirement_ids":[]}]}
class UnifiedTests(unittest.TestCase):
    def test_exact_migration_overlap(self):
        out=migration_compaction(DEPLOY,MIGRATION)
        self.assertEqual(out,"Containerized and deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes and persistent storage.")
        self.assertNotIn("Alembic",out)
        for term in ("Docker","Kubernetes","Traefik Ingress","health/readiness probes","persistent storage"):
            self.assertIn(term,out)
        self.assertIsNone(migration_compaction(DEPLOY,TESTING))
        self.assertIsNone(migration_compaction(DEPLOY,MIGRATION.replace("Implemented","Planned")))
        self.assertIsNone(migration_compaction(DEPLOY.replace("Alembic migrations","Alembic migration automation"),MIGRATION))
    def test_shared_claim_and_wording_audit(self):
        old=project([LEAD,DETAIL,DEPLOY,MIGRATION,TESTING])
        new=project([LEAD,lead_detail_wording(LEAD,DETAIL),migration_compaction(DEPLOY,MIGRATION),MIGRATION,TESTING])
        sk=skills(["Python","Lua","ImGui"])
        a=audit(old,sk,SCOPE); b=audit(new,sk,SCOPE)
        self.assertEqual({i["kind"] for i in a["issues"]},{"repeated_product_context","generic_migration_overlap"})
        self.assertFalse(b["issues"])
        self.assertGreater(quality(new,sk,SCOPE),quality(old,sk,SCOPE))
        self.assertFalse(regression(a["quality"],b["quality"]))
        self.assertTrue(regression(b["quality"],a["quality"]))
        self.assertIn(TESTING,new["recommended_projects"][0]["draft_bullets"])
    def test_skill_fallback_not_jd_match(self):
        row={"skill":"Lua","jd_relevance":3,"selected_project_support":True,"matched_requirement_ids":[]}
        self.assertTrue(redundant_skill("Lua",project([LEAD]),SCOPE,row))
        self.assertFalse(redundant_skill("Python",project([LEAD]),SCOPE,{}))
        self.assertFalse(redundant_skill("Lua",project([LEAD]),SCOPE,{**row,"matched_requirement_ids":["actual"]}))
        self.assertFalse(redundant_skill("Other",project([LEAD]),SCOPE,{}))
        self.assertFalse(redundant_skill("Lua",project([LEAD]),SCOPE,{**row,"jd_relevance":5}))
        self.assertFalse(redundant_skill("Lua",project([LEAD]),SCOPE,{**row,"b243_jd_relevance":2}))
        self.assertTrue(redundant_skill("Lua",project([LEAD]),SCOPE,{**row,"b243_jd_relevance":0}))
        self.assertGreater(initial_skill_order({"skill":"React","b243_jd_relevance":7}),initial_skill_order(row))
        self.assertEqual(quality(project([LEAD]),skills(["Python"]),SCOPE),quality(project([LEAD]),skills(["Python","Lua","ImGui"]),SCOPE))
    def test_general_project_representative(self):
        title="Inventory Tracking Portal"
        core="Built an inventory tracking portal for managing stock and item requests."
        detail="Implemented login for registered users."
        self.assertGreater(representative(title,core),representative(title,detail))
        self.assertGreater(representative("Document RAG Q&A Assistant",RAG),representative("Document RAG Q&A Assistant",SQLITE))
        self.assertEqual(representative(title,"Planned an inventory tracking portal."),0)
    def test_existing_representative_protection(self):
        row={"title":"Document RAG Q&A Assistant","draft_bullets":[SQLITE]}
        meta={SQLITE:{"bullet_text":SQLITE,"supported_requirement_ids":["backend"]}}
        item={"text":RAG,"metadata":{"bullet_text":RAG,"supported_requirement_ids":["backend"]},"sources":["library"],"admission":"eligible"}
        self.assertEqual(representative_items(row,[item],meta,set(),set()),[item])
        self.assertFalse(representative_items(row,[item],meta,{SQLITE},set()))
        self.assertFalse(representative_items(row,[item],meta,set(),{SQLITE}))
    def test_cross_project_scope(self):
        rows={"recommended_projects":[{"title":"Deployment","draft_bullets":[DEPLOY]},{"title":"Database","draft_bullets":[MIGRATION]}]}
        self.assertFalse(any(i["kind"]=="generic_migration_overlap" for i in audit(rows,skills([]),SCOPE)["issues"]))
