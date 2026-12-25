from copy import deepcopy
import unittest

from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection


class SkillSelectionRelevanceTests(unittest.TestCase):
    def test_recognition_uses_owned_pool_and_keeps_native_evidence_labels(self):
        labels = ["PostgreSQL", "Python", "TypeScript", "GitHub Actions", "Automated Testing", "Blender", "data"]
        saved = {"deterministic_skill_ranking": [
            {"skill": label, "category": "Tools", "jd_relevance": 1, "evidence_strength": 2,
             "deterministic_priority_score": 24,
             "skill_sources": ["evidence_library.tool"] if label in {"PostgreSQL", "Python", "TypeScript", "GitHub Actions"}
             else ["evidence_library.skill"]}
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

    def test_supported_literal_framework_in_compound_jd_is_ranked_without_awarding_credit(self):
        stable = {"canonical_requirements": [{
            "requirement_id": "web-stack", "importance": "core",
            "text": "Develop full-stack applications using Java, Spring Boot and Maven.",
            "match_label": "none", "evidence_strength": 0,
        }]}
        source = {"deterministic_skill_ranking": [
            {"skill": "Spring Boot", "category": "Backend & Database", "resume_support": True,
             "jd_relevance": 2, "evidence_strength": 3, "deterministic_priority_score": 45},
            {"skill": "Spring", "category": "Backend & Database", "resume_support": True,
             "jd_relevance": 2, "evidence_strength": 3, "deterministic_priority_score": 45},
        ]}
        initial = deepcopy(stable)
        result = apply_adaptive_skill_selection(source, mode="full_pool_optimized", stable_analysis=stable)
        framework, other = result["deterministic_skill_ranking"]
        self.assertEqual(framework["relevance_classification"], "exact_named_jd_technology")
        self.assertEqual(framework["selection_requirement_associations"][0]["requirement_id"], "web-stack")
        self.assertFalse(framework.get("required_match", False))
        self.assertEqual(other["selection_requirement_associations"], [])
        self.assertEqual(stable, initial)

    def test_adaptive_modes_distinguish_rendering_eligibility_and_manual_identity(self):
        labels = ["Python", "C", "C++", "C#", "F#", *[f"Tool {index:03}" for index in range(126)]]
        saved = {"deterministic_skill_ranking": [
            {"skill": label, "category": "Programming" if index < 5 else "Tools",
             "evidence_strength": 3, "jd_relevance": 2, "deterministic_priority_score": 42,
             "skill_sources": ["resume.languages"] if index < 5 else ["evidence_library.tool"]}
            for index, label in enumerate(labels)
        ]}
        stable = {"canonical_requirements": [
            {"requirement_id": "language", "importance": "core", "text": "Proficiency in Python"},
        ]}
        focused = apply_adaptive_skill_selection(saved, mode="jd_focused", stable_analysis=stable)
        balanced = apply_adaptive_skill_selection(saved, mode="balanced", stable_analysis=stable)
        preserve = apply_adaptive_skill_selection(saved, mode="preserve_supported", stable_analysis=stable)
        full = apply_adaptive_skill_selection(saved, mode="preserve_supported", stable_analysis=stable,
                                              allow_skills_compaction=False)
        manual = apply_adaptive_skill_selection(saved, mode="manual", stable_analysis=stable,
                                                selected_keys=["C", "C++", "C#", "F#"])
        self.assertEqual(focused["adaptive_fit_selection"]["selected_count"], 8)
        self.assertEqual(focused["skill_priorities"][0]["skill"], "Python")
        self.assertEqual(balanced["adaptive_fit_selection"]["selected_count"], 24)
        receipt = preserve["adaptive_fit_selection"]
        # No prior skill_lines footprint: the current minimum-eight seed applies.
        self.assertEqual(receipt["initial_rendered_skill_count"], 8)
        self.assertEqual(receipt["selected_count"], 8)
        eligible = receipt["restoration_eligible_skill_keys"]
        selected = receipt["selected_skill_keys"]
        deferred = receipt["initially_deferred_skill_keys"]
        self.assertEqual(len(eligible), 131)
        self.assertEqual(len(set(eligible)), 131)
        self.assertEqual(len(deferred), 123)
        self.assertEqual(len(set(selected)), 8)
        self.assertEqual(len(set(deferred)), 123)
        self.assertEqual(set(selected) | set(deferred), set(eligible))
        self.assertFalse(set(selected) & set(deferred))
        self.assertEqual(preserve["skill_priorities"][0]["skill"], "Python")
        self.assertEqual(receipt["protected_skill_keys"], [])
        self.assertEqual(full["adaptive_fit_selection"]["selected_count"], 131)
        self.assertEqual(full["adaptive_fit_selection"]["restoration_eligible_skill_keys"], [])
        self.assertEqual({row["skill"] for row in manual["skill_priorities"]}, {"C", "C++", "C#", "F#"})
