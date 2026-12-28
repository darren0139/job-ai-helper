import os
import unittest
from unittest.mock import patch

from tailoring.b35_screening_profile import screening_profile
from tailoring.fit_execution_control import FitInterrupted


class ScreeningProfileTests(unittest.TestCase):
    def test_disabled(self):
        receipt = {}
        with patch.dict(os.environ, {"JOB_AI_B35_SCREENING_PROFILE": "0"}):
            with screening_profile(receipt):
                pass
        self.assertNotIn("b35_screening_profile", receipt)
        self.assertEqual(receipt["b35_optimization_health"]["attempts"][0]["outcome"], "completed")

    def test_interruption_retains_profile_and_propagates(self):
        receipt = {}
        with patch.dict(os.environ, {"JOB_AI_B35_SCREENING_PROFILE": "1"}):
            with self.assertRaises(FitInterrupted):
                with screening_profile(receipt):
                    raise FitInterrupted("elapsed_time_budget_exhausted")
        attempt = receipt["b35_screening_profile"]["attempts"][0]
        self.assertEqual(attempt["outcome"], "FitInterrupted")
        self.assertTrue(attempt["top_cumulative"])
        self.assertTrue(attempt["top_self"])

    def test_bounded_attempts(self):
        receipt = {}
        with patch.dict(os.environ, {"JOB_AI_B35_SCREENING_PROFILE": "1"}):
            for _ in range(5):
                with screening_profile(receipt):
                    sum(range(10))
        report = receipt["b35_screening_profile"]
        self.assertEqual(report["attempt_count"], 5)
        self.assertEqual(len(report["attempts"]), 3)
        self.assertEqual(report["omitted_attempts"], 2)
