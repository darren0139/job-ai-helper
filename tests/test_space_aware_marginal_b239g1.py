import unittest
from copy import deepcopy
from tailoring.space_aware_marginal_b239g1 import activity, scope, quality, delta, donor_allowed, variants
from tailoring.candidate_quality_b241b_b239g import pick_wave

LEAD="Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."
CI="Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions; added Prometheus metrics, alerts, and Grafana dashboards."
DEPLOY="Containerized frontend and backend services with Docker, serving the production-style React application through Nginx; deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes, persistent storage, and Alembic migrations."
MIGRATION="Implemented Alembic migrations for version-controlled PostgreSQL schema changes and automated migrations before startup across Docker Compose, Kubernetes, and Render."
DUP="Created Kubernetes Deployments for frontend, backend, Prometheus, and Grafana, plus a PostgreSQL StatefulSet with persistent storage."
TEST="Created automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation."
AUTH="Implemented JWT-based registration, login, and protected sessions, securing authenticated access across the React frontend and FastAPI backend."
ANALYSIS={"canonical_requirements":[
    {"requirement_id":"test","importance":"core","text":"Hands-on experience with test automation and CI/CD workflow","match_label":"direct"},
    {"requirement_id":"web","importance":"core","text":"Min 1-2 years of full stack web app development experience","match_label":"transferable"},
    {"requirement_id":"docker","importance":"preferred","text":"Hands-on experience with Docker and Kubernetes is preferred","match_label":"transferable"},
    {"requirement_id":"db","importance":"core","text":"Hands-on experience with back-end technologies/framework such as Python, Node, Express and SQL/NoSQL Database","match_label":"transferable"},
]}

def metadata(t,i=0,protect=False,ids=()):
    return {"bullet_text":t,"bullet_index":i,"supported_requirement_ids":list(ids),
            "protected_requirement_ids":[],"protect_during_fitting":protect,
            "unique_required_core_count":0,"evidence_value":0}
def row(title,texts,protected=(),ids=None):
    return {"title":title,"draft_bullets":list(texts),"bullet_evidence_priorities":[
        metadata(t,i,t in protected,(ids or {}).get(t,())) for i,t in enumerate(texts)]}
def meta(r):
    ts=r["draft_bullets"]; ms=r["bullet_evidence_priorities"]
    if len(ts)!=len(ms) or any(m["bullet_text"]!=t or m["bullet_index"]!=i for i,(t,m) in enumerate(zip(ts,ms))):return None
    return dict(zip(ts,ms))
def remap(p,rows,pos,metadata,texts,records):
    p=deepcopy(p)
    r=p["recommended_projects"][pos]
    r["draft_bullets"]=list(texts)
    r["bullet_evidence_priorities"]=[{**metadata[t],"bullet_index":i} for i,t in enumerate(texts)]
    return p
def cost(p,s,h):
    return sum((len(t)+105)//106 for r in p["recommended_projects"] for t in r["draft_bullets"])
def item(t,title="Project",**kw):
    return {"text":t,"sources":["library"],"admission":"eligible","current_project":title,"metadata":metadata(t),"hits":[],**kw}

class MarginalTests(unittest.TestCase):
    def setUp(self):
        r=row("Project",[LEAD,CI,DEPLOY,MIGRATION,DUP],protected=[LEAD,CI,DEPLOY])
        r["b234_consolidation_trials"]=[{"retained":DEPLOY,"sources":["old one","old two"]}]
        self.p={"recommended_projects":[r]}
        self.active=scope(ANALYSIS)
    def propose(self,items=None,donors=None,p=None,witnesses=None):
        return variants(projects=self.p if p is None else p,skills={},header="inline",
                        admission={"bullets":[item(TEST),item(AUTH)] if items is None else items},
                        allowed_donors=[(0,DUP),(0,MIGRATION)] if donors is None else donors,
                        active=self.active,witnesses=set() if witnesses is None else witnesses,max_bullets=5,
                        geometry_cost=cost,meta_reader=meta,project_variant=remap,
                        title=lambda r:r["title"],same_achievement=lambda a,b:a==b)
    def test_actual_testing_distinct_from_ci_and_security(self):
        self.assertIn("test_authorship",activity(TEST))
        self.assertNotIn("test_authorship",activity(CI))
        self.assertNotIn("authentication",activity(TEST))
        self.assertNotIn("authorization",activity(TEST))
        self.assertIn("authentication",activity(AUTH))
        self.assertNotIn("authentication",activity("Learned about JWT authentication."))
    def test_exact_app25_reinvestment_candidate(self):
        before=deepcopy(self.p)
        moves=self.propose()
        choices=[m for m in moves if m["item"]["text"]==TEST and m["donor"]==(0,DUP)]
        self.assertTrue(choices,moves)
        c=choices[0]
        self.assertLessEqual(c["cost"],0)
        self.assertGreater(c["delta"][0],0)
        self.assertEqual(c["item"]["hits"],[])
        self.assertIn(DEPLOY,c["projects"]["recommended_projects"][0]["draft_bullets"])
        self.assertIn(MIGRATION,c["projects"]["recommended_projects"][0]["draft_bullets"])
        self.assertEqual(before,self.p)
    def test_source_and_metadata_authority(self):
        for field,value in [("sources",[]),("admission","user_excluded"),("current_project","Another"),("metadata",{"bullet_text":"unrelated"})]:
            i=item(TEST);i[field]=value
            self.assertEqual(self.propose([i]),[])
        self.assertEqual(self.propose([item("old one")]),[])
    def test_donor_protection_and_no_unique_requirement_loss(self):
        self.assertFalse(donor_allowed(self.p,0,LEAD,meta,set()))
        self.assertFalse(donor_allowed(self.p,0,DEPLOY,meta,set()))
        self.assertFalse(donor_allowed(self.p,0,DUP,meta,{DUP}))
        p=deepcopy(self.p);p["recommended_projects"][0]["bullet_evidence_priorities"][-1]["supported_requirement_ids"]=["unique"]
        self.assertFalse(donor_allowed(p,0,DUP,meta,set()))
        p=deepcopy(self.p);p["recommended_projects"][0]["bullet_evidence_priorities"][-1]["bullet_index"]=99
        self.assertFalse(donor_allowed(p,0,DUP,meta,set()))
    def test_unrelated_scope_and_no_reward_for_repeated_deployment(self):
        inactive=scope({"canonical_requirements":[{"importance":"core","text":"Accounting experience"}]})
        self.assertEqual(quality(self.p,inactive),(0,0))
        self.assertEqual(scope({"canonical_requirements":[{"importance":"core","text":"Automated tests","tailoring_eligible":False}]}),frozenset())
        p={"recommended_projects":[row("Project",[LEAD,CI,DEPLOY,MIGRATION])]}
        self.assertEqual(delta(p,self.p,self.active)[0],0)
        self.assertLess(delta(p,self.p,self.active)[1],0)
    def test_cross_project_swap_does_not_delete_project(self):
        p=deepcopy(self.p)
        p["recommended_projects"].append(row("Another",[LEAD,DUP]))
        moves=self.propose([item(TEST)],[(1,DUP)],p)
        # target is at max bullets; cannot add simply because another project has space.
        self.assertEqual(moves,[])
        p["recommended_projects"][0]=row("Project",[LEAD,CI,DEPLOY,MIGRATION],protected=[LEAD,CI,DEPLOY])
        moves=self.propose([item(TEST)],[(1,DUP)],p)
        self.assertTrue(any(m["donor"]==(1,DUP) for m in moves))
        self.assertTrue(all(len(m["projects"]["recommended_projects"])==2 for m in moves))
    def test_scheduling_distinct_move_and_exact_recovery_priority(self):
        move=next(m for m in self.propose() if m["item"]["text"]==TEST)
        neutral={"signature":"test","strategy":"merge_and_reinvest","projects":move["projects"],"gap_hits":[],"layout_line_estimate_delta":move["cost"],"b239b_method":"compact_marginal_reinvestment"}
        # A retrieval-only move with no actual additional scoped activity.
        duplicate={"signature":"dup","strategy":"merge_and_reinvest","projects":self.p,"gap_hits":[{"requirement_id":"docker","reason":"retrieval_signal","proposed_label":"direct","restores_base":False}],"layout_line_estimate_delta":0,"b239b_method":"old"}
        recovery={**duplicate,"signature":"recover","strategy":"exchange_bullet","gap_hits":[{"requirement_id":"web","reason":"literal_base_witness","proposed_label":"direct","restores_base":True}]}
        self.assertEqual(pick_wave([duplicate,neutral],1,[],ANALYSIS,current_projects=self.p)[0]["signature"],"test")
        self.assertEqual(pick_wave([duplicate,neutral,recovery],1,[],ANALYSIS,current_projects=self.p)[0]["signature"],"recover")

if __name__=="__main__":unittest.main()
