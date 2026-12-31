from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
import shutil
import socket
import sqlite3
import unittest
import uuid

from tools import manager_replay_v2 as replay


def scratch_directory():
    root = Path(__file__).resolve().parents[1] / '.private-replay' / 'benchmark-unit-tests'
    root.mkdir(parents=True, exist_ok=True)
    path = root / ('manager-' + uuid.uuid4().hex)
    path.mkdir()
    return path


class DurableManagerReplayTests(unittest.TestCase):
    def setUp(self):
        self.work = scratch_directory()

    def tearDown(self):
        shutil.rmtree(self.work)

    def test_disposable_clone_does_not_change_source_and_integrity_guard_detects_change(self):
        source = self.work / 'source.sqlite3'
        with closing(sqlite3.connect(source)) as connection:
            with connection:
                connection.execute('CREATE TABLE evidence (value TEXT)')
                connection.execute('INSERT INTO evidence VALUES (?)', ('synthetic',))
        baseline = replay.database_integrity_snapshot(source)
        clone = self.work / 'clone.sqlite3'
        clone_hash = replay.create_disposable_database_clone(source, clone)
        self.assertTrue(clone_hash)
        self.assertEqual(replay.database_integrity_snapshot(source), baseline)
        with closing(sqlite3.connect(clone)) as connection:
            with connection:
                connection.execute('INSERT INTO evidence VALUES (?)', ('clone-only',))
        with closing(sqlite3.connect(source)) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM evidence').fetchone()[0], 1)
        with self.assertRaisesRegex(ValueError, 'synthetic replay failure') as failure:
            with replay.source_database_integrity_guard(source, baseline):
                raise ValueError('synthetic replay failure')
        self.assertTrue(failure.exception.source_database_integrity['unchanged'])
        with self.assertRaises(replay.SourceDatabaseChanged):
            with replay.source_database_integrity_guard(source, baseline):
                with closing(sqlite3.connect(source)) as connection:
                    with connection:
                        connection.execute('INSERT INTO evidence VALUES (?)', ('changed',))

    def test_manager_offline_guard_blocks_socket_connect(self):
        with replay.manager_offline_guards():
            with socket.socket() as connection:
                with self.assertRaisesRegex(RuntimeError, 'blocked network access'):
                    connection.connect(('127.0.0.1', 9))

    def test_restricted_router_sends_bound_and_default_application_paths_to_clone(self):
        source = self.work / 'source.sqlite3'
        clone = self.work / 'clone.sqlite3'
        render_cache = self.work / 'render-cache.sqlite3'
        with closing(sqlite3.connect(source)) as connection:
            connection.execute('CREATE TABLE route_check (value INTEGER)')
        replay.create_disposable_database_clone(source, clone)
        route = replay.create_restricted_database_router(
            repo=self.work, source=source, clone=clone, render_cache=render_cache,
            connect=sqlite3.connect)
        for requested in (source, self.work / 'data' / 'applications.db'):
            connection = route(requested)
            try:
                self.assertEqual(Path(connection.execute('PRAGMA database_list').fetchone()[2]).resolve(), clone.resolve())
            finally:
                connection.close()
        with self.assertRaisesRegex(AssertionError, 'blocked unexpected database access'):
            route(self.work / 'unexpected.sqlite3')

    def test_exact_case_binding_accepts_frozen_bytes_and_rejects_identity_or_artifact_mismatch(self):
        packet = self.work / 'packet'
        case_dir = packet / 'synthetic_case'
        case_dir.mkdir(parents=True)
        bundle = b'{"synthetic":true}'
        base = b'base-docx-fixture'
        final = b'final-docx-fixture'
        (case_dir / 'bundle.json').write_bytes(bundle)
        (case_dir / 'base.docx').write_bytes(base)
        (case_dir / 'final.docx').write_bytes(final)
        identity = {'base_sha256': replay.sha_bytes(base), 'final_sha256': replay.sha_bytes(final)}
        packet_case = {'case_id': 'synthetic_case', 'profile': 'synthetic', 'application_id': 7,
                       'generation_id': 'synthetic-generation', 'identity': identity}
        content = {'bundle': bundle, 'base_docx': base, 'final_docx': final}
        spec_path = self.work / 'spec.json'
        spec_case = {'case_id': 'synthetic_case', 'profile': 'synthetic', 'application_id': 7,
                     'generation_id': 'synthetic-generation', 'identity': identity,
                     'bundle': 'packet/synthetic_case/bundle.json',
                     'base_docx': 'packet/synthetic_case/base.docx',
                     'final_docx': 'packet/synthetic_case/final.docx', 'phase8': None}
        spec_path.write_text(json.dumps({'packet_digest': 'packet-digest', 'cases': [spec_case]}), encoding='utf-8')
        with unittest.mock.patch.object(replay.bench, 'packet_cases',
                                        return_value=({'digest': 'packet-digest'}, [(packet_case, {}, content)])):
            loaded = replay.load_exact_case(spec_path, packet, 'synthetic_case', repo=self.work / 'repo')
            self.assertEqual(loaded[2]['identity'], identity)
            spec_case['identity'] = {'base_sha256': 'wrong'}
            spec_path.write_text(json.dumps({'packet_digest': 'packet-digest', 'cases': [spec_case]}), encoding='utf-8')
            with self.assertRaisesRegex(replay.ReplayBlocked, 'artifact identity does not match'):
                replay.load_exact_case(spec_path, packet, 'synthetic_case', repo=self.work / 'repo')
            spec_case['identity'] = identity
            spec_case['final_docx'] = 'packet/synthetic_case/missing.docx'
            spec_path.write_text(json.dumps({'packet_digest': 'packet-digest', 'cases': [spec_case]}), encoding='utf-8')
            with self.assertRaisesRegex(replay.ReplayBlocked, 'artifact is missing'):
                replay.load_exact_case(spec_path, packet, 'synthetic_case', repo=self.work / 'repo')

    def test_runner_source_has_no_user_specific_paths_or_database_fallbacks(self):
        source = Path(replay.__file__).read_text(encoding='utf-8').casefold()
        for marker in ('visualizations', 'downloads\\', 'your_session', 'legacy_database_fallback'):
            self.assertNotIn(marker, source)
        self.assertIn('provider_call_telemetry', source)
        self.assertNotIn("'paid_calls': 0", source)


if __name__ == '__main__':
    unittest.main()
