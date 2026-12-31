import unittest
from resume_builder.paired_witness_fitting_p3c2d1b import protect_reductions
A = "Developed automated unit tests"
B = "Executed automated tests through GitHub Actions CI"
R = {"requirement_id":"r", "requirement_text":"Develop and execute automated tests", "importance":"core"}
def state(*groups, match=R):
    return {"recommended_projects":[{"draft_bullets":list(g), "requirement_matches":[match]} for g in groups]}
def candidate(s): return {"projects":s,"change":{"change_type":"remove_bullet"}}
class PairFitting(unittest.TestCase):
    def test_removal(self):
        safe=candidate(state([A,B])); bad=candidate(state([A]))
        kept,rejected=protect_reductions(state([A,B]),[bad,safe])
        self.assertEqual(kept,[safe]); self.assertEqual(rejected[0]["requirement_ids"],["r"])
    def test_cross_project(self):
        self.assertFalse(protect_reductions(state([A,B]),[candidate(state([A],[B]))])[0])
    def test_replacement(self):
        self.assertTrue(protect_reductions(state([A,B]),[candidate(state([A,B],[A]))])[0])
    def test_no_pair(self):
        c=candidate(state([A])); self.assertEqual(protect_reductions(state([A]),[c]),([c],[]))
    def test_excluded(self):
        c=candidate(state([A])); self.assertEqual(protect_reductions(state([A,B],match=dict(R,score_eligible=False)),[c]),([c],[]))
