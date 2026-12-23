import unittest
from copy import deepcopy
from tailoring.optimizer_quality_b233 import protect_base_witnesses, compatible_draft_reasons
from tailoring.phase9f_bullet_redundancy import partial_overlap, same_achievement

class QualityB233Tests(unittest.TestCase):
    def test_team_integration_partial_not_equivalent(self):
        a = "Integrated team members' code into a working build and implemented image-attachment support using Coil."
        b = "Integrated team members’ code into a working Android application, supporting collaboration across a 5-person project."
        self.assertEqual(partial_overlap(a,b), "team_code_integration")
        self.assertFalse(same_achievement(a,b))
        self.assertFalse(partial_overlap(a, "Developed a GPS-based Android application."))

    def test_ci_distinct_facts_are_not_equivalent(self):
        a = "Built 30-job corpus regression/audit tooling and GitHub Actions CI across Windows/Ubuntu to validate scoring, taxonomy resolution, sessions, and UI workflows."
        b = "Added automated unit tests and GitHub Actions CI across Ubuntu and Windows, running dependency checks, compilation, the full test suite, and a Streamlit startup health check."
        self.assertEqual(partial_overlap(a,b), "ci_testing_validation")
        self.assertFalse(same_achievement(a,b))

    def test_exact_base_witness_protected_without_score_change(self):
        text = "Engineered a deterministic Job Match pipeline with requirement decomposition, weighted scoring, provenance tracking, and governed capability/technology taxonomy."
        p = {"recommended_projects": [{"title": "Job AI Helper", "draft_bullets": [text], "bullet_evidence_priorities": [{"bullet_index": 0, "bullet_text": text, "evidence_value": 0}]}]}
        b = {"canonical_requirements": [{"requirement_id": "req_58d928e5adb3", "match_label": "direct", "score_eligible": True, "evidence": [{"section": "projects", "text": text}]}]}
        old = deepcopy(p)
        out, audit = protect_base_witnesses(p,b)
        self.assertEqual(p,old)
        m = out["recommended_projects"][0]["bullet_evidence_priorities"][0]
        self.assertTrue(m["protect_during_fitting"])
        self.assertEqual(m["evidence_value"],0)
        self.assertEqual(m["protected_requirement_ids"],["req_58d928e5adb3"])
        self.assertEqual(len(audit),1)
        b["canonical_requirements"][0]["score_eligible"] = False
        self.assertEqual(protect_base_witnesses(p,b),(p,[]))
        b["canonical_requirements"][0]["score_eligible"] = True
        p["recommended_projects"].append(deepcopy(p["recommended_projects"][0]))
        self.assertEqual(protect_base_witnesses(p,b),(p,[]))

    def test_current_search_can_reverify_a_known_same_scope_historical_policy(self):
        from tailoring.b228_live_joint import VERSION as live
        from tailoring.b228h_candidate_search import VERSION as current
        from tailoring.optimizer_quality_b233 import compatible_search_policy_revision

        previous = "b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248+b249c"
        self.assertTrue(compatible_search_policy_revision(f"{live}+{previous}", f"{live}+{current}"))
        self.assertFalse(compatible_search_policy_revision(f"{live}+unrecognized", f"{live}+{current}"))

    def test_compatibility_reasons(self):
        def gen(gid):
            return {"generation_id":gid,"application_id":162,"status":"draft","projects":{"adaptive_fit_original_projects":[]},"skills":{"adaptive_fit_original_skill_ranking":[]},"life":{"generation_input_fingerprint":"abc","fit":{"status":"completed","settings":{"adaptive_skills_mode":"full_pool_optimized","adaptive_projects_mode":"portfolio_quality"}}}}
        a,b=gen("a"),gen("b")
        f=lambda g:g["life"]
        self.assertEqual(compatible_draft_reasons(a,b,context_matches=True,lifecycle=f),[])
        b["life"]["fit"]["settings"]["project_header_layout"]="inline"
        self.assertEqual(compatible_draft_reasons(a,b,context_matches=True,lifecycle=f),["fit_setting:project_header_layout"])
        self.assertEqual(compatible_draft_reasons(a,b,context_matches=False,lifecycle=f),["draft_or_context_mismatch"])

if __name__ == "__main__": unittest.main()
