import unittest
from unittest.mock import patch
from tailoring import capability_taxonomy as taxonomy


class RequirementClassificationReuseTests(unittest.TestCase):
    def test_evidence_independent_reuse(self):
        req = {'text': 'Experience with software integration'}
        texts = ['Integrated software components using APIs', 'Wrote documentation', '']
        expected = [taxonomy.evaluate_evidence(req, text) for text in texts]
        with patch.object(taxonomy, 'classify_requirement_diagnostics', wraps=taxonomy.classify_requirement_diagnostics) as classify:
            with taxonomy.requirement_classification_scope():
                self.assertEqual([taxonomy.evaluate_evidence(req, text) for text in texts], expected)
                self.assertEqual(classify.call_count, 1)
            taxonomy.evaluate_evidence(req, texts[0])
            self.assertEqual(classify.call_count, 2)

    def test_provenance_and_negative_results(self):
        req = {'text': 'unrecognizable xyz'}
        other = {**req, 'source_provenance': [{'parent_text': 'different'}]}
        with patch.object(taxonomy, 'classify_requirement_diagnostics', wraps=taxonomy.classify_requirement_diagnostics) as classify:
            with taxonomy.requirement_classification_scope():
                for row in (req, req, other, other):
                    self.assertIsNone(taxonomy.classify_requirement_record(row))
                self.assertEqual(classify.call_count, 2)

    def test_review_bypass(self):
        req = {'text': 'software integration'}
        current = taxonomy.get_default_taxonomy()
        with patch.object(taxonomy, 'classify_requirement_diagnostics', wraps=taxonomy.classify_requirement_diagnostics) as classify:
            with taxonomy.requirement_classification_scope():
                taxonomy.classify_requirement_record(req)
                with taxonomy.temporary_taxonomy_scope(current):
                    taxonomy.classify_requirement_record(req)
                    taxonomy.classify_requirement_record(req)
                taxonomy.classify_requirement_record(req)
                self.assertEqual(classify.call_count, 3)

    def test_registry_identity_change(self):
        from taxonomy_discovery import technology_registry as tr
        registry = tr.get_default_registry()
        req = {'text': 'software integration'}
        with patch.object(tr, 'get_default_registry', return_value=registry) as get_registry:
            with patch.object(taxonomy, 'classify_requirement_diagnostics', wraps=taxonomy.classify_requirement_diagnostics) as classify:
                with taxonomy.requirement_classification_scope():
                    taxonomy.classify_requirement_record(req)
                    taxonomy.classify_requirement_record(req)
                    get_registry.return_value = tr.TechnologyRegistry(registry.version, registry.entries)
                    taxonomy.classify_requirement_record(req)
                    self.assertEqual(classify.call_count, 2)
