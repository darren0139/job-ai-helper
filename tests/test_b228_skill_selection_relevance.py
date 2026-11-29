from copy import deepcopy
import unittest

from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection


class SkillSelectionRelevanceTests(unittest.TestCase):
    def test_recognition_uses_owned_pool_and_keeps_native_evidence_labels(self):
        labels = ["PostgreSQL", "Python", "TypeScript", "GitHub Actions", "Automated Testing", "Blender", "data"]
        saved = {"deterministic_skill_ranking": [
            {"skill": label, "category": "Tools", "jd_relevance": 1, "evidence_strength": 2,
             "deterministic_priority_score": 24}
            for label in labels
        ], "evidence_supported_additions": ["Kubernetes"]}
        stable = {"canonical_requirements": [
            {"requirement_id": "database", "importance": "preferred", "text": "Proficiency in database"},
            {"requirement_id": "backend", "importance": "core",
             "text": "Proficiency in one or more backend languages (Java/.NET/Python/PHP)"},
            {"requirement_id": "build", "importance": "core", "capability_id": "operations.configuration",
             "text": "Using configuration management, integration and build automation tools to deploy applications"},
            {"requirement_id": "tests", "importance": "core", "capability_id": "quality.qa_testing",
             "text": "Execute unit, integration, system and user acceptance testing"},
            {"requirement_id": "data", "importance": "core", "text": "Data structures and algorithms"},
        ]}
        frozen = deepcopy(stable)
        result = apply_adaptive_skill_selection(saved, mode="balanced", stable_analysis=stable)
        rows = {row["skill"]: row for row in result["deterministic_skill_ranking"]}
        self.assertEqual(stable, frozen)
        self.assertEqual(set(rows), set(labels))
        self.assertEqual(rows["PostgreSQL"]["relevance_classification"], "relevant_implementation_technology")
        self.assertGreater(rows["PostgreSQL"]["jd_relevance"], 2)
        self.assertEqual(rows["Python"]["relevance_classification"], "accepted_alternative_technology")
        self.assertEqual(rows["TypeScript"]["selection_requirement_associations"], [])
        self.assertEqual(rows["GitHub Actions"]["relevance_classification"], "capability_related_supporting_skill")
        self.assertEqual(rows["Automated Testing"]["relevance_classification"], "capability_related_supporting_skill")
        self.assertFalse(rows["Automated Testing"].get("required_match"))
        for label in ("Blender", "data"):
            self.assertEqual(rows[label]["relevance_classification"], "unrelated_supported_skill")
        second = apply_adaptive_skill_selection(result, mode="balanced", stable_analysis=stable)
        self.assertEqual(second["deterministic_skill_ranking"], result["deterministic_skill_ranking"])
