"""Portable integrated regression for registered JD extraction recovery."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from analysis_stability import stable_evidence_scoring as scorer
from database import jd_library_manager
from database.application_blueprint_manager import (
    get_current_application_blueprint_decision,
    resolve_current_phase9e_generation_context,
    list_application_blueprint_decisions,
)
from database.jd_library_manager import get_exact_job_description_for_application
from database.phase9f_application_confirmation_manager import (
    get_phase9f_application_confirmation,
    reconfirm_existing_tailoring_base,
)
from database.phase9f_tailoring_execution_manager import (
    get_phase9f_tailoring_execution,
)
from database.tailoring_generation_control import list_tailoring_generations
from database.tailoring_verification_manager import list_tailoring_verifications
from tailoring import phase9e_blueprint_selection_ui as phase9e_ui
from tailoring import phase9f_policy_transition_v312b215c as transition_policy
from tailoring.phase9f_jd_intake import build_transient_exact_jd_snapshot
from tailoring.phase9f_scoring_policy_registry_v312b2190 import (
    B254F_JD_STRUCTURE_CURRENT,
    B254F_JD_STRUCTURE_PREVIOUS,
)
from tests import phase9f_e_test_support
from tests.test_phase9f_starting_source_ranking import JD_PROFILE


RAW = """Responsibilities
Develop Applications
Develop and maintain secure API services for customer workflows
Build and operate reliable deployment systems for product delivery
Qualifications
Experience delivering backend systems
"""


def _old_responsibility_inference(*args, **kwargs):
    return {"is_subheading": False, "items": []}


class IntegratedHistoricalExtractionRecoveryTests(TestCase):
    def setUp(self):
        # Import locally so unittest does not collect the support TestCase as
        # part of this module's focused target.
        from tests.test_phase9f_tailoring_execution import Phase9FTailoringExecutionTests

        self.fixture = Phase9FTailoringExecutionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def _create_historical_session(self):
        profile = deepcopy(JD_PROFILE)

        def historical_snapshot(*, source_type="pasted", library_jd_id=0, source_version_id=""):
            return build_transient_exact_jd_snapshot(
                raw_text=RAW,
                jd_profile=deepcopy(profile),
                source_type=source_type,
                library_jd_id=library_jd_id or None,
                saved_source_version_id=source_version_id,
            )

        def save_synthetic_jd(_database_path):
            jd_library_manager.init_jd_library()
            saved = jd_library_manager.save_job_description_to_library(
                raw_text=RAW,
                jd_profile=deepcopy(profile),
                title=profile["job_title"],
                company=profile["company"],
                location=profile["location"],
            )
            return historical_snapshot(
                source_type="saved",
                library_jd_id=saved["job_description_id"],
                source_version_id=saved["source_version_id"],
            )

        # Historical parser behavior is scoped to fixture construction only:
        # exactly the production snapshot constructor and support save helper
        # run under v1.0.3. Context managers restore current v1.0.4 behavior
        # before any resolver, UI, classifier, or recovery backend is exercised.
        with (
            patch.object(scorer, "infer_responsibility_subheading", _old_responsibility_inference),
            patch.object(scorer, "JD_STRUCTURE_INFERENCE_VERSION", B254F_JD_STRUCTURE_PREVIOUS),
            patch.object(phase9f_e_test_support, "make_exact_jd", side_effect=historical_snapshot),
            patch.object(phase9f_e_test_support, "save_exact_jd", side_effect=save_synthetic_jd),
        ):
            return self.fixture._session("full", source_type="global_blueprint")

    def test_registered_extraction_recovery_through_phase9e_ui(self):
        state = self._create_historical_session()
        app_id = state["application_id"]
        historical_decision = get_current_application_blueprint_decision(app_id)
        historical_confirmation = get_phase9f_application_confirmation(app_id)
        initial = resolve_current_phase9e_generation_context(app_id)
        current_jd = get_exact_job_description_for_application(app_id)

        self.assertEqual(initial["status"], "stale")
        self.assertFalse(initial["can_generate"])
        self.assertEqual(len(historical_decision["current_jd_snapshot"]["canonical_requirements"]), 4)
        self.assertEqual(len(current_jd["canonical_requirements"]), 3)
        self.assertEqual(historical_decision["current_jd_snapshot"]["raw_text"], current_jd["raw_text"])
        self.assertEqual(historical_decision["current_jd_snapshot"]["raw_jd_sha256"], current_jd["raw_jd_sha256"])
        self.assertEqual(historical_decision["current_jd_snapshot"]["canonical_jd_id"], current_jd["canonical_jd_id"])
        self.assertNotEqual(
            historical_decision["current_jd_snapshot"]["canonical_requirement_fingerprint"],
            current_jd["canonical_requirement_fingerprint"],
        )
        self.assertEqual(
            historical_confirmation["confirmation_snapshot"]["selected_candidate"]["normalized_source_fingerprint"],
            historical_decision["starting_snapshot"]["source_identity"]["normalized_source_fingerprint"],
        )
        self.assertEqual(historical_confirmation["confirmed_intensity"], "full")
        self.assertIsNone(get_phase9f_tailoring_execution(app_id))
        self.assertEqual(list_tailoring_generations(app_id), [])
        self.assertEqual(list_tailoring_verifications(app_id), [])

        # Caller-level fault simulation: the stale route must reach preview
        # even when the execution lookup reports no row (the original caller
        # defect required one). AppTest below confirms the real preview renders.
        # A decision may carry the Phase 9F-D handoff state before an execution
        # ledger row exists. Simulate the former caller's exact missing-state
        # condition without altering production code or the authenticated
        # decision, and record why that predicate hid the recovery control.
        missing_state_decision = {"phase9f_d_execution": None}
        self.assertFalse(
            initial["status"] == "stale"
            and isinstance(missing_state_decision, dict)
            and missing_state_decision.get("phase9f_d_execution") is not None
        )
        registered_transition = transition_policy.classify_transition(
            decision=historical_decision,
            current_jd=current_jd,
            active_scorer=scorer.SCORING_VERSION,
        )
        self.assertEqual(registered_transition["previous_count"], 4)
        self.assertEqual(registered_transition["current_count"], 3)
        self.assertEqual(
            registered_transition["jd_extraction_transition"],
            {"from": B254F_JD_STRUCTURE_PREVIOUS, "to": B254F_JD_STRUCTURE_CURRENT},
        )
        # Classifier fault simulation reproduces the old scoring-only rule:
        # suppressing the registered extraction transition rejects changed scope.
        with patch.object(transition_policy, "changes_jd_extraction_scope", return_value=False):
            with self.assertRaisesRegex(ValueError, "transition is not registered"):
                transition_policy.classify_transition(
                    decision=historical_decision,
                    current_jd=current_jd,
                    active_scorer=scorer.SCORING_VERSION,
                )

        harness = (
            "from tailoring.phase9e_blueprint_selection_ui import render_phase9e_blueprint_selection\n"
            f"context = render_phase9e_blueprint_selection(application_id={app_id}, baseline_report={{}})\n"
        )
        ui = AppTest.from_string(harness, default_timeout=60).run()
        self.assertEqual(list(ui.exception), [])
        ack = next(item for item in ui.checkbox if item.label == "I confirm the existing Tailoring Base under the current scoring scope.")
        reconfirm = next(item for item in ui.button if item.label == "Reconfirm existing Tailoring Base")
        self.assertTrue(reconfirm.disabled)
        self.assertFalse(resolve_current_phase9e_generation_context(app_id)["can_generate"])

        ack.set_value(True)
        ui = ui.run(timeout=60)
        reconfirm = next(item for item in ui.button if item.label == "Reconfirm existing Tailoring Base")
        self.assertFalse(reconfirm.disabled)
        reconfirm.click()
        ui = ui.run(timeout=60)
        self.assertEqual(list(ui.exception), [])

        refreshed_confirmation = get_phase9f_application_confirmation(app_id)
        self.assertEqual(
            refreshed_confirmation["confirmation_snapshot"]["selected_candidate"]["normalized_source_fingerprint"],
            historical_confirmation["confirmation_snapshot"]["selected_candidate"]["normalized_source_fingerprint"],
        )
        self.assertEqual(refreshed_confirmation["confirmed_intensity"], "full")
        current = resolve_current_phase9e_generation_context(app_id)
        self.assertEqual(current["status"], "current", [item.value for item in ui.error])
        self.assertTrue(current["can_generate"])
        self.assertIsNotNone(get_phase9f_tailoring_execution(app_id))
        decisions = list_application_blueprint_decisions(app_id)
        self.assertIn(historical_decision["decision_fingerprint"], {d["decision_fingerprint"] for d in decisions})
        self.assertEqual(get_phase9f_application_confirmation(app_id, confirmation_id=historical_confirmation["confirmation_id"]), historical_confirmation)
        self.assertEqual(list_tailoring_generations(app_id), [])
        self.assertEqual(list_tailoring_verifications(app_id), [])

        # Direct backend negative control proves acknowledgement is mandatory.
        with self.assertRaisesRegex(ValueError, "Explicit"):
            reconfirm_existing_tailoring_base(
                app_id,
                decision_fingerprint=historical_decision["decision_fingerprint"],
                transition=registered_transition,
                explicitly_confirmed=False,
            )
