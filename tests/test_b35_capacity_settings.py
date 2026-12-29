import tempfile
import unittest
from pathlib import Path

from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.b35_capacity_settings import capacity_scope, capacity_limit, capacity_source
from tailoring.b35_evidence_profile_reuse import evidence_profile_diagnostics


class CapacitySettingsTests(unittest.TestCase):
    def test_legacy_and_invalid_values(self):
        self.assertEqual(lifecycle.validate_settings({})['optimization_capacity']['entries'], 512)
        for name, (default, low, high) in lifecycle.OPTIMIZATION_CAPACITY.items():
            for value in (True, low - 1, high + 1, float(default)):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    lifecycle.validate_settings({'optimization_capacity': {name: value}})

    def test_snapshot_and_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache.db'
            lifecycle.save_settings(path, {'optimization_capacity': {'entries': 1024}})
            with capacity_scope(path):
                lifecycle.save_settings(path, {'optimization_capacity': {'entries': 256}})
                self.assertEqual(capacity_limit('entries', 512), 1024)
                with evidence_profile_diagnostics() as report:
                    pass
                self.assertEqual(report['limits']['entries'], 1024)
            self.assertEqual(capacity_limit('entries', 512), 512)
            with capacity_scope(path):
                self.assertEqual(capacity_limit('entries', 512), 256)

    def test_invalid_file_and_exception_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache.db'
            lifecycle.settings_path(path).write_text('invalid', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                with capacity_scope(path):
                    self.assertEqual(capacity_source(), 'invalid_settings_defaults')
                    raise RuntimeError('interrupted')
            self.assertEqual(capacity_source(), 'built_in_defaults')
