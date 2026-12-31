from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from tailoring import document_grounded_analysis as document
from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache
from tailoring.phase8_verification import build_phase8_verification
from tests import test_document_grounded_analysis as fixture
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory
from tests.test_b250c6_achievement_regressions import write_doc


class CandidateKeywordCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(isolated_test_directory()))
        self.path = self.root / "cache.sqlite3"

    def cache(self, profile="profile", policy="policy"):
        return CandidateKeywordCache(path=self.path, profile=profile, policy=policy)

    def test_actual_phase8_outputs_match_and_duplicate_is_still_blocked(self):
        baseline = fixture.report()
        docx = self.root / "candidate.docx"
        generation = fixture.FinalDocumentTests().generation(docx)
        unsupported = "Wrote a user guide that explains how to organize printed records and label archive folders."
        for bullets in ([fixture.BULLET], [unsupported], [fixture.BULLET, fixture.BULLET]):
            with self.subTest(bullets=bullets):
                write_doc(docx, bullets)
                kwargs = dict(baseline_report=baseline, generation_state=generation, raw_jd_text=fixture.JD)
                expected = build_phase8_verification(**kwargs)
                cold, warm = self.cache(), self.cache()
                with cold.execution():
                    self.assertEqual(build_phase8_verification(
                        **kwargs, selected_base_sha="base", candidate_keyword_cache=cold), expected)
                self.assertEqual(cold.stats["stores"], 1)
                with warm.execution(), patch.object(document, "build_deterministic_keyword_match",
                                                    side_effect=AssertionError("unexpected evaluation")):
                    actual = build_phase8_verification(
                        **kwargs, selected_base_sha="base", candidate_keyword_cache=warm)
                self.assertEqual(actual, expected)
                self.assertEqual(warm.stats["hits"], 1)
                self.assertEqual(actual["document_analysis"]["final_document_sha256"], sha256(docx.read_bytes()).hexdigest())
                if len(bullets) == 2:
                    self.assertEqual(actual["b249d_uniqueness"]["status"], "confirmed_duplicates")
                    self.assertFalse(actual["approval_ready"])
                elif bullets == [unsupported]:
                    self.assertEqual(actual["after_stable_analysis"]["canonical_requirements"][0]["match_label"], "none")

    def test_restart_and_exact_identity_changes(self):
        inputs = {"requirements": [{"text": "API"}], "resume_profile": {"skills": {"A": ["API"], "B": ["REST"]}}}
        identity = {"base_sha": "base", "docx_sha": "docx", "jd_text": "jd"}
        expected = {"present": [], "missing": [{"keyword": "API"}]}
        self.assertEqual(self.cache().match(lambda **_: expected, inputs, **identity), expected)
        code = """
import sys
from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache
cache = CandidateKeywordCache(path=sys.argv[1], profile="profile", policy="policy")
def unexpected(**kwargs):
    raise AssertionError("recomputed")
inputs = {"requirements": [{"text": "API"}], "resume_profile": {"skills": {"A": ["API"], "B": ["REST"]}}}
assert cache.match(unexpected, inputs, base_sha="base", docx_sha="docx", jd_text="jd")["missing"]
assert cache.stats["hits"] == 1
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(self.path)], check=True, capture_output=True, timeout=30)
        for cache, variant, context in (
            (self.cache(profile="other"), inputs, identity),
            (self.cache(policy="changed"), inputs, identity),
            (self.cache(), inputs, {**identity, "jd_text": "changed jd"}),
            (self.cache(), inputs, {**identity, "docx_sha": "changed docx"}),
            (self.cache(), inputs, {**identity, "base_sha": "changed base"}),
            (self.cache(), {**inputs, "requirements": [{"text": "API", "evidence_eligible": False}]}, identity),
            (self.cache(), {**inputs, "resume_profile": {"skills": {"B": ["REST"], "A": ["API"]}}}, identity),
        ):
            self.assertEqual(cache.match(lambda **_: expected, variant, **context), expected)
            self.assertEqual(cache.stats["computations"], 1)

    def test_corruption_cancellation_timeout_and_maintenance(self):
        expected = {"present": [], "missing": [{"keyword": "API"}]}
        identity = {"base_sha": "base", "docx_sha": "docx", "jd_text": "jd"}
        seed = self.cache()
        seed.match(lambda **_: expected, {}, **identity)
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute(f"UPDATE {seed.table} SET digest='invalid'")
        active = self.cache()
        with active.execution():
            self.assertEqual(active.match(lambda **_: expected, {}, **identity), expected)
            self.assertEqual(seed.maintain(clear_profile=True)["cleared"], 1)
        self.assertEqual(active.stats["maintenance_fenced_rows"], 1)
        self.assertEqual(seed.inspect()["entry_count"], 0)
        for deadline in (None, 1):
            stopped = False
            control = FitExecutionControl(deadline=deadline, cancel_requested=lambda: stopped)

            def compute(**_):
                nonlocal stopped
                stopped = True
                return expected

            with self.assertRaises(FitInterrupted), active.execution():
                active.match(compute, {}, **identity, control=control)
            self.assertEqual(stopped, deadline is None)
            self.assertEqual(seed.inspect()["entry_count"], 0)
        late_control = FitExecutionControl(cancel_requested=lambda: True)
        with active.execution():
            with self.assertRaises(FitInterrupted), active.trial():
                active.match(lambda **_: expected, {}, **identity)
                late_control.check()
        self.assertEqual(seed.inspect()["entry_count"], 0)
        self.assertEqual(active.match(lambda **_: expected, {}, **identity), expected)
