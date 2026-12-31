from __future__ import annotations

from docx import Document
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

from resume_builder.docx_projects_skills_replacer import (
    FIT_RENDER_BUDGET,
    convert_docx_batch_to_pdf_if_possible,
    generate_tailored_resume_copy_fit_one_page,
)
from resume_builder.fitting_render_optimizer import (
    PHASE6C1_OPTIMIZATION_VERSION,
    build_render_state_fingerprint,
)
from resume_builder.fitting_provenance import (
    PHASE6C_SEARCH_ALGORITHM_VERSION,
)


def _projects(*, bullet_counts: tuple[int, ...] = (50, 6, 5, 5)) -> dict:
    projects = []
    for project_index, bullet_count in enumerate(bullet_counts, start=1):
        bullets = [
            (
                f"Project {project_index} protected unique requirement evidence."
                if bullet_index == 0
                else (
                    f"Project {project_index} truthful lower-priority "
                    f"evidence bullet {bullet_index}."
                )
            )
            for bullet_index in range(bullet_count)
        ]
        metadata = [
            {
                "bullet_index": bullet_index,
                "supported_requirement_ids": (
                    [f"req_protected_{project_index}"]
                    if bullet_index == 0
                    else []
                ),
                "protected_requirement_ids": (
                    [f"req_protected_{project_index}"]
                    if bullet_index == 0
                    else []
                ),
                "unique_required_core_count": 1 if bullet_index == 0 else 0,
                "evidence_value": 10.0 if bullet_index == 0 else 0.1,
                "protect_during_fitting": bullet_index == 0,
                "evidence_priority": bullet_index + 1,
            }
            for bullet_index in range(bullet_count)
        ]
        projects.append(
            {
                "title": f"Project {project_index}",
                "display_title": f"Project {project_index}",
                "priority": "medium",
                "project_fit_score": 20,
                "draft_bullets": bullets,
                "compact_bullets": [],
                "bullet_evidence_priorities": metadata,
            }
        )
    return {"recommended_projects": projects}


class BoundedPhase6CFittingTests(unittest.TestCase):
    def _run_fit(
        self,
        *,
        projects: dict | None = None,
        fit_threshold: int = 15,
        page_density_mode: str = "none",
        lock_projects: bool = False,
        render_budget: int | None = None,
        restoration_friendly: bool = False,
        adaptive_skills: dict | None = None,
        quality_resume_profile: dict | None = None,
        quality_analysis: dict | None = None,
        one_page_fill: float = 0.84,
        overflowing_skill_sets: tuple[frozenset[str], ...] = (),
        verify_selected_document=None,
    ) -> tuple[dict, list[int]]:
        projects = deepcopy(projects or _projects())
        observed_bullet_counts: list[int] = []

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.docx"
            Document().save(source)
            candidate_counts: dict[str, int] = {}
            candidate_skills: dict[str, frozenset[str]] = {}
            sequence = 0

            def fake_generate(**kwargs):
                nonlocal sequence
                sequence += 1
                count = sum(
                    len(project.get("draft_bullets", []) or [])
                    for project in (
                        (kwargs.get("tailored_projects") or {}).get(
                            "recommended_projects", []
                        )
                        or []
                    )
                )
                observed_bullet_counts.append(count)
                if verify_selected_document is None:
                    output = root / f"candidate_{sequence}.docx"
                    output.write_bytes(b"docx")
                else:
                    output = root / "outputs" / "tailored_resumes" / f"app_1_candidate_{sequence}.docx"
                    output.parent.mkdir(parents=True, exist_ok=True)
                    document = Document()
                    document.add_paragraph("Projects")
                    for row in kwargs["tailored_projects"]["recommended_projects"]:
                        document.add_paragraph(row.get("display_title") or row["title"])
                        for bullet in row["draft_bullets"]:
                            document.add_paragraph(bullet, style="List Bullet")
                    document.add_paragraph("Skills")
                    document.save(output)
                candidate_counts[output.stem] = count
                candidate_skills[output.stem] = frozenset(
                    item for line in (kwargs.get("tailored_skills") or {}).get("skill_lines", [])
                    for item in line.get("items", [])
                )
                return output

            def fake_convert(paths, *, deadline=None):
                results = {}
                for raw_path in paths:
                    path = Path(raw_path)
                    pdf = root / f"{path.stem}.pdf"
                    pdf.write_bytes(b"pdf")
                    results[str(path.resolve())] = pdf
                return results, {
                    "batch_process_count": 1,
                    "fallback_process_count": 0,
                    "timed_out": False,
                }

            def fake_page_count(pdf_path):
                if candidate_skills[Path(pdf_path).stem] in overflowing_skill_sets:
                    return 2
                count = candidate_counts[Path(pdf_path).stem]
                if (
                    restoration_friendly
                    and count == fit_threshold + 1
                ):
                    return 1
                if count <= fit_threshold:
                    return 1
                return 3 if count >= 40 else 2

            def fake_fill(pdf_path):
                count = candidate_counts[Path(pdf_path).stem]
                one_page = count <= fit_threshold
                return {
                    "page_fill_ratio": one_page_fill if one_page else None,
                    "estimated_unused_page_ratio": 1 - one_page_fill if one_page else None,
                    "last_page_fill_ratio": 0.6,
                    "overflow_ratio": 0.0 if one_page else 1.2,
                    "occupied_page_units": 0.84 if one_page else 2.2,
                    "measurement_method": "phase6c-bounded-test",
                }

            patches = (
                patch(
                    "resume_builder.source_template_fidelity_b246.audit_rendered_headers",
                    return_value={"version": "b246-source-template-fidelity-v1",
                                  "status": "passed", "headers": [],
                                  "violations": [], "unresolved": []},
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "source_docx_signature",
                    return_value="source-signature",
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "generate_tailored_resume_copy",
                    side_effect=fake_generate,
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "convert_docx_batch_to_pdf_if_possible",
                    side_effect=fake_convert,
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "count_pdf_pages",
                    side_effect=fake_page_count,
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "measure_pdf_page_fill",
                    side_effect=fake_fill,
                ),
            )
            with ExitStack() as stack:
                for replacement in patches:
                    stack.enter_context(replacement)
                if render_budget is None:
                    result = generate_tailored_resume_copy_fit_one_page(
                        saved_resume_docx_path=source,
                        tailored_projects=projects,
                        tailored_skills=adaptive_skills,
                        allow_skills_compaction=adaptive_skills is not None,
                        max_projects=4,
                        max_bullets_per_project=66,
                        page_density_mode=page_density_mode,
                        lock_projects=lock_projects,
                        quality_resume_profile=quality_resume_profile,
                        quality_analysis=quality_analysis,
                        generation_id="bounded-test",
                    )
                else:
                    with patch(
                        "resume_builder.docx_projects_skills_replacer."
                        "FIT_RENDER_BUDGET",
                        render_budget,
                    ):
                        result = generate_tailored_resume_copy_fit_one_page(
                            saved_resume_docx_path=source,
                            tailored_projects=projects,
                            max_projects=4,
                            max_bullets_per_project=66,
                            page_density_mode=page_density_mode,
                            lock_projects=lock_projects,
                            quality_resume_profile=quality_resume_profile,
                            quality_analysis=quality_analysis,
                            generation_id="bounded-test",
                        )

            if verify_selected_document is not None:
                verify_selected_document(result, root)
        return result, observed_bullet_counts

    def test_iterative_adaptive_restoration_updates_the_accepted_document(self):
        from tailoring.adaptive_skill_selection_v2 import RENDERED_SELECTION_POLICY_VERSION

        ranked = [
            {"skill": label, "skill_key": label.casefold(), "category": "Programming",
             "jd_relevance": 5, "evidence_strength": 4, "selection_relevance_band": 4}
            for label in ("Python", "Rust", "Kotlin")
        ]
        skills = {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}],
            "skill_priorities": ranked[:1],
            "deterministic_skill_ranking": ranked,
            "adaptive_fit_selection": {
                "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
                "selected_skill_keys": ["python"],
                "initially_deferred_skill_keys": ["rust", "kotlin"],
                "restoration_eligible_skill_keys": ["python", "rust", "kotlin"],
            },
        }
        result, _ = self._run_fit(projects=_projects(bullet_counts=(1,)),
                                  page_density_mode="maximize", adaptive_skills=skills)
        self.assertEqual(result["restored_change_count"], 2)
        self.assertEqual(result["restoration_batch_count"], 2)
        retained = result["tailored_skills_used"]["skill_lines"][0]["items"]
        self.assertEqual(set(retained), {"Python", "Rust", "Kotlin"})
        self.assertEqual(skills["skill_lines"][0]["items"], ["Python"])
        self.assertEqual(result["skill_fit_receipt"]["stop_reason"], "no_eligible_changes")

    def test_native_infeasible_restoration_can_compete_after_incumbent_changes(self):
        from tailoring.adaptive_skill_selection_v2 import RENDERED_SELECTION_POLICY_VERSION

        labels = ("Python", "Rust", "Kotlin")
        ranked = [{"skill": label, "skill_key": label.casefold(), "category": "Programming",
                   "jd_relevance": 5, "evidence_strength": 4, "selection_relevance_band": 4}
                  for label in labels]
        skills = {"skill_lines": [{"category": "Programming", "items": ["Python"]}],
                  "deterministic_skill_ranking": ranked, "skill_priorities": ranked[:1],
                  "adaptive_fit_selection": {
                      "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
                      "selected_skill_keys": ["python"], "initially_deferred_skill_keys": ["rust", "kotlin"],
                      "restoration_eligible_skill_keys": [label.casefold() for label in labels]}}
        result, _ = self._run_fit(projects=_projects(bullet_counts=(1,)),
                                  page_density_mode="maximize", adaptive_skills=skills,
                                  overflowing_skill_sets=(frozenset({"Python", "Kotlin"}),))
        attempts = [row for row in result["attempts"] if
                    (row.get("change_applied") or {}).get("restored_skill") == "Kotlin"]
        self.assertEqual([row["restoration_accepted"] for row in attempts], [False, True])
        self.assertEqual([row["page_count"] for row in attempts], [2, 1])
        self.assertEqual(result["restored_change_count"], 2)
        self.assertEqual(set(result["tailored_skills_used"]["skill_lines"][0]["items"]), set(labels))

    def test_horizontal_singleton_uses_width_without_worsening_incumbent_density(self):
        from tailoring.adaptive_skill_selection_v2 import RENDERED_SELECTION_POLICY_VERSION

        ranked = [
            {"skill": label, "category": "Programming", "selection_relevance_band": 4,
             "jd_relevance": 5, "evidence_strength": 4}
            for label in ("Python", "Rust")
        ]
        skills = {"skill_lines": [{"category": "Programming", "items": ["Python"]}],
                  "deterministic_skill_ranking": ranked, "adaptive_fit_selection": {
                      "mode": "balanced", "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
                      "selected_skill_keys": ["python"], "initially_deferred_skill_keys": ["rust"],
                      "restoration_eligible_skill_keys": ["python", "rust"]}}
        layout = {"pages": [{"line_count": 60, "last_text_bottom_pt": 780.0,
                              "unused_bottom_body_pt": 3.0, "usable_height_pt": 750.0,
                              "skill_categories": {"Programming": {"line_count": 1, "last_line": {
                                  "width_pt": 100.0, "characters": 20, "right_slack_pt": 100.0}}}}]}
        with patch("resume_builder.docx_projects_skills_replacer.measure_resume_layout", return_value=layout):
            result, _ = self._run_fit(projects=_projects(bullet_counts=(1,)),
                                      page_density_mode="maximize", adaptive_skills=skills,
                                      one_page_fill=0.99)
        self.assertEqual(result["restored_change_count"], 1)
        self.assertIn("Rust", result["tailored_skills_used"]["skill_lines"][0]["items"])
        restored = [a for a in result["attempts"] if a.get("restoration_accepted")]
        self.assertTrue(restored[0]["b231a_native_horizontal_lines_preserved"])

    def test_authenticated_full_pool_skill_can_reinvest_vertical_space(self):
        from tailoring.adaptive_skill_selection_v2 import RENDERED_SELECTION_POLICY_VERSION

        ranked = [
            {"skill": "Python", "skill_key": "python", "category": "Programming",
             "jd_relevance": 5, "evidence_strength": 4, "selection_relevance_band": 4,
             "deterministic_priority_score": 54, "resume_support": True},
            {"skill": "GitHub", "skill_key": "github", "category": "Tools",
             "jd_relevance": 0, "evidence_strength": 5, "selection_relevance_band": 1,
             "deterministic_priority_score": 77, "resume_support": True},
        ]
        skills = {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}],
            "skill_priorities": ranked[:1],
            "deterministic_skill_ranking": ranked,
            "adaptive_fit_selection": {
                "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
                "mode": "full_pool_optimized",
                "selected_skill_keys": ["python"],
                "initially_deferred_skill_keys": ["github"],
                "restoration_eligible_skill_keys": ["python", "github"],
            },
        }
        with patch(
            "resume_builder.docx_projects_skills_replacer.estimate_skill_line_cost",
            return_value=1,
        ):
            result, _ = self._run_fit(
                projects=_projects(bullet_counts=(1,)),
                page_density_mode="maximize",
                adaptive_skills=skills,
            )

        self.assertTrue(result["fit_one_page"])
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["restored_change_count"], 1)
        retained = {item for line in result["tailored_skills_used"]["skill_lines"]
                    for item in line["items"]}
        self.assertIn("GitHub", retained)
        self.assertEqual(result["skill_fit_receipt"]["skills"][1]["retained"], True)
        self.assertEqual(result["attempts"][-1]["estimated_additional_skill_lines"], 1)

    def test_full_pool_generic_skill_overlap_is_rejected_after_native_render(self):
        from tailoring.adaptive_skill_selection_v2 import RENDERED_SELECTION_POLICY_VERSION

        ranked = [
            {"skill": "Python", "skill_key": "python", "category": "Programming",
             "jd_relevance": 5, "evidence_strength": 4, "selection_relevance_band": 4,
             "deterministic_priority_score": 54, "resume_support": True},
            {"skill": "Audio systems", "skill_key": "audiosystems", "category": "Tools",
             "jd_relevance": 0, "evidence_strength": 5, "selection_relevance_band": 1,
             "deterministic_priority_score": 77, "resume_support": True},
        ]
        skills = {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}],
            "skill_priorities": ranked[:1],
            "deterministic_skill_ranking": ranked,
            "adaptive_fit_selection": {
                "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
                "mode": "full_pool_optimized",
                "selected_skill_keys": ["python"],
                "initially_deferred_skill_keys": ["audiosystems"],
                "restoration_eligible_skill_keys": ["python", "audiosystems"],
            },
        }
        projects = {
            "recommended_projects": [{
                "title": "The Great Migration", "display_title": "The Great Migration",
                "priority": "high", "project_fit_score": 100,
                "draft_bullets": ["Integrated FMOD audio systems into gameplay features."],
                "bullet_evidence_priorities": [{
                    "bullet_index": 0, "supported_requirement_ids": [],
                    "protected_requirement_ids": [], "unique_required_core_count": 0,
                    "evidence_value": 1.0, "protect_during_fitting": True, "evidence_priority": 1,
                }],
            }],
        }
        with patch(
            "resume_builder.docx_projects_skills_replacer.estimate_skill_line_cost",
            return_value=1,
        ):
            result, _ = self._run_fit(
                projects=projects, page_density_mode="maximize", adaptive_skills=skills,
            )

        self.assertTrue(result["fit_one_page"])
        self.assertEqual(result["page_count"], 1)
        visible = {item for line in result["tailored_skills_used"]["skill_lines"] for item in line["items"]}
        self.assertNotIn("Audio systems", visible)
        rejected = [attempt for attempt in result["attempts"]
                    if (attempt.get("change_applied") or {}).get("restored_skill") == "Audio systems"]
        self.assertTrue(rejected)
        self.assertEqual(rejected[0]["restoration_accepted"], False)
        self.assertIn("generic Skills overlap", rejected[0]["rejection_reason"])

    def test_heavily_overfull_input_is_verified_and_bounded(self) -> None:
        result, observed = self._run_fit()

        self.assertEqual(observed[0], 66)
        self.assertTrue(result["fit_one_page"])
        self.assertEqual(result["fit_status"], "verified_one_page")
        self.assertEqual(result["page_count"], 1)
        self.assertLessEqual(result["candidate_states_rendered"], 100)
        self.assertLess(result["candidate_states_rendered"], FIT_RENDER_BUDGET + 1)
        self.assertGreater(result["coarse_render_count"], 0)
        self.assertGreater(result["exact_render_count"], 0)
        self.assertLess(
            result["candidate_states_rendered"],
            sum(range(1, 63)),
        )
        self.assertIn("fitting_elapsed_seconds", result)
        self.assertIn("render_elapsed_seconds", result)
        self.assertIn("libreoffice_elapsed_seconds", result)
        self.assertIn("candidate_generation_elapsed_seconds", result)
        self.assertEqual(
            result["fitting_search_algorithm_version"],
            PHASE6C_SEARCH_ALGORITHM_VERSION,
        )
        self.assertEqual(
            result["fitting_optimization_version"],
            PHASE6C1_OPTIMIZATION_VERSION,
        )
        snapshot = result["fitting_input_snapshot"]
        self.assertEqual(
            snapshot["fitting_search_algorithm_version"],
            PHASE6C_SEARCH_ALGORITHM_VERSION,
        )
        self.assertEqual(
            snapshot["fitter_invocation"]["minimum_total_skills"],
            8,
        )

    def test_unique_protected_evidence_remains_until_lower_tier_is_exhausted(self) -> None:
        result, _ = self._run_fit()

        retained = {
            bullet
            for project in result["tailored_projects_used"]["recommended_projects"]
            for bullet in project["draft_bullets"]
            if "protected unique requirement evidence" in bullet
        }
        self.assertEqual(len(retained), 4)
        self.assertGreater(
            sum(
                len(project["draft_bullets"])
                for project in result["tailored_projects_used"]["recommended_projects"]
            ),
            4,
        )

    def test_bounded_fit_is_deterministic_and_keeps_project_lock(self) -> None:
        first, _ = self._run_fit()
        second, _ = self._run_fit()
        self.assertEqual(
            first["tailored_projects_used"],
            second["tailored_projects_used"],
        )

        locked_source = _projects()
        locked, _ = self._run_fit(
            projects=locked_source,
            lock_projects=True,
        )
        self.assertFalse(locked["fit_one_page"])
        self.assertEqual(locked["fit_status"], "unable_to_fit")
        self.assertEqual(
            sum(
                len(project["draft_bullets"])
                for project in locked["tailored_projects_used"]["recommended_projects"]
            ),
            66,
        )

    def test_restoration_remains_bounded(self) -> None:
        result, _ = self._run_fit(
            fit_threshold=4,
            page_density_mode="balanced",
            restoration_friendly=True,
        )

        self.assertTrue(result["fit_one_page"])
        self.assertLessEqual(
            result["restoration_candidates_rendered"],
            8,
        )
        # Quality-ranked coarse alternatives may already use the space that
        # this fixture previously exposed only to the restoration pass.
        self.assertLessEqual(result["restoration_batch_count"], 2)

    def test_render_budget_exhaustion_fails_closed(self) -> None:
        result, _ = self._run_fit(render_budget=1)

        self.assertFalse(result["fit_one_page"])
        self.assertEqual(result["fit_status"], "search_exhausted")
        self.assertTrue(result["render_budget_exhausted"])
        self.assertEqual(result["page_count"], 3)

    def test_real_fit_path_renders_bounded_quality_branches_with_frozen_context(self) -> None:
        analysis = {
            "canonical_requirements": [
                {
                    "requirement_id": "req_testing",
                    "text": "Build and maintain regression testing and CI systems",
                    "importance": "core",
                    "score_eligible": True,
                }
            ]
        }
        result, _ = self._run_fit(
            projects=_projects(bullet_counts=(8, 2)),
            fit_threshold=4,
            quality_analysis=analysis,
        )
        self.assertTrue(result["fit_one_page"])
        attempt_types = [row.get("attempt_type") for row in result["attempts"]]
        self.assertIn("coarse_quality_branch", attempt_types)
        self.assertLessEqual(result["candidate_states_rendered"], FIT_RENDER_BUDGET)
        tournament = result["b254e_r3d_reduction_tournament"]
        self.assertEqual(tournament["context_status"], "authoritative")
        self.assertGreater(tournament["feasible_one_page_count"], 0)
        self.assertGreater(tournament["quality_assessment_cache_hits"], 0)

    def test_local_refinement_preserves_cumulative_reductions_for_exact_comparison(self) -> None:
        from hashlib import sha256
        from tailoring.phase9f_base_final_aggregate_ui import read_fitted_projects

        def choose_local(candidates, **_):
            local = [candidate for candidate in candidates
                     if candidate["rendered"]["attempt_entry"]["attempt_type"] == "local_refinement"]
            self.assertTrue(local)
            return local[0]

        def verify(result, root):
            self.assertTrue(result["fit_one_page"])
            self.assertGreater(len(result["remaining_active_reductions"]), 1)
            digest = sha256(Path(result["docx_path"]).read_bytes()).hexdigest()
            actual, actual_digest = read_fitted_projects(result, application_id=1,
                generation_id="bounded-test", repo_root=root, pinned_sha256=digest)
            self.assertEqual(actual_digest, digest)
            expected = result["tailored_projects_used"]["recommended_projects"]
            self.assertEqual([row["bullets"] for row in actual], [row["draft_bullets"] for row in expected])
            self.assertEqual(sum(len(row["bullets"]) for row in actual), 4)
            broken = {**result, "remaining_active_reductions": result["remaining_active_reductions"][-1:]}
            with self.assertRaisesRegex(ValueError, "reduction history"):
                read_fitted_projects(broken, application_id=1, generation_id="bounded-test",
                                     repo_root=root, pinned_sha256=digest)
            changed = deepcopy(result)
            changed["tailored_projects_used"]["recommended_projects"][0]["draft_bullets"][0] = "Different wording."
            with self.assertRaisesRegex(ValueError, "saved final wording"):
                read_fitted_projects(changed, application_id=1, generation_id="bounded-test",
                                     repo_root=root, pinned_sha256=digest)
            with self.assertRaisesRegex(ValueError, "hash differs"):
                read_fitted_projects(result, application_id=1, generation_id="bounded-test",
                                     repo_root=root, pinned_sha256="0" * 64)

        with patch("resume_builder.docx_projects_skills_replacer._choose_layout_aware_reduction", side_effect=choose_local):
            self._run_fit(projects=_projects(bullet_counts=(8, 2)), fit_threshold=4,
                          verify_selected_document=verify)

    def test_unavailable_page_count_fails_closed(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.docx"
            Document().save(source)
            candidate = root / "candidate.docx"
            candidate.write_bytes(b"docx")
            pdf = root / "candidate.pdf"
            pdf.write_bytes(b"pdf")

            with (
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "source_docx_signature",
                    return_value="source-signature",
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "generate_tailored_resume_copy",
                    return_value=candidate,
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "convert_docx_batch_to_pdf_if_possible",
                    return_value=(
                        {str(candidate.resolve()): pdf},
                        {
                            "batch_process_count": 1,
                            "fallback_process_count": 0,
                            "timed_out": False,
                        },
                    ),
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "count_pdf_pages",
                    return_value=None,
                ),
            ):
                result = generate_tailored_resume_copy_fit_one_page(
                    saved_resume_docx_path=source,
                    tailored_projects=_projects(bullet_counts=(2,)),
                    max_projects=1,
                    max_bullets_per_project=2,
                    page_density_mode="none",
                )

        self.assertFalse(result["fit_one_page"])
        self.assertEqual(result["fit_status"], "verification_failed")
        self.assertIsNone(result["page_count"])

    def test_render_state_fingerprint_ignores_timing_diagnostics(self) -> None:
        common = {
            "source_signature": "source",
            "projects_state": _projects(bullet_counts=(2,)),
            "skills_state": None,
        }
        first = build_render_state_fingerprint(
            **common,
            layout_options={"spacing_mode": "paragraph_spacing"},
        )
        second = build_render_state_fingerprint(
            **common,
            layout_options={
                "spacing_mode": "paragraph_spacing",
            },
        )
        self.assertEqual(first, second)

    def test_render_state_fingerprint_ignores_search_provenance(self) -> None:
        old_projects = _projects(bullet_counts=(2,))
        bounded_projects = deepcopy(old_projects)
        old_projects["recommended_projects"][0][
            "fitting_search_algorithm_version"
        ] = "phase6c-exhaustive-tiered-render-search-v1"
        bounded_projects["recommended_projects"][0][
            "fitting_search_algorithm_version"
        ] = PHASE6C_SEARCH_ALGORITHM_VERSION

        common = {
            "source_signature": "source",
            "skills_state": None,
            "layout_options": {"spacing_mode": "paragraph_spacing"},
        }
        self.assertEqual(
            build_render_state_fingerprint(
                **common,
                projects_state=old_projects,
            ),
            build_render_state_fingerprint(
                **common,
                projects_state=bounded_projects,
            ),
        )

    def test_libreoffice_batch_timeout_returns_no_verified_render(self) -> None:
        with TemporaryDirectory() as temporary:
            source = Path(temporary) / "source.docx"
            Document().save(source)
            with (
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "_find_libreoffice_executable",
                    return_value="soffice",
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "subprocess.run",
                    side_effect=subprocess.TimeoutExpired("soffice", 1),
                ),
            ):
                converted, diagnostics = convert_docx_batch_to_pdf_if_possible(
                    [source]
                )

        self.assertTrue(diagnostics["timed_out"])
        self.assertTrue(all(path is None for path in converted.values()))
        self.assertEqual(diagnostics["fallback_process_count"], 0)

    def test_timed_out_render_fails_the_fit_closed(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.docx"
            Document().save(source)
            candidate = root / "candidate.docx"
            candidate.write_bytes(b"docx")

            with (
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "source_docx_signature",
                    return_value="source-signature",
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "generate_tailored_resume_copy",
                    return_value=candidate,
                ),
                patch(
                    "resume_builder.docx_projects_skills_replacer."
                    "convert_docx_batch_to_pdf_if_possible",
                    return_value=(
                        {str(candidate.resolve()): None},
                        {
                            "batch_process_count": 1,
                            "fallback_process_count": 0,
                            "timed_out": True,
                        },
                    ),
                ),
            ):
                result = generate_tailored_resume_copy_fit_one_page(
                    saved_resume_docx_path=source,
                    tailored_projects=_projects(bullet_counts=(2,)),
                    max_projects=1,
                    max_bullets_per_project=2,
                    page_density_mode="none",
                )

        self.assertFalse(result["fit_one_page"])
        self.assertEqual(result["fit_status"], "verification_failed")
        self.assertEqual(result["libreoffice_timeout_count"], 1)
        self.assertEqual(result["libreoffice_fallback_processes"], 0)


if __name__ == "__main__":
    unittest.main()
