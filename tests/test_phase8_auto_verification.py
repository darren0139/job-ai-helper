from __future__ import annotations

import unittest
from pathlib import Path
from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from unittest.mock import patch

from tailoring.phase8_auto_verification import (
    phase8_verification_is_current,
    phase8_verification_refresh_reason,
)
from tailoring.phase8_verification import (
    PHASE8_PREAPPROVAL_GATE_VERSION,
    PHASE8_VERIFICATION_VERSION,
)


class Phase8AutoVerificationTests(unittest.TestCase):
    def test_verification_fingerprint_tracks_jd_evidence_policy_and_base(self):
        from copy import deepcopy
        from tailoring.phase8_verification import _verification_fingerprint

        baseline = {"stable_analysis": {"input_fingerprint": "evidence-a",
                    "canonical_requirements": [{"requirement_id": "req-a"}]},
                    "meta": {"document_analysis": {"source_sha256": "base-a"}}}
        generation = {"generation_id": "g1", "fit_result": {}}

        def fingerprint(report, jd):
            return _verification_fingerprint(report, generation, jd, audited_docx_sha256="doc-a")

        original = fingerprint(baseline, "original job description")
        changed_evidence = deepcopy(baseline)
        changed_evidence["stable_analysis"]["input_fingerprint"] = "evidence-b"
        changed_base = deepcopy(baseline)
        changed_base["meta"]["document_analysis"]["source_sha256"] = "base-b"
        self.assertNotEqual(original, fingerprint(baseline, "different job description"))
        self.assertNotEqual(original, fingerprint(changed_evidence, "original job description"))
        self.assertNotEqual(original, fingerprint(changed_base, "original job description"))
        with patch("tailoring.phase8_verification.SCORING_VERSION", "different-policy"):
            self.assertNotEqual(original, fingerprint(baseline, "original job description"))

    def setUp(self):
        self.generation = {"application_id": 12, "generation_id": "g1", "fit_result": {"fit_one_page": True, "page_count": 1}}
        self.verification = {
            "application_id": 12,
            "generation_id": "g1",
            "phase8_version": PHASE8_VERIFICATION_VERSION,
            "approval_gate_version": PHASE8_PREAPPROVAL_GATE_VERSION,
            "verified_generation_snapshot_fingerprint": "snap1",
            "after_stable_analysis": {"scoring_version": SCORING_VERSION},
        }

    @patch(
        "tailoring.phase8_auto_verification.build_phase8_generation_snapshot_fingerprint",
        return_value="snap1",
    )
    @patch(
        "tailoring.phase8_auto_verification.inspect_job_match_ab_lifecycle",
        return_value={
            "state": "both_analyses_available_and_comparable",
            "comparable": True,
            "reasons": [],
        },
    )
    def test_exact_snapshot_is_current(self, _lifecycle, _mocked):
        self.assertTrue(phase8_verification_is_current(self.verification, self.generation))
        self.assertEqual(
            phase8_verification_refresh_reason(self.verification, self.generation),
            "current",
        )

    def test_receipt_must_bind_to_exact_application_and_generation(self):
        wrong_generation = {**self.verification, "generation_id": "g2"}
        self.assertFalse(phase8_verification_is_current(wrong_generation, self.generation))
        self.assertEqual(
            phase8_verification_refresh_reason(wrong_generation, self.generation),
            "generation_binding_mismatch",
        )
        wrong_application = {**self.verification, "application_id": 13}
        self.assertFalse(phase8_verification_is_current(wrong_application, self.generation))
        self.assertEqual(
            phase8_verification_refresh_reason(wrong_application, self.generation),
            "application_binding_mismatch",
        )

    @patch(
        "tailoring.phase8_auto_verification.build_phase8_generation_snapshot_fingerprint",
        return_value="snap2",
    )
    def test_changed_snapshot_is_stale(self, _mocked):
        self.assertFalse(phase8_verification_is_current(self.verification, self.generation))
        self.assertEqual(
            phase8_verification_refresh_reason(self.verification, self.generation),
            "fitted_snapshot_changed",
        )

    @patch(
        "tailoring.phase8_auto_verification.build_phase8_generation_snapshot_fingerprint",
        return_value="snap1",
    )
    def test_legacy_payload_without_ab_identity_is_explicitly_stale(self, _mocked):
        legacy = dict(self.verification)
        self.assertNotIn("job_match_ab", legacy)
        self.assertFalse(phase8_verification_is_current(legacy, self.generation))
        self.assertEqual(
            phase8_verification_refresh_reason(legacy, self.generation),
            "no_initial_analysis",
        )
        self.assertNotIn("job_match_ab", legacy)

    def test_ui_contract_exposes_explicit_verification_without_auto_approve(self):
        ui = Path("tailoring/phase8_verification_ui.py").read_text(encoding="utf-8")
        app = Path("app.py").read_text(encoding="utf-8")
        self.assertIn("Verify exact fitted résumé", ui)
        self.assertIn("Re-run Phase 8 verification", ui)
        self.assertNotIn("Verify Selected Tailored Résumé", ui)
        self.assertNotIn("approve_tailoring_generation(", ui)
        self.assertIn('["After fitting", "Before fitting"]', app)


if __name__ == "__main__":
    unittest.main()
