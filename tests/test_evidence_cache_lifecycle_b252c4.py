"""Retention and maintenance of the shared Evidence Intelligence store."""
from contextlib import closing
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch

from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.evidence_intelligence_cache import (
    EvidenceIntelligenceCache, EvidenceRelationshipCache, RequirementScreeningCache,
)
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory
from tests.test_evidence_relationships_b252c2 import CONCISE, DETAILED, PROJECT, TESTS, bullet


class EvidenceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(isolated_test_directory())) / "cache.sqlite3"

    def relationship(self, profile="one", policy="v1"):
        return EvidenceRelationshipCache(path=self.path, profile=profile, policy=policy)

    def test_production_defaults_legacy_opt_outs_and_global_toggle(self):
        from resume_builder.native_render_cache_b230 import begin_render_cache, end_render_cache
        from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache

        workspace = self.path.with_name("workspace.sqlite")
        with closing(sqlite3.connect(workspace)) as con:
            con.execute("CREATE TABLE fixture(id INTEGER)")
        with (patch.dict("os.environ", {}, clear=True),
              patch("tailoring.evidence_intelligence_cache.CACHE_PATH", self.path)):
            owner = EvidenceIntelligenceCache.for_workspace(workspace)
            self.assertTrue(lifecycle.enabled(owner.settings, owner.table))
            self.assertIsNotNone(owner.relationships())
            self.assertIsNone(owner.requirement_screening())
            self.assertIsNotNone(CandidateKeywordCache.for_workspace(workspace))
            native, token = begin_render_cache(1, path=self.path)
            end_render_cache(token)
            self.assertTrue(native.pdf_enabled and native.layout_enabled)

            candidate = CandidateKeywordCache.for_workspace(workspace)
            payload = {"present": [], "missing": []}
            self.assertEqual(candidate.match(lambda **_: payload, {}, base_sha="base",
                                             docx_sha="docx", jd_text="JD"), payload)
            before = candidate.inspect()["entry_count"]
            lifecycle.save_settings(self.path, {"enabled": {CandidateKeywordCache.table: False, "layout_cache": False}})
            self.assertIsNone(CandidateKeywordCache.for_workspace(workspace))
            native, token = begin_render_cache(1, path=self.path)
            end_render_cache(token)
            self.assertTrue(native.pdf_enabled)
            self.assertFalse(native.layout_enabled)
            with patch.dict("os.environ", {"JOB_AI_HELPER_CANDIDATE_KEYWORD_CACHE": "1"}):
                self.assertIsNotNone(CandidateKeywordCache.for_workspace(workspace))
                lifecycle.save_settings(self.path, {"persistent_enabled": False})
                self.assertIsNone(CandidateKeywordCache.for_workspace(workspace))
                native, token = begin_render_cache(1, path=self.path)
                end_render_cache(token)
                self.assertIsNone(native)
            self.assertEqual(candidate.inspect()["entry_count"], before)

    def test_persistent_settings_are_validated_and_loaded_by_new_stores(self):
        saved = lifecycle.save_settings(self.path, {"layers": {EvidenceRelationshipCache.table: {"entries": 3}}})
        self.assertEqual(self.relationship().limits.entries, 3)
        self.assertEqual(lifecycle.load_settings(self.path), saved)
        self.assertEqual(EvidenceIntelligenceCache(path=self.path, profile="one", policy="v1").limits.entries,
                         lifecycle.DEFAULTS[EvidenceIntelligenceCache.table].entries)
        with self.assertRaises(ValueError):
            lifecycle.save_settings(self.path, {"total_payload_bytes": -1})
        self.assertEqual(lifecycle.load_settings(self.path), saved)

    def test_legacy_rows_migrate_without_rewriting_identity_or_expiring(self):
        layers = (EvidenceIntelligenceCache(path=self.path, profile="one", policy="v1"),
                  self.relationship(), RequirementScreeningCache(path=self.path, profile="one", policy="v1"))
        row = {"title": "Project"}
        candidate = {"title": "Project", "resume_evidence": {"bullets": ["Built a service."]}}
        args = ("requirement", "evidence", "Built a service.", True, "native", True)
        layers[0].recognize_project(row, lambda _: candidate, kind="base", source_identity=1)
        layers[1].compare(CONCISE, DETAILED, project=PROJECT)
        layers[2].evaluate(*args, lambda: (False, None))
        columns = "key,profile,source,source_kind,policy,payload,digest,size,written"
        legacy = self.path.with_name("legacy.sqlite3")
        with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(legacy)) as dst, dst:
            for store in layers:
                store._schema(dst)
                for entry in src.execute(f"SELECT {columns} FROM {store.table}"):
                    dst.execute(f"INSERT INTO {store.table} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (*entry[:-1], time.time() - 90 * 86400))

        recognition, relationship, screening = [
            type(store)(path=legacy, profile="one", policy="v1") for store in layers]
        with closing(sqlite3.connect(legacy)) as con:
            keys_before = {store.table: con.execute(f"SELECT {columns} FROM {store.table}").fetchall()
                           for store in layers}
        self.assertEqual(relationship.maintain()["status"], "completed")
        with closing(sqlite3.connect(legacy)) as con:
            for store in layers:
                self.assertEqual(con.execute(f"SELECT {columns} FROM {store.table}").fetchall(), keys_before[store.table])
        with recognition.execution():
            self.assertEqual(recognition.recognize_project(
                row, lambda _: self.fail("old recognition recomputed"), kind="base", source_identity=1), candidate)
        with relationship.execution(), patch(
                "tailoring.phase9f_bullet_redundancy.achievement_relationship", side_effect=AssertionError):
            self.assertEqual(relationship.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        with screening.execution():
            self.assertEqual(screening.evaluate(*args, lambda: self.fail("old screening recomputed")), (False, None))
        self.assertEqual([store.stats["hits"] for store in (recognition, relationship, screening)], [1, 1, 1])

    def test_usage_and_profile_rank_protect_reused_entries_under_layer_pressure(self):
        lifecycle.save_settings(self.path, {"layers": {EvidenceRelationshipCache.table: {"entries": 3}}})
        a, b = self.relationship(), self.relationship(profile="two")
        a.compare(CONCISE, DETAILED, project=PROJECT)
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute(f"UPDATE {a.table} SET written=1")
        a.compare(CONCISE, TESTS, project=PROJECT)
        with a.execution():
            a.compare(CONCISE, DETAILED, project=PROJECT)
            a.compare(CONCISE, DETAILED, project=PROJECT)
        self.assertEqual(a.stats["access_transactions"], 1)
        b.compare(CONCISE, TESTS, project=PROJECT)
        a.compare(DETAILED, TESTS, project=PROJECT)
        self.assertEqual(a.stats["evicted_layer_capacity"], 1)
        self.assertEqual(b.inspect()["entry_count"], 1)
        reader = self.relationship()
        with patch("tailoring.phase9f_bullet_redundancy.achievement_relationship", side_effect=AssertionError):
            self.assertEqual(reader.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        page = reader.inspect(limit=1)
        self.assertEqual((page["entry_count"], len(page["entries"]), page["has_more"]), (2, 1, True))
        self.assertGreater(page["file_bytes"]["database"], page["payload_bytes"])

    def test_byte_budgets_and_oversized_values_preserve_authoritative_output(self):
        table = EvidenceRelationshipCache.table
        lifecycle.save_settings(self.path, {"total_payload_bytes": 18,
                                "layers": {table: {"payload_bytes": 16, "item_bytes": 16}}})
        a = self.relationship()
        self.assertEqual(a.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual(a.compare(CONCISE, TESTS, project=PROJECT), "distinct")
        self.assertEqual(a.stats["evicted_layer_capacity"], 1)
        screen = RequirementScreeningCache(path=self.path, profile="two", policy="v1")
        self.assertEqual(screen.evaluate("r", "e", "text", True, "scorer", True, lambda: (False, None)), (False, None))
        self.assertEqual(screen.stats["evicted_overall_capacity"], 1)
        lifecycle.save_settings(self.path, {"layers": {table: {"item_bytes": 4}}})
        restricted = self.relationship()
        self.assertEqual(restricted.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual((restricted.stats["stores"], restricted.stats["bypassed"]), (0, 1))

    def test_maintenance_prunes_policy_and_clears_layer_or_profile(self):
        old, current, other = self.relationship(), self.relationship(policy="v2"), self.relationship("two")
        for store in (old, current, other):
            store.compare(CONCISE, DETAILED, project=PROJECT)
        screen = RequirementScreeningCache(path=self.path, profile="one", policy="v1")
        screen.evaluate("r", "e", "text", True, "scorer", True, lambda: (False, None))
        self.assertEqual(current.maintain(prune_obsolete=True)["obsolete_policy"], 1)
        self.assertEqual((current.inspect()["entry_count"], other.inspect()["entry_count"]), (1, 1))
        self.assertEqual(current.maintain(clear_profile=True)["cleared"], 2)
        self.assertEqual(other.inspect()["entry_count"], 1)
        self.assertEqual(current.maintain(clear_layer=True)["cleared"], 1)
        self.assertEqual(other.inspect()["entry_count"], 0)
        self.assertEqual(current.inspect()["last_maintenance"]["status"], "completed")

    def test_maintenance_applies_tighter_limits_without_new_evaluations(self):
        seed = self.relationship()
        seed.compare(CONCISE, DETAILED, project=PROJECT)
        seed.compare(CONCISE, TESTS, project=PROJECT)
        seed.compare(DETAILED, TESTS, project=PROJECT)
        lifecycle.save_settings(self.path, {"layers": {seed.table: {"item_bytes": 10, "entries": 1}}})
        narrowed = self.relationship()
        result = narrowed.maintain()
        self.assertEqual((result["oversized"], result["layer_capacity"]), (1, 1))
        self.assertEqual((narrowed.inspect()["entry_count"], narrowed.stats["computations"]), (1, 0))

    def test_maintenance_fences_pending_writes_and_preserves_unrelated_tables(self):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("CREATE TABLE unrelated (marker TEXT)")
            con.execute("INSERT INTO unrelated VALUES ('original')")
        active, maintenance = self.relationship(), self.relationship()
        with active.execution():
            self.assertEqual(active.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
            self.assertEqual(maintenance.maintain(clear_profile=True)["status"], "completed")
            self.assertEqual(active.compare(CONCISE, TESTS, project=PROJECT), "distinct")
        self.assertEqual((active.stats["stores"], active.stats["maintenance_fenced_rows"]), (0, 2))
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT marker FROM unrelated").fetchone(), ("original",))
        with active.execution():
            self.assertEqual(active.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual(active.stats["stores"], 1)

    def test_preload_has_independent_cap_and_uses_targeted_lookup_above_cap(self):
        cache = self.relationship()
        for index in range(5):
            cache.compare(CONCISE, bullet(f"Wrote test {index}.", str(index)), project=PROJECT)
        cache.compare(CONCISE, DETAILED, project=PROJECT)
        warm = self.relationship()
        with patch("tailoring.evidence_intelligence_cache._RELATIONSHIP_PREFETCH_ROWS", 2), warm.execution():
            self.assertEqual(warm.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
            self.assertEqual(warm.compare(CONCISE, DETAILED, project=PROJECT), "right_subsumes")
        self.assertEqual((warm.stats["persistent_prefetches"], warm.stats["persistent_lookups"],
                          warm.stats["hits"], warm.stats["local_hits"], warm.stats["connections_opened"]),
                         (1, 2, 1, 1, 1))
