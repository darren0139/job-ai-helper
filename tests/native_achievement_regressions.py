"""Explicit LibreOffice regression group. Run with python -m unittest tests.native_achievement_regressions."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from resume_builder import docx_projects_skills_replacer as fitter
from tailoring.b228_base_preservation import compare_native_evidence
from tailoring.final_uniqueness_b249d import audit_fit
from tailoring.phase9f_prefit_dedupe_v39 import repair_fitted_projects
from tailoring.phase9f_bullet_redundancy import preserves_achievement
from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
from taxonomy_discovery.offline_execution import offline_execution
from tests.test_b229_recognition import native
from tests.test_b250c6_achievement_regressions import BASE, NAV, LIBRARY, OBSTACLE, fit_input, selection, write_doc
from database.phase9f_tailoring_execution_manager import _current_unique_fit, _verify_fit_against_frozen_source


class NativeAchievementTests(unittest.TestCase):
    def test_native_repair_repaginates_and_verifies_claims(self):
        self.assertTrue(fitter._find_libreoffice_executable(), "LibreOffice is required for the native group")
        with TemporaryDirectory() as raw, ExitStack() as stack:
            root = Path(raw)
            source = root / "base.docx"
            write_doc(source, [BASE])
            for field in ("TAILORED_RESUME_DIR", "PREVIEW_DIR", "SAVED_RESUME_DIR"):
                stack.enter_context(patch.object(fitter, field, root / field.lower()))
            stack.enter_context(offline_execution("Achievement regression has no external dependencies"))
            for module in (sqlite3, sqlite3.dbapi2):
                stack.enter_context(patch.object(module, "connect", side_effect=AssertionError("No database in native replay")))
            stack.enter_context(patch.object(socket.socket, "connect", side_effect=AssertionError("No network in native replay")))

            payload = selection(prior_witness=True)
            settings = fit_input(source, payload, locked=True)
            settings["spacing_mode"] = "paragraph_spacing"
            settings["application_id"] = 1
            settings["generation_id"] = "synthetic-achievement"
            original = fitter.generate_tailored_resume_copy_fit_one_page(**settings)
            self.assertEqual(original["page_count"], 1, "Historical fixture should fit without any repairs")
            self.assertEqual(audit_fit(original)["status"], "confirmed_duplicates", "Historical DOCX did not reproduce")

            jd = "Requirements\n" + NAV["requirements"][0]["text"]
            artifact = {"artifact_bytes": source.read_bytes(), "artifact_type": "docx"}
            artifact.update(sha256=sha256(artifact["artifact_bytes"]).hexdigest(), byte_size=len(artifact["artifact_bytes"]))
            baseline, contract = build_frozen_selected_base_document_report(
                baseline_report={"stable_analysis": native(jd, bullets=[BASE]), "raw_jd_text": jd,
                                 "resume_profile": {"projects": [{"title": NAV["project"], "bullets": [BASE]}],
                                                    "skills": {"Tools": ["C++", "Git"]}}},
                jd_text=jd, source_artifact=artifact,
            )

            def verify(fit):
                state = {"application_id": 1, "generation_id": settings["generation_id"], "status": "draft",
                         "projects": payload, "skills": settings["tailored_skills"], "fit_result": fit}
                return _verify_fit_against_frozen_source(
                    baseline=baseline, contract=contract, artifact=artifact, generation=state,
                )

            def render(projects, skills, header):
                return fitter.generate_tailored_resume_copy_fit_one_page(**{
                    **settings, "tailored_projects": projects, "tailored_skills": skills,
                    "project_header_layout": header, "lock_skills": True,
                })

            repaired, decision = repair_fitted_projects(original, prepared_projects=payload, locked=False,
                                                        render=render, verify=verify)
            self.assertEqual(decision["status"], "verified_repair", decision.get("trials"))
            self.assertEqual(fitter.count_pdf_pages(repaired["pdf_path"]), 1)
            self.assertEqual(audit_fit(repaired)["status"], "checked")
            final_bullets = repaired["tailored_projects_used"]["recommended_projects"][0]["draft_bullets"]
            for source_claim in (LIBRARY, OBSTACLE):
                self.assertTrue(any(preserves_achievement(printed, source_claim) for printed in final_bullets),
                                f"Repaired document lost authenticated claim: {source_claim}")
            verification, _ = verify(repaired)
            repaired["achievement_uniqueness"] = decision
            self.assertTrue(_current_unique_fit(repaired), "Exact fit cache disagrees with a fresh DOCX audit")
            self.assertFalse(_current_unique_fit(original), "Exact fit cache accepted the duplicate incumbent")
            self.assertEqual(verification["claim_lineage"]["claim_review_required_count"], 0)
            before, _ = verify(original)
            self.assertIn(compare_native_evidence(before["after_stable_analysis"], verification["after_stable_analysis"])["status"],
                          {"equivalent", "improved"})
            self.assertEqual(audit_fit(original)["status"], "confirmed_duplicates", "Original DOCX changed")

            # A freshly allocated slate can reach final verification without a duplicate.
            # Preserve its selected obstacle claim if fitting had printed only the grid detail.
            from copy import deepcopy

            trimmed = deepcopy(payload)
            project, = trimmed["recommended_projects"]
            project["draft_bullets"] = [LIBRARY]
            project["bullet_evidence_priorities"] = project["bullet_evidence_priorities"][:1]
            unique_fit = render(trimmed, settings["tailored_skills"], repaired["project_header_layout_used"])
            from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects

            selected = dedupe_prepared_projects(selection())
            restored, detail = repair_fitted_projects(unique_fit, prepared_projects=selected, locked=False,
                                                      render=render, verify=verify)
            self.assertEqual(detail["status"], "verified_detail_preservation", detail["trials"])
            self.assertEqual(audit_fit(restored)["status"], "checked")
            self.assertTrue(any(preserves_achievement(text, OBSTACLE)
                                for row in restored["tailored_projects_used"]["recommended_projects"]
                                for text in row["draft_bullets"]))


if __name__ == "__main__":
    unittest.main()
