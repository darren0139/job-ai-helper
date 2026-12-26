from __future__ import annotations

import unittest

from tailoring.unified_content_quality_b243 import audit, compare


class QualityCountIncentiveTests(unittest.TestCase):
    def test_raw_skill_count_does_not_improve_quality_and_old_behavior_fails(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": []}
        before = {"skill_lines": [{"category": "Tools & Platforms", "items": ["Docker"]}]}
        after = {"skill_lines": [{"category": "Tools & Platforms", "items": [
            "Docker", "audio systems", "UI implementation", "game systems"
        ]}]}

        old = audit(projects, before, analysis)
        new = audit(projects, after, analysis)
        result = compare(projects, before, projects, after, analysis)
        self.assertEqual(old["quality"], new["quality"])
        self.assertEqual((old["visible_skill_count"], new["visible_skill_count"]), (1, 4))
        self.assertEqual(result["status"], "equivalent")
        self.assertFalse(result["regression"])
        # Negative control: the former positive item-count vector slot reported
        # improvement when every other content facet was tied.
        old_vector = (*old["quality"][:5], old["visible_skill_count"], *old["quality"][6:])
        new_vector = (*new["quality"][:5], new["visible_skill_count"], *new["quality"][6:])
        self.assertGreater(new_vector, old_vector)

    def test_populated_category_count_is_diagnostic_only(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": []}
        before = {"skill_lines": [{"category": "Tools & Platforms", "items": ["Docker", "Git"]}]}
        after = {"skill_lines": [
            {"category": "Tools & Platforms", "items": ["Docker"]},
            {"category": "Programming", "items": ["Git"]},
        ]}
        old, new = audit(projects, before, analysis), audit(projects, after, analysis)
        result = compare(projects, before, projects, after, analysis)
        self.assertEqual((old["visible_category_count"], new["visible_category_count"]), (1, 2))
        self.assertEqual(old["quality"], new["quality"])
        self.assertEqual(result["status"], "equivalent")
        # Negative control: an old category-count tie-break would prefer after.
        old_vector = (*old["quality"], old["visible_category_count"])
        new_vector = (*new["quality"], new["visible_category_count"])
        self.assertGreater(new_vector, old_vector)

    def test_same_requirement_capabilities_receive_one_coverage_credit(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": [{"requirement_id": "req-ui", "text": "interface design"}]}
        first = {"skill_lines": [{"category": "Technical Skills", "items": ["UI implementation"]}],
                 "deterministic_skill_ranking": [{"skill": "UI implementation", "requirement_match_details": [
                     {"requirement_id": "req-ui", "match_label": "direct"}],
                     "skill_sources": ["evidence_library.skill"]}]}
        second = {"skill_lines": [{"category": "Technical Skills", "items": ["UI implementation", "interface design"]}],
                  "deterministic_skill_ranking": [
                      {"skill": "UI implementation", "requirement_match_details": [
                          {"requirement_id": "req-ui", "match_label": "direct"}],
                       "skill_sources": ["evidence_library.skill"]},
                      {"skill": "interface design", "requirement_match_details": [
                          {"requirement_id": "req-ui", "match_label": "transferable"}],
                       "skill_sources": ["resume.capabilities"]},
                  ]}
        first_audit, second_audit = audit(projects, first, analysis), audit(projects, second, analysis)
        self.assertEqual(first_audit["quality"][4], 1)
        self.assertEqual(second_audit["quality"][4], 1)
        self.assertEqual(first_audit["quality"][5], second_audit["quality"][5])

    def test_capability_without_requirement_witness_adds_no_credit(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": []}
        before = {"skill_lines": [{"category": "Technical Skills", "items": ["UI implementation"]}],
                  "deterministic_skill_ranking": [{"skill": "UI implementation", "b243_jd_relevance": 1}]}
        after = {"skill_lines": [{"category": "Technical Skills", "items": [
            "UI implementation", "game systems"
        ]}], "deterministic_skill_ranking": [
            {"skill": "UI implementation", "b243_jd_relevance": 1},
            {"skill": "game systems", "b243_jd_relevance": 1},
        ]}
        self.assertEqual(audit(projects, before, analysis)["quality"],
                         audit(projects, after, analysis)["quality"])

    def test_unproven_jd_named_technology_does_not_receive_skill_coverage(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": [{
            "requirement_id": "req-python", "text": "Python development",
        }]}
        empty = {"skill_lines": []}
        unsupported = {"skill_lines": [{"category": "Programming", "items": ["Python"]}]}
        self.assertEqual(audit(projects, empty, analysis)["quality"],
                         audit(projects, unsupported, analysis)["quality"])

    def test_distinct_authenticated_requirements_receive_distinct_credit(self):
        projects = {"recommended_projects": []}
        analysis = {"canonical_requirements": [
            {"requirement_id": "req-python", "text": "Python development"},
            {"requirement_id": "req-react", "text": "React development"},
        ]}
        one = {"skill_lines": [{"category": "Programming", "items": ["Python"]}],
               "deterministic_skill_ranking": [{"skill": "Python", "skill_sources": ["resume.languages"],
                   "requirement_match_details": [{"requirement_id": "req-python", "match_label": "direct"}]}]}
        two = {"skill_lines": [{"category": "Programming", "items": ["Python", "React"]}],
               "deterministic_skill_ranking": [
                   {"skill": "Python", "skill_sources": ["resume.languages"],
                    "requirement_match_details": [{"requirement_id": "req-python", "match_label": "direct"}]},
                   {"skill": "React", "skill_sources": ["evidence_library.skill"],
                    "requirement_match_details": [{"requirement_id": "req-react", "match_label": "direct"}]},
               ]}
        one_quality = audit(projects, one, analysis)["quality"]
        two_quality = audit(projects, two, analysis)["quality"]
        self.assertEqual((one_quality[4], two_quality[4]), (1, 2))
        self.assertGreater(two_quality, one_quality)


if __name__ == "__main__":
    unittest.main()
