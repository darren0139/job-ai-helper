"""Self-contained offline replay for the achievement uniqueness contract."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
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
from tailoring.final_uniqueness_b249d import audit_bytes, audit_fit
from tailoring.optimizer_consolidation_b234 import (
    consolidation_credit, propose_project_consolidations, reintroduced_sources,
)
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
    def test_historical_uniqueness_receipts_are_not_current(self):
        from hashlib import sha256
        from unittest.mock import patch
        from tailoring.final_uniqueness_b249d import VERSION, receipt_policy_is_current

        content = b"synthetic document identity"
        digest = sha256(content).hexdigest()
        state = {"fit_result": {"docx_path": "synthetic.docx"}}
        receipt = {"document_analysis": {"final_document_sha256": digest},
                   "b249d_uniqueness": {"version": VERSION, "status": "checked", "document_sha256": digest}}
        with patch("pathlib.Path.read_bytes", return_value=content):
            for historical_version in (
                "project-document-uniqueness-v5-tabless-headings+project-achievement-relationships-v6",
                "project-document-uniqueness-v5-tabless-headings+project-achievement-relationships-v7",
            ):
                with self.subTest(version=historical_version):
                    self.assertNotEqual(historical_version, VERSION, "Fixture must represent a stale version")
                    receipt["b249d_uniqueness"]["version"] = historical_version
                    self.assertFalse(receipt_policy_is_current(receipt, state))
            receipt["b249d_uniqueness"]["version"] = VERSION
            self.assertTrue(receipt_policy_is_current(receipt, state))

    def test_delivery_verb_variants_and_distinct_objects(self):
        for verb in ("Built", "Created", "Developed", "Implemented"):
            with self.subTest(verb=verb):
                self.assertEqual(
                    achievement_relationship("Built regression tooling for import validation.",
                                             f"{verb} regression tooling for import validation."),
                    "equivalent",
                )
                self.assertEqual(
                    achievement_relationship("Built regression tooling for import validation.",
                                             f"{verb} a unit test suite for routing."),
                    "distinct",
                )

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

    def test_gameplay_feature_equivalence_reaches_final_document_audit(self):
        # Anonymized App 163 reproduction: two sources describe the same
        # gameplay features with different lead-in wording.
        base = "Scripted power-ups, navigation hazards, and score tracking for a mobile game."
        library = ("Scripted Unity gameplay features including power-ups, navigation hazards, "
                   "and score tracking for a mobile game.")
        self.assertEqual(achievement_relationship(base, library), "equivalent",
                         "Recognition stage must connect the existing policy to this source wording")
        document = Document()
        document.add_paragraph("Projects")
        document.add_paragraph("Synthetic Game")
        document.add_paragraph(base, style="List Bullet")
        document.add_paragraph(library, style="List Bullet")
        rendered = BytesIO()
        document.save(rendered)
        audit = audit_bytes(rendered.getvalue())
        self.assertEqual(audit["status"], "confirmed_duplicates",
                         "Actual-document audit must use the same relationship contract")
        self.assertEqual(audit["confirmed"][0]["relationship"], "equivalent")

        superset = "Scripted power-ups, navigation hazards, and score tracking for a mobile game."
        subset = "Scripted power-ups and navigation hazards for a mobile game."
        partial = "Scripted navigation hazards and score tracking for a mobile game."
        distinct = "Scripted save slots and checkpoint recovery for a mobile game."
        self.assertEqual(achievement_relationship(superset, subset), "left_subsumes")
        self.assertEqual(achievement_relationship(subset, partial), "partial_overlap")
        self.assertEqual(achievement_relationship(subset, distinct), "distinct")
        self.assertEqual(achievement_relationship(library, library.replace("Unity", "Godot")), "partial_overlap",
                         "Conflicting named engines need review")
        first_release = base.replace("mobile game", "game published on Store A")
        second_release = base.replace("mobile game", "game published on Store B")
        self.assertEqual(achievement_relationship(first_release, second_release), "partial_overlap",
                         "Conflicting publication contexts need review")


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

    def test_cross_source_integration_preserves_distinct_objects_and_provenance(self):
        case = CASES["cross_source_integration"]
        master, library, distinct = (case[key] for key in ("master", "library", "distinct"))
        self.assertEqual(achievement_relationship(master, library), "equivalent")
        self.assertEqual(achievement_relationship(master, distinct), "distinct")
        self.assertEqual(achievement_relationship(master, library.replace("portal", "background worker")), "distinct")
        profile = {"projects": [{"title": case["project"], "bullets": [master, distinct]}]}
        items = [{"category": "project", "id": "archive-library", "title": case["project"], "description": library}]
        candidate, = build_project_candidate_pool(resume_profile=profile, evidence_items=items)
        plan, = replay_allocation([(candidate, {"project_id": "archive", "title": case["project"],
                                                "final_score": 25, "requirement_matches": []})],
                                  BULLET_ALLOCATION_MODE_ALL_CANONICAL, 3)["projects"]
        self.assertTrue(distinct in plan["allocated_blueprint_bullets"])
        self.assertEqual(len({master, library} & set(plan["allocated_blueprint_bullets"])), 1)
        group, = plan["same_work_groups_b249a"]
        self.assertEqual({tuple(group["representative_sources"]), tuple(group["alternative_sources"])},
                         {("base",), ("library",)})

        texts = [master, library, distinct]
        slate = {"recommended_projects": [{"title": case["project"], "draft_bullets": texts,
                 "selected_blueprint_bullets": texts, "selected_bullet_sources": [["master"], ["library"], ["blueprint"]]}]}
        locked = replay_prefit(slate, locked=True)
        self.assertEqual(locked["recommended_projects"], slate["recommended_projects"])
        self.assertEqual(locked["_v39_auto_dedupe"]["status"], "projects_locked")
        self.assertEqual(len(locked["_v39_auto_dedupe"]["unresolved"]), 1)
        prepared = replay_prefit(slate)
        row, = prepared["recommended_projects"]
        receipt, = row["achievement_source_alternatives"]
        self.assertEqual({receipt["removed"], receipt["retained"]}, {master, library})
        self.assertEqual({tuple(receipt["removed_sources"]), tuple(receipt["retained_sources"])},
                         {("Master Resume",), ("Evidence Library",)})
        self.assertIn(distinct, row["draft_bullets"])
        with TemporaryDirectory() as raw:
            path = Path(raw) / "candidate.docx"
            write_doc(path, texts)
            fit = {"docx_path": path, "fit_one_page": True}
            _, decision = repair_fitted_projects(fit, prepared_projects=slate, locked=True,
                                                render=self.fail, verify=self.fail)
            self.assertEqual(decision["correction"], "requires_separate_project_edit_or_unlocked_fit")
            self.assertEqual(len(decision["actual"]["confirmed"]), 1)

    def test_gameplay_feature_pair_is_deduped_before_fit_with_source_lineage(self):
        base = "Scripted power-ups, environmental hazards, and score tracking for a mobile game."
        library = ("Scripted Unity gameplay features including power-ups, environmental hazards, "
                   "and score tracking for a mobile game.")
        raw = {"recommended_projects": [{
            "title": "Synthetic Game",
            "draft_bullets": [base, library],
            "selected_blueprint_bullets": [base, library],
            "selected_bullet_sources": [["base"], ["library"]],
            "bullet_evidence_priorities": [
                {"bullet_text": base, "evidence_value": 8},
                {"bullet_text": library, "evidence_value": 8},
            ],
        }]}
        result = dedupe_prepared_projects(raw)
        row = result["recommended_projects"][0]
        self.assertEqual(len(row["draft_bullets"]), 1)
        self.assertEqual(row["draft_bullets"][0], library,
                         "Keep the supported engine detail carried by the Library wording")
        removal, = result["_v39_auto_dedupe"]["removals"]
        self.assertEqual(removal["relationship"], "equivalent")
        self.assertEqual(removal["removed_sources"], ["Base Resume"])
        self.assertEqual(removal["retained_sources"], ["Evidence Library"])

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
        from tailoring.phase9f_prefit_dedupe_v39 import SUPPORTED_RECEIPT_VERSIONS

        inputs = {"lifecycle": {"generation_input_fingerprint": "frozen-project-selection"},
                  "projects": selection(), "skills": {}, "canonical_fit_settings": {},
                  "source_artifact": {"sha256": "fixture-base"}, "section_scope_fingerprint": "sections"}
        current = build_phase9f_normal_fit_input_fingerprint(**inputs)
        with patch("tailoring.final_uniqueness_b249d.VERSION", "superseded-policy"):
            old = build_phase9f_normal_fit_input_fingerprint(**inputs)
        self.assertNotEqual(current, old, "Older uniqueness policy reused the normal fit identity")
        for historical_relationship in ("v5", "v6", "v7"):
            with self.subTest(version=historical_relationship):
                self.assertIn(
                    f"phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-{historical_relationship}",
                    SUPPORTED_RECEIPT_VERSIONS,
                    "Historical V3.9 receipts remain inspectable after policy-version bump",
                )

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

    def test_testing_fusion_replaces_visible_authenticated_paraphrase(self):
        unit, source = CASES["cross_source_integration"]["ci"]
        printed = source.replace("Created", "Developed", 1)
        self.assertEqual(achievement_relationship(printed, source), "equivalent")
        # The checkpoint already treated shared CI with different test targets as partial overlap.
        self.assertEqual(achievement_relationship(source, source.replace("file parsing", "routing")), "partial_overlap")
        editor_feature = "Added keyboard shortcuts in the editor for opening imports."
        self.assertEqual(achievement_relationship(source, editor_feature), "distinct")
        row = {"title": "Archive", "draft_bullets": [unit, printed],
               "bullet_evidence_priorities": [{"bullet_index": i, "bullet_text": text}
                                               for i, text in enumerate((unit, printed))]}
        (fused, proof), = propose_project_consolidations(row, {unit, source})
        self.assertEqual(proof["sources"], [unit, source])
        self.assertEqual(proof["replaced_wordings"], [unit, printed])
        actual, = fused["draft_bullets"]
        self.assertIn("unit testing", actual)
        self.assertIn("regression tooling", actual)
        self.assertEqual(actual.count("GitHub Actions"), 1)
        payload = {"recommended_projects": [fused]}
        self.assertEqual(consolidation_credit(payload), 1)
        self.assertFalse(reintroduced_sources(payload))
        fused["draft_bullets"].append(printed)
        self.assertTrue(reintroduced_sources(payload), "An equivalent retired source re-entered the slate")

    def test_consolidation_checks_all_surviving_bullets_and_readback(self):
        unit, regression_with_ci = CASES["cross_source_integration"]["ci"]
        regression = "Created import regression tooling to validate deduplication and file parsing."
        unique = "Implemented database access policies and verified permissions for catalog editors."
        texts = [unit, regression_with_ci, regression, unique]
        row = {
            "title": "Archive", "draft_bullets": texts,
            "selected_blueprint_bullets": texts,
            "selected_bullet_sources": [["base"], ["base"], ["library"], ["library"]],
            "bullet_evidence_priorities": [
                {"bullet_index": i, "bullet_text": text} for i, text in enumerate(texts)
            ],
        }
        (candidate, proof), = propose_project_consolidations(row, set(texts))
        fused = proof["retained"]
        self.assertEqual(candidate["draft_bullets"], [fused, unique])
        self.assertEqual(proof["sources"], [unit, regression_with_ci])
        alternative, = candidate["achievement_source_alternatives"]
        self.assertEqual(alternative["removed"], regression)
        self.assertEqual(alternative["removed_sources"], ["Evidence Library"])
        self.assertEqual(achievement_relationship(fused, regression), "left_subsumes")
        self.assertEqual(achievement_relationship(regression, fused), "right_subsumes")
        changed_target = regression.replace("file parsing", "permissions")
        self.assertEqual(achievement_relationship(fused, changed_target), "distinct")
        self.assertEqual(achievement_relationship(fused, unique), "distinct")

        with TemporaryDirectory() as raw:
            path = Path(raw) / "candidate.docx"
            write_doc(path, [fused, unique, regression])
            result = audit_fit({"docx_path": path})
            match, = result["confirmed"]
            self.assertEqual(match["bullets"], [fused, regression])
            self.assertEqual(match["relationship"], "left_subsumes")
            self.assertTrue(reintroduced_sources({"recommended_projects": [{
                **candidate, "draft_bullets": [fused, unique, regression],
            }]}))
            write_doc(path, [fused, unique, changed_target])
            self.assertEqual(audit_fit({"docx_path": path})["status"], "checked")

        row["bullet_evidence_priorities"][2]["protected_requirement_ids"] = ["separately_protected"]
        row["bullet_evidence_priorities"][2]["protect_during_fitting"] = True
        self.assertEqual(propose_project_consolidations(row, set(texts)), [])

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
        cases = {"audit_bullets": app["audit_bullets"], "mobile_bullets": app["mobile_bullets"],
                 "ci": CASES["cross_source_integration"]["ci"]}
        for field, texts in cases.items():
            self.assertEqual(achievement_relationship(*texts), "partial_overlap")
            row = {"title": "Fixture", "draft_bullets": texts, "bullet_evidence_priorities": [
                {"bullet_index": i, "bullet_text": text} for i, text in enumerate(texts)
            ]}
            results = propose_project_consolidations(row, set(texts))
            self.assertTrue(results, f"{field} consolidation candidate disappeared")
            candidate, proof = results[0]
            self.assertEqual(set(proof["sources"]), set(texts), f"{field} lost authenticated source wording")
            self.assertEqual(consolidation_credit({"recommended_projects": [candidate]}), 1)



class TechnologyDisplayTests(unittest.TestCase):
    def test_project_header_normalises_only_scoped_supported_aliases(self):
        from resume_builder.project_header_format import format_project_metadata

        raw = {"title": "Terrain Lab", "resume_header_tools": [
            "C++", "Custom Engine", "React", "Postgres", "PostgreSQL", "GitHub Actions (CI)",
            "Custom Physics Engine",
        ], "canonical_tools": ["Custom Game Engine", "Python"],
            "resume_header_context": ["Team of 3"]}
        original = deepcopy(raw)
        self.assertEqual(format_project_metadata(raw),
                         "C++, Custom Game Engine, React, PostgreSQL, GitHub Actions, Custom Physics Engine | Team of 3")
        self.assertEqual(raw, original)
        self.assertEqual(format_project_metadata({"title": "Parser", "resume_header_tools": ["Custom Engine"]}),
                         "Custom Engine")
        ambiguous = {**raw, "canonical_tools": ["Custom Engine", "Custom Game Engine"]}
        self.assertIn("Custom Engine,", format_project_metadata(ambiguous))
        split = {**raw, "resume_header_tools": ["Custom Game Engine", "C++"],
                 "resume_header_context": ["Custom Engine", "Internal prototype", "Team of 3"]}
        self.assertEqual(format_project_metadata(split),
                         "Custom Game Engine, C++ | Internal prototype | Team of 3")
        self.assertIn("| Custom Engine |", format_project_metadata(
            {**split, "canonical_tools": ["Custom Engine", "Custom Game Engine"]}))

    def test_skill_display_is_idempotent_and_preserves_capabilities_and_rank_data(self):
        from tailoring.technology_display import skills_payload

        source = {"skill_lines": [
            {"category": "Game & Engine", "items": ["C#", "Unity Engine", "FMOD"]},
            {"category": "Tools", "items": ["GitHub Actions (CI)", "GitHub", "CI/CD", "K8s", "Docker", "AWS", "Spring Boot"]},
            {"category": "Backend & Database", "items": ["Postgres", "PostgreSQL", "SQLite", "Supabase"]},
            {"category": "Programming", "items": ["C", "C++", "Python", "Java", "SQL", "Kubernetes deployment"]},
            {"category": "Web & App", "items": ["Full-stack development", "GitHub Actions"]},
        ], "deterministic_skill_ranking": [{"skill": "Kubernetes deployment", "source": "evidence_library.skill"}]}
        result = skills_payload(source)
        self.assertEqual(skills_payload(result), result)
        groups = {row["category"]: set(row["items"]) for row in result["skill_lines"]}
        self.assertEqual(groups["Programming"], {"C#", "C", "C++", "Python", "Java"})
        self.assertEqual(groups["Frameworks & Libraries"], {"Unity Engine", "FMOD", "Spring Boot"})
        self.assertEqual(groups["Databases & Data"], {"PostgreSQL", "SQLite", "Supabase", "SQL"})
        self.assertEqual(groups["Tools & Platforms"], {"GitHub Actions", "CI/CD", "K8s", "Docker", "AWS", "GitHub"})
        self.assertEqual(groups["Technical Skills"], {"Full-stack development"})
        self.assertNotIn("DevOps & Tools", groups)
        self.assertEqual(
            [row["category"] for row in result["skill_lines"]],
            ["Programming", "Frameworks & Libraries", "Databases & Data", "Tools & Platforms", "Technical Skills"],
        )
        flattened = [item for row in result["skill_lines"] for item in row["items"]]
        self.assertEqual(len(flattened), len(set(flattened)))
        self.assertIs(result["deterministic_skill_ranking"], source["deterministic_skill_ranking"])
        self.assertEqual({row["category"]: set(row["items"]) for row in
                          skills_payload({**source, "skill_lines": list(reversed(source["skill_lines"]))})["skill_lines"]},
                         groups)

    def test_canonical_rendered_skill_keeps_fit_priority_and_cannot_be_restored_twice(self):
        from resume_builder.skills_section_compactor import compact_skills_one_step, restore_skill_change
        from resume_builder.adaptive_skill_restoration import skill_fit_receipt

        ranked = {"skill": "GitHub Actions (CI)", "category": "Tools", "required_match": True}
        skills = {
            "skill_lines": [{"category": "Tools", "items": ["GitHub Actions", "Example packager"]}],
            "skill_priorities": [ranked, {"skill": "Example packager", "jd_relevance": 2}],
            "deterministic_skill_ranking": [ranked],
        }
        _, changed, removal = compact_skills_one_step(skills, minimum_total_items=1)
        self.assertTrue(changed)
        self.assertEqual(removal["removed_skill"], "Example packager")
        _, restored, _ = restore_skill_change(skills, {
            "section": "skills", "change_type": "remove_skill", "category": "Other",
            "removed_skill": "GitHub Actions (CI)", "initially_deferred": True,
        })
        self.assertFalse(restored)
        receipt = skill_fit_receipt(skills, {}, [], lock_skills=False,
                                    stop_reason="fixture", budget=0, used=0)
        self.assertTrue(receipt["skills"][0]["retained"])

    def test_adaptive_compaction_breaks_equal_priority_by_relevance_band(self):
        from resume_builder.skills_section_compactor import compact_skills_one_step

        skills = {
            "skill_lines": [{"category": "Programming", "items": ["C++", "Kotlin"]}],
            "skill_priorities": [
                {"skill": "C++", "jd_relevance": 3, "evidence_strength": 5, "selection_relevance_band": 6},
                {"skill": "Kotlin", "jd_relevance": 3, "evidence_strength": 5, "selection_relevance_band": 1},
            ],
            "adaptive_fit_selection": {"rendered_selection_policy_version": "fixture"},
        }
        result, changed, removal = compact_skills_one_step(skills, minimum_total_items=1)
        self.assertTrue(changed)
        self.assertEqual(removal["skill_priority_score"], 400)
        self.assertEqual(removal["removed_skill"], "Kotlin")
        self.assertEqual(result["skill_lines"][0]["items"], ["C++"])

    def test_compaction_lowers_demonstrated_generic_capability_without_penalizing_technology(self):
        from resume_builder.skills_section_compactor import compact_skills_one_step

        skills = {
            "skill_lines": [{"category":"Game & Engine", "items":["game systems", "Docker"]}],
            "skill_priorities": [
                {"skill":"game systems", "jd_relevance":3, "evidence_strength":3},
                {"skill":"Docker", "jd_relevance":2, "evidence_strength":4},
            ],
            "deterministic_skill_ranking": [
                {"skill":"game systems", "selection_relevance_band":1},
                {"skill":"Docker", "technology_id":"docker", "selection_relevance_band":0},
            ],
        }
        projects = {"recommended_projects":[{"title":"Game", "draft_bullets":[
            "Implemented game systems for a custom engine."]}]}
        result, changed, removal = compact_skills_one_step(
            skills, minimum_total_items=1, quality_projects=projects,
        )
        self.assertTrue(changed)
        self.assertEqual(removal["removed_skill"], "game systems")
        self.assertEqual(result["skill_lines"][0]["items"], ["Docker"])
        self.assertIsNotNone(removal["marginal_capability_overlap"])

    def test_skill_audit_distinguishes_allocation_from_rendering_and_unsupported(self):
        from tailoring.technology_display import audit_docx_display

        ranked = [{"skill": "GitHub Actions (CI)", "skill_key": "githubactionsci"},
                  {"skill": "PostgreSQL", "skill_key": "postgresql", "deterministic_priority_score": 62},
                  {"skill": "C++", "skill_key": "c++"}]
        fit = {"tailored_skills_used": {
            "skill_lines": [{"category": "Tools", "items": ["GitHub Actions"]},
                            {"category": "Programming", "items": ["C++"]}],
            "deterministic_skill_ranking": ranked,
            "unsupported_jd_skills": [{"skill": "Example Tool", "reason": "No saved evidence"}],
            "adaptive_fit_selection": {"eligible_skill_keys": ["githubactionsci", "postgresql", "c++"],
                                       "selected_skill_keys": ["githubactionsci", "c++"]},
        }}
        with TemporaryDirectory() as raw:
            path = Path(raw) / "fit.docx"
            doc = Document()
            doc.add_paragraph("Skills")
            doc.add_paragraph("Tools: GitHub Actions")
            doc.save(path)
            digest = sha256(path.read_bytes()).hexdigest()
            audit = audit_docx_display(path, fit, expected_sha256=digest)
        self.assertEqual(audit["document_sha256"], digest)
        self.assertEqual(len(audit["selected_skills_missing_from_document"]), 1)
        outcomes = {row["skill"]: row for row in audit["skill_selection_outcomes"]}
        self.assertEqual(outcomes["GitHub Actions (CI)"]["decision"], "retained")
        self.assertEqual(outcomes["PostgreSQL"]["decision"], "deferred_by_initial_allocation")
        self.assertEqual(outcomes["PostgreSQL"]["priority"], 62)
        self.assertEqual(outcomes["C++"]["decision"], "missing_from_rendered_document")
        self.assertEqual(outcomes["Example Tool"]["decision"], "unsupported_by_saved_evidence")

    def test_readback_compares_selected_skills_even_when_project_metadata_exists(self):
        from tailoring.technology_display import audit_docx_display

        project = {"title": "Archive", "resume_header_tools": ["PostgreSQL"]}
        fit = {"tailored_projects_used": {"recommended_projects": [project]},
               "tailored_skills_used": {"skill_lines": [{"category": "Backend & Database", "items": ["PostgreSQL"]}]}}
        with TemporaryDirectory() as raw:
            path = Path(raw) / "fit.docx"
            doc = Document()
            for line in ("Projects", "Archive", "PostgreSQL", "Skills",
                         "Backend & Database: PostgreSQL, Postgres", "Tools: Unknown Tool"):
                doc.add_paragraph(line)
            doc.save(path)
            digest = sha256(path.read_bytes()).hexdigest()
            audit = audit_docx_display(path, fit, expected_sha256=digest)
            self.assertEqual(audit["duplicates"], ["Postgres"])
            self.assertEqual(audit["skills_outside_selected_payload"], ["Unknown Tool"])
            self.assertTrue(audit["project_metadata"][0]["found_in_document"])
            doc.add_paragraph("Edited")
            doc.save(path)
            with self.assertRaisesRegex(ValueError, "changed"):
                audit_docx_display(path, fit, expected_sha256=digest)


if __name__ == "__main__":
    unittest.main()
