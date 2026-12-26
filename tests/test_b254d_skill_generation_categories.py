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
        self.assertEqual(lines["Databases & Data"], {"PostgreSQL"})
        self.assertEqual(lines["Tools & Platforms"], {"Docker"})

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
                {"skill": "C#", "skill_key": "c#", "category": "Programming", "skill_sources": ["resume.languages"]},
                {"skill": "SQL", "skill_key": "sql", "category": "Programming", "skill_sources": ["resume.languages"]},
                {"skill": "Kubernetes", "skill_key": "kubernetes", "category": "Tools & Platforms", "skill_sources": ["resume.platforms"]},
                {"skill": "K8s", "skill_key": "k8s", "category": "Tools & Platforms", "skill_sources": ["resume.platforms"]},
                {"skill": "Docker", "skill_key": "docker", "category": "Tools & Platforms", "skill_sources": ["resume.tools"]},
            ],
        }
        original = deepcopy(source)

        result = apply_adaptive_skill_selection(source, mode="legacy")

        groups = {row["category"]: row["items"] for row in result["skill_lines"]}
        self.assertEqual(groups["Programming"], ["C#"])
        self.assertEqual(groups["Databases & Data"], ["SQL"])
        self.assertEqual(groups["Tools & Platforms"], ["Kubernetes", "Docker"])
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
        self.assertEqual(groups["Tools & Platforms"], [
            "AWS", "Docker", "K8s", "Cloud Computing", "GitHub", "GitHub Actions", "CI/CD",
            "GHCR", "Grafana", "Prometheus",
        ])
        self.assertEqual(groups["Databases & Data"], ["SQL"])
        self.assertEqual(groups["Technical Skills"], ["JWT authentication"])
        self.assertNotIn("DevOps & Tools", groups)
        self.assertEqual(
            list(groups.keys()),
            ["Programming", "Databases & Data", "Tools & Platforms", "Technical Skills"],
        )
        self.assertEqual(skills_payload(result), result)

        generic_tools = skills_payload({"skill_lines": [
            {"category": "Tools", "items": ["audio systems"]},
        ]})
        self.assertEqual(generic_tools["skill_lines"], [
            {"category": "Technical Skills", "items": ["audio systems"]},
        ])

        labels = [item for line in result["skill_lines"] for item in line["items"]]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertTrue({"C", "C++", "C#", "GitHub", "GitHub Actions"}.issubset(labels))

    def test_four_primary_categories_optional_technical_and_display_readback(self) -> None:
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from docx import Document
        from tailoring.technology_display import (
            ALL_DISPLAY_CATEGORIES, DISPLAY_CATEGORIES, OPTIONAL_DISPLAY_CATEGORIES,
            audit_docx_display, intrinsic_category,
        )

        self.assertEqual(
            DISPLAY_CATEGORIES,
            (
                "Programming",
                "Frameworks & Libraries",
                "Databases & Data",
                "Tools & Platforms",
            ),
        )
        self.assertEqual(OPTIONAL_DISPLAY_CATEGORIES, ("Technical Skills",))
        self.assertEqual(ALL_DISPLAY_CATEGORIES[-1], "Technical Skills")
        self.assertEqual(intrinsic_category("Python unittest"), "Frameworks & Libraries")
        self.assertEqual(intrinsic_category("Android Studio"), "Tools & Platforms")
        self.assertEqual(intrinsic_category("Jetpack Compose"), "Frameworks & Libraries")
        self.assertEqual(intrinsic_category("Spring Boot"), "Frameworks & Libraries")
        self.assertEqual(intrinsic_category("Unity"), "Frameworks & Libraries")
        self.assertEqual(intrinsic_category("FMOD"), "Frameworks & Libraries")
        self.assertEqual(intrinsic_category("PostgREST"), "Databases & Data")
        self.assertEqual(intrinsic_category("RAG"), "Databases & Data")
        self.assertEqual(intrinsic_category("SQL Server"), "Databases & Data")
        self.assertIsNone(intrinsic_category("Unknown Proprietary Tool"))

        payload = {
            "skill_lines": [
                {"category": "Tools", "items": ["Android Studio", "Git/GitHub", "GitHub", "GitHub Actions", "CI/CD"]},
                {"category": "Backend & Database", "items": ["PostgreSQL", "SQL", "SQL Server", "PostgREST", "RAG"]},
                {"category": "Web & App", "items": ["Jetpack Compose", "Spring Boot", "Python unittest"]},
                {"category": "Game & Engine", "items": ["Unity", "FMOD"]},
                {"category": "Programming", "items": ["Python"]},
            ]
        }
        normalized = skills_payload(payload)
        self.assertEqual(skills_payload(normalized), normalized)
        self.assertNotIn("Technical Skills", [row["category"] for row in normalized["skill_lines"]])
        self.assertEqual(
            [row["category"] for row in normalized["skill_lines"]],
            ["Programming", "Frameworks & Libraries", "Databases & Data", "Tools & Platforms"],
        )

        with TemporaryDirectory() as directory:
            path = Path(directory) / "optional_technical.docx"
            doc = Document()
            doc.add_paragraph("SKILLS")
            for row in normalized["skill_lines"]:
                doc.add_paragraph(f"{row['category']}: {', '.join(row['items'])}")
            doc.add_paragraph("Technical Skills: Unknown Proprietary Tool")
            doc.save(path)
            digest = sha256(path.read_bytes()).hexdigest()
            audit = audit_docx_display(
                path,
                {"tailored_projects_used": {}, "tailored_skills_used": normalized},
                expected_sha256=digest,
            )
        self.assertTrue(audit["category_order_valid"])
        self.assertEqual(audit["duplicates"], [])
        self.assertEqual(
            audit["unclassified_skills"],
            [{"skill": "Unknown Proprietary Tool", "category": "Technical Skills"}],
        )


if __name__ == "__main__":
    unittest.main()
