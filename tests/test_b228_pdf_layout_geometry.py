from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document

from resume_builder.pdf_layout_geometry import estimate_skill_line_cost, measure_resume_layout, single_line_skill_categories
from resume_builder.skills_section_compactor import compact_skills_one_step


class PdfLayoutGeometryTests(unittest.TestCase):
    def test_pack_respects_combined_tail_width(self):
        from resume_builder.adaptive_skill_restoration import pack_restoration_candidates

        line = {"width_pt": 50, "characters": 10, "right_slack_pt": 68}
        layout = {"pages": [{"skill_categories": {"Tools": {"last_line": line}}}]}
        candidates = [
            {"skills": [label], "change_key": label, "change_index": i, "quality_gain": 10,
             "estimated_additional_skill_lines": 0,
             "change_applied": {"restored_skill": label, "category": "Tools"}}
            for i, label in enumerate(("Git", "Docker", "Bash"))
        ]
        pack = pack_restoration_candidates(
            candidates, layout, lambda skills, i: ([*skills, candidates[i]["change_key"]], True),
        )
        self.assertEqual(pack["skills"], ["Git", "Docker"])
        self.assertEqual(pack["change_indices"], [0, 1])

    def test_body_geometry_distinguishes_remaining_height_and_category_wrap(self):
        import pymupdf

        with TemporaryDirectory() as folder:
            pdf_path = Path(folder) / "rendered.pdf"
            docx_path = Path(folder) / "rendered.docx"
            Document().save(docx_path)
            with pymupdf.open() as pdf:
                page = pdf.new_page(width=612, height=792)
                page.insert_text((90, 90), "SKILLS", fontsize=10)
                page.insert_text((90, 105), "Programming: Python, C++", fontsize=10)
                page.insert_text((90, 120), "TypeScript", fontsize=10)
                page.insert_text((90, 155), "Tools: Git", fontsize=10)
                page.insert_text((90, 185), "PROJECTS", fontsize=10)
                page.insert_text((90, 200), "Implemented a finished feature.", fontsize=10)
                pdf.save(pdf_path)
            result = measure_resume_layout(pdf_path, docx_path, skill_categories=["Programming", "Tools"])
        page = result["pages"][0]
        self.assertEqual(page["line_count"], 6)
        self.assertEqual(page["usable_width_pt"], 432)
        self.assertGreater(page["unused_bottom_body_pt"], 400)
        self.assertEqual(page["skill_categories"]["Programming"]["wrapped_lines"], 1)
        self.assertEqual(estimate_skill_line_cost(result, "Programming", "Rust"), 0)
        self.assertEqual(estimate_skill_line_cost(result, "New Category", "Rust"), 1)
        self.assertTrue(page["observed_internal_gaps"]["between_sections"])
        self.assertTrue(page["observed_internal_gaps"]["within_sections"])

    def test_compaction_preserves_complete_short_lines_and_can_trim_wrapped_lines(self):
        import pymupdf

        lines = [{"category": "Programming", "items": ["Java", "C++"]},
                 {"category": "Tools", "items": ["Git", "Docker"]}]
        with TemporaryDirectory() as folder:
            pdf_path = Path(folder) / "layout.pdf"
            docx_path = Path(folder) / "layout.docx"
            Document().save(docx_path)
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text((90, 90), "SKILLS")
                page.insert_text((90, 110), "Tools: Git,")
                continuation = pdf.new_page()
                continuation.insert_text((90, 90), "Docker")
                continuation.insert_text((90, 110), "Programming: Java, C++")
                pdf.save(pdf_path)
            layout = measure_resume_layout(pdf_path, docx_path, skill_categories=["Programming", "Tools"])
        single = single_line_skill_categories(layout, lines)
        self.assertEqual(single, {"Programming"})
        skills = {"skill_lines": lines, "skill_priorities": [
            {"skill": label, "jd_relevance": 3} for label in ("Java", "C++", "Git", "Docker")
        ]}
        reduced, changed, action = compact_skills_one_step(
            skills, minimum_total_items=2, observed_single_line_categories=frozenset(single))
        self.assertTrue(changed)
        self.assertEqual(action["category"], "Tools")
        self.assertEqual(reduced["skill_lines"][0]["items"], ["Java", "C++"])

    def test_adaptive_reduction_can_recover_an_unrelated_singleton_line(self):
        skills = {
            "skill_lines": [{"category": "Tools", "items": ["Editor"]},
                            {"category": "Languages", "items": ["C", "C++"]}],
            "skill_priorities": [
                {"skill": "Editor", "selection_relevance_band": 0, "jd_relevance": 1},
                {"skill": "C", "selection_relevance_band": 5, "jd_relevance": 4},
                {"skill": "C++", "selection_relevance_band": 6, "jd_relevance": 5},
            ],
            "adaptive_fit_selection": {"rendered_selection_policy_version": "adaptive"},
        }
        reduced, changed, action = compact_skills_one_step(skills, minimum_total_items=2)
        self.assertTrue(changed)
        self.assertEqual(action["removed_skill"], "Editor")
        self.assertEqual(reduced["skill_lines"][1]["items"], ["C", "C++"])
