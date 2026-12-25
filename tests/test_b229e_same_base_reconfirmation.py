"""Guarded same-source policy reconfirmation on disposable application records."""
from copy import deepcopy
from unittest import TestCase, skipUnless
from unittest.mock import patch
from contextlib import nullcontext

from analysis_stability import stable_evidence_scoring as scorer
from database import phase9f_tailoring_execution_manager as execution
from database.application_blueprint_manager import (
    get_current_application_blueprint_decision, resolve_current_phase9e_generation_context,
)
from database.jd_library_manager import get_exact_job_description_for_application
from database.phase9f_application_confirmation_manager import (
    confirm_phase9f_application_session, get_phase9f_application_confirmation, reconfirm_existing_tailoring_base,
)
from database.tailoring_generation_control import approve_tailoring_generation, list_tailoring_generations
from database.tailoring_verification_manager import get_latest_tailoring_verification
from tailoring import phase9f_starting_source_ranking as ranking
from tailoring import phase9e_blueprint_selection_ui as phase9e_ui
from tailoring.phase9f_policy_transition_v312b215c import classify_transition, describe_requirement_changes
from tailoring.phase9f_scoring_policy_registry_v312b2190 import B229C, NATIVE_POLICY_ACTIVE
from tests.phase9f_d_test_support import build_scope
from tests.test_phase9f_session_revision import register_b
from tests.phase9f_e_test_support import (
    phase9f_projects_for_document_verification, phase9f_skills_for_document_verification,
    write_phase9f_document_verification_fit,
)
from tests import test_phase9f_tailoring_execution as support
from tests.test_v312b215c_policy_transition import _row, _snapshot


class RequirementChangesTests(TestCase):
    def test_count_change_accounts_for_id_weight_importance_additions_and_removals(self):
        stable = [_row(str(i), f"Stable requirement {i}") for i in range(15)]
        old = _snapshot(stable + [
            _row("old-id", "Same wording"), _row("weighted", "Shared work"), _row("removed", "Removed work"),
        ])
        new = _snapshot(stable + [
            _row("new-id", "Same wording"),
            {**_row("weighted", "Shared work", "preferred"), "group_weight_fraction": 0.5},
            _row("added", "Data warehousing"), _row("added-2", "Other new work"),
        ])
        self.assertEqual((len(old["canonical_requirements"]), len(new["canonical_requirements"])), (18, 19))
        rows = {r["Requirement"]: r for r in describe_requirement_changes(old, new)}
        self.assertEqual(rows["Same wording"]["Change"], "Modified")
        self.assertEqual((rows["Same wording"]["Previous ID"], rows["Same wording"]["Current ID"]), ("old-id", "new-id"))
        self.assertEqual((rows["Shared work"]["Previous importance"], rows["Shared work"]["Current importance"]), ("core", "preferred"))
        self.assertEqual((rows["Shared work"]["Previous weight share"], rows["Shared work"]["Current weight share"]), (1.0, 0.5))
        self.assertEqual(rows["Removed work"]["Change"], "Removed")
        self.assertEqual(rows["Data warehousing"]["Change"], "Added")
        self.assertEqual(rows["Other new work"]["Change"], "Added")


class StaleReuseUnchangedCallerTests(TestCase):
    def test_stale_reuse_unchanged_without_execution_reaches_guarded_recovery(self):
        exact_jd = {"raw_text": "unchanged exact JD", "canonical_requirements": [
            _row("new-id", "Build responsive applications"),
        ]}
        decision = {
            "phase9e_version": "phase9e-phase9f-d-exact-binding-v1",
            "scope_activation_status": "active", "current_scope_status": "stale",
            "decision_fingerprint": "stale-saved-decision",
            "stale_reasons": ["The application's canonical JD scope changed."],
            "current_jd_snapshot": {"raw_text": "unchanged exact JD", "canonical_requirements": [
                _row("old-id", "Build responsive applications"),
            ]},
            "phase9f_d_execution": None,
            "selection": {"recommended_tailoring": "reuse_unchanged"},
        }
        context = {"status": "stale", "can_generate": False, "decision": decision}

        class FakeStreamlit:
            session_state = {}

            @staticmethod
            def divider(): pass

            @staticmethod
            def header(*args, **kwargs): pass

            @staticmethod
            def caption(*args, **kwargs): pass

            @staticmethod
            def warning(*args, **kwargs): pass

            @staticmethod
            def expander(*args, **kwargs): return nullcontext()

        fake_st = FakeStreamlit()
        old_caller_would_render = (
            context.get("status") == "stale"
            and isinstance(decision, dict)
            and phase9e_ui.phase9f_d_execution_state(decision) is not None
        )
        self.assertFalse(old_caller_would_render)
        with (patch.object(phase9e_ui, "st", fake_st),
              patch.object(phase9e_ui, "resolve_current_phase9e_generation_context", return_value=context),
              patch.object(phase9e_ui, "phase9f_d_execution_state", return_value=None),
              patch("tailoring.phase9f_policy_transition_v312b215c.render_transition_preview") as preview,
              patch.object(phase9e_ui, "_show_decision"),
              patch.object(phase9e_ui, "_render_decision_history"),
              patch.object(phase9e_ui, "_render_application_result_history")):
            result = phase9e_ui.render_phase9e_blueprint_selection(
                application_id=160, baseline_report={},
            )

        self.assertIs(result, context)
        preview.assert_called_once_with(fake_st, application_id=160, decision=decision)
        self.assertFalse(result["can_generate"])


@skipUnless(NATIVE_POLICY_ACTIVE, "requires the active native scoring policy")
class SameBaseReconfirmationTests(TestCase):
    def setUp(self):
        self.fixture = support.Phase9FTailoringExecutionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def create_previous_policy_session(self, *, fitted=False):
        with (patch.object(scorer, "SCORING_VERSION", B229C),
              patch.object(ranking, "SCORING_VERSION", B229C)):
            state = self.fixture._session("full")
            app = state["application_id"]
            if fitted:
                generation = execution.run_phase9f_normal_generation(
                    application_id=app, generation_settings={"max_projects": 4}, generation_model="synthetic",
                    projects_writer=lambda **kw: phase9f_projects_for_document_verification(kw["resume_profile"]),
                    skills_writer=lambda **kw: phase9f_skills_for_document_verification(kw["resume_profile"]),
                )["generation"]
                # Construct the historical fitted state without the newer
                # automatic Phase 8 wrapper. Reconfirmation must not verify it.
                execution._run_phase9f_normal_fit(
                    application_id=app, generation_id=generation["generation_id"],
                    fit_writer=lambda **kw: write_phase9f_document_verification_fit(
                        state["blueprint"]["docx_path"], self.fixture.output_docx, self.fixture.output_pdf, **kw,
                    ),
                )
        decision = get_current_application_blueprint_decision(app)
        self.assertEqual(decision["current_scope_status"], "stale")
        jd = get_exact_job_description_for_application(app)
        transition = classify_transition(decision=decision, current_jd=jd, active_scorer=scorer.SCORING_VERSION)
        self.assertEqual(transition["old_scope_fingerprint"], transition["new_scope_fingerprint"])
        return app, state, decision, transition

    def test_scoring_only_reconfirmation_without_fit_enables_new_tailoring(self):
        app, state, decision, transition = self.create_previous_policy_session()
        self.assertEqual(list_tailoring_generations(app), [])
        result = reconfirm_existing_tailoring_base(
            app, decision_fingerprint=decision["decision_fingerprint"],
            transition=transition, explicitly_confirmed=True,
        )["confirmation"]
        self.assertEqual(result["application_id"], app)
        def selected_identity(confirmation):
            return confirmation["confirmation_snapshot"]["selected_candidate"]["normalized_source_fingerprint"]

        self.assertEqual(selected_identity(result), selected_identity(state["confirmation"]))
        self.assertEqual(result["confirmed_intensity"], state["confirmation"]["confirmed_intensity"])
        self.assertNotEqual(result["phase9e_decision_fingerprint"], decision["decision_fingerprint"])
        self.assertEqual(get_phase9f_application_confirmation(app, confirmation_id=state["confirmation"]["confirmation_id"]),
                         state["confirmation"])
        execution.prepare_or_reuse_phase9f_tailoring_execution(application_id=app)
        for _ in range(2):
            current = resolve_current_phase9e_generation_context(app)
            self.assertEqual(current["status"], "current")
            self.assertEqual(current["decision"]["section_lock_scope"], decision["section_lock_scope"])
            self.assertTrue(current["can_generate"])
            self.assertEqual(current["decision"]["decision_fingerprint"], result["phase9e_decision_fingerprint"])
            self.assertEqual(current["effective_report"]["stable_analysis"]["scoring_version"], scorer.SCORING_VERSION)
        self.assertEqual(list_tailoring_generations(app), [])

    def test_unverified_fitted_history_is_preserved_and_remains_ineligible_for_approval(self):
        app, _, decision, transition = self.create_previous_policy_session(fitted=True)
        history = list_tailoring_generations(app)
        gid = history[0]["generation_id"]
        self.assertIsNone(get_latest_tailoring_verification(app, gid, read_only=True))
        before = self.fixture.output_docx.read_bytes()
        reconfirm_existing_tailoring_base(
            app, decision_fingerprint=decision["decision_fingerprint"],
            transition=transition, explicitly_confirmed=True,
        )
        self.assertEqual(list_tailoring_generations(app), history)
        self.assertEqual(self.fixture.output_docx.read_bytes(), before)
        self.assertIsNone(get_latest_tailoring_verification(app, gid, read_only=True))
        with self.assertRaises(ValueError):
            approve_tailoring_generation(app, gid)

    def test_fit_owned_by_an_earlier_binding_remains_historical(self):
        app, state, _, _ = self.create_previous_policy_session(fitted=True)
        earlier_generations = list_tailoring_generations(app)
        with (patch.object(scorer, "SCORING_VERSION", B229C),
              patch.object(ranking, "SCORING_VERSION", B229C)):
            register_b(self.fixture.root / "replacement")
            phase9f_a = state["confirmation"]["confirmation_snapshot"]["phase9f_a_snapshot"]
            candidates, recommendation = build_scope(self.fixture.database_path, phase9f_a_snapshot=phase9f_a)
            candidate = next(row for row in candidates["ranked_candidates"] if row["source_type"] == "base_resume")
            confirm_phase9f_application_session(
                phase9f_a_snapshot=phase9f_a, persisted_exact_jd_snapshot=state["persisted_jd"],
                ranking_result=candidates, phase9f_c_recommendation=recommendation,
                confirmed_normalized_source_fingerprint=candidate["normalized_source_fingerprint"],
                confirmed_intensity="full", application_intent_id="historical-fit-fixture",
                existing_application_id=app, reconfirm_confirmation_id=state["confirmation"]["confirmation_id"],
            )
        decision = get_current_application_blueprint_decision(app)
        self.assertTrue(all(g["phase9e_decision_fingerprint"] != decision["decision_fingerprint"] for g in earlier_generations))
        transition = classify_transition(decision=decision, current_jd=get_exact_job_description_for_application(app),
                                         active_scorer=scorer.SCORING_VERSION)
        reconfirm_existing_tailoring_base(
            app, decision_fingerprint=decision["decision_fingerprint"],
            transition=transition, explicitly_confirmed=True,
        )
        self.assertEqual(list_tailoring_generations(app), earlier_generations)

    def test_changed_jd_invalid_source_and_unreviewed_scope_fail_closed(self):
        app, state, decision, transition = self.create_previous_policy_session()
        args = dict(decision_fingerprint=decision["decision_fingerprint"],
                    transition=transition, explicitly_confirmed=True)
        with self.assertRaisesRegex(ValueError, "Explicit"):
            reconfirm_existing_tailoring_base(app, **{**args, "explicitly_confirmed": False})
        with self.assertRaisesRegex(ValueError, "scope changed"):
            reconfirm_existing_tailoring_base(app, **{**args,
                "transition": {**transition, "new_scope_fingerprint": "changed"}})
        jd = deepcopy(get_exact_job_description_for_application(app))
        jd["raw_text"] += " New duty."
        with (patch("database.jd_library_manager.get_exact_job_description_for_application", return_value=jd),
              self.assertRaisesRegex(ValueError, "Exact JD text changed")):
            reconfirm_existing_tailoring_base(app, **args)
        docx = state["blueprint"]["docx_path"]
        docx.write_bytes(docx.read_bytes() + b" changed")
        with self.assertRaises(ValueError):
            reconfirm_existing_tailoring_base(app, **args)
        self.assertEqual(get_phase9f_application_confirmation(app), state["confirmation"])
        self.assertEqual(resolve_current_phase9e_generation_context(app)["status"], "stale")
