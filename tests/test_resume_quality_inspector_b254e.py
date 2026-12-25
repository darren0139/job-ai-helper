from hashlib import sha256
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from docx import Document

from tailoring.resume_quality_inspector_b254e import (
    compare_whole_resume, inspect_final_resume, read_exact_document_content,
)
from tailoring.stable_tailoring_ranking import EVIDENCE_MAPPING_VERSION, PROJECT_RANKING_VERSION


class ResumeQualityInspectorTests(unittest.TestCase):
    def test_shared_comparison_reports_project_contribution_and_preserves_score_authority(self):
        before = {"recommended_projects": [{"title":"Older", "period":"Jan 2018 - Feb 2018",
            "draft_bullets":["Contributed to a game project."]}]}
        after = {"recommended_projects": [{"title":"Recent", "period":"May 2026 - Dec 2026",
            "draft_bullets":["Built an AI assistant for document analysis using Python and Streamlit.",
                              "Created automated regression tests for application workflows."]}]}
        result = compare_whole_resume(before, {"skill_lines":[]}, after, {"skill_lines":[]}, {},
                                      resume_profile={"experience":[]})
        self.assertIn("project_contribution", result["after"])
        self.assertGreater(result["after"]["quality"][10], result["before"]["quality"][10])
        self.assertFalse(result["native_score_modified"])

    def test_final_document_inspection_is_not_overall_quality_approval(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.docx"
            doc = Document()
            doc.add_paragraph("PROJECTS")
            doc.add_paragraph("Recent")
            doc.add_paragraph("Built a document analysis assistant with Python.", style="List Bullet")
            doc.add_paragraph("SKILLS")
            doc.add_paragraph("Programming: Python")
            doc.save(path)
            digest = sha256(path.read_bytes()).hexdigest()
            fit = {"docx_path":str(path), "docx_sha256":digest, "fit_one_page":True,
                   "page_count":1, "tailored_projects_used":{"recommended_projects":[
                       {"title":"Recent", "draft_bullets":["Built a document analysis assistant with Python."]}]},
                   "candidate_project_ranking":[{
                       "title":"Recent", "ranking_version":PROJECT_RANKING_VERSION,
                       "requirement_matches":[{
                           "requirement_id":"core", "requirement_text":"Build a project",
                           "importance":"core", "match_label":"direct", "group_weight_fraction":1.0,
                           "coverage_points":36.0, "evidence_ids":["ev-core"],
                           "evidence_snippets":["Built a document analysis assistant with Python."],
                           "source":"python_b229_single_project_witness",
                           "mapping_similarity":1.0,
                           "evidence_mapping_version":EVIDENCE_MAPPING_VERSION,
                       }],
                   }],
                   "tailored_skills_used":{"skill_lines":[{"category":"Programming","items":["Python"]}]},
                   "layout_geometry":{"status":"measured", "pages":[{
                       "usable_width_pt":500, "vertical_text_extent_pt":600,
                       "unused_bottom_body_pt":40, "mean_horizontal_line_utilization":0.44,
                       "line_count":4, "skill_categories":{}}]}}
            result = inspect_final_resume(fit)
            without_fit_digest = dict(fit)
            without_fit_digest.pop("docx_sha256")
            bound_result = inspect_final_resume(
                without_fit_digest,
                verification={"document_analysis":{"final_document_sha256":digest}},
            )
        self.assertFalse(result["acceptance_eligible"])
        self.assertFalse(result["overall_resume_quality_approval"])
        self.assertEqual(result["native_layout"]["remaining_bottom_body_pt"], 40)
        self.assertFalse(result["safeguards"]["phase8_current"])
        self.assertEqual(result["project_selection_score_breakdown"]["space_efficiency"]["source"],
                         "measured_native_geometry")
        self.assertFalse(result["project_selection_score_breakdown"]["native_job_match_changed"])
        saved = result["saved_requirement_calculations"]
        self.assertEqual(saved["status"], "saved_record_not_currentness_checked")
        self.assertEqual(saved["projects"]["Recent"]["core"]["saved_coverage_points"], 36.0)
        self.assertTrue(saved["projects"]["Recent"]["core"]["policy_replay_reconciles_saved"])
        self.assertFalse(saved["projects"]["Recent"]["core"]["calculation_status"] == "validated_current")
        self.assertTrue(bound_result["saved_docx_identity_matches"])

    def test_quality_inputs_use_exact_rendered_projects_and_skills(self):
        from io import BytesIO

        document = Document()
        document.add_paragraph("PROJECTS")
        document.add_paragraph("Recent")
        document.add_paragraph("Python, Streamlit | Team of 2")
        document.add_paragraph("Built a document analysis assistant with Python.", style="List Bullet")
        document.add_paragraph("SKILLS")
        document.add_paragraph("Programming: Python, C++")
        document.add_paragraph("EDUCATION")
        stream = BytesIO()
        document.save(stream)
        exact, reason = read_exact_document_content(stream.getvalue(), {
            "recommended_projects": [{"title":"Recent", "draft_bullets":["stale payload text"]}]
        })
        self.assertEqual(reason, "")
        self.assertEqual(exact["projects"]["recommended_projects"][0]["draft_bullets"],
                         ["Built a document analysis assistant with Python."])
        self.assertEqual(exact["projects"]["recommended_projects"][0]["resume_header_tools"],
                         ["Python", "Streamlit"])
        self.assertEqual(exact["skills"]["skill_lines"], [
            {"category":"Programming", "items":["Python", "C++"]}
        ])

    def test_final_duplicate_count_comes_from_exact_document_audit(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.docx"
            document = Document()
            document.add_paragraph("PROJECTS")
            document.add_paragraph("Recent")
            bullet = "Built an application workflow with Python."
            document.add_paragraph(bullet, style="List Bullet")
            document.add_paragraph(bullet, style="List Bullet")
            document.add_paragraph("SKILLS")
            document.add_paragraph("Programming: Python")
            document.save(path)
            digest = sha256(path.read_bytes()).hexdigest()
            fit = {"docx_path":str(path), "docx_sha256":digest, "fit_one_page":True,
                   "page_count":1, "tailored_projects_used":{"recommended_projects":[
                       {"title":"Recent", "draft_bullets":[bullet, bullet]}]},
                   "tailored_skills_used":{"skill_lines":[{"category":"Programming","items":["Python"]}]}}
            result = inspect_final_resume(fit)
        self.assertEqual(result["safeguards"]["confirmed_duplicate_count"], 1)
        self.assertFalse(result["acceptance_eligible"])


if __name__ == "__main__":
    unittest.main()
