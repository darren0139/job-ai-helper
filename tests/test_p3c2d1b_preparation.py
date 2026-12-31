import unittest
from tests.test_p3c2d1b_native_fitting import state,A,B
from resume_builder.paired_witness_fitting_p3c2d1b import preparation_guard, preparation_report
class PreparationTests(unittest.TestCase):
    def test_guard(self):
        before=state([A,B]); after=state([A]); audit=[]
        self.assertEqual(preparation_guard(before,after,"dedupe",audit),before)
        self.assertEqual(audit[0]["lost_requirement_ids"],["r"])
    def test_report(self):
        audit=[]; preparation_report(state([A,B]),state([A]),"caps",audit)
        self.assertEqual(audit[0]["action"],"cap_loss")
    def test_safe(self):
        audit=[]; after=state([A,B]); self.assertEqual(preparation_guard(state([A,B]),after,"lead",audit),after)
