
import unittest
from tailoring.unified_content_quality_b243 import quality, skill_tradeoff, migration_refinements, migration_compaction, project_contribution
from tests.test_unified_content_quality_b243 import LEAD,DETAIL,DEPLOY,MIGRATION,TESTING,project,skills,SCOPE

class UtilityTests(unittest.TestCase):
    def test_actual_same_geometry_deletions(self):
        before=skills(["Python","Lua","ImGui","ImNodes","C++"])
        for removed in ("Lua","ImGui","ImNodes","C++"):
            after=skills([x for x in before["skill_lines"][0]["items"] if x!=removed])
            decision=skill_tradeoff(before,after,SCOPE,before_pt=4.53,after_pt=4.53)
            self.assertFalse(decision["allowed"])
            self.assertEqual(decision["reason"],"no_meaningful_skill_tradeoff")
            self.assertGreater(quality(project([LEAD]),before,SCOPE),quality(project([LEAD]),after,SCOPE))
    def test_missing_or_small_geometry_is_not_recovery(self):
        for before,after in ((None,None),(4.53,5.5),(4.53,13.9),(float("nan"),20)):
            self.assertFalse(skill_tradeoff(skills(["Python","Lua"]),skills(["Python"]),SCOPE,before_pt=before,after_pt=after)["allowed"])
    def test_actual_space_recovery_and_project_gain(self):
        left,right=skills(["Python","Lua"]),skills(["Python"])
        self.assertTrue(skill_tradeoff(left,right,SCOPE,before_pt=4.53,after_pt=16.53)["allowed"])
        self.assertTrue(skill_tradeoff(left,right,SCOPE,distinct_gain=2)["allowed"])
        self.assertTrue(skill_tradeoff(left,right,SCOPE,native_improved=True)["allowed"])
        self.assertTrue(skill_tradeoff(left,right,SCOPE,representative_gain=3)["allowed"])
    def test_relevant_exchange_and_alias(self):
        left=skills(["Python","Lua"]); right=skills(["Python","React"])
        self.assertEqual(skill_tradeoff(left,right,SCOPE)["reason"],"positive_skill_exchange")
        self.assertFalse(skill_tradeoff(right,left,SCOPE)["allowed"])
        self.assertTrue(skill_tradeoff(skills(["React.js","React"]),skills(["React"]),SCOPE,identity=lambda t:t.lower().removesuffix(".js"))["allowed"])
    def test_no_penalty_for_header_overlap(self):
        a=project([LEAD]); b=project([LEAD]); b["recommended_projects"][0]["resume_header_tools"]=[]
        sk=skills(["Python","Lua","ImGui"])
        self.assertEqual(quality(a,sk,SCOPE),quality(b,sk,SCOPE))
    def test_project_marginal_recency_and_depth_are_gradual_and_section_aware(self):
        profile={"experience":[{"bullets":["Configured Docker deployment for a data-processing workflow."]}],
                 "skills":{"Tools":["Docker"]}}
        recent={"recommended_projects":[{"title":"Recent","period":"May 2026 - Dec 2026",
            "resume_header_tools":["Docker"],"draft_bullets":[
                "Built an AI assistant for document analysis using Python and Streamlit.",
                "Created automated regression tests for application workflows."]}]}
        older={"recommended_projects":[{"title":"Older","period":"Jan 2018 - Feb 2018",
            "resume_header_tools":["Unity Engine"],"draft_bullets":[
                "Contributed to a project team."]}]}
        recent_result=project_contribution(recent,skills(["Docker"]),resume_profile=profile)
        older_result=project_contribution(older,skills(["Docker"]),resume_profile=profile)
        recent_row=recent_result["projects"][0]
        older_row=older_result["projects"][0]
        self.assertGreater(recent_row["recency_preference_units"],older_row["recency_preference_units"])
        self.assertGreater(recent_row["technical_depth_units"],older_row["technical_depth_units"])
        self.assertTrue(recent_result["registered_technology_repetition_preserved"])
    def test_protected_refinement_and_blockers(self):
        ts=[DEPLOY,MIGRATION]
        meta={DEPLOY:{"protect_during_fitting":True,"protected_requirement_ids":["req_37773f212860"]},MIGRATION:{}}
        auth={t:{"sources":["base"]} for t in ts}
        logs=[]
        def log(reason,**kw):logs.append((reason,kw))
        def accept(*args):return {"preserves_minimum":True}
        r=list(migration_refinements(ts,auth,meta,lambda _:False,lambda _:False,accept,log))
        self.assertEqual(len(r),1)
        self.assertEqual(r[0][:3],(DEPLOY,MIGRATION,migration_compaction(DEPLOY,MIGRATION)))
        self.assertTrue(logs[-1][1]["protected_metadata"])
        self.assertEqual(meta[DEPLOY]["protected_requirement_ids"],["req_37773f212860"])
        cases=[({},meta,lambda _:False,lambda _:False,accept,"b2431_source_not_authorized"),
               (auth,{},lambda _:False,lambda _:False,accept,"b2431_missing_metadata"),
               (auth,meta,lambda _:True,lambda _:False,accept,"b2431_immutable_proof_or_lead"),
               (auth,meta,lambda _:False,lambda _:True,accept,"b2431_immutable_proof_or_lead"),
               (auth,meta,lambda _:False,lambda _:False,lambda *a:{"preserves_minimum":False},"car_rejected")]
        for aa,mm,po,pr,car,reason in cases:
            self.assertFalse(list(migration_refinements(ts,aa,mm,po,pr,car,log)))
            self.assertEqual(logs[-1][0],reason)
    def test_no_cross_project_or_non_generic_removal(self):
        auth={DEPLOY:{"sources":["base"]},MIGRATION:{"sources":["library"]}}
        self.assertFalse(list(migration_refinements([DEPLOY],auth,{DEPLOY:{}},lambda _:False,lambda _:False,lambda *a:{"preserves_minimum":True},lambda *a,**k:None)))
        self.assertIsNone(migration_compaction(DEPLOY.replace("Alembic migrations","Alembic migration automation"),MIGRATION))
