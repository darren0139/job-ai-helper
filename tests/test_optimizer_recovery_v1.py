"""Source recovery and cache tests. No application database or model provider."""
from __future__ import annotations

import ast
from contextlib import closing
import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from tailoring.optimizer_search_checkpoint import SearchCheckpoint, checkpoint_identity
from tailoring.phase9f_bullet_redundancy import same_achievement
from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects

ROOT = Path(__file__).resolve().parents[1]


class CheckpointRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'search.sqlite3'
        self.identity = checkpoint_identity(application_id=162, input_fingerprint='fit',
                                            renderer='renderer', authority='jd1', source_pool=['pool'])
        self.cache = SearchCheckpoint(self.path, self.identity)

    def test_roundtrip_and_other_context(self):
        queue = {'pending': [{'signature': 'first'}, {'signature': 'second'}]}
        self.cache.save('search', queue)
        self.cache.save('first', {'reason': 'native_overflow', 'conclusive': True, 'pages': 2})
        self.assertEqual(self.cache.load()['search'], queue)
        self.assertTrue(self.cache.load()['first']['conclusive'])
        self.assertEqual(SearchCheckpoint(self.path, 'other').load(), {})

    def test_context_identity_changes_with_authority_and_pool(self):
        args = dict(application_id=162, input_fingerprint='fit', renderer='renderer',
                    authority='jd1', source_pool=['pool'])
        for key, value in [('application_id', 163), ('input_fingerprint', 'other'),
                           ('renderer', 'new'), ('authority', 'jd2'), ('source_pool', ['different'])]:
            self.assertNotEqual(self.identity, checkpoint_identity(**{**args, key: value}))

    def test_bad_compressed_row_fails_open(self):
        self.cache.save('search', {'pending': []})
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('UPDATE optimizer_search_checkpoints SET payload=?', (b'not a zlib stream',))
        self.assertEqual(self.cache.load(), {})
        self.assertEqual(self.cache.errors, 1)

    def test_invalid_json_shape_fails_open(self):
        self.cache.save('search', {'pending': []})
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('UPDATE optimizer_search_checkpoints SET payload=?', (zlib.compress(b'[]'),))
        self.assertEqual(self.cache.load(), {})
        self.assertEqual(self.cache.errors, 1)

    def test_oversized_uncompressed_payload_rejected_on_save_and_load(self):
        self.cache.save('search', {'pending': []})
        with patch('tailoring.optimizer_search_checkpoint.MAX_UNCOMPRESSED', 128):
            self.cache.save('large', {'text': 'x' * 200})
            self.assertNotIn('large', self.cache.load())
            with closing(sqlite3.connect(self.path)) as conn, conn:
                conn.execute('UPDATE optimizer_search_checkpoints SET payload=?',
                             (zlib.compress(b'{"text":"' + b'x' * 200 + b'"}'),))
            self.assertEqual(self.cache.load(), {})
        self.assertEqual(self.cache.errors, 2)

    def test_item_bound(self):
        with patch('tailoring.optimizer_search_checkpoint.MAX_ITEMS', 3):
            for i in range(6):
                self.cache.save(str(i), {'conclusive': True})
            self.cache.save('search', {'pending': []})
            self.assertEqual(len(self.cache.load()), 3)

    def test_io_error_is_optional(self):
        self.cache.path = self.path.parent  # SQLite cannot open a directory as DB.
        self.cache.save('search', {'pending': []})
        self.assertEqual(self.cache.load(), {})
        self.assertEqual(self.cache.errors, 2)


class SourceRecoveryTests(unittest.TestCase):
    def test_legacy_fit_does_not_reference_normal_lifecycle_warm_state(self):
        tree = ast.parse((ROOT / 'database/phase9f_tailoring_execution_manager.py').read_bytes())
        legacy = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                      and node.name == 'execute_phase9f_tailoring')
        names = {node.id for node in ast.walk(legacy) if isinstance(node, ast.Name)}
        self.assertNotIn('warm_fit', names)
        self.assertNotIn('_compatible_warm_start', names)

    def test_distinct_non_ascii_achievement_not_collapsed(self):
        self.assertFalse(same_achievement('Built dashboard 客户', 'Built dashboard 财务'))
        self.assertTrue(same_achievement('Built dashboard 客户', 'Built dashboard 客户'))
        self.assertTrue(same_achievement("Integrated team members’ code into a working build and implemented image-attachment support using Coil.", "Implemented image attachment support using Coil."))
        raw = {'recommended_projects': [{'title': 'Project', 'draft_bullets':
               ['Built dashboard 客户', 'Built dashboard 财务']}]}
        self.assertEqual(dedupe_prepared_projects(raw)['recommended_projects'][0]['draft_bullets'],
                         raw['recommended_projects'][0]['draft_bullets'])

    def test_normal_fit_can_continue_budget_limited_search(self):
        tree = ast.parse((ROOT / 'database/phase9f_tailoring_execution_manager.py').read_bytes())
        normal = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                      and node.name == '_run_phase9f_normal_fit')
        names = {node.id for node in ast.walk(normal) if isinstance(node, ast.Name)}
        self.assertIn('resume_requested', names)
        self.assertIn('_compatible_warm_start', names)


if __name__ == '__main__':
    unittest.main()
