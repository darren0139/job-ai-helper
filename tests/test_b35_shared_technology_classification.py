from __future__ import annotations

import unittest

from tailoring.technology_display import skill_lines, _authenticated_tool_keys
from tailoring.technology_first_skill_admission import has_explicit_technology_source


class SharedTechnologyClassificationTests(unittest.TestCase):
    def test_explicit_sources_preserve_ranked_tools_category(self):
        for row in (
            {"skill": "Google Play", "skill_sources": ["resume.platforms"]},
            {"skill": "Traefik", "source_provenance": [{"source_field": "tools"}]},
            {"skill": "Example Platform", "skill_sources": ["resume.technologies"]},
        ):
            with self.subTest(row=row):
                self.assertTrue(has_explicit_technology_source(row))
                keys = _authenticated_tool_keys([row], {})
                lines = [{"category": "Tools & Platforms", "items": [row["skill"]]}]
                self.assertEqual(skill_lines(lines, authenticated_tool_keys=keys, entries={}), lines)

    def test_capability_and_missing_provenance_do_not_promote(self):
        for row in (
            {"skill": "Example capability", "skill_sources": ["evidence_library.skill"]},
            {"skill": "Example capability"},
        ):
            self.assertFalse(has_explicit_technology_source(row))
            self.assertEqual(skill_lines(
                [{"category": "Tools & Platforms", "items": [row["skill"]]}],
                authenticated_tool_keys=_authenticated_tool_keys([row], {}), entries={}),
                [{"category": "Technical Skills", "items": [row["skill"]]}])

    def test_intrinsic_category_still_wins(self):
        row = {"skill": "React", "skill_sources": ["resume.platforms"]}
        self.assertEqual(skill_lines(
            [{"category": "Tools & Platforms", "items": ["React"]}],
            authenticated_tool_keys=_authenticated_tool_keys([row], {}), entries={}),
            [{"category": "Frameworks & Libraries", "items": ["React"]}])


if __name__ == "__main__":
    unittest.main()
