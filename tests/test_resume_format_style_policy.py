from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.shared import Pt

from database import user_profile_manager as profile_manager
from resume_builder.project_header_format import (
    build_project_title,
    format_project_metadata,
    inline_project_header,
    normalise_project_header_layout,
    normalise_project_metadata_style,
    split_legacy_project_title,
)
from resume_builder.docx_projects_skills_replacer import (
    apply_source_project_display_fallbacks,
    replace_projects_section,
)
from tailoring.project_section_tailor import (
    _evidence_item_to_candidate,
    build_project_candidate_pool,
)


class ResumeFormatStylePolicyTests(unittest.TestCase):
    def test_pipe_groups_are_semantic_not_baked_into_title(self):
        project = {
            "title": "CyberSphere",
            "resume_header_tools": ["Unity Engine", "C#"],
            "resume_header_context": ["Team of 2", "Published on Google Play"],
        }
        self.assertEqual(build_project_title(project), "CyberSphere")
        self.assertEqual(
            format_project_metadata(project, style="pipes"),
            "Unity Engine, C# | Team of 2 | Published on Google Play",
        )
        self.assertEqual(
            inline_project_header(project, style="pipes"),
            "CyberSphere | Unity Engine, C# | Team of 2 | Published on Google Play",
        )

    def test_parentheses_remain_legacy_option(self):
        project = {
            "title": "CyberSphere",
            "resume_header_tools": ["Unity Engine", "C#"],
            "resume_header_context": ["Team of 2"],
        }
        self.assertEqual(
            inline_project_header(project, style="parentheses"),
            "CyberSphere (Unity Engine, C#, Team of 2)",
        )

    def test_subtitle_is_separate_from_metadata(self):
        project = {
            "title": "RequestFlow",
            "subtitle": "IT Service Request Tracker",
            "resume_header_tools": ["React", "TypeScript", "FastAPI"],
            "resume_header_context": ["Individual Project"],
        }
        self.assertEqual(
            build_project_title(project),
            "RequestFlow — IT Service Request Tracker",
        )
        self.assertEqual(
            format_project_metadata(project, style="pipes"),
            "React, TypeScript, FastAPI | Individual Project",
        )

    def test_source_title_with_separately_filled_subtitle_is_not_duplicated(self):
        project = {
            "title": "Job AI Helper — AI-Powered Resume Tailoring System",
            "subtitle": "AI-Powered Resume Tailoring System",
        }
        self.assertEqual(
            build_project_title(project),
            "Job AI Helper — AI-Powered Resume Tailoring System",
        )

    def test_source_fallback_does_not_duplicate_full_title_subtitle(self):
        with tempfile.TemporaryDirectory() as temporary:
            source_path = Path(temporary) / "base.docx"
            document = Document()
            document.add_paragraph("PROJECTS")
            heading = document.add_paragraph()
            heading.add_run("Job AI Helper — AI-Powered Resume Tailoring System")
            heading.add_run("\tMay 2026 - Dec 2026")
            document.add_paragraph("Python, Streamlit | Team of 2")
            document.add_paragraph("• Built the source workflow.")
            document.add_paragraph("SKILLS")
            document.add_paragraph("Programming: Python")
            document.save(source_path)
            incoming = {"recommended_projects": [{
                "title":"Job AI Helper — AI-Powered Resume Tailoring System",
                "draft_bullets":["Built the tailored workflow."],
            }]}
            enriched = apply_source_project_display_fallbacks(source_path, incoming)
        project = enriched["recommended_projects"][0]
        self.assertEqual(project["subtitle"], "AI-Powered Resume Tailoring System")
        self.assertEqual(project["display_title"], "Job AI Helper — AI-Powered Resume Tailoring System")

    def test_project_header_policy_is_part_of_fit_cache_identity(self):
        from resume_builder.project_header_format import VERSION
        from tailoring.quality_cache_inspector_b2550f import (
            fit_policy_identity, inspect_saved_quality_cache,
        )
        from tailoring.resume_quality_inspector_b254e import VERSION as inspector_version

        current = fit_policy_identity()
        self.assertEqual(current["project_header_format"], VERSION)
        self.assertEqual(current["resume_quality_inspector"], inspector_version)
        old = {key:value for key, value in current.items()
               if key not in {"project_header_format", "resume_quality_inspector"}}
        report = inspect_saved_quality_cache({"generation_settings": {
            "phase9f_f_normal_lifecycle": {"fit": {"quality_policy_identity": old}}
        }})
        self.assertEqual(report["fit_cache"]["compatibility"], "stale")
        old_portfolio = dict(current)
        old_portfolio["portfolio_quality_selection"] = "portfolio-quality-selection-v312b54e-whole-resume-marginal-v2"
        old_portfolio["adaptive_project_selection"] = "adaptive-project-selection-v3-b254e-whole-resume-marginal-v2"
        stale_portfolio = inspect_saved_quality_cache({"generation_settings": {
            "phase9f_f_normal_lifecycle": {"fit": {"quality_policy_identity": old_portfolio}}
        }})
        self.assertEqual(stale_portfolio["fit_cache"]["compatibility"], "stale")

    def test_legacy_title_parser(self):
        parsed = split_legacy_project_title(
            "CyberSphere (Unity Engine, Team of 2, Published on Google Play)"
        )
        self.assertEqual(parsed["title"], "CyberSphere")
        self.assertEqual(parsed["resume_header_tools"], ["Unity Engine"])
        self.assertEqual(
            parsed["resume_header_context"],
            ["Team of 2", "Published on Google Play"],
        )
        self.assertTrue(parsed["legacy_metadata_found"])

    def test_defaults_fail_safe(self):
        self.assertEqual(normalise_project_header_layout("nonsense"), "auto")
        self.assertEqual(normalise_project_metadata_style("nonsense"), "pipes")

    def test_evidence_candidate_propagates_metadata(self):
        candidate = _evidence_item_to_candidate({
            "category": "Project",
            "title": "CyberSphere",
            "subtitle": "",
            "description": "Built gameplay systems.",
            "period": "Jan 2018 - Feb 2018",
            "skills": ["Gameplay scripting"],
            "tools": ["Unity Engine", "C#"],
            "resume_header_tools": ["Unity Engine", "C#"],
            "resume_header_context": ["Team of 2", "Published on Google Play"],
            "impact": "Published mobile game",
        })
        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["title"], "CyberSphere")
        self.assertEqual(candidate["resume_header_tools"], ["Unity Engine", "C#"])

    def test_resume_subtitle_survives_empty_evidence_display_fields(self):
        pool = build_project_candidate_pool(
            resume_profile={
                "projects": [
                    {
                        "title": (
                            "Job AI Helper — AI-Powered Resume Tailoring System"
                        ),
                        "date": "May 2026 - Aug 2026",
                        "bullets": ["Built the application."],
                    }
                ]
            },
            evidence_items=[
                {
                    "category": "Project",
                    "title": "Job AI Helper",
                    "description": "Built the application.",
                    "period": "May 2026 - Aug 2026",
                    "tools": ["Python", "Streamlit", "OpenAI API"],
                    "resume_header_tools": [],
                    "resume_header_context": [],
                }
            ],
        )
        self.assertEqual(len(pool), 1)
        project = pool[0]
        self.assertEqual(project["title"], "Job AI Helper")
        self.assertEqual(
            project["subtitle"],
            "AI-Powered Resume Tailoring System",
        )
        self.assertEqual(
            project["display_title"],
            "Job AI Helper — AI-Powered Resume Tailoring System",
        )
        self.assertEqual(
            project["canonical_tools"],
            ["Python", "Streamlit", "OpenAI API"],
        )

    def test_source_docx_fallback_preserves_stacked_groups_and_metadata_style(self):
        with tempfile.TemporaryDirectory() as temporary:
            source_path = Path(temporary) / "base.docx"
            document = Document()

            document.add_paragraph("WORK EXPERIENCE")
            experience_title = document.add_paragraph()
            experience_title.add_run("Example Company — Software Engineer")
            experience_title.add_run("\tMay 2025 - Apr 2026")
            document.add_paragraph(
                "Project Context | Python, Docker | Team of 2"
            )
            document.add_paragraph("• Preserved work-experience bullet.")

            document.add_paragraph("PROJECTS")
            title_paragraph = document.add_paragraph()
            title_run = title_paragraph.add_run(
                "Job AI Helper — AI-Powered Resume Tailoring System"
            )
            title_run.bold = True
            title_paragraph.add_run("\tMay 2026 - Aug 2026")

            metadata_paragraph = document.add_paragraph()
            metadata_paragraph.paragraph_format.space_before = Pt(2)
            metadata_paragraph.paragraph_format.space_after = Pt(1)
            metadata_run = metadata_paragraph.add_run(
                "Python, Streamlit, OpenAI, SQLite, ChromaDB"
                " | GitHub Actions | Individual Project"
            )
            metadata_run.italic = False

            document.add_paragraph("• Original project bullet.")
            document.add_paragraph("SKILLS")
            document.add_paragraph("Programming: Python")
            document.save(source_path)

            tailored = {
                "recommended_projects": [
                    {
                        "title": "Job AI Helper",
                        "subtitle": "",
                        "display_title": "Job AI Helper",
                        "resume_header_tools": [],
                        "resume_header_context": [],
                        "canonical_tools": [
                            "Python",
                            "Streamlit",
                            "OpenAI API",
                            "SQLite",
                            "ChromaDB",
                            "LiteLLM",
                            "pypdf",
                            "python-docx",
                            "GitHub",
                            "GitHub Actions (CI)",
                        ],
                        "period": "May 2026 - Aug 2026",
                        "draft_bullets": ["Tailored project bullet."],
                    }
                ]
            }

            enriched = apply_source_project_display_fallbacks(
                source_path,
                tailored,
            )
            project = enriched["recommended_projects"][0]
            self.assertEqual(
                project["subtitle"],
                "AI-Powered Resume Tailoring System",
            )
            self.assertEqual(
                project["resume_header_tools"],
                ["Python", "Streamlit", "OpenAI", "SQLite", "ChromaDB"],
            )
            self.assertEqual(
                project["resume_header_context"],
                ["GitHub Actions", "Individual Project"],
            )

            rendered = Document(source_path)
            before_texts = [paragraph.text for paragraph in rendered.paragraphs]
            work_heading_index = before_texts.index("WORK EXPERIENCE")
            projects_heading_index = before_texts.index("PROJECTS")
            work_before = before_texts[
                work_heading_index + 1 : projects_heading_index
            ]

            replace_projects_section(
                rendered,
                enriched,
                max_projects=1,
                max_bullets_per_project=1,
                project_header_layout="stacked",
                project_metadata_style="pipes",
            )

            texts = [paragraph.text for paragraph in rendered.paragraphs]
            self.assertIn(
                "Job AI Helper — AI-Powered Resume Tailoring System"
                "\tMay 2026 - Aug 2026",
                texts,
            )
            expected_metadata = (
                "Python, Streamlit, OpenAI, SQLite, ChromaDB"
                " | GitHub Actions | Individual Project"
            )
            self.assertIn(expected_metadata, texts)
            self.assertNotIn(
                "Python, Streamlit, OpenAI API, SQLite, ChromaDB, "
                "LiteLLM, pypdf, python-docx, GitHub, GitHub Actions (CI)",
                texts,
            )

            metadata = next(
                paragraph
                for paragraph in rendered.paragraphs
                if paragraph.text == expected_metadata
            )
            self.assertEqual(metadata.paragraph_format.space_before, Pt(2))
            self.assertEqual(metadata.paragraph_format.space_after, Pt(1))
            self.assertFalse(bool(metadata.runs[0].italic))

            work_heading_index = texts.index("WORK EXPERIENCE")
            projects_heading_index = texts.index("PROJECTS")
            work_after = texts[
                work_heading_index + 1 : projects_heading_index
            ]
            self.assertEqual(work_after, work_before)

    def test_explicit_structured_metadata_wins_over_source_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            source_path = Path(temporary) / "base.docx"
            document = Document()
            document.add_paragraph("PROJECTS")
            title = document.add_paragraph()
            title.add_run("CyberSphere — Shooter Game")
            title.add_run("\tJan 2018 - Feb 2018")
            document.add_paragraph(
                "C#, Unity Engine | Published on Google Play | Team of 2"
            )
            document.add_paragraph("• Original bullet.")
            document.add_paragraph("SKILLS")
            document.add_paragraph("Game & Engine: C#")
            document.save(source_path)

            tailored = {
                "recommended_projects": [
                    {
                        "title": "CyberSphere",
                        "subtitle": "Updated Subtitle",
                        "resume_header_tools": ["Unity Engine"],
                        "resume_header_context": ["Individual Project"],
                        "canonical_tools": ["Unity Engine", "C#"],
                        "period": "Jan 2018 - Feb 2018",
                        "draft_bullets": ["Tailored bullet."],
                    }
                ]
            }
            enriched = apply_source_project_display_fallbacks(
                source_path,
                tailored,
            )
            project = enriched["recommended_projects"][0]
            self.assertEqual(project["subtitle"], "Updated Subtitle")
            self.assertEqual(
                project["resume_header_tools"],
                ["Unity Engine"],
            )
            self.assertEqual(
                project["resume_header_context"],
                ["Individual Project"],
            )

    def test_database_migration_preserves_id_and_canonical_tools(self):
        original_db = profile_manager.DB_PATH
        with tempfile.TemporaryDirectory() as temporary:
            profile_manager.DB_PATH = Path(temporary) / "applications.db"
            try:
                profile_manager.init_user_profile_library()
                item_id = profile_manager.create_evidence_item(
                    category="Project",
                    title=(
                        "CyberSphere (Unity Engine, Team of 2, "
                        "Published on Google Play)"
                    ),
                    description="Built gameplay systems.",
                    tools=["Unity Engine", "C#"],
                )
                self.assertEqual(
                    profile_manager.migrate_legacy_project_titles_to_structured_metadata(),
                    1,
                )
                item = profile_manager.get_evidence_item_by_id(item_id)
                self.assertIsNotNone(item)
                assert item is not None
                self.assertEqual(item["id"], item_id)
                self.assertEqual(item["title"], "CyberSphere")
                self.assertEqual(item["tools"], ["Unity Engine", "C#"])
                self.assertEqual(item["resume_header_tools"], ["Unity Engine"])
                self.assertEqual(
                    item["resume_header_context"],
                    ["Team of 2", "Published on Google Play"],
                )
            finally:
                profile_manager.DB_PATH = original_db

    def test_profile_preferences(self):
        original_db = profile_manager.DB_PATH
        with tempfile.TemporaryDirectory() as temporary:
            profile_manager.DB_PATH = Path(temporary) / "applications.db"
            try:
                profile_manager.init_user_profile_library()
                self.assertEqual(
                    profile_manager.get_resume_format_preferences(),
                    {"project_header_layout": "auto", "project_metadata_style": "pipes"},
                )
                profile_manager.update_resume_format_preferences(
                    project_header_layout="stacked",
                    project_metadata_style="parentheses",
                )
                self.assertEqual(
                    profile_manager.get_resume_format_preferences(),
                    {"project_header_layout": "stacked", "project_metadata_style": "parentheses"},
                )
            finally:
                profile_manager.DB_PATH = original_db

    def test_project_header_deduplicates_comma_separated_tool_context(self):
        from resume_builder.project_header_format import format_project_metadata

        metadata = format_project_metadata({
            "title": "Job AI Helper — AI-Powered Resume Tailoring System",
            "resume_header_tools": ["Python", "Streamlit", "OpenAI/LiteLLM", "SQLite", "ChromaDB", "GitHub Actions"],
            "resume_header_context": ["Python, Streamlit, OpenAI/LiteLLM, SQLite, ChromaDB", "GitHub Actions", "Team of 2"],
        }, style="pipes")
        self.assertEqual(
            metadata,
            "Python, Streamlit, OpenAI/LiteLLM, SQLite, ChromaDB, GitHub Actions | Team of 2",
        )

    def test_compound_skill_alias_dedupes_without_merging_github_actions(self):
        import hashlib
        from docx import Document
        from tailoring.technology_display import audit_docx_display, skills_payload

        raw_payload = {
            "skill_lines": [
                {"category": "Tools & Platforms", "items": ["Git/GitHub", "GitHub Actions"]},
                {"category": "Tools", "items": ["GitHub", "Git"]},
            ]
        }
        normalized = skills_payload(raw_payload)
        self.assertEqual(skills_payload(normalized), normalized)
        self.assertEqual(
            normalized["skill_lines"],
            [{"category": "Tools & Platforms", "items": ["Git/GitHub", "GitHub Actions"]}],
        )

        # Verify audit_docx_display flags compound alias duplicates if present in a DOCX
        with tempfile.TemporaryDirectory() as directory:
            docx_path = Path(directory) / "alias_dup.docx"
            doc = Document()
            doc.add_paragraph("SKILLS")
            doc.add_paragraph("Tools & Platforms: Git/GitHub, GitHub Actions")
            doc.add_paragraph("Tools: GitHub")
            doc.save(docx_path)
            digest = hashlib.sha256(docx_path.read_bytes()).hexdigest()
            audit = audit_docx_display(
                docx_path,
                {"tailored_projects_used": {}, "tailored_skills_used": raw_payload},
                expected_sha256=digest,
            )
        self.assertIn("GitHub", audit["duplicates"])
        self.assertNotIn("GitHub Actions", audit["duplicates"])

    def test_source_template_spacing_preserves_compacted_layout_and_five_cat_skills(self):
        from docx import Document
        from docx.shared import Pt
        from resume_builder.docx_projects_skills_replacer import replace_projects_section, replace_skills_section
        from tailoring.technology_display import skills_payload

        doc = Document()
        p_sec = doc.add_paragraph()
        p_sec.add_run("PROJECTS").bold = True
        p_t1 = doc.add_paragraph()
        p_t1.paragraph_format.space_before = Pt(1.8)
        p_t1.add_run("Alpha\tJan 2025 - Feb 2025").bold = True
        p_ctx = doc.add_paragraph("Python | Team of 2")
        p_b1 = doc.add_paragraph("• Built Alpha.")
        p_b1.paragraph_format.space_after = Pt(0.7)
        p_skills = doc.add_paragraph()
        p_skills.add_run("SKILLS").bold = True
        doc.add_paragraph("Programming: Python")

        projects = {
            "recommended_projects": [
                {
                    "title": "Alpha",
                    "date": "Jan 2025 - Feb 2025",
                    "resume_header_tools": ["Python", "Streamlit"],
                    "resume_header_context": ["Python, Streamlit", "Team of 2"],
                    "draft_bullets": ["Built Alpha with Python.", "Tested Alpha workflows."],
                },
                {
                    "title": "Beta",
                    "date": "Mar 2025 - Apr 2025",
                    "resume_header_tools": ["SQL"],
                    "resume_header_context": ["Team of 3"],
                    "draft_bullets": ["Built Beta with SQL."],
                },
            ]
        }
        skills = skills_payload({
            "skill_lines": [
                {"category": "Programming", "items": ["Python"]},
                {"category": "Backend & Database", "items": ["SQL", "PostgreSQL"]},
                {"category": "Tools", "items": ["Git/GitHub", "GitHub", "GitHub Actions"]},
            ]
        })
        replace_skills_section(doc, skills)
        replace_projects_section(
            doc, projects,
            max_projects=len(projects["recommended_projects"]),
            max_bullets_per_project=max(len(p["draft_bullets"]) for p in projects["recommended_projects"]),
            spacing_mode="source_template",
            project_header_layout="stacked",
            project_metadata_style="pipes",
        )
        beta_heading = next(p for p in doc.paragraphs if p.text.startswith("Beta"))
        self.assertAlmostEqual(beta_heading.paragraph_format.space_before.pt, 1.8, places=1)
        alpha_ctx = next(p for p in doc.paragraphs if "Streamlit" in p.text)
        self.assertEqual(alpha_ctx.text, "Python, Streamlit | Team of 2")
        skill_lines = [p.text for p in doc.paragraphs if ":" in p.text and not p.text.startswith("•")]
        self.assertEqual(
            [line.split(":", 1)[0].strip() for line in skill_lines],
            ["Programming", "Databases & Data", "Tools & Platforms"],
        )

    def test_explicit_project_spacing_does_not_inherit_additional_template_gap(self):
        from docx import Document
        from docx.shared import Pt
        from resume_builder.docx_projects_skills_replacer import replace_projects_section

        projects = {"recommended_projects": [
            {"title": name, "draft_bullets": [f"Built the {name} application."]}
            for name in ("Alpha", "Beta")
        ]}
        for mode, expected in (("source_template", [6, 6]),
                               ("paragraph_spacing", [0, 3]),
                               ("blank_line", [0, 0])):
            with self.subTest(mode=mode):
                doc = Document()
                doc.add_paragraph().add_run("PROJECTS").bold = True
                title = doc.add_paragraph()
                title.add_run("Original\tJan 2025 - Feb 2025").bold = True
                title.paragraph_format.space_before = Pt(6)
                bullet = doc.add_paragraph("• Built the original application.")
                bullet.paragraph_format.space_after = Pt(1.5)
                doc.add_paragraph().add_run("SKILLS").bold = True
                replace_projects_section(doc, projects, max_projects=2,
                                         spacing_mode=mode, project_spacing_pt=3,
                                         after_projects_spacing_pt=0,
                                         blank_lines_between_projects=0,
                                         blank_lines_after_projects=0)
                headings = [p for p in doc.paragraphs if p.text in {"Alpha", "Beta"}]
                self.assertEqual([p.paragraph_format.space_before.pt for p in headings], expected)
                first_bullet = next(p for p in doc.paragraphs if "Built the Alpha" in p.text)
                self.assertAlmostEqual(first_bullet.paragraph_format.space_after.pt, 1.5)

    def test_exact_reconstruction_retains_all_four_selected_achievements(self):
        from io import BytesIO
        from docx import Document
        from resume_builder.docx_projects_skills_replacer import replace_projects_section
        from tailoring.final_uniqueness_b249d import audit_bytes

        four_bullets = [f"Delivered milestone {i} for Project Four." for i in range(1, 5)]
        payload = {
            "recommended_projects": [
                {"title": "Project Four", "date": "Jan 2026 - Apr 2026", "draft_bullets": four_bullets}
            ]
        }

        def build(max_bullets):
            doc = Document()
            doc.add_paragraph().add_run("PROJECTS").bold = True
            doc.add_paragraph().add_run("Project Four\tJan 2026 - Apr 2026").bold = True
            doc.add_paragraph("• Placeholder.")
            doc.add_paragraph().add_run("SKILLS").bold = True
            replace_projects_section(
                doc, payload, max_projects=1, max_bullets_per_project=max_bullets,
                spacing_mode="source_template", project_header_layout="stacked",
            )
            buf = BytesIO()
            doc.save(buf)
            return buf.getvalue()

        full_audit = audit_bytes(build(max_bullets=4), expected_projects=payload["recommended_projects"])
        self.assertEqual(full_audit["status"], "checked")
        self.assertEqual(full_audit["bullet_count"], 4)

        trunc_audit = audit_bytes(build(max_bullets=3), expected_projects=payload["recommended_projects"])
        self.assertEqual(trunc_audit["status"], "incomplete_project_readback")
        self.assertEqual(trunc_audit["bullet_count"], 3)
        self.assertEqual(trunc_audit["expected_bullet_count"], 4)


if __name__ == "__main__":
    unittest.main()
