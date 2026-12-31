"""B3.4c-1b: skipped restoration must bind to the selected artifact."""
import unittest
from hashlib import sha256
from pathlib import Path
from tests import test_b228d6_live_joint as fixtures


class SkipReceiptTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.LiveJoint("test_adopt_exact_artifact_and_snapshot")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_skips_for_adopted_and_retained_fits(self):
        f = self.fixture
        for adopted in (True, False):
            for reason in ("elapsed_time_budget_exhausted", "cancelled",
                           "restoration_callback_unavailable"):
                with self.subTest(adopted=adopted, reason=reason):
                    def campaign(**kwargs):
                        result = f.campaign(**kwargs) if adopted else {"status": "hold_incumbent"}
                        if reason != "restoration_callback_unavailable":
                            result["stop_reason"] = reason
                        return result

                    def unexpected(*args, **kwargs):
                        self.fail("Skipped restoration must not render")

                    fit, receipt = f.run_joint(
                        campaign, settings={**f.settings, "page_density_mode": "maximize"},
                        restore_render=None if reason == "restoration_callback_unavailable" else unexpected)
                    self.assertEqual(fit, f.challenger if adopted else f.base)
                    self.assertEqual(receipt["adopted"], adopted)
                    skip = receipt["final_restoration"]
                    self.assertEqual(skip["reason"], reason)
                    self.assertFalse(skip["adopted"])
                    self.assertEqual(skip["render_requests"], 0)
                    self.assertEqual(skip["requested_mode"], "maximize")
                    for kind in ("docx", "pdf"):
                        self.assertEqual(skip["final_" + kind + "_sha256"],
                                         sha256(Path(fit[kind + "_path"]).read_bytes()).hexdigest())

    def test_nested_restoration_does_not_report_missing_callback(self):
        f = self.fixture
        fit, receipt = f.run_joint(settings={**f.settings, "final_density_restoration": True})
        self.assertEqual(fit, f.challenger)
        self.assertNotIn("final_restoration", receipt)
