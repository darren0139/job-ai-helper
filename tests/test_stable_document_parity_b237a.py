import unittest
from tailoring.stable_document_parity_b237a import exact_reference, parity, parity_profile
from copy import deepcopy
from pathlib import Path

def analysis(score=37,label="transferable",strength=3):
    return dict(scoring_version="same", deterministic_alignment_score=score,
        required_core_coverage_score=score, preferred_coverage_score=14, evidence_strength_score=89,
        canonical_requirements=[dict(requirement_id="ci",importance="core",score_eligible=True,
            evidence_eligible=True,match_label=label,match_value=.55 if label=="transferable" else 1.0,evidence_strength=strength)])

class StableDocumentParity(unittest.TestCase):
    def test_exact_source_profile_not_fit_overlay(self):
        base=dict(raw_resume_text="same text",raw_jd_text="jd",resume_profile={"skills":{"concepts":["CI"]}})
        ref=exact_reference("same text","jd",base,base,lambda r: {"fingerprint":"authenticated"})
        self.assertEqual(ref[0],"selected_base")
        result=parity_profile(ref,{"skills":{"Tools":["CI"]}})
        self.assertEqual(result,base["resume_profile"])
        result["skills"].clear()
        self.assertTrue(base["resume_profile"]["skills"])
    def test_changed_text_or_jd_never_reuses_profile(self):
        base=dict(raw_resume_text="same",raw_jd_text="jd")
        for text,jd in (("changed","jd"),("same","changed")):
            self.assertIsNone(exact_reference(text,jd,base,base,lambda r: self.fail("wrong reference")))
    def test_initial_reference(self):
        base=dict(raw_resume_text="base",raw_jd_text="jd")
        initial=dict(raw_resume_text="initial",raw_jd_text="jd")
        self.assertEqual(exact_reference("initial","jd",base,initial,lambda r: {})[0],"initial")
    def test_source_authentication_failure_propagates(self):
        base=dict(raw_resume_text="same",raw_jd_text="jd")
        def invalid(r): raise ValueError("invalid seal")
        with self.assertRaisesRegex(ValueError,"invalid seal"):
            exact_reference("same","jd",base,base,invalid)
    def test_app162_conflicting_outcomes_detected(self):
        result=parity(analysis(),analysis(40,"direct",5))
        self.assertEqual(result["status"],"mismatch")
        self.assertEqual(result["changed_requirement_ids"],["ci"])
        self.assertEqual(result["changed_metrics"]["deterministic_alignment_score"],{"source":37,"recomputed":40})
    def test_equivalent_outcomes_ignore_diagnostic_metadata(self):
        a=analysis(); b=deepcopy(a); b["input_fingerprint"]="different diagnostic"
        self.assertEqual(parity(a,b)["status"],"matched")
    def test_duplicate_scope_and_policy_mismatch(self):
        a=analysis(); b=deepcopy(a); b["canonical_requirements"]*=2
        self.assertEqual(parity(a,b)["status"],"unavailable")
        b=deepcopy(a); b["scoring_version"]="other"
        self.assertEqual(parity(a,b)["status"],"mismatch")
    def test_live_source_wiring(self):
        s=(Path(__file__).resolve().parents[1]/"tailoring/phase8_verification.py").read_text(encoding="utf-8")
        self.assertIn("resume_profile=parity_profile(exact_reference_context, final_profile)",s)
        self.assertIn("and parity_ok",s)
        self.assertIn("invalid_identical_document_parity",s)
        self.assertIn('"b237a_document_parity": document_parity',s)
