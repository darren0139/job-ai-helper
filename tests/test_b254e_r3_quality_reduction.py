"""Focused regression tests for B2.54e-R3 quality-aware reduction."""
from __future__ import annotations

import json
import ast
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from resume_builder.docx_projects_skills_replacer import _choose_layout_aware_reduction
from resume_builder.skills_section_compactor import compact_skills_one_step
from tailoring.final_uniqueness_b249d import audit_bytes
from tailoring.technology_display import ALL_DISPLAY_CATEGORIES, skills_payload
from tailoring.unified_content_quality_b243 import audit as b243_audit


class QualityAwareReductionTests(unittest.TestCase):
    def test_low_value_skill_removal_beats_dropping_distinct_achievement(self) -> None:
        ci_bullet = (
            "Developed automated regression and audit tooling with GitHub Actions CI "
            "across Windows and Ubuntu to validate scoring and UI workflows."
        )
        base_projects = {
            "recommended_projects": [
                {
                    "title": "Job AI Helper",
                    "date": "May 2026 - Dec 2026",
                    "draft_bullets": [
                        "Built an AI-assisted Streamlit platform for resume parsing.",
                        ci_bullet,
                    ],
                }
            ]
        }
        base_skills = {
            "skill_lines": [
                {"category": "Programming", "items": ["Python"]},
                {"category": "Tools & Platforms", "items": ["GitHub Actions", "Git"]},
            ],
            "deterministic_skill_ranking": [
                {"skill": "Python", "deterministic_priority_score": 10},
                {"skill": "GitHub Actions", "deterministic_priority_score": 8},
                {"skill": "Git", "deterministic_priority_score": 1},
            ],
        }
        baseline_q = b243_audit(base_projects, base_skills, {})["quality"]

        drop_ci_projects = {
            "recommended_projects": [
                {
                    "title": "Job AI Helper",
                    "date": "May 2026 - Dec 2026",
                    "draft_bullets": [
                        "Built an AI-assisted Streamlit platform for resume parsing.",
                    ],
                }
            ]
        }
        drop_skill_skills = {
            "skill_lines": [
                {"category": "Programming", "items": ["Python"]},
                {"category": "Tools & Platforms", "items": ["GitHub Actions"]},
            ],
            "deterministic_skill_ranking": base_skills["deterministic_skill_ranking"],
        }

        candidates = [
            {
                "candidate_order": 0,
                "reaches_one_page": True,
                "space_saved_ratio": 0.05,
                "quality_loss": 1,
                "change": {"protection_tier": 0, "evidence_priority": 1},
                "projects": drop_ci_projects,
                "skills": base_skills,
            },
            {
                "candidate_order": 1,
                "reaches_one_page": True,
                "space_saved_ratio": 0.05,
                "quality_loss": 2,
                "change": {"protection_tier": 0, "evidence_priority": 1},
                "projects": base_projects,
                "skills": drop_skill_skills,
            },
        ]
        chosen = _choose_layout_aware_reduction(candidates, baseline_quality=baseline_q)
        self.assertEqual(chosen["candidate_order"], 1)
        self.assertIn(ci_bullet, chosen["projects"]["recommended_projects"][0]["draft_bullets"])

    def test_app162_disposable_record_retains_five_projects_eleven_bullets_and_five_categories(self) -> None:
        db = Path(".validation-work/applications-disposable.db")
        docx = Path(".private-replay/migration-validation/app162/app_162_tailored_resume_20261216_221731_236551.docx")
        if not db.is_file() or not docx.is_file():
            self.skipTest("App 162 disposable DB or historical DOCX not present")
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        row = con.execute(
            "SELECT fit_result_json FROM application_tailoring_versions "
            "WHERE application_id = 162 AND generation_id = '7d5ba1fc1d26455bb4d62034f2f6b61e'"
        ).fetchone()
        con.close()
        self.assertIsNotNone(row)
        fit = json.loads(row[0])
        projects = fit["tailored_projects_used"]["recommended_projects"]
        self.assertEqual(len(projects), 5)
        self.assertEqual(sum(len(p.get("draft_bullets") or []) for p in projects), 11)
        norm_skills = skills_payload(fit["tailored_skills_used"])
        self.assertEqual(skills_payload(norm_skills), norm_skills)
        cats = [r["category"] for r in norm_skills["skill_lines"]]
        self.assertEqual(cats, [c for c in ALL_DISPLAY_CATEGORIES if c in cats])
        audit = audit_bytes(docx.read_bytes(), expected_projects=projects)
        self.assertEqual(audit["status"], "checked")
        self.assertEqual((audit["project_count"], audit["bullet_count"]), (5, 11))

    def test_unevaluated_candidate_ranks_after_evaluated_nonregressing(self) -> None:
        base_q = (6, 0, 0, 0, 2, 3, 0, 0, 0, 2, 8, 6)
        candidates = [
            {
                "candidate_order": 0,
                "reaches_one_page": True,
                "space_saved_ratio": 0.05,
                "quality_loss": 0,
                "change": {"protection_tier": 0, "evidence_priority": 5},
                # Neither b243_quality nor projects/skills -> unevaluated (rank 1)
            },
            {
                "candidate_order": 1,
                "reaches_one_page": True,
                "space_saved_ratio": 0.05,
                "quality_loss": 1,
                "change": {"protection_tier": 0, "evidence_priority": 1},
                "b243_quality": base_q,  # evaluated non-regressing (rank 0)
            },
            {
                "candidate_order": 2,
                "reaches_one_page": True,
                "space_saved_ratio": 0.05,
                "quality_loss": 0,
                "change": {"protection_tier": 0, "evidence_priority": 9},
                "b243_quality": (6, 0, 0, 0, 2, 4, 0, 0, 0, 1, 8, 5),  # regressed (rank 2)
            },
        ]
        chosen = _choose_layout_aware_reduction(candidates, baseline_quality=base_q)
        self.assertEqual(chosen["candidate_order"], 1)

    def test_layout_reduction_evaluates_with_frozen_jd_context(self) -> None:
        analysis = {
            "canonical_requirements": [
                {"requirement_id": "req-python", "text": "Python", "score_eligible": True}
            ]
        }
        candidate = {
            "candidate_order": 0,
            "reaches_one_page": True,
            "change": {"protection_tier": 0},
            "projects": {"recommended_projects": []},
            "skills": {"skill_lines": [{"category": "Programming", "items": ["Python"]}]},
        }
        with patch(
            "tailoring.unified_content_quality_b243.audit",
            return_value={"quality": (0,)},
        ) as audit:
            _choose_layout_aware_reduction(
                [candidate], baseline_quality=(0,), analysis=analysis
            )
        self.assertIs(audit.call_args.args[2], analysis)

    def test_partial_quality_audit_is_not_ranked_as_verified(self) -> None:
        base_q = (5, 0, 0, 0, 1, 1, 0, 0, 0, 1, 5, 3)
        candidates = [
            {
                "candidate_order": 0,
                "reaches_one_page": True,
                "change": {"protection_tier": 0},
                "projects": {"recommended_projects": []},
                "skills": {"skill_lines": []},
            },
            {
                "candidate_order": 1,
                "reaches_one_page": True,
                "change": {"protection_tier": 0},
                "b243_quality": base_q,
            },
        ]
        chosen = _choose_layout_aware_reduction(
            candidates, baseline_quality=base_q
        )
        self.assertEqual(chosen["candidate_order"], 1)

    def test_streamlit_fit_entry_passes_current_stable_analysis(self) -> None:
        tree = ast.parse(Path("app.py").read_text(encoding="utf-8"))
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "generate_tailored_resume_copy_fit_one_page"
        ]
        self.assertTrue(calls)
        self.assertTrue(
            any(
                keyword.arg == "quality_analysis"
                and isinstance(keyword.value, ast.IfExp)
                and isinstance(keyword.value.body, ast.Call)
                and isinstance(keyword.value.body.func, ast.Attribute)
                and keyword.value.body.func.attr == "get"
                and isinstance(keyword.value.body.args[0], ast.Constant)
                and keyword.value.body.args[0].value == "stable_analysis"
                for call in calls
                for keyword in call.keywords
            )
        )

    def test_skill_compaction_uses_frozen_jd_context(self) -> None:
        analysis = {"canonical_requirements": [{"requirement_id": "req-ci"}]}
        skills = {
            "skill_lines": [
                {"category": "Technical Skills", "items": ["CI/CD", "Teamwork"]}
            ],
            "deterministic_skill_ranking": [],
        }
        with patch(
            "tailoring.unified_content_quality_b243.marginally_redundant_capability",
            return_value=None,
        ) as marginal:
            compact_skills_one_step(
                skills,
                minimum_total_items=1,
                quality_projects={"recommended_projects": []},
                quality_analysis=analysis,
            )
        self.assertEqual(marginal.call_count, 2)
        self.assertTrue(all(call.args[2] is analysis for call in marginal.call_args_list))

    def test_declared_skill_does_not_erase_demonstrated_project_facet(self) -> None:
        from tailoring.unified_content_quality_b243 import project_contribution

        projects = {
            "recommended_projects": [
                {
                    "title": "The Great Migration",
                    "date": "Sep 2023 - Apr 2024",
                    "draft_bullets": [
                        "Built a C++ asset manager that centralised engine asset loading.",
                        "Integrated FMOD into gameplay systems, supporting proximity-based audio logic.",
                    ],
                }
            ]
        }
        without_skill = project_contribution(projects, {"skill_lines": []})
        with_skill = project_contribution(
            projects,
            {"skill_lines": [{"category": "Technical Skills", "items": ["Gameplay scripting"]}]},
        )
        self.assertEqual(
            with_skill["marginal_activity_facets"],
            without_skill["marginal_activity_facets"],
        )
        self.assertEqual(with_skill["technical_depth"], without_skill["technical_depth"])

    def test_audit_fit_propagates_expected_projects_and_policy_versions_bumped(self) -> None:
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        from docx import Document
        from resume_builder.fitting_provenance import PHASE6C_SEARCH_ALGORITHM_VERSION
        from tailoring.final_uniqueness_b249d import VERSION as UNIQ_VERSION, audit_fit

        self.assertIn("b243-quality-reduction-v1", PHASE6C_SEARCH_ALGORITHM_VERSION)
        self.assertIn("v5-tabless-headings", UNIQ_VERSION)

        with TemporaryDirectory() as directory:
            docx_path = Path(directory) / "fit.docx"
            doc = Document()
            doc.add_paragraph().add_run("PROJECTS").bold = True
            doc.add_paragraph().add_run("Alpha\tJan 2026 - Feb 2026").bold = True
            doc.add_paragraph("• Built Alpha.")
            doc.add_paragraph().add_run("SKILLS").bold = True
            doc.save(docx_path)
            digest = sha256(docx_path.read_bytes()).hexdigest()
            mismatch = audit_fit({
                "docx_path": str(docx_path),
                "docx_sha256": digest,
                "tailored_projects_used": {
                    "recommended_projects": [{"title": "Alpha", "draft_bullets": ["a", "b"]}]
                },
            })
            self.assertEqual(mismatch["status"], "incomplete_project_readback")
            self.assertTrue(mismatch.get("readback_mismatch"))


if __name__ == "__main__":
    unittest.main()
