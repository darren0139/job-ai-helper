import unittest
from pathlib import Path
from copy import deepcopy
from tests.test_stable_document_parity_b237a import analysis
from tailoring.historical_draft_protection_b237b import historical_draft_reasons, historical_preference
from tailoring.optimizer_quality_b233 import compatible_draft_reasons

def decision(eligible=True):
    return dict(eligible=eligible,application_id=162,base_docx_sha256="base",jd_sha256="jd",
        canonical_requirement_fingerprint="scope",native_identity={"scoring":"same"})

class HistoricalDraftProtection(unittest.TestCase):
    def test_higher_compatible_native_score(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(40,"direct",5),analysis(),
            {"status":"improved"}),"retain_native_gain")
    def test_no_lower_score_or_component_trade(self):
        old=analysis(40,"direct",5); new=analysis()
        old["preferred_coverage_score"]=0
        self.assertEqual(historical_preference(decision(),decision(),old,new,{"status":"improved"}),
                         "prior_evidence_or_component_loss")
        self.assertEqual(historical_preference(decision(),decision(),analysis(),analysis(40,"direct",5),
            {"status":"regressed"}),"prior_evidence_or_component_loss")
    def test_mixed_requirement_loss_not_a_gain(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(40,"direct",5),analysis(),
            {"status":"regressed"}),"prior_evidence_or_component_loss")
    def test_eligible_before_ineligible(self):
        self.assertEqual(historical_preference(decision(),decision(False),analysis(),analysis(40,"direct",5),
            {"status":"regressed"}),"retain_only_eligible")
    def test_missing_or_foreign_authority(self):
        foreign=decision(); foreign["base_docx_sha256"]="different"
        self.assertEqual(historical_preference(foreign,decision(),analysis(),analysis(),{"status":"equivalent"}),
                         "authority_mismatch")
        self.assertEqual(historical_preference(decision(False),decision(),analysis(),analysis(),{"status":"equivalent"}),
                         "prior_ineligible")
    def test_equivalent_native_quality_gain(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(),analysis(),{"status":"equivalent"},
            (0,0,0,0,0),(-1,0,0,0,0),quality_mode=True),"retain_quality_gain")
    def test_no_duplicate_regression(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(40,"direct",5),analysis(),
            {"status":"improved"},(-1,0,0,0,0),(0,0,0,0,0),quality_mode=True),
            "prior_redundancy_or_order_regression")
    def test_current_wins_tie(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(),analysis(),{"status":"equivalent"}),
                         "keep_current_equivalent")
    def test_unavailable_quality_or_scope(self):
        self.assertEqual(historical_preference(decision(),decision(),analysis(),analysis(),{"status":"equivalent"},
            None,(0,0,0,0,0),quality_mode=True),"quality_unavailable")
        self.assertEqual(historical_preference(decision(),decision(),analysis(),analysis(),{"status":"unavailable"}),
                         "incomparable")
    def test_quality_comparison_only_ignores_search_state_versions(self):
        def draft(generation_id):
            return {"application_id": 1, "generation_id": generation_id, "status": "draft",
                    "projects": {"adaptive_fit_original_projects": []},
                    "skills": {"adaptive_fit_original_skill_ranking": []},
                    "lifecycle": {"generation_input_fingerprint": "bound-input",
                                  "fit": {"status": "completed", "settings": {
                                      "adaptive_skills_mode": "full_pool_optimized",
                                      "adaptive_projects_mode": "preserve_generated",
                                      "fitting_search_algorithm_version": "old-fit",
                                      "joint_optimization_policy": "old-search",
                                  }}}}
        old, new = draft("old"), draft("new")
        new["lifecycle"]["fit"]["settings"].update(
            fitting_search_algorithm_version="new-fit", joint_optimization_policy="new-search")
        matching = {"context_matches": True, "lifecycle": lambda row: row["lifecycle"]}
        self.assertEqual(compatible_draft_reasons(old, new, **matching), [
            "fit_setting:fitting_search_algorithm_version", "fit_setting:joint_optimization_policy"])
        self.assertEqual(historical_draft_reasons(old, new, **matching), [])
        self.assertEqual(historical_draft_reasons({**old, "status": "approved"}, new, **matching), [])
        self.assertEqual(historical_draft_reasons(old, new, **{**matching, "context_matches": False}),
                         ["draft_or_context_mismatch"])
        new["lifecycle"]["fit"]["settings"]["adaptive_projects_mode"] = "manual"
        self.assertIn("selection_policy", historical_draft_reasons(old, new, **matching))

    def test_historical_context_rejects_changed_jd_evidence_or_section_scope(self):
        from database.phase9f_tailoring_execution_manager import _normal_generation_matches_context

        keys = ("execution_fingerprint", "confirmation_fingerprint", "phase9e_decision_fingerprint",
                "exact_jd_identity_fingerprint", "evidence_snapshot_fingerprint", "section_scope_fingerprint")
        execution = {key: key for key in keys}
        generation = {"generation_settings": {
            "phase9f_f_normal_lifecycle": {"provenance": deepcopy(execution)}
        }}
        self.assertTrue(_normal_generation_matches_context(execution=execution, generation=generation))
        for key in keys:
            with self.subTest(key=key):
                changed = {**execution, key: "different"}
                self.assertFalse(_normal_generation_matches_context(execution=changed, generation=generation))

    def test_added_required_witness_can_dilute_mean_without_evidence_loss(self):
        old, new = analysis(46, "direct", 5), analysis(42, "direct", 5)
        old["evidence_strength_score"] = 74
        new["evidence_strength_score"] = 75
        comparison = {"status": "improved", "gained": [
            {"before": {"match_label": "none"}, "after": {"match_label": "transferable"}}
        ]}
        self.assertEqual(historical_preference(decision(), decision(), old, new, comparison),
                         "retain_native_gain")
        self.assertEqual(historical_preference(decision(), decision(), old, new, {"status": "improved"}),
                         "prior_evidence_or_component_loss")

    def test_fresh_verification_wired(self):
        s=(Path(__file__).resolve().parents[1]/"database/phase9f_tailoring_execution_manager.py").read_text(encoding="utf-8")
        s=s.split("def _retain_compatible_verified_draft(",1)[1].split("def run_phase9f_normal_fit(",1)[0]
        self.assertIn("fresh, fresh_jd = old_verifier(candidate",s)
        self.assertIn("parity(old_analysis, fresh_analysis)",s)
        self.assertIn("compare_native_evidence(current_analysis, fresh_analysis)",s)
        self.assertIn("historical_draft_reasons", s)
        self.assertIn("authenticate_final(", s)
        self.assertIn("_historical_native_page_matches", s)
