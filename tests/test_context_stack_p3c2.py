import unittest
from analysis_stability.context_stack_p3c2 import contextual_activity, required_stack, apply_stack_cap, classification_proposals
from analysis_stability.qualification_duration_p3c2a import experience_witnesses, duration_spec
from tailoring.phase9f_scoring_policy_registry_v312b2190 import P3C2A, B229D, P3C2_CONTEXT_STACK, P3C2D2, P3C2D3, P3C2D4, DEFAULT_NATIVE_SCORER, policy_path

KEITH="Built a full-stack IT service request tracker with JWT authentication, role-based access control, request workflows, comments, and admin-only internal notes."
DARREN="Built full-stack help-desk workflows in a 4-person team using React and Supabase/PostgreSQL, connecting frontend ticket-management features with a secure database-backed service."
REQ="Experience developing full-stack or operator-facing applications using Java, Maven and Spring Boot"
class ContextStackTests(unittest.TestCase):
    def test_actual_profiles_activity_not_duration(self):
        for t in (KEITH,DARREN):
            profile={"projects":[{"title":"App","date":"Jan 2020 – Jan 2025","bullets":[t]}]}
            src="resume_profile.projects[0].bullets[0]"
            label,witnesses,months=experience_witnesses(duration_spec("Min 1-2 years of full stack web app development experience"),profile,{src:{"text":t}},t)
            self.assertEqual((label,months),("transferable",0))
            self.assertTrue(witnesses)
    def test_negative(self):
        for t in ("Created automated frontend and backend tests for a full-stack application","Built a full-stack testing pipeline for authentication","Built a full-stack app without backend integration","Built a full-stack app"):
            self.assertFalse(contextual_activity(t),t)
    def test_raw_visibility_and_professional(self):
        p={"projects":[{"bullets":[KEITH]}]}; idx={"resume_profile.projects[0].bullets[0]":{"text":KEITH}}
        for req,raw in [("Min 1-2 years of full stack web app development experience","not the text"),("Minimum 1 year of professional full stack development experience",KEITH)]:
            self.assertEqual(experience_witnesses(duration_spec(req),p,idx,raw)[0],"none")
    def test_stack(self):
        self.assertEqual(set(required_stack(REQ)),{"Java","Maven","Spring Boot"})
        self.assertFalse(required_stack("Build applications using Java or equivalent"))
        def run(text):
            row={"text":REQ,"match_label":"direct","match_value":1,"evidence_strength":5}
            e={"text":text,"section":"projects","source":"resume_profile.projects[0].bullets[0]","evidence_id":"a"}
            apply_stack_cap([row],[e],text,coverage=lambda *a:(.5,1),similarity=lambda *a:.5,acronym_map={})
            return row["match_label"]
        self.assertEqual(run(DARREN),"transferable")
        self.assertEqual(run("Built a full-stack application with React frontend and Java Spring Boot backend, Maven and REST APIs."),"direct")
    def test_scope_proposal_nonmutating(self):
        r={"text":"Having domain knowledge in Homeland Security sector will be an added bonus","importance":"core"}
        t={"text":"Applicants with more than 5 years’ relevant experience will be considered for more senior positions","importance":"core"}
        self.assertEqual(len(classification_proposals([r,t])),2)
        self.assertEqual(r["importance"],"core")
    def test_exact_upgrade_path(self):
        self.assertEqual(DEFAULT_NATIVE_SCORER, P3C2D4)
        self.assertEqual(policy_path(P3C2D2, DEFAULT_NATIVE_SCORER), (P3C2D2, P3C2D3, P3C2D4))
        self.assertEqual(policy_path(P3C2D3, DEFAULT_NATIVE_SCORER), (P3C2D3, P3C2D4))
        self.assertEqual(policy_path(B229D,P3C2_CONTEXT_STACK),(B229D,P3C2A,P3C2_CONTEXT_STACK))
