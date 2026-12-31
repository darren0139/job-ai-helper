import unittest
from copy import deepcopy
from tailoring.candidate_quality_b241b_b239g import deployment_wording,pick_wave,reinvest_items
A="Containerized frontend and backend services with Docker, serving the production-style React application through Nginx."
B="Containerized and deployed the application using Docker and Kubernetes with Traefik Ingress, health/readiness probes, persistent storage, and Alembic migrations."
TEST="Created automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation."
CI="Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions; added Prometheus metrics, alerts, and Grafana dashboards."
def proposal(key,strategy,rid="r",restore=False,**kw):
    return {"signature":key,"strategy":strategy,"gap_hits":[{"requirement_id":rid,"importance":"core","restores_base":restore,"reason":"retrieval_signal","proposed_label":"direct"}],**kw}
class QualityTests(unittest.TestCase):
    def test_family_diversity_under_same_hard_gap(self):
        slate=[proposal(str(i),"layout_and_project") for i in range(20)]+[proposal("x","exchange_bullet"),proposal("y","merge_and_reinvest")]
        before=deepcopy(slate)
        analysis={"canonical_requirements":[{"requirement_id":"r","importance":"core","match_label":"none"}]}
        wave=pick_wave(slate,3,[],analysis)
        self.assertEqual({x["strategy"] for x in wave},{"layout_and_project","exchange_bullet","merge_and_reinvest"})
        self.assertEqual(slate,before)
        self.assertEqual(wave,pick_wave(slate,3,[],analysis))
        self.assertIn(pick_wave(slate,1,slate[:10],analysis)[0]["strategy"],{"exchange_bullet","merge_and_reinvest"})
    def test_exact_recovery_precedes_diversity(self):
        analysis={"canonical_requirements":[{"requirement_id":"r","importance":"core","match_label":"none"}]}
        high=proposal("h","layout_and_project",restore=True)
        other=proposal("o","exchange_bullet")
        self.assertEqual(pick_wave([other,high],1,[high]*10,analysis),[high])
    def test_literal_deployment_fusion(self):
        merged=deployment_wording(A,B)
        self.assertTrue(merged)
        self.assertEqual(merged,deployment_wording(B,A))
        self.assertIn(A[:-1],merged)
        self.assertIn(B.replace("Containerized and deployed","deployed"),merged)
        self.assertLess(len(merged),len(A)+len(B))
        self.assertIsNone(deployment_wording(A,B.replace("Docker and Kubernetes","Docker")))
        self.assertIsNone(deployment_wording(A,B.replace("the application","another application")))
    def test_distinct_test_authorship_without_fake_gap_hit(self):
        item={"text":TEST,"admission":"eligible","sources":["library"],"metadata":{"bullet_text":TEST},"hits":[]}
        scope=[{"text":"Hands-on experience with test automation and CI/CD workflow","score_eligible":True}]
        self.assertEqual(reinvest_items([item],[CI,A],[],scope),[(item,{"test_authorship"})])
        self.assertEqual(reinvest_items([item],[TEST,CI,A],[],scope),[])
        self.assertEqual(reinvest_items([item],[CI,A],[TEST],scope),[])
        self.assertEqual(reinvest_items([{**item,"sources":[]}],[CI,A],[],scope),[])
        self.assertEqual(reinvest_items([item],[CI,A],[],[]),[])
class IntegrationTests(unittest.TestCase):
    def test_new_deployment_proof_uses_existing_gate_and_metadata(self):
        from tailoring.optimizer_consolidation_b234 import candidate_wording,consolidation_credit,reintroduced_sources
        from tests.test_optimizer_consolidation_b234 import row,proposals
        source=row(A,B)
        before=deepcopy(source)
        merged,kind=candidate_wording(A,B)
        self.assertEqual(kind,"containerized_deployment")
        self.assertEqual(merged,deployment_wording(A,B))
        result=proposals(source)
        self.assertEqual(len(result),1)
        candidate,proof=result[0]
        self.assertEqual(source,before)
        self.assertEqual(candidate["draft_bullets"],[merged])
        self.assertEqual(consolidation_credit({"recommended_projects":[candidate]}),1)
        self.assertEqual(set(candidate["bullet_evidence_priorities"][0]["protected_requirement_ids"]),{"req_0","req_1"})
        self.assertEqual(proposals(source,{A}),[])
        self.assertEqual(proposals(source,car=False),[])
        candidate["draft_bullets"].append(A)
        self.assertTrue(reintroduced_sources({"recommended_projects":[candidate]}))
        self.assertEqual(consolidation_credit({"recommended_projects":[candidate]}),0)
if __name__=="__main__":unittest.main()
