"""P3c.2a.1: policy-only recovery, with strict negative controls."""
import copy
import unittest
from tailoring import phase9f_policy_transition_v312b215c as transition
from tailoring.phase9f_scoring_policy_registry_v312b2190 import B229C, B229D, P3C2A
from tests.test_v312b215c_policy_transition import _row, _snapshot, _decision

QUAL = "Postgraduate / Tertiary qualification in computer science, engineering, information systems or other quantitative/analytical fields"

class QualificationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.row = {**_row("a", QUAL), "atomic_focus": QUAL,
                    "credential_policy": "", "credential_evidence_policy_version": "credential-evidence-policy-v1",
                    "score_eligible": True, "evidence_eligible": True, "tailoring_eligible": True,
                    "sources": ["raw_jd"]}
        self.other = {**_row("b", "Python"), "credential_policy": ""}
        self.old = _snapshot([self.row, self.other], raw=QUAL + "\nPython")
        self.new_row = {**self.row, "credential_policy": "explicit_education"}
        self.new = _snapshot([self.new_row, self.other], raw=self.old["raw_text"])
        self.decision = _decision(self.old)
        self.decision["comparison"]["stable_analysis_snapshot"]["scoring_version"] = B229D
    def classify(self):
        return transition.classify_transition(decision=self.decision, current_jd=self.new, active_scorer=P3C2A)
    def test_exact_metadata_change_allowed(self):
        before = copy.deepcopy((self.decision, self.new))
        result = self.classify()
        self.assertEqual(result["old_scorer"], B229D)
        self.assertEqual(result["new_scorer"], P3C2A)
        self.assertEqual(result["old_scope_fingerprint"], result["new_scope_fingerprint"])
        self.assertEqual(result["previous_count"], result["current_count"])
        self.assertEqual((self.decision, self.new), before)
    def test_real_scope_or_provenance_changes_blocked(self):
        for field,value in [("importance","required"),("group_weight_fraction",0.5),
                            ("score_eligible",False),("atomic_focus","Python"),
                            ("text","Different requirement"),("sources",["other"]),
                            ("credential_evidence_policy_version","future"),
                            ("credential_policy","explicit_certification")]:
            with self.subTest(field=field):
                self.new = _snapshot([{**self.new_row, field:value}, self.other], raw=self.old["raw_text"])
                with self.assertRaises(ValueError): self.classify()
    def test_unrelated_credential_promotion_blocked(self):
        self.new = _snapshot([self.new_row, {**self.other,"credential_policy":"explicit_education"}], raw=self.old["raw_text"])
        with self.assertRaises(ValueError): self.classify()
    def test_exact_jd_and_scope_hashes_still_checked(self):
        for field,value in [("raw_text","Changed"),("jd_profile",{}),("canonical_requirement_fingerprint","0"*64),
                            ("source_version_id","wrong")]:
            with self.subTest(field=field):
                self.new = _snapshot([self.new_row,self.other],raw=self.old["raw_text"])
                self.new[field] = value
                with self.assertRaises(ValueError): self.classify()
    def test_wrong_policy_edge_and_missing_field_blocked(self):
        fn = transition._p3c2a_surviving_requirement_matches
        self.assertFalse(fn(self.row,self.new_row,(B229C,B229D)))
        missing = dict(self.row); missing.pop("credential_policy")
        self.assertFalse(fn(missing,self.new_row,(B229D,P3C2A)))
    def test_scope_order_change_blocked(self):
        self.new = _snapshot([self.other,self.new_row],raw=self.old["raw_text"])
        with self.assertRaises(ValueError): self.classify()
    def test_unchanged_row_allowed(self):
        self.new = copy.deepcopy(self.old)
        self.assertEqual(self.classify()["current_count"],2)

if __name__ == "__main__":
    unittest.main()
