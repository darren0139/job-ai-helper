import unittest
from pathlib import Path
from copy import deepcopy
from tests.test_stable_document_parity_b237a import analysis
from tailoring.historical_draft_protection_b237b import historical_preference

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
    def test_fresh_verification_wired(self):
        s=(Path(__file__).resolve().parents[1]/"database/phase9f_tailoring_execution_manager.py").read_text(encoding="utf-8")
        s=s.split("def _retain_compatible_verified_draft(",1)[1].split("def run_phase9f_normal_fit(",1)[0]
        self.assertIn("fresh, fresh_jd = old_verifier(candidate",s)
        self.assertIn("parity(old_analysis, fresh_analysis)",s)
        self.assertIn("compare_native_evidence(current_analysis, fresh_analysis)",s)
        self.assertIn("compatible_search_policy_revision",s)
