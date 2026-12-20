"""Parity and persistence for ordered achievement decisions in pre-fit dedupe."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch

from tailoring import phase9f_bullet_redundancy as policy
from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache, EvidenceRelationshipCache
from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


def bullet(text, identity, source="Evidence Library"):
    return {"text": text, "source_bullet_ids": [identity], "sources": [source]}


CONCISE = bullet("Implemented A* pathfinding in a custom C++ engine for enemy navigation.", "one", "Base Resume")
DETAILED = bullet("Implemented grid-based A* pathfinding in a custom C++ engine for enemy navigation.", "two")
OBSTACLE = bullet("Implemented AI agent navigation around obstacles, enabling enemies to calculate valid routes and reach gameplay targets without predefined paths.", "three")
TESTS = bullet("Wrote integration tests for the editor.", "four")
PROJECT = {"title": "Synthetic engine", "base_sha256": "base-example"}


class RelationshipCacheTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(isolated_test_directory())) / "cache.sqlite3"

    def cache(self, profile="first", version="first-version"):
        return EvidenceRelationshipCache(profile=profile, policy=version, path=self.path)

    def test_ordered_classifications_are_reused_after_restart(self):
        pairs = [(DETAILED, CONCISE), (CONCISE, DETAILED), (CONCISE, OBSTACLE), (TESTS, CONCISE)]
        expected = ["left_subsumes", "right_subsumes", "partial_overlap", "distinct"]
        self.assertEqual([policy.achievement_relationship(a["text"], b["text"]) for a, b in pairs], expected)
        cold, warm = self.cache(), self.cache()
        with patch.object(policy, "achievement_relationship", wraps=policy.achievement_relationship) as evaluator:
            for store in (cold, warm):
                self.assertEqual([store.compare(a, b, project=PROJECT) for a, b in pairs], expected)
            self.assertEqual(evaluator.call_count, 4)
        self.assertEqual((cold.stats["misses"], cold.stats["stores"], warm.stats["hits"]), (4, 4, 4))
        code = """
from pathlib import Path
from unittest.mock import patch
from tailoring.evidence_intelligence_cache import EvidenceRelationshipCache
from tests.test_evidence_relationships_b252c2 import CONCISE, DETAILED, PROJECT
import sys
cache = EvidenceRelationshipCache(profile='first', policy='first-version', path=Path(sys.argv[1]))
with patch('tailoring.phase9f_bullet_redundancy.achievement_relationship', side_effect=AssertionError('unexpected evaluation')):
    assert cache.compare(CONCISE, DETAILED, project=PROJECT) == 'right_subsumes'
    assert cache.stats['hits'] == 1
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(self.path)], check=True,
                       capture_output=True, text=True, timeout=30)

    def test_prefit_decisions_and_source_ids_match_without_cache(self):
        def apply(rows, cache=None):
            payload = {"recommended_projects": [{
                "title": PROJECT["title"], "draft_bullets": [row["text"] for row in rows],
                "bullet_decision_receipts": [{"bullet": row["text"], "bullet_id": row["source_bullet_ids"][0],
                                              "sources": row["sources"]} for row in rows],
            }]}
            return dedupe_prepared_projects(payload, relationship_cache=cache, base_sha256=PROJECT["base_sha256"])

        rows = [DETAILED, CONCISE, TESTS]
        baseline = apply(rows)
        cold, warm = self.cache(), self.cache()
        self.assertEqual(apply(rows, cold), baseline)
        with patch.object(policy, "achievement_relationship", side_effect=AssertionError("unexpected evaluation")):
            self.assertEqual(apply(rows, warm), baseline)
        self.assertGreater(warm.stats["hits"], 0)
        removal, = baseline["_v39_auto_dedupe"]["removals"]
        self.assertEqual(removal["removed_source_bullet_ids"], ["one"])
        self.assertEqual(removal["retained_source_bullet_ids"], ["two"])
        self.assertEqual(apply([DETAILED, TESTS], warm), apply([DETAILED, TESTS]))
        self.assertEqual(apply([DETAILED, TESTS, OBSTACLE], warm), apply([DETAILED, TESTS, OBSTACLE]))
        self.assertEqual(warm.stats["misses"], 2)

    def test_context_edits_policy_profile_and_corrupt_fallback(self):
        original = self.cache()
        original.compare(CONCISE, DETAILED, project=PROJECT)
        edited = {**DETAILED, "text": TESTS["text"]}
        self.assertEqual(original.compare(CONCISE, edited, project=PROJECT), "distinct")
        self.assertEqual(original.stats["incompatible"], 1)
        original.compare({**CONCISE, "sources": ["Master Resume"]}, DETAILED, project=PROJECT)
        original.compare(CONCISE, DETAILED, project={**PROJECT, "base_sha256": "edited-base"})
        self.assertEqual(original.stats["misses"], 4)
        for separate in (self.cache(profile="second"), self.cache(version="next-version")):
            self.assertEqual(separate.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
            self.assertEqual((separate.stats["hits"], separate.stats["misses"]), (0, 1))
        self.assertEqual(self.cache(profile="second").inspect()["entry_count"], 1)
        self.assertEqual(EvidenceIntelligenceCache(profile="first", policy="recognition", path=self.path).inspect()["status"], "empty")
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("UPDATE evidence_relationships_v1 SET digest='broken'")
        repaired = self.cache()
        self.assertEqual(repaired.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual((repaired.stats["invalid"], repaired.stats["stores"]), (1, 1))
        unavailable = EvidenceRelationshipCache(profile="first", policy="first-version", path=self.path / "nested")
        self.assertEqual(unavailable.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual(unavailable.stats["stores"], 0)

    def test_cancelled_and_invalid_results_do_not_publish(self):
        event = Event()
        cache = self.cache()
        def interrupted(*args):
            event.set()
            return "right_subsumes"
        with patch.object(policy, "achievement_relationship", side_effect=interrupted):
            with self.assertRaises(FitInterrupted):
                cache.compare(CONCISE, DETAILED, project=PROJECT,
                              control=FitExecutionControl(cancel_requested=event.is_set))
        self.assertFalse(self.path.exists())
        with patch.object(policy, "achievement_relationship", return_value=None):
            cache.compare(CONCISE, DETAILED, project=PROJECT)
        self.assertFalse(self.path.exists())
        self.assertEqual(cache.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual(cache.stats["stores"], 1)
