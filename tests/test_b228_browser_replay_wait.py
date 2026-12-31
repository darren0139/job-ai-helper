from __future__ import annotations

import unittest

from tools.b228_browser_replay import wait_for_generate_fit_completion


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class GenerateFitWaitTests(unittest.TestCase):
    def run_wait(self, snapshots, *, timeout=20, inactivity=10, poll=2):
        clock = FakeClock()
        observed = []

        def read_snapshot():
            index = min(int(clock.value // poll), len(snapshots) - 1)
            return snapshots[index]

        result = wait_for_generate_fit_completion(
            read_snapshot,
            timeout_seconds=timeout,
            inactivity_timeout_seconds=inactivity,
            poll_interval_seconds=poll,
            clock=clock.now,
            pause=clock.sleep,
            progress=observed.append,
        )
        return result, observed

    def test_reports_completed_after_visible_progress(self):
        result, progress = self.run_wait([
            {"terminal": None, "progress": "Joint optimization: screened 20", "text": "active"},
            {"terminal": None, "progress": "Joint optimization: rendered 1", "text": "active"},
            {"terminal": "completed", "progress": "", "text": "Last Generate & Fit: completed"},
        ])
        self.assertEqual("completed", result.status)
        self.assertEqual(2, result.progress_updates)
        self.assertEqual(2, len(progress))

    def test_distinguishes_production_failure(self):
        result, _ = self.run_wait([
            {"terminal": "failed", "progress": "", "text": "Last Generate & Fit: failed"},
        ])
        self.assertEqual("production_failure", result.status)

    def test_detects_inactivity_stall(self):
        result, _ = self.run_wait([
            {"terminal": None, "progress": "Joint optimization: rendering candidate", "text": "active"},
        ], timeout=20, inactivity=5, poll=1)
        self.assertEqual("stalled_execution", result.status)
        self.assertEqual(1, result.progress_updates)

    def test_distinguishes_overall_timeout_while_progress_continues(self):
        result, _ = self.run_wait([
            {"terminal": None, "progress": "screening round 1", "text": "active"},
            {"terminal": None, "progress": "screening round 2", "text": "active"},
            {"terminal": None, "progress": "screening round 3", "text": "active"},
            {"terminal": None, "progress": "screening round 4", "text": "active"},
            {"terminal": None, "progress": "screening round 5", "text": "active"},
            {"terminal": None, "progress": "screening round 6", "text": "active"},
        ], timeout=5, inactivity=20, poll=1)
        self.assertEqual("overall_timeout", result.status)
        self.assertGreaterEqual(result.elapsed_seconds, 5)

    def test_reports_locator_failure_separately(self):
        def broken_snapshot():
            raise RuntimeError("page target closed")

        result = wait_for_generate_fit_completion(
            broken_snapshot, timeout_seconds=20, inactivity_timeout_seconds=10,
            clock=FakeClock().now, pause=FakeClock().sleep, progress=lambda _: None,
        )
        self.assertEqual("browser_locator_failure", result.status)
        self.assertIn("page target closed", result.reason)


if __name__ == "__main__":
    unittest.main()
