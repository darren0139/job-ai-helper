import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tailoring import capability_taxonomy as taxonomy
from taxonomy_discovery import technology_registry as registry, source_authority


class PolicyPathReuseTests(unittest.TestCase):
    def test_currentness_without_repeated_resolution(self):
        for module, path_name, getter, loader in (
            (taxonomy, 'TAXONOMY_PATH', taxonomy.get_default_taxonomy, 'load_taxonomy'),
            (registry, 'REGISTRY_PATH', registry.get_default_registry, 'load_registry'),
        ):
            with self.subTest(module=module.__name__), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'policy.json'
                path.write_text('first')
                with patch.object(module, path_name, path), patch.object(module, loader, side_effect=lambda p: Path(p).read_text()) as load:
                    getter.cache_clear()
                    try:
                        with patch.object(Path, 'resolve', side_effect=AssertionError('unexpected resolution')):
                            self.assertEqual(getter(), 'first')
                            self.assertEqual(getter(), 'first')
                            self.assertEqual(load.call_count, 1)
                            replacement = path.with_suffix('.new')
                            replacement.write_text('other')
                            os.replace(replacement, path)
                            self.assertEqual(getter(), 'other')
                            self.assertEqual(load.call_count, 2)
                            path.unlink()
                            with self.assertRaises(FileNotFoundError):
                                getter()
                    finally:
                        getter.cache_clear()

    def test_source_authority_path_is_stable(self):
        expected = source_authority.default_source_authority_registry_path()
        with patch.object(Path, 'resolve', side_effect=AssertionError('unexpected resolution')):
            self.assertEqual(source_authority.default_source_authority_registry_path(), expected)
            self.assertEqual(source_authority.default_source_authority_registry_path(), expected)
