"""Synthetic coverage of the production optimizer source-pool cache."""
import json
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch

from docx import Document
from tailoring import project_section_tailor as projects
from tailoring.b228h_evidence_pool import build_source_pool
from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache, workspace_profile_identity
from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


LIBRARY = [
    {"id": 1, "category": "project", "title": "Relay", "description": "Built a queue service.\nWrote integration tests.",
     "source_type": "manual", "tools": ["Python"]},
    {"id": 2, "category": "project", "title": "Index", "description": "Created a search index.",
     "source_type": "manual", "tools": ["PostgreSQL"]},
]


def run_pool(base, library, cache=None, *, control=None):
    return build_source_pool(
        base_path=base, base_sha256=sha256(base.read_bytes()).hexdigest(),
        resume_profile={"projects": [{"title": "Relay", "bullets": ["Built a queue service."]}]},
        evidence_items=library, evidence_cache=cache, control=control,
    )


class EvidenceIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(isolated_test_directory()))
        self.base = self.root / "source.docx"
        document = Document()
        document.add_heading("Projects")
        document.add_paragraph("Relay")
        document.add_paragraph("Built a queue service.", style="List Bullet")
        document.save(self.base)
        self.path = self.root / "cache.sqlite3"

    def cache(self, profile="profile-a", policy="policy-a", path=None):
        return EvidenceIntelligenceCache(profile=profile, policy=policy, path=path or self.path)

    def test_disabled_cold_warm_new_process_and_profile_isolation(self):
        with patch.object(projects, "_evidence_item_to_candidate", wraps=projects._evidence_item_to_candidate) as recognize:
            baseline = run_pool(self.base, LIBRARY)
            self.assertEqual(recognize.call_count, 2)
            cold = self.cache()
            self.assertEqual(run_pool(self.base, LIBRARY, cold), baseline)
            self.assertEqual(cold.stats["computations"], 3)
            self.assertEqual(cold.stats["stores"], 3)
            other_application_same_profile = self.cache()
            self.assertEqual(run_pool(self.base, LIBRARY, other_application_same_profile), baseline)
            self.assertEqual(other_application_same_profile.stats["hits"], 3)
            self.assertEqual(recognize.call_count, 4)

        code = """
import json, sys
from pathlib import Path
from unittest.mock import patch
from tests.test_evidence_intelligence_b252c1 import LIBRARY, run_pool
from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache
cache = EvidenceIntelligenceCache(profile='profile-a', policy='policy-a', path=Path(sys.argv[2]))
with patch('tailoring.project_section_tailor._evidence_item_to_candidate', side_effect=AssertionError('repeated library recognition')), patch('tailoring.project_section_tailor._resume_project_to_candidate', side_effect=AssertionError('repeated base recognition')):
    pool = run_pool(Path(sys.argv[1]), LIBRARY, cache)
print(json.dumps([pool, cache.receipt()]))
"""
        child = subprocess.run([sys.executable, "-B", "-c", code, str(self.base), str(self.path)],
                               capture_output=True, text=True, check=True, timeout=30)
        pool, receipt = json.loads(child.stdout.splitlines()[-1])
        self.assertEqual(pool, baseline)
        self.assertEqual((receipt["hits"], receipt["misses"], receipt["computations"]), (3, 0, 0))
        other = self.cache(profile="profile-b")
        self.assertEqual(run_pool(self.base, LIBRARY, other), baseline)
        self.assertEqual((other.stats["hits"], other.stats["misses"]), (0, 3))
        self.assertEqual(other.inspect()["entry_count"], 3)
        self.assertEqual(cold.inspect()["entry_count"], 3)
        self.assertNotIn("Built a queue", json.dumps(other.inspect()))

    def test_incremental_edits_provenance_and_policy_change(self):
        run_pool(self.base, LIBRARY, self.cache())
        edited = {**LIBRARY[0], "description": "Implemented retries and integration tests."}
        added = {"id": 3, "category": "project", "title": "Pager", "description": "Configured monitoring."}
        incremental = self.cache()
        current = [edited, LIBRARY[1], added]
        self.assertEqual(run_pool(self.base, current, incremental), run_pool(self.base, current))
        self.assertEqual((incremental.stats["hits"], incremental.stats["misses"], incremental.stats["incompatible"]),
                         (2, 2, 1))
        deleted = self.cache()
        pool = run_pool(self.base, [edited, added], deleted)
        self.assertNotIn("Index", [row["title"] for row in pool["projects"]])
        self.assertEqual((deleted.stats["hits"], deleted.stats["misses"]), (3, 0))
        different_record = self.cache()
        run_pool(self.base, [{**edited, "id": 99}, added], different_record)
        self.assertEqual((different_record.stats["hits"], different_record.stats["misses"]), (2, 1))
        changed_policy = self.cache(policy="policy-b")
        self.assertEqual(run_pool(self.base, current, changed_policy), run_pool(self.base, current))
        self.assertEqual((changed_policy.stats["hits"], changed_policy.stats["incompatible"]), (0, 4))

    def test_base_sync_invalidates_base_only_and_non_project_rows_bypass_storage(self):
        library = [*LIBRARY, {"id": 3, "category": "skill", "title": "Python"}]
        run_pool(self.base, library, self.cache())
        document = Document(self.base)
        document.add_paragraph("Additional Base text")
        document.save(self.base)
        cache = self.cache()
        self.assertEqual(run_pool(self.base, library, cache), run_pool(self.base, library))
        self.assertEqual((cache.stats["hits"], cache.stats["misses"], cache.stats["stores"]), (2, 1, 1))

    def test_storage_failure_corrupt_entry_and_interruption(self):
        baseline = run_pool(self.base, LIBRARY)
        self.path.write_bytes(b"invalid SQLite")
        bad = self.cache()
        self.assertEqual(run_pool(self.base, LIBRARY, bad), baseline)
        self.assertEqual(bad.inspect()["status"], "unavailable")
        self.assertEqual(bad.stats["hits"], 0)
        self.assertEqual(self.path.read_bytes(), b"invalid SQLite")
        unavailable = self.cache(path=self.path / "blocked.sqlite3")
        self.assertEqual(run_pool(self.base, LIBRARY, unavailable), baseline)
        self.assertEqual(unavailable.stats["stores"], 0)

        usable = self.cache(path=self.root / "usable.sqlite3")
        cancel = Event()

        def cancelled(row):
            cancel.set()
            return projects._evidence_item_to_candidate(row)

        with self.assertRaises(FitInterrupted):
            usable.recognize_project(LIBRARY[0], cancelled, kind="library", source_identity=1,
                                     control=FitExecutionControl(cancel_requested=cancel.is_set))
        self.assertFalse(usable.path.exists())
        usable.recognize_project(LIBRARY[0], lambda _: {"title": "partial"}, kind="library", source_identity=1)
        self.assertFalse(usable.path.exists())
        self.assertEqual(run_pool(self.base, LIBRARY, usable), baseline)
        with closing(sqlite3.connect(usable.path)) as db, db:
            db.execute("UPDATE evidence_intelligence_v1 SET payload = '{}' WHERE source_kind = 'library'")
        repaired = self.cache(path=usable.path)
        self.assertEqual(run_pool(self.base, LIBRARY, repaired), baseline)
        self.assertEqual((repaired.stats["invalid"], repaired.stats["stores"]), (2, 2))

    def test_workspace_identity_uses_physical_db_and_disable_switch(self):
        first, second = self.root / "first.db", self.root / "second.db"
        first.touch()
        second.touch()
        self.assertNotEqual(workspace_profile_identity(first), workspace_profile_identity(second))
        with patch.dict("os.environ", {"JOB_AI_HELPER_EVIDENCE_CACHE": "off", "JOB_AI_HELPER_OFFLINE_REPLAY": "0"}):
            self.assertIsNone(EvidenceIntelligenceCache.for_workspace(first))
        with patch.dict("os.environ", {"JOB_AI_HELPER_EVIDENCE_CACHE": "on", "JOB_AI_HELPER_OFFLINE_REPLAY": "0"}), \
             patch("tailoring.evidence_intelligence_cache.CACHE_PATH", self.path):
            local = EvidenceIntelligenceCache.for_workspace(first)
            self.assertEqual(local.profile, workspace_profile_identity(first))
            self.assertFalse(self.path.exists())
            self.assertEqual(local.inspect()["status"], "empty")
            self.assertFalse(self.path.exists())
