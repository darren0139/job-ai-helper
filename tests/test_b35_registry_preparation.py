import unittest
from unittest.mock import patch
from taxonomy_discovery.technology_registry import TechnologyRegistry, get_default_registry, temporary_registry_scope
from tailoring import technology_display as display


class RegistryPreparationTests(unittest.TestCase):
    def test_real_registry_parity_and_scope_cleanup(self):
        registry = get_default_registry()
        expected = display._build_registry_entries(registry)
        labels = list(expected) + ['C#', 'unknown technology', 'React']
        categories = [display.intrinsic_category(label, entries=expected) for label in labels]
        with display.registry_preparation_diagnostics() as report:
            with display.registry_preparation_scope():
                self.assertEqual(display._registry_entries(), expected)
                self.assertEqual([display.intrinsic_category(label) for label in labels], categories)
                self.assertEqual(report['builds'], 1)
                self.assertEqual(report['hits'], len(labels))
            self.assertEqual(display._registry_entries(), expected)
            self.assertEqual(report['builds'], 2)

    def test_publication_and_review(self):
        original = get_default_registry()
        replacement = TechnologyRegistry(original.version, ())
        with display.registry_preparation_diagnostics() as report, display.registry_preparation_scope():
            self.assertTrue(display._registry_entries())
            with temporary_registry_scope(replacement):
                self.assertEqual(display._registry_entries(), {})
            self.assertTrue(display._registry_entries())
            with patch.object(display, 'get_default_registry', return_value=replacement):
                self.assertEqual(display._registry_entries(), {})
                self.assertEqual(display._registry_entries(), {})
            self.assertEqual(report['publication_changes'], 1)
            self.assertEqual(report['review_bypasses'], 1)

    def test_capacity_and_interruption(self):
        with display.registry_preparation_diagnostics() as report:
            with self.assertRaises(RuntimeError):
                with display.registry_preparation_scope(), patch.object(display, '_MAX_LABELS', 0):
                    display._registry_entries()
                    display._registry_entries()
                    raise RuntimeError('interrupt')
            self.assertEqual(report['capacity_bypasses'], 2)
            self.assertEqual(report['hits'], 0)
            self.assertIsNone(display._prepared_registry.get())
