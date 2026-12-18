"""Self-contained offline replay for the achievement uniqueness contract."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document

from resume_builder.docx_projects_skills_replacer import _restore_whole_resume_change, prepare_fitting_input_snapshot
from tailoring.b228h_candidate_search import propose_complete
from tailoring.deterministic_bullet_allocation import (
    BULLET_ALLOCATION_MODE_ADAPTIVE,
    BULLET_ALLOCATION_MODE_ALL_CANONICAL,
    BULLET_ALLOCATION_MODE_PREFER_AVAILABLE,
)
from tailoring.final_uniqueness_b249d import audit_fit
from tailoring.optimizer_consolidation_b234 import consolidation_credit, propose_project_consolidations
from tailoring.phase9f_bullet_redundancy import achievement_relationship
from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects, repair_fitted_projects
from tailoring.same_work_reinsertion_b249c import conflicts
from tests.test_b229_recognition import native
from tools.b247a_cross_profile_benchmark import native_guard
from tools.achievement_regression_replay import load_fixture, replay_allocation, replay_prefit

with patch.dict(os.environ, {"LITELLM_LOCAL_MODEL_COST_MAP": "True"}):
    from database.phase9f_tailoring_execution_manager import (
        _current_unique_fit, build_phase9f_normal_fit_input_fingerprint,
    )
    from tailoring.project_section_tailor import build_project_candidate_pool

CASES = load_fixture()["cases"]
NAV = CASES["navigation"]
LIBRARY, BASE, OBSTACLE = (NAV[key] for key in ("library", "base", "complement"))


def selection(*, prior_witness=False):
    bullets = [LIBRARY, BASE, OBSTACLE]
    metadata = [
        {"bullet_index": i, "bullet_text": text, "supported_requirement_ids": ["engine"] if i < 2 else [],
         "protected_requirement_ids": ["engine"] if i == 0 else [], "unique_required_core_count": int(i == 0),
         "evidence_value": 10 if i < 2 else 0, "protect_during_fitting": i == 0}
        for i, text in enumerate(bullets)
    ]
    if prior_witness:
        metadata[1].update(protected_requirement_ids=["integration"], protect_during_fitting=True,
                           b249b_protection_attribution={"integration": "frozen_base_only"})
    return {"recommended_projects": [{
        "project_id": "simulation", "title": NAV["project"], "display_title": NAV["project"],
        "selected_blueprint_bullets": bullets[:], "selected_bullet_sources": [["library"], ["base"], ["library"]],
        "draft_bullets": bullets, "bullet_evidence_priorities": metadata,
    }]}


def fit_input(source, projects, *, locked=False):
    return {
        "saved_resume_docx_path": source, "tailored_projects": projects,
        "tailored_skills": {"skill_lines": [{"category": "Tools", "items": ["C++", "Git"]}]},
        "max_projects": NAV["recorded"]["max_projects"],
        "max_bullets_per_project": NAV["recorded"]["max_bullets_per_project"],
        "spacing_mode": "preserve_template", "project_spacing_pt": 0, "after_projects_spacing_pt": 0,
        "blank_lines_between_projects": 0, "blank_lines_after_projects": 0,
        "add_spacing_before_first_project": False, "use_compact_before_delete": True,
        "prefer_balanced_bullets": False, "allow_skills_compaction": False, "lock_projects": locked,
        "lock_skills": False, "minimum_total_skills": 2, "page_density_mode": "none",
        "allow_margin_compaction": False, "project_header_layout": "auto", "project_metadata_style": "pipes",
        "source_artifact_identity": None,
    }


def write_doc(path, bullets):
    document = Document()
    document.add_paragraph("Sample Applicant")
    document.add_paragraph("Projects")
    document.add_paragraph(NAV["project"])
    for text in bullets:
        document.add_paragraph(text, style="List Bullet")
    document.add_paragraph("Skills")
    document.add_paragraph("Tools: C++, Git")
    document.add_paragraph("Education")
    document.add_paragraph("Bachelor of Computing, Example Institute of Technology, 2020 to 2024")
    document.save(path)


class RecognitionTests(unittest.TestCase):
    def test_relationships_and_false_positive_controls(self):
        web = CASES["web"]
        app = CASES["cross_profile"]
        for left, right, expected in (
            (BASE, NAV["equivalent_variant"], "equivalent"),
            (LIBRARY, BASE, "left_subsumes"),
            (BASE, LIBRARY, "right_subsumes"),
            (LIBRARY, OBSTACLE, "partial_overlap"),
            (web["pipeline"], web["tests"], "distinct"),
            (*app["audit_bullets"], "partial_overlap"),
            (*app["mobile_bullets"], "partial_overlap"),
            (BASE, BASE.replace("C++", "Rust"), "distinct"),
            (BASE, "Planned to " + BASE, "distinct"),
        ):
            with self.subTest(expected=expected, left=left, right=right):
                self.assertEqual(achievement_relationship(left, right), expected, "Recognition stage")


    def test_nested_test_scope_is_a_wording_observation(self):
        from tailoring.claim_observations_b250a import analyze_project

        web = CASES["web"]
        findings = analyze_project(web["project"], [], [web["pipeline"], web["tests"]])
        scope, = findings
        self.assertEqual(scope["kind"], "nested_test_scope")
        self.assertEqual(scope["disposition"], "candidate_only")
        self.assertEqual([row["index"] for row in scope["occurrences"]], [1, 1])

    def test_existing_skill_alias_scope(self):
        from tailoring.adaptive_skill_selection_v2 import full_pool_skill_identity

        aliases = CASES["cross_profile"]["skill_aliases"]
        self.assertEqual(len({full_pool_skill_identity(label) for label in aliases}), 1)
        self.assertNotEqual(full_pool_skill_identity(aliases[0]), full_pool_skill_identity("Automated testing"))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        guard = native_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    def test_admission_and_optimizer_use_real_source_witnesses(self):
        web = CASES["web"]
        profile = {"skills": {"Tools": ["C++", "Git"]}, "projects": [
            {"title": NAV["project"], "bullets": [BASE]},
            {"title": web["project"], "bullets": [web["pipeline"]]},
        ]}
        library = [{"category": "project", "id": "source-library-a", "title": NAV["project"],
                    "description": f"- {LIBRARY}\n- {OBSTACLE}", "tools": ["C++"]},
                   {"category": "project", "id": "source-library-b", "title": web["project"],
                    "description": web["tests"], "tools": ["GitHub Actions"]}]
        candidates = build_project_candidate_pool(resume_profile=profile, evidence_items=library)
        ranked = [(row, {"project_id": f"project-{i}", "title": row["title"],
                         "final_score": 25, "requirement_matches": []}) for i, row in enumerate(candidates)]
        for mode in (BULLET_ALLOCATION_MODE_ALL_CANONICAL, BULLET_ALLOCATION_MODE_PREFER_AVAILABLE,
                     BULLET_ALLOCATION_MODE_ADAPTIVE):
            with self.subTest(mode=mode):
                allocated = replay_allocation(ranked, mode, 3)
                nav = next(row for row in allocated["projects"] if row["title"] == NAV["project"])
                self.assertIn(LIBRARY, nav["allocated_blueprint_bullets"], "Allocation lost the detailed witness")
                self.assertNotIn(BASE, nav["allocated_blueprint_bullets"], "Allocation selected the Base alternative")
                group, = nav["same_work_groups_b249a"]
                self.assertEqual(group["representative_sources"], ["library"], "Allocation source lineage")
                self.assertEqual(group["alternative_sources"], ["base"], "Allocation alternative lineage")
                if mode == BULLET_ALLOCATION_MODE_ALL_CANONICAL:
                    self.assertIn(OBSTACLE, nav["allocated_blueprint_bullets"], "Allocation lost obstacle routing")
                    other = next(row for row in allocated["projects"] if row["title"] == web["project"])
                    self.assertEqual(set(other["allocated_blueprint_bullets"]), {web["pipeline"], web["tests"]})

        selected = replay_prefit(selection())
        fit = {"tailored_projects_used": selected, "tailored_skills_used": {"skill_lines": []},
               "project_header_layout_used": "stacked"}
        jd = "Requirements\nExperience developing applications using C++"
        normal = native(jd, bullets=[LIBRARY, OBSTACLE])
        base = native(jd, bullets=[BASE], skills=["Git"])
        pool = {"base_profile": profile, "base_sha256": "fixture-base", "library": library, "projects": candidates}
        settings = {"allow_skills_compaction": True, "max_projects": 3, "max_bullets_per_project": 3,
                    "minimum_total_skills": 1, "adaptive_skills_mode": "full_pool_optimized"}
        first, _ = propose_complete(pool, selection(), fit, normal, base, settings)
        second, _ = propose_complete(pool, selection(), fit, normal, base, settings)
        self.assertTrue(first, "Optimizer fixture did not produce moves")
        self.assertEqual([move["signature"] for move in first], [move["signature"] for move in second])
        for move in first:
            self.assertFalse(conflicts(move["projects"]), f"Optimizer proposed a duplicate in {move['strategy']}")

    def test_preparation_rechecks_historical_slate_and_preserves_locks(self):
        with TemporaryDirectory() as raw:
            source = Path(raw) / "base.docx"
            write_doc(source, [BASE])
            historical = selection()
            historical["_v39_auto_dedupe"] = {"version": NAV["recorded"]["policy"], "status": NAV["recorded"]["prefit_status"]}
            original = deepcopy(historical)
            prepared = prepare_fitting_input_snapshot(**fit_input(source, historical))
            project, = prepared.working_projects["recommended_projects"]
            self.assertEqual(project["draft_bullets"], [LIBRARY, OBSTACLE], "Historical selection revalidation")
            self.assertEqual(project["protected_bullet_indexes"], [0], "Required/Core protection")
            self.assertEqual(project["bullet_evidence_priorities"][0]["supported_requirement_ids"], ["engine"])
            locked = prepare_fitting_input_snapshot(**fit_input(source, historical, locked=True))
            self.assertEqual(locked.working_projects["recommended_projects"][0]["draft_bullets"], [LIBRARY, BASE, OBSTACLE])
            self.assertEqual(locked.working_projects["_v39_auto_dedupe"]["status"], "projects_locked")
            self.assertEqual(historical, original, "Historical payload mutated")

            rejected = _restore_whole_resume_change(prepared.working_projects, None, {
                "change_type": "compact_rewrite", "project": NAV["project"],
                "original_draft_bullets": [LIBRARY, BASE, OBSTACLE],
            })
            self.assertFalse(rejected[2], "Fitter restored a rejected alternative")

    def test_frozen_base_witness_requires_native_revalidation(self):
        original = selection(prior_witness=True)
        held = dedupe_prepared_projects(original)
        self.assertEqual(held["_v39_auto_dedupe"]["status"], "unresolved_duplicates")
        trial = dedupe_prepared_projects(original, native_trial=True)
        self.assertEqual(trial["recommended_projects"][0]["draft_bullets"], [LIBRARY, OBSTACLE])
        kept = trial["recommended_projects"][0]["bullet_evidence_priorities"][0]
        self.assertNotIn("integration", kept["supported_requirement_ids"], "Trial invented a requirement link")
        removal = original["recommended_projects"][0]["bullet_evidence_priorities"][1]
        removal["b249b_protection_attribution"]["integration"] = "current_support_and_frozen_base"
        removal["supported_requirement_ids"] = ["engine", "integration"]
        held = dedupe_prepared_projects(original, native_trial=True)
        self.assertEqual(held["_v39_auto_dedupe"]["status"], "unresolved_duplicates",
                         "Native proposal discarded unmatched current evidence")

    def test_policy_change_invalidates_fitting_identity(self):
        inputs = {"lifecycle": {"generation_input_fingerprint": "frozen-project-selection"},
                  "projects": selection(), "skills": {}, "canonical_fit_settings": {},
                  "source_artifact": {"sha256": "fixture-base"}, "section_scope_fingerprint": "sections"}
        current = build_phase9f_normal_fit_input_fingerprint(**inputs)
        with patch("tailoring.final_uniqueness_b249d.VERSION", "superseded-policy"):
            old = build_phase9f_normal_fit_input_fingerprint(**inputs)
        self.assertNotEqual(current, old, "Older uniqueness policy reused the normal fit identity")

    def test_actual_docx_and_cache_validate_current_bytes(self):
        with TemporaryDirectory() as raw:
            path = Path(raw) / "candidate.docx"
            write_doc(path, [LIBRARY, OBSTACLE])
            fit = {"docx_path": path, "fit_one_page": True}
            fit["achievement_uniqueness"] = {"actual": audit_fit(fit)}
            self.assertTrue(_current_unique_fit(fit))
            old = deepcopy(fit)
            old["achievement_uniqueness"]["actual"]["version"] = "older policy"
            self.assertFalse(_current_unique_fit(old), "Cache accepted an older policy receipt")
            write_doc(path, [LIBRARY, BASE, OBSTACLE])
            self.assertFalse(_current_unique_fit(fit), "Cache accepted changed document content")
            original_sha = sha256(path.read_bytes()).hexdigest()
            _, result = repair_fitted_projects(fit, prepared_projects=selection(), locked=True,
                                              render=self.fail, verify=self.fail)
            self.assertEqual(result["status"], "unresolved_projects_locked")
            self.assertEqual(len(result["actual"]["confirmed"]), 1, "Final audit missed the surviving duplicate")
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), original_sha, "Historical DOCX was overwritten")

    def test_fitting_keeps_the_distinct_android_product_lead(self):
        app = CASES["cross_profile"]
        project = {"title": app["mobile_project"], "draft_bullets": [*app["mobile_bullets"], app["mobile_lead"]]}
        project["bullet_evidence_priorities"] = [{"bullet_index": i, "bullet_text": text}
                                                 for i, text in enumerate(project["draft_bullets"])]
        with TemporaryDirectory() as raw:
            source = Path(raw) / "base.docx"
            write_doc(source, [BASE])
            kwargs = fit_input(source, {"recommended_projects": [project]})
            kwargs["max_bullets_per_project"] = 2
            prepared = prepare_fitting_input_snapshot(**kwargs).working_projects
        row, = prepared["recommended_projects"]
        self.assertEqual(row["draft_bullets"][0], app["mobile_lead"], "Fitting dropped the distinct source lead")
        self.assertTrue(row["bullet_evidence_priorities"][0]["protect_during_fitting"])

    def test_existing_partial_consolidation_retains_lineage(self):
        app = CASES["cross_profile"]
        for field in ("audit_bullets", "mobile_bullets"):
            texts = app[field]
            row = {"title": "Fixture", "draft_bullets": texts, "bullet_evidence_priorities": [
                {"bullet_index": i, "bullet_text": text} for i, text in enumerate(texts)
            ]}
            results = propose_project_consolidations(row, set(texts))
            self.assertTrue(results, f"{field} consolidation candidate disappeared")
            candidate, proof = results[0]
            self.assertEqual(set(proof["sources"]), set(texts), f"{field} lost authenticated source wording")
            self.assertEqual(consolidation_credit({"recommended_projects": [candidate]}), 1)


if __name__ == "__main__":
    unittest.main()
