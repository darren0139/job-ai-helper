"""Exact reuse of the production source-pool screening evaluator."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch

from tailoring import b228h_evidence_pool, performance_b238_b241 as performance
from tailoring.b228h_candidate_search import propose_complete
from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache, RequirementScreeningCache
from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
from tests import test_b228h_complete_search as search
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


class RequirementScreeningTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(isolated_test_directory())) / "requirements.sqlite3"
        example = search.CompletePoolTests()
        example.setUp()
        self.example = example
        for source in example.pool["projects"]:
            evidence = source.get("evidence_library_evidence") or {}
            evidence["bullets"] = [
                text.rstrip(".") + " with validation of daily customer records, error handling and alerts for failed imports."
                for text in evidence.get("bullets", [])
            ]

    def cache(self, profile="profile-one", policy="policy-one"):
        return RequirementScreeningCache(profile=profile, policy=policy, path=self.path)

    def screen(self, cache=None, **settings):
        e = self.example
        admission, ranking = b228h_evidence_pool.screen_pool(
            e.pool, e.fit, e.normal, e.base, e.projects,
            {**e.settings, **settings, "requirement_screening_cache": cache})
        admission.pop("b241_screening_hint_cache")
        return admission, ranking

    def test_production_screening_parity_and_compatible_application_reuse(self):
        baseline = self.screen()
        normal_before = deepcopy(self.example.normal)
        cold, warm = self.cache(), self.cache()
        self.assertEqual(self.screen(cold, application_id=1), baseline)
        self.assertGreater(cold.stats["stores"], 0)
        self.assertEqual(self.screen(warm, application_id=2), baseline)
        self.assertEqual(warm.stats["hits"], cold.stats["stores"])
        self.assertEqual(warm.stats["computations"], 0)
        self.assertEqual(self.example.normal, normal_before)
        self.assertEqual(self.screen(self.cache(), lock_projects=True), self.screen(lock_projects=True))
        for index, row in enumerate(self.example.pool["library"]):
            row["id"] = index + 100
        updated = self.cache()
        self.assertEqual(self.screen(updated), self.screen())
        self.assertEqual(updated.stats["hits"], 0)
        self.assertEqual(updated.stats["computations"], cold.stats["stores"])

    def test_candidate_selection_matches_with_warm_retrieval_hints(self):
        e = self.example

        def propose(cache=None):
            settings = {**e.settings, "requirement_screening_cache": cache}
            return propose_complete(e.pool, e.projects, e.fit, e.normal, e.base, settings)[0]

        baseline = propose()
        self.assertTrue(baseline)
        cold, warm = self.cache(), self.cache()
        self.assertEqual(propose(cold), baseline)
        self.assertEqual(propose(warm), baseline)
        self.assertGreater(warm.stats["hits"], 0)
        self.assertEqual(warm.stats["computations"], 0)

    def test_profile_cache_factory_is_opt_in(self):
        owner = EvidenceIntelligenceCache(profile="profile-one", policy="recognition", path=self.path)
        with patch.dict("os.environ", {"JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE": "0"}):
            self.assertIsNone(owner.requirement_screening())
        with patch.dict("os.environ", {"JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE": "1"}):
            cache = owner.requirement_screening()
            self.assertEqual(cache.profile, owner.profile)
            self.assertEqual(cache.inspect()["entry_count"], 0)
            self.assertFalse(self.path.exists())

    def test_restart_policy_profile_and_input_changes(self):
        args = ("exact-requirement", "exact-evidence", "source text", True, "scorer", True)
        expected = (False, ("transferable", "source_match"))
        cache = self.cache()
        with cache.execution():
            self.assertEqual(cache.evaluate(*args, lambda: expected), expected)
        code = """
import sys
from tailoring.evidence_intelligence_cache import RequirementScreeningCache
cache = RequirementScreeningCache(path=sys.argv[1], profile='profile-one', policy='policy-one')
def unexpected():
    raise AssertionError('recomputed after restart')
with cache.execution():
    assert cache.evaluate('exact-requirement', 'exact-evidence', 'source text', True, 'scorer', True,
                          unexpected) == (False, ('transferable', 'source_match'))
assert cache.stats['hits'] == 1
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(self.path)],
                       check=True, capture_output=True, timeout=30)
        for changed in (self.cache(profile="other"), self.cache(policy="changed")):
            with changed.execution():
                self.assertEqual(changed.evaluate(*args, lambda: expected), expected)
            self.assertEqual(changed.stats["computations"], 1)
        changed = self.cache()
        with changed.execution():
            for index, value in enumerate(("new jd", "other source", "new text", False, "new scorer", False)):
                new_args = (*args[:index], value, *args[index + 1:])
                self.assertEqual(changed.evaluate(*new_args, lambda: (False, None)), (False, None))
        self.assertEqual(changed.stats["computations"], len(args))

    def test_real_evaluator_parity_for_duration_experience_and_negative(self):
        row = {"requirement_id": "r", "text": "Three years of full stack development experience"}
        row_json = performance.json_bytes(row)
        requirement = sha256(row_json).hexdigest()
        texts = ("Implemented a React frontend and a FastAPI backend.",
                 "Never implemented a React frontend and a FastAPI backend.")
        for warm in (False, True):
            cache = self.cache()
            with cache.execution():
                for text in texts:
                    for experience in (True, False):
                        args = row_json, text, experience, "scorer", True
                        baseline = performance.evaluate_native_hint(*args)
                        self.assertEqual(cache.evaluate(
                            requirement, "source", text, experience, "scorer", True,
                            lambda: self.fail("recomputed") if warm else baseline), baseline)

    def test_corruption_invalid_result_and_interruption(self):
        args = ("r", "source", "evidence", True, "scorer", True)
        initial = self.cache()
        self.assertEqual(initial.evaluate(*args, lambda: (True, ("none", "negative"))), (True, ("none", "negative")))
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("UPDATE requirement_screening_v1 SET payload='broken json'")
        cache = self.cache()
        with cache.execution():
            self.assertEqual(cache.evaluate(*args, lambda: (False, None)), (False, None))
        self.assertEqual((cache.stats["errors"], cache.stats["stores"]), (1, 1))
        event = Event()
        cancelled = self.cache(policy="new")

        def interrupted():
            event.set()
            return False, None

        with self.assertRaises(FitInterrupted), cancelled.execution():
            cancelled.evaluate(*args, interrupted, control=FitExecutionControl(cancel_requested=event.is_set))
        self.assertEqual(cancelled.inspect()["entry_count"], 1)  # Only the original policy.
        with cancelled.execution():
            cancelled.evaluate(*args, lambda: (True, None))
        self.assertEqual(cancelled.stats["stores"], 0)
        self.assertEqual(cancelled.evaluate(*args, lambda: (False, None)), (False, None))
