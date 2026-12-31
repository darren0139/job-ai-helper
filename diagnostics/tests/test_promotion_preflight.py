import copy
import json
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.guards.architecture_guards import MANDATORY_B35_CONTRACTS, guard_mandatory_b35_contracts
from diagnostics.tools.promotion_preflight import inventory, private_artifact, validation_issues, native_observation_issues, native_acceptance_gaps


class PromotionTests(unittest.TestCase):
    def test_committed_range_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root).decode().strip()
            git('init', '-q')
            git('config', 'user.name', 'Fixture')
            git('config', 'user.email', 'fixture@example.invalid')
            (root / 'source.py').write_text('old')
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            (root / 'source.py').write_text('new')
            (root / 'private.zip').write_bytes(b'fixture')
            git('add', '.')
            git('commit', '-qm', 'candidate')
            result = inventory(root, base)
            self.assertEqual(result['base'], base)
            self.assertEqual(result['source'], ['source.py'])
            self.assertEqual(result['committed_artifacts'], ['private.zip'])
            self.assertEqual(result['tracked_changes'], [])
            self.assertEqual(inventory(root)['source'], [])
            with self.assertRaises(subprocess.CalledProcessError):
                inventory(root, 'invalid-ref')

    def test_bound_evidence_rejects_mismatch(self):
        from diagnostics.tools.promotion_preflight import promotion_identity, read_json
        root = Path(__file__).resolve().parents[2]
        current = {'base': 'base', 'head': 'head', 'source': ['source.py'],
                   'committed_changes': ['source.py'], 'tracked_changes': [], 'staged': [],
                   'committed_artifacts': [], 'staged_artifacts': [],
                   'source_digest': 'digest', 'source_hashes': {'source.py': 'hash'}}
        identity = promotion_identity(current)
        plan = {'tests': [{'path': 'test.py', 'executable': True}]}
        report = {'repository_root': str(root), 'exit_code': 4, 'dry_run': False,
                  'execution': {'executed': True},
                  'tests': [{'path': 'test.py', 'status': 'passed', 'returncode': 0}],
                  'promotion_binding': {'schema': 'b35-promotion-binding-v1',
                                        'before': identity, 'after': identity, 'destination': 'target'}}
        def issues(value):
            return validation_issues(plan, [value], [{'inventory': current}], current, root, None)
        with patch('diagnostics.tools.promotion_preflight.git', return_value='tree'):
            self.assertEqual(issues(report), [])
            self.assertTrue(issues({**report, 'promotion_binding': {}}))
            self.assertTrue(issues({**report, 'exit_code': 1}))
            self.assertTrue(issues({**report, 'promotion_binding': {**report['promotion_binding'],
                                                                  'after': {**identity, 'head': 'other'}}}))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.json'
            for encoding in ('utf-8', 'utf-8-sig', 'utf-16'):
                path.write_text(json.dumps(report), encoding=encoding)
                self.assertEqual(read_json(path), report)

    def test_artifacts_and_source(self):
        for path in ('app27_replay.json', 'data/applications.db', 'outputs/test.docx', 'foo.zip', 'tmp/test.py', 'run.log', 'cache/payload.json', 'other.sqlite3-journal', 'replay_diagnostic.json'):
            self.assertTrue(private_artifact(path), path)
        for path in ('tailoring/new.py', 'tests/test_new.py', 'diagnostics/registry/regression_registry.json', 'Disposable_Streamlit.cmd'):
            self.assertFalse(private_artifact(path), path)

    def test_stale_or_incomplete_execution_blocks(self):
        root = Path(__file__).resolve().parents[2]
        registry = root / 'diagnostics/registry/regression_registry.json'
        plan = {'tests': [{'path': 'tests/test_new.py', 'executable': True}]}
        current = {'source_digest': 'a', 'head': 'b', 'source_hashes': {'source.py': '1'}}
        report = {'dry_run': False, 'execution': {'executed': True}, 'exit_code': 0,
                  'repository_root': str(root),
                  'tests': [{'path': 'tests/test_new.py', 'status': 'passed', 'returncode': 0}]}
        snapshot = {'inventory': current.copy()}

        def issues(reports, snapshots, inventory=current):
            return validation_issues(plan, reports, snapshots, inventory, root, registry)

        self.assertEqual(issues([report], [snapshot]), [])
        self.assertTrue(issues([report], []))
        self.assertTrue(issues([report], [{"inventory": {**current, "base": "other"}}]))
        self.assertTrue(issues([{**report, 'tests': []}], [snapshot]))
        self.assertTrue(issues([{**report, 'dry_run': True}], [snapshot]))
        self.assertTrue(issues([{**report, 'repository_root': 'other'}], [snapshot]))
        changed = {**current, 'source_digest': 'changed', 'source_hashes': {'source.py': '2'}}
        with patch('diagnostics.tools.promotion_preflight.plan_for_paths', return_value={**plan, 'exit_code': 0}):
            self.assertTrue(issues([report], [snapshot], changed))
            self.assertEqual(issues([report, report], [snapshot, {'inventory': changed}], changed), [])

    def test_native_observation_requires_current_version_and_exact_bytes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artifacts = {}
            for kind, directory in (('docx', 'tailored_resumes'), ('pdf', 'resume_previews')):
                path = root / 'outputs' / directory / ('candidate.' + kind)
                path.parent.mkdir(parents=True)
                path.write_bytes(kind.encode())
                artifacts[kind] = {'filename': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            observation = {'runs': [{'search_version': 'v', 'generation_id': 'g', 'verification_id': 'p8',
                                      'campaign': {'constructed_candidate_count': 1, 'challenger_native_verifications': 1},
                                      'artifacts': artifacts}]}
            self.assertEqual(native_observation_issues(root, observation, 'v'), [])
            self.assertTrue(native_observation_issues(root, observation, 'old'))
            self.assertTrue(native_acceptance_gaps(root, None, {'source_digest': 'x'}))
            path.write_bytes(b'changed')
            self.assertTrue(native_observation_issues(root, observation, 'v'))

    def test_mandatory_contract_removal_or_weakened_floor_fails(self):
        root = Path(__file__).resolve().parents[2]
        original = json.loads((root / 'diagnostics/registry/regression_registry.json').read_text())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'registry.json'
            for pid in MANDATORY_B35_CONTRACTS:
                for field in ('registration', 'source_paths', 'test_paths', 'defect_ids', 'required_validation_level'):
                    data = copy.deepcopy(original)
                    entry = next(e for e in data['entries'] if e['protection_id'] == pid)
                    if field == 'registration':
                        data['entries'].remove(entry)
                    else:
                        entry[field] = 'L0' if field == 'required_validation_level' else entry[field][1:]
                    path.write_text(json.dumps(data), encoding='utf-8')
                    self.assertEqual(guard_mandatory_b35_contracts(path)['status'], 'failed', (pid, field))
