"""Parity and persistence for ordered achievement decisions in pre-fit dedupe."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Barrier, Event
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

    def test_scoped_connections_close_on_success_cancel_and_exception(self):
        self.cache().compare(CONCISE, DETAILED, project=PROJECT)
        for exit_kind in ("success", "cancel", "exception"):
            with self.subTest(exit_kind=exit_kind):
                cache = self.cache()
                opened = []
                original_open = cache._open
                def track(*args, **kwargs):
                    connection = original_open(*args, **kwargs)
                    opened.append(connection)
                    return connection
                with patch.object(cache, "_open", side_effect=track):
                    def run():
                        with cache.execution():
                            cache.compare(CONCISE, DETAILED, project=PROJECT)
                            cache.compare(CONCISE, TESTS, project=PROJECT)
                            # Open the writer while the scope is active as well.
                            from tailoring.evidence_intelligence_cache import _ACTIVE
                            _ACTIVE.get().flush()
                            if exit_kind == "cancel":
                                cache.compare(CONCISE, DETAILED, project=PROJECT,
                                              control=FitExecutionControl(cancel_requested=lambda: True))
                            if exit_kind == "exception":
                                raise RuntimeError("test failure")
                    if exit_kind == "success":
                        run()
                    else:
                        with self.assertRaises(FitInterrupted if exit_kind == "cancel" else RuntimeError):
                            run()
                self.assertTrue(opened)
                for connection in opened:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        connection.execute("SELECT 1")

    def test_scoped_preload_keys_preserve_order_sources_policy_and_profile(self):
        self.cache().compare(CONCISE, DETAILED, project=PROJECT)
        variants = [(CONCISE, DETAILED, PROJECT), (DETAILED, CONCISE, PROJECT),
                    ({**CONCISE, "source_bullet_ids": ["edited"]}, DETAILED, PROJECT),
                    (CONCISE, DETAILED, {**PROJECT, "base_sha256": "edited"}),
                    (CONCISE, {**DETAILED, "text": TESTS["text"]}, PROJECT)]
        expected = [policy.achievement_relationship(a["text"], b["text"]) for a, b, _ in variants]
        cache = self.cache()
        with cache.execution(), patch.object(policy, "achievement_relationship", wraps=policy.achievement_relationship) as evaluate:
            self.assertEqual([cache.compare(a, b, project=p) for a, b, p in variants], expected)
            self.assertEqual(evaluate.call_count, 4)
        self.assertEqual(cache.stats["persistent_prefetches"], 1)
        for separate in (self.cache(profile="second"), self.cache(version="second")):
            with separate.execution():
                self.assertEqual(separate.compare(CONCISE, DETAILED, project=PROJECT), expected[0])
            self.assertEqual((separate.stats["hits"], separate.stats["computations"]), (0, 1))

    def test_scoped_storage_failures_fall_back_and_failed_batch_rolls_back(self):
        seed = self.cache()
        seed.compare(CONCISE, DETAILED, project=PROJECT)
        expected = policy.achievement_relationship(CONCISE["text"], TESTS["text"])
        for method in ("_read", "_write"):
            with self.subTest(method=method):
                cache = self.cache(version=method)
                with patch.object(cache, method, side_effect=sqlite3.OperationalError("unavailable")), cache.execution():
                    self.assertEqual(cache.compare(CONCISE, TESTS, project=PROJECT), expected)
                self.assertGreater(cache.stats["errors"], 0)
        with closing(sqlite3.connect(self.path)) as con, con:
            before = con.execute("SELECT count(*) FROM evidence_relationships_v1").fetchone()[0]
            con.execute(f"CREATE TRIGGER reject_batch BEFORE INSERT ON evidence_relationships_v1 "
                        f"WHEN (SELECT count(*) FROM evidence_relationships_v1) > {before} "
                        "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        cache = self.cache()
        with cache.execution():
            self.assertEqual(cache.compare(CONCISE, TESTS, project=PROJECT), expected)
            cache.compare(DETAILED, TESTS, project=PROJECT)
        self.assertEqual(cache.stats["stores"], 0)
        self.assertGreater(cache.stats["errors"], 0)
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM evidence_relationships_v1").fetchone()[0], before)

    def test_independent_thread_scopes_do_not_share_connections_or_memos(self):
        self.cache().compare(CONCISE, DETAILED, project=PROJECT)
        cache = self.cache()
        barrier = Barrier(2)
        opened = []
        original_open = cache._open
        def track(*args, **kwargs):
            connection = original_open(*args, **kwargs)
            opened.append(connection)
            return connection
        def run():
            with cache.execution():
                first = cache.compare(CONCISE, DETAILED, project=PROJECT)
                barrier.wait(timeout=10)
                return first, cache.compare(CONCISE, DETAILED, project=PROJECT)
        with patch.object(cache, "_open", side_effect=track), ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run) for _ in range(2)]
            self.assertEqual([f.result(timeout=15) for f in futures], [("right_subsumes", "right_subsumes")] * 2)
        self.assertEqual(len(opened), 2)
        self.assertIsNot(opened[0], opened[1])
        self.assertEqual((cache.stats["hits"], cache.stats["local_hits"]), (2, 2))

    def test_execution_reuses_connections_and_batches_completed_misses(self):
        a = self.cache()
        pairs = [(CONCISE, bullet(f"Wrote integration test {i}.", str(i))) for i in range(8)]
        expected = [policy.achievement_relationship(x["text"], y["text"]) for x, y in pairs]
        with a.execution():
            for _ in range(3):
                self.assertEqual([a.compare(x, y, project=PROJECT) for x, y in pairs], expected)
            self.assertFalse(self.path.exists())
        self.assertEqual((a.stats["computations"], a.stats["local_hits"], a.stats["stores"]), (8, 16, 8))
        self.assertEqual((a.stats["connections_opened"], a.stats["write_transactions"]), (1, 1))

        warm = self.cache()
        with warm.execution(), patch.object(policy, "achievement_relationship", side_effect=AssertionError):
            for _ in range(3):
                self.assertEqual([warm.compare(x, y, project=PROJECT) for x, y in pairs], expected)
        self.assertEqual((warm.stats["persistent_lookups"], warm.stats["hits"], warm.stats["local_hits"]), (1, 8, 16))
        self.assertEqual((warm.stats["connections_opened"], warm.stats["write_transactions"]), (1, 0))
        self.assertEqual(warm.stats["persistent_prefetches"], 1)

    def test_scope_discards_pending_on_exception_and_checks_cancel_on_local_hit(self):
        cache = self.cache()
        cancelled = Event()
        with self.assertRaises(FitInterrupted), cache.execution():
            self.assertEqual(cache.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
            cancelled.set()
            cache.compare(CONCISE, DETAILED, project=PROJECT,
                          control=FitExecutionControl(cancel_requested=cancelled.is_set))
        self.assertFalse(self.path.exists())
        self.assertEqual(cache.stats["local_hits"], 0)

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
