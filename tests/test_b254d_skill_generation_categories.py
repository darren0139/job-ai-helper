from __future__ import annotations

import unittest

from tailoring.stable_tailoring_ranking import build_deterministic_skills_result
from tailoring.technology_display import skills_payload


class SkillGenerationCategoryTests(unittest.TestCase):
    def test_authenticated_database_skill_competes_at_generation_boundary(self) -> None:
        profile = {
            "skills": {
                "languages": ["C", "C++", "C#", "SQL"],
                "tools": ["AWS", "GitHub", "GitHub Actions"],
            }
        }
        evidence = [
            {
                "id": 44,
                "project_id": "project-1",
                "title": "Service project",
                "category": "Project",
                "skills": ["PostgreSQL"],
                "tools": ["Docker", "Kubernetes"],
            }
        ]
        selected_projects = {
            "recommended_projects": [
                {"project_id": "project-1", "title": "Service project"}
            ]
        }
        result = build_deterministic_skills_result(
            raw_result={},
            resume_profile=profile,
            evidence_items=evidence,
            stable_analysis={
                "canonical_requirements": [
                    {
                        "requirement_id": "requirement-1",
                        "text": "software development",
                        "importance": "preferred",
                        "explicit_only_requirement": False,
                    }
                ]
            },
            selected_projects_result=selected_projects,
            max_items=2,
        )

        ranking = {row["skill"]: row for row in result["deterministic_skill_ranking"]}
        selected = {
            item
            for line in result["skill_lines"]
            for item in line["items"]
        }
        self.assertTrue(ranking["PostgreSQL"]["selected_project_support"])
        self.assertIn("PostgreSQL", selected)
        self.assertNotIn("AWS", selected)
        self.assertNotIn("Unsupported Database", ranking)

        lines = {row["category"]: set(row["items"]) for row in result["skill_lines"]}
        self.assertEqual(lines["Backend & Database"], {"PostgreSQL"})
        self.assertEqual(lines["Cloud & DevOps"], {"Docker"})

    def test_generation_output_reuses_existing_alias_normalizer(self) -> None:
        result = build_deterministic_skills_result(
            raw_result={},
            resume_profile={
                "skills": {
                    "languages": ["C", "C++", "C#", "SQL"],
                    "platforms": ["Kubernetes"],
                    "tools": ["GitHub", "GitHub Actions"],
                }
            },
            evidence_items=[
                {
                    "id": 45,
                    "title": "Service project",
                    "category": "Project",
                    "skills": [],
                    "tools": ["K8s", "Docker"],
                }
            ],
            stable_analysis={
                "canonical_requirements": [
                    {
                        "requirement_id": "requirement-2",
                        "text": "software development",
                        "importance": "preferred",
                        "explicit_only_requirement": False,
                    }
                ]
            },
            max_items=30,
        )
        labels = [item for line in result["skill_lines"] for item in line["items"]]

        self.assertEqual(labels.count("Kubernetes"), 1)
        self.assertNotIn("K8s", labels)
        self.assertTrue({"C", "C++", "C#", "GitHub", "GitHub Actions"}.issubset(labels))
        from tailoring.technology_display import skill_identity

        identities = [skill_identity(label) for label in labels]
        self.assertEqual(len(identities), len(set(identities)))

    def test_legacy_fit_reuse_applies_display_policy_without_reselecting(self) -> None:
        from copy import deepcopy
        from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection

        source = {
            "skill_lines": [
                {"category": "Programming", "items": ["C#", "SQL"]},
                {"category": "DevOps & Tools", "items": ["Kubernetes", "K8s", "Docker"]},
            ],
            "deterministic_skill_ranking": [
                {"skill": "SQL", "skill_key": "sql", "category": "Programming"}
            ],
        }
        original = deepcopy(source)

        result = apply_adaptive_skill_selection(source, mode="legacy")

        groups = {row["category"]: row["items"] for row in result["skill_lines"]}
        self.assertEqual(groups["Programming"], ["C#"])
        self.assertEqual(groups["Backend & Database"], ["SQL"])
        self.assertEqual(groups["Cloud & DevOps"], ["Kubernetes", "Docker"])
        self.assertEqual(source, original)
        self.assertEqual(result["deterministic_skill_ranking"], source["deterministic_skill_ranking"])

    def test_sql_languages_and_devops_display_are_canonical_and_distinct(self) -> None:
        payload = {
            "skill_lines": [
                {"category": "Programming", "items": ["C", "C++", "C#", "SQL"]},
                {
                    "category": "DevOps & Tools",
                    "items": ["AWS", "Docker", "K8s", "Cloud Computing"],
                },
                {
                    "category": "Tools",
                    "items": ["GitHub", "GitHub Actions (CI)", "CI/CD", "GHCR",
                              "Grafana", "Prometheus", "JWT authentication"],
                },
            ]
        }

        result = skills_payload(payload)
        groups = {row["category"]: row["items"] for row in result["skill_lines"]}

        self.assertEqual(groups["Programming"], ["C", "C++", "C#"])
        self.assertEqual(groups["Tools"], ["GitHub"])
        self.assertEqual(groups["Cloud & DevOps"], [
            "AWS", "Docker", "K8s", "Cloud Computing", "GitHub Actions", "CI/CD",
            "GHCR", "Grafana", "Prometheus",
        ])
        self.assertEqual(groups["Backend & Database"], ["SQL", "JWT authentication"])
        self.assertNotIn("DevOps & Tools", groups)
        self.assertEqual(skills_payload(result), result)

        labels = [item for line in result["skill_lines"] for item in line["items"]]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertTrue({"C", "C++", "C#", "GitHub", "GitHub Actions"}.issubset(labels))


if __name__ == "__main__":
    unittest.main()
