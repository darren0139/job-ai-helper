from __future__ import annotations

from docx import Document
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from database import (
    db_manager,
    jd_library_manager,
    tailoring_version_manager,
    user_profile_manager,
)
from database.phase9f_tailoring_execution_manager import (
    get_phase9f_tailoring_execution,
)
import database.phase9f_tailoring_execution_manager as execution_manager
from database.tailoring_generation_control import list_tailoring_generations
from database.tailoring_verification_manager import get_latest_tailoring_verification
from tailoring.phase9f_tailoring_execution import (
    PHASE9F_F_SECTION_SCOPE_POLICY_VERSION,
    Phase9FFExecutionError,
)
from tests.phase9f_d_test_support import configure_database
from tests.phase9f_e_test_support import create_d_reuse_session


REPO_ROOT = Path(__file__).resolve().parents[1]
HARNESS = REPO_ROOT / "tests" / "phase9f_tailoring_execution_streamlit_harness.py"


class Phase9FTailoringExecutionStreamlitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.database_path = self.root / "phase9f-f-ui.db"
        self.source_root = self.root / "sources"
        self.source_root.mkdir()
        self.old_paths = (
            db_manager.DB_PATH,
            jd_library_manager.DB_PATH,
            tailoring_version_manager.DB_PATH,
            user_profile_manager.DB_PATH,
        )
        configure_database(self.database_path)
        user_profile_manager.DB_PATH = self.database_path
        state = create_d_reuse_session(
            self.database_path,
            source_type="global_blueprint",
            artifact_root=self.source_root,
            confirmed_intensity="minor",
        )
        self.application_id = state["application_id"]
        self.source_docx = self.root / "source.docx"
        self.output_docx = self.root / "output.docx"
        self.output_pdf = self.root / "output.pdf"
        source_document = Document()
        source_document.add_heading("Software Engineer", level=1)
        source_document.add_paragraph(
            "Built and maintained web applications using Python, React, and PostgreSQL. "
            "Designed REST APIs, improved database reliability, and wrote automated tests "
            "for production workflows. Collaborated with engineering teams to deliver "
            "accessible software and maintain clear technical documentation."
        )
        source_document.save(self.source_docx)
        self.output_docx.write_bytes(b"phase9f-f-settings-output-docx")
        self.output_pdf.write_bytes(b"phase9f-f-settings-output-pdf")
        self.environment = {
            "PHASE9F_F_TEST_DATABASE": str(self.database_path),
            "PHASE9F_F_TEST_APPLICATION_ID": str(self.application_id),
            "PHASE9F_F_TEST_SOURCE_DOCX": str(self.source_docx),
            "PHASE9F_F_TEST_OUTPUT_DOCX": str(self.output_docx),
            "PHASE9F_F_TEST_OUTPUT_PDF": str(self.output_pdf),
        }

    def tearDown(self) -> None:
        (
            db_manager.DB_PATH,
            jd_library_manager.DB_PATH,
            tailoring_version_manager.DB_PATH,
            user_profile_manager.DB_PATH,
        ) = self.old_paths
        self.temporary.cleanup()

    def _counts(self) -> tuple[int, int]:
        connection = tailoring_version_manager._connect()
        try:
            tables = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            return tuple(
                int(
                    connection.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE application_id=?",
                        (self.application_id,),
                    ).fetchone()[0]
                )
                if table in tables
                else 0
                for table in (
                    "phase9f_tailoring_executions",
                    "application_tailoring_versions",
                )
            )
        finally:
            connection.close()

    def _event_count(self) -> int:
        connection = tailoring_version_manager._connect()
        try:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                ("phase9f_tailoring_execution_events",),
            ).fetchone()
            if exists is None:
                return 0
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM phase9f_tailoring_execution_events "
                    "WHERE application_id=?",
                    (self.application_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    @staticmethod
    def _widget(elements, label: str):
        return next(item for item in elements if item.label == label)

    def _settings_environment(self) -> dict[str, str]:
        return {
            **self.environment,
            "PHASE9F_F_TEST_SURFACE": "settings",
        }

    def _add_evidence(self) -> None:
        user_profile_manager.init_user_profile_library()
        user_profile_manager.create_evidence_item(
            category="Project",
            title="Fresh F settings evidence",
            description=(
                "Built a truthful React and PostgreSQL integration for a target JD."
            ),
            skills=["React", "PostgreSQL"],
            tools=["PostgREST"],
        )

    def _addressable_scope(self, **kwargs) -> dict:
        return {
            "policy_version": PHASE9F_F_SECTION_SCOPE_POLICY_VERSION,
            "phase9a_version": "phase9a-evidence-opportunity-v1",
            "confirmed_intensity": kwargs["confirmed_intensity"],
            "opportunity_fingerprint": "status-ui-opportunity",
            "selected_evidence_ids": [],
            "selected_evidence_fingerprint": "status-ui-evidence",
            "projects_addressable": True,
            "skills_addressable": True,
            "enabled_sections": ["projects", "skills"],
            "selected_evidence": [],
            "opportunity": {},
            "scope_fingerprint": "status-ui-scope",
        }

    def _source_bundle(self) -> dict:
        source_bytes = self.source_docx.read_bytes()
        return {
            "artifacts": [
                {
                    "artifact_type": "docx",
                    "source_path": str(self.source_docx),
                    "artifact_bytes": source_bytes,
                    "sha256": hashlib.sha256(source_bytes).hexdigest(),
                    "byte_size": len(source_bytes),
                }
            ]
        }

    def _prepare_addressable_execution(self) -> dict:
        with (
            patch.object(execution_manager, "build_section_scope", self._addressable_scope),
            patch.object(
                execution_manager,
                "resolve_exact_phase9f_d_source",
                lambda **_kwargs: self._source_bundle(),
            ),
        ):
            return execution_manager.prepare_or_reuse_phase9f_tailoring_execution(
                application_id=self.application_id
            )["execution"]

    def test_passive_render_writes_nothing_then_prepare_creates_one_blocked_execution(self) -> None:
        before = self._counts()
        events_before = self._event_count()
        with patch.dict(os.environ, self.environment):
            app = AppTest.from_file(str(HARNESS), default_timeout=60).run()
        self.assertEqual(app.exception, [])
        self.assertEqual(self._counts(), before)
        self.assertEqual(self._event_count(), events_before)
        self.assertTrue(
            any(
                "No Phase 9F-F execution record exists" in str(item.value)
                for item in app.info
            )
        )
        self.assertTrue(any("Begin Minor tailoring" == button.label for button in app.button))

        prepare = next(button for button in app.button if button.label == "Begin Minor tailoring")
        with patch.dict(os.environ, self.environment):
            blocked = prepare.click().run(timeout=60)
        self.assertEqual(blocked.exception, [])
        execution = get_phase9f_tailoring_execution(self.application_id)
        self.assertIsNotNone(execution)
        self.assertEqual(execution["status"], "blocked")
        self.assertEqual(self._counts(), (1, 0))
        self.assertTrue(any("No truthful Projects or Skills change" in str(item.value) for item in blocked.warning))

    def test_interrupted_model_stage_renders_uncertainty_without_a_passive_write(self) -> None:
        def scope(**kwargs):
            return {
                "policy_version": PHASE9F_F_SECTION_SCOPE_POLICY_VERSION,
                "phase9a_version": "phase9a-evidence-opportunity-v1",
                "confirmed_intensity": kwargs["confirmed_intensity"],
                "opportunity_fingerprint": "ui-interrupted-opportunity",
                "selected_evidence_ids": [],
                "selected_evidence_fingerprint": "ui-interrupted-evidence",
                "projects_addressable": True,
                "skills_addressable": True,
                "enabled_sections": ["projects", "skills"],
                "selected_evidence": [],
                "opportunity": {},
                "scope_fingerprint": "ui-interrupted-scope",
            }

        with patch.object(execution_manager, "build_section_scope", scope):
            prepared = execution_manager.prepare_or_reuse_phase9f_tailoring_execution(
                application_id=self.application_id
            )["execution"]
            prepared, settings_snapshot = (
                execution_manager._freeze_or_reuse_generation_settings(
                    execution=prepared,
                    generation_settings={
                        "max_projects": 2,
                        "max_bullets": 3,
                        "bullet_allocation_mode": "adaptive",
                    },
                    selected_model="focused-ui-model",
                    actor_label="Focused UI test",
                )
            )
            execution_manager._mark_stage_requested(
                execution=prepared,
                stage="projects",
                input_fingerprint="ui-lost-projects-response",
                actor_label="Focused UI test",
                settings_snapshot=settings_snapshot,
            )
        connection = tailoring_version_manager._connect()
        try:
            events_before = int(
                connection.execute(
                    "SELECT COUNT(*) FROM phase9f_tailoring_execution_events WHERE application_id=?",
                    (self.application_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()
        before = self._counts()
        with patch.dict(os.environ, self.environment):
            app = AppTest.from_file(str(HARNESS), default_timeout=60).run()
        self.assertEqual(app.exception, [])
        self.assertEqual(self._counts(), before)
        connection = tailoring_version_manager._connect()
        try:
            events_after = int(
                connection.execute(
                    "SELECT COUNT(*) FROM phase9f_tailoring_execution_events WHERE application_id=?",
                    (self.application_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()
        self.assertEqual(events_after, events_before)
        self.assertTrue(
            any("prior paid model attempt" in str(item.value).lower() for item in app.error)
        )
        self.assertEqual(self._widget(app.metric, "Status").value, "running")
        self.assertEqual(self._widget(app.metric, "Stage").value, "projects")
        self.assertTrue(
            any(
                "Recovery state: model attempt uncertain at projects" in str(item.value)
                for item in app.warning
            )
        )
        execution = get_phase9f_tailoring_execution(self.application_id)
        self.assertEqual(execution["recovery_state"], "model_attempt_uncertain")

    def test_failed_execution_status_is_allowlisted_and_passive(self) -> None:
        prepared = self._prepare_addressable_execution()
        execution_manager._update_execution(
            execution_id=prepared["execution_id"],
            status="failed",
            current_stage="fitting",
            stage_outputs={
                "evidence_snapshot": {"secret": "never render this"},
                "source_artifact": {"secret": "never render this"},
                "semantic_identity": {"secret": "never render this"},
                "stage_outputs": {"secret": "never render this"},
            },
            last_error=Phase9FFExecutionError(
                "The persisted fitting source was unavailable.",
                code="source_docx_missing",
                stage="fitting",
            ),
            event_type="focused_status_failure",
            actor_label="Focused Streamlit test",
            details={},
        )
        before = self._counts()
        events_before = self._event_count()

        with patch.dict(os.environ, self.environment):
            app = AppTest.from_file(str(HARNESS), default_timeout=60).run()

        self.assertEqual(app.exception, [])
        self.assertEqual(self._counts(), before)
        self.assertEqual(self._event_count(), events_before)
        self.assertEqual(self._widget(app.metric, "Status").value, "failed")
        self.assertEqual(self._widget(app.metric, "Stage").value, "fitting")
        self.assertTrue(
            any(
                "source_docx_missing" in str(item.value)
                and "at fitting" in str(item.value)
                and "persisted fitting source was unavailable" in str(item.value).lower()
                for item in app.error
            )
        )
        self.assertEqual(list(app.json), [])
        visible = " ".join(
            str(item.value)
            for collection in (app.markdown, app.caption, app.info, app.warning, app.error)
            for item in collection
        )
        self.assertNotIn("never render this", visible)

    def test_fresh_full_uses_normal_generations_without_session_wide_settings_lock(self) -> None:
        full_database = self.root / "phase9f-f-full-settings-ui.db"
        configure_database(full_database)
        user_profile_manager.DB_PATH = full_database
        self._add_evidence()
        state = create_d_reuse_session(
            full_database,
            source_type="global_blueprint",
            artifact_root=self.source_root,
            confirmed_intensity="full",
        )
        application_id = state["application_id"]
        environment = {
            **self._settings_environment(),
            "PHASE9F_F_TEST_DATABASE": str(full_database),
            "PHASE9F_F_TEST_APPLICATION_ID": str(application_id),
        }

        with patch.dict(os.environ, environment):
            app = AppTest.from_file(str(HARNESS), default_timeout=60).run()
        self.assertEqual(app.exception, [])
        begin = self._widget(app.button, "Begin Full tailoring")
        self.assertFalse(begin.disabled)

        with patch.dict(os.environ, environment):
            initialized = begin.click().run(timeout=60)
        self.assertEqual(initialized.exception, [])
        max_projects = self._widget(initialized.slider, "Maximum projects")
        allocation = self._widget(initialized.radio, "Bullet allocation")
        max_bullets = self._widget(initialized.slider, "Bullet limit per project")
        self.assertFalse(max_projects.disabled)
        self.assertFalse(allocation.disabled)
        self.assertFalse(max_bullets.disabled)

        execution = get_phase9f_tailoring_execution(application_id)
        self.assertEqual(execution["stage_outputs"].get("generation_settings"), None)
        self.assertNotIn("projects", execution["stage_outputs"])
        events_before_tuning = self._event_count_for(application_id)

        with patch.dict(os.environ, environment):
            tuned = max_projects.set_value(5).run(timeout=60)
            tuned = self._widget(tuned.radio, "Bullet allocation").set_value(
                "Adaptive"
            ).run(timeout=60)
            tuned = self._widget(tuned.slider, "Bullet limit per project").set_value(
                4
            ).run(timeout=60)
        self.assertEqual(tuned.exception, [])
        self.assertEqual(self._event_count_for(application_id), events_before_tuning)
        unchanged = get_phase9f_tailoring_execution(application_id)
        self.assertNotIn("generation_settings", unchanged["stage_outputs"])
        self.assertNotIn("projects", unchanged["stage_outputs"])
        self.assertNotIn("skills", unchanged["stage_outputs"])

        acknowledgement = self._widget(
            tuned.checkbox,
            "I understand this starts paid Projects/Skills generation for the enabled sections.",
        )
        with patch.dict(os.environ, environment):
            ready = acknowledgement.set_value(True).run(timeout=60)
            generated = self._widget(
                ready.button, "Generate Projects + Skills"
            ).click().run(timeout=60)
        self.assertEqual(generated.exception, [])
        bound = get_phase9f_tailoring_execution(application_id)
        self.assertNotIn("generation_settings", bound["stage_outputs"])
        self.assertNotIn("projects", bound["stage_outputs"])
        self.assertNotIn("skills", bound["stage_outputs"])
        versions = execution_manager.list_tailoring_generations(application_id)
        self.assertEqual(len(versions), 1)
        lifecycle = versions[0]["generation_settings"][
            "phase9f_f_normal_lifecycle"
        ]
        settings = lifecycle["settings"]
        self.assertEqual(
            settings,
            {
                "policy_version": "phase9f-f-generation-settings-stage-v1",
                "max_projects": 5,
                "max_bullets": 4,
                "bullet_allocation_mode": "adaptive",
            },
        )
        self.assertEqual(lifecycle["generation_status"], "completed")
        self.assertFalse(
            self._widget(generated.slider, "Maximum projects").disabled
        )
        self.assertFalse(
            self._widget(generated.radio, "Bullet allocation").disabled
        )
        self.assertFalse(
            self._widget(generated.slider, "Bullet limit per project").disabled
        )

        # Sections are durable, but the first deterministic fitting attempt has
        # not happened. Its normal controls remain editable.
        page_density = self._widget(generated.radio, "Page density")
        self.assertFalse(page_density.disabled)
        with patch.dict(os.environ, environment):
            fitted = self._widget(generated.button, "Build and Fit").click().run(
                timeout=60
            )
        self.assertEqual(fitted.exception, [])
        self.assertFalse(self._widget(fitted.radio, "Page density").disabled)
        visible = " ".join(
            str(item.value)
            for collection in (fitted.success, fitted.info, fitted.warning, fitted.error, fitted.caption)
            for item in collection
        )
        self.assertIn("current exact fitted snapshot", visible)
        self.assertNotIn("No current Phase 8 receipt", visible)
        metric_labels = [metric.label for metric in fitted.metric]
        self.assertIn("Selected Base Job Match", metric_labels)
        self.assertIn("Final Job Match", metric_labels)
        self.assertIn("Required/Core Δ", metric_labels)
        self.assertTrue(
            any(
                button.label == "Download Phase 8 Verification JSON"
                for button in fitted.get("download_button")
            ),
            "A current automatic receipt should expose its Phase 8 download.",
        )
        self.assertFalse(
            any(button.label == "Verify exact fitted résumé" for button in fitted.button),
            "A completed Build and Fit UI action must already expose its current Phase 8 receipt.",
        )
        fitted_generation = next(
            row for row in list_tailoring_generations(application_id)
            if (row.get("fit_result") or {}).get("fit_one_page") is True
        )
        receipt = get_latest_tailoring_verification(
            application_id, fitted_generation["generation_id"], read_only=True
        )
        from tailoring.phase8_auto_verification import phase8_verification_is_current
        self.assertTrue(phase8_verification_is_current(receipt, fitted_generation))
        fitted_versions = execution_manager.list_tailoring_generations(application_id)
        self.assertEqual(len(fitted_versions), 1)
        fit_stage = fitted_versions[0]["generation_settings"][
            "phase9f_f_normal_lifecycle"
        ]["fit"]
        self.assertEqual(fit_stage["status"], "completed")
        self.assertEqual(
            fit_stage["settings"]["page_density_mode"],
            "balanced",
        )

    def test_f_normal_generation_has_visible_spinner_feedback(self) -> None:
        app_text = (REPO_ROOT / "app.py").read_text(encoding="utf-8")
        message = '"Generating Projects and Skills from the frozen application context..."'
        self.assertIn(message, app_text)
        message_at = app_text.index(message)
        spinner_at = app_text.rfind("with st.spinner(", 0, message_at)
        call_at = app_text.index(
            "normal_generation = run_phase9f_normal_generation(",
            message_at,
        )
        rerun_at = app_text.index("st.rerun()", call_at)
        self.assertGreaterEqual(spinner_at, 0)
        self.assertLess(spinner_at, message_at)
        self.assertLess(message_at, call_at)
        self.assertLess(call_at, rerun_at)

    def test_legacy_uncertain_stage_keeps_controls_locked(self) -> None:
        self._add_evidence()

        def scope(**kwargs):
            return {
                "policy_version": PHASE9F_F_SECTION_SCOPE_POLICY_VERSION,
                "phase9a_version": "phase9a-evidence-opportunity-v1",
                "confirmed_intensity": kwargs["confirmed_intensity"],
                "opportunity_fingerprint": "legacy-uncertain-opportunity",
                "selected_evidence_ids": [],
                "selected_evidence_fingerprint": "legacy-uncertain-evidence",
                "projects_addressable": True,
                "skills_addressable": True,
                "enabled_sections": ["projects", "skills"],
                "selected_evidence": [],
                "opportunity": {},
                "scope_fingerprint": "legacy-uncertain-scope",
            }

        with patch.object(execution_manager, "build_section_scope", scope):
            prepared = execution_manager.prepare_or_reuse_phase9f_tailoring_execution(
                application_id=self.application_id
            )["execution"]
            outputs = dict(prepared["stage_outputs"])
            outputs["projects"] = {
                "status": "requested",
                "input_fingerprint": "legacy-uncertain-request",
            }
            execution_manager._update_execution(
                execution_id=prepared["execution_id"],
                status="running",
                current_stage="projects",
                stage_outputs=outputs,
                event_type="legacy_model_stage_observed",
                actor_label="Focused Streamlit test",
                details={},
            )
        connection = tailoring_version_manager._connect()
        try:
            connection.execute(
                "UPDATE phase9f_tailoring_executions SET identity_policy_version=? "
                "WHERE application_id=?",
                ("phase9f-tailoring-execution-identity-v2", self.application_id),
            )
            connection.commit()
        finally:
            connection.close()

        with patch.dict(os.environ, self._settings_environment()):
            app = AppTest.from_file(str(HARNESS), default_timeout=60).run()
        self.assertEqual(app.exception, [])
        self.assertTrue(self._widget(app.slider, "Maximum projects").disabled)
        self.assertTrue(self._widget(app.radio, "Bullet allocation").disabled)
        self.assertTrue(self._widget(app.slider, "Bullet limit per project").disabled)

    def _event_count_for(self, application_id: int) -> int:
        connection = tailoring_version_manager._connect()
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM phase9f_tailoring_execution_events "
                    "WHERE application_id=?",
                    (int(application_id),),
                ).fetchone()[0]
            )
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
