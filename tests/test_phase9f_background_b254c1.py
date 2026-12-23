"""B2.54c.1 progress, outcome and guarded hydration regressions."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import unittest

from database.phase9f_background_jobs import BackgroundJobs
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


class BackgroundProgressPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(isolated_test_directory())).resolve()
        self.queue = BackgroundJobs(self.root / "applications.db")

    def test_progress_outcome_and_operation_are_persisted_on_authoritative_job(self):
        self.queue.submit(7, {"generate_only": False, "generation_id": "draft-7",
                              "fit_settings": {"joint_optimization_effort": "thorough"}})
        job = self.queue.claim()
        self.assertEqual(job["application_id"], 7)
        self.queue.progress(job, message="Joint optimizer screened 12 skills and 18 bullets; 5 candidates queued, 2 evaluated.",
                            completed=["Validate source and policy"],
                            pending=["Initial native fitting", "Joint optimization and verification"],
                            metrics={"candidates_queued": 5, "candidates_evaluated": 2}, force=True)
        self.queue.record_outcome(job, {"generation": {"created": False},
                                        "changes": {"projects": "unchanged", "scores": {}}})
        self.queue.finish(job, status="completed", result="result-7")
        saved = self.queue.latest(7)
        self.assertEqual(saved["operation"], "fit_existing_draft")
        self.assertEqual(saved["result_generation_id"], "result-7")
        self.assertEqual(saved["progress"]["metrics"]["candidates_evaluated"], 2)
        self.assertEqual(saved["progress"]["completed_stages"], ["Validate source and policy"])
        self.assertFalse(saved["outcome"]["generation"]["created"])

    def test_queued_position_is_live_and_application_scoped(self):
        self.queue.submit(1, {"generate_only": True})
        second_id, _ = self.queue.submit(2, {"generate_only": False, "generation_id": "draft"})
        self.assertEqual(self.queue.latest(2)["queue_position"], 2)
        active = self.queue.claim()
        self.assertEqual(active["application_id"], 1)
        self.assertEqual(self.queue.latest(2)["queue_position"], 1)
        self.assertEqual(self.queue.latest(1)["status"], "running")
        self.assertEqual(self.queue.latest(2)["id"], second_id)

    def test_existing_queue_schema_is_upgraded_without_changing_job_identity(self):
        database = self.root / "applications.db.tailoring-jobs.sqlite3"
        with closing(sqlite3.connect(database)) as con, con:
            con.execute("""CREATE TABLE jobs (
                sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, application_id INTEGER NOT NULL,
                request TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL,
                submitted REAL NOT NULL, started REAL, ended REAL, owner TEXT,
                result_generation_id TEXT, error_code TEXT, partial_usage TEXT,
                cancel_requested REAL, stage_started REAL, stage_seconds TEXT
            )""")
            con.execute("INSERT INTO jobs(id,application_id,request,status,stage,submitted,ended,result_generation_id) "
                        "VALUES ('old-job', 9, ?, 'completed', 'fitting', 1, 2, 'saved-gen')",
                        (json.dumps({"generate_only": False, "generation_id": "draft"}),))
        migrated = self.queue.latest(9)
        self.assertEqual(migrated["id"], "old-job")
        self.assertEqual(migrated["result_generation_id"], "saved-gen")
        self.assertEqual(migrated["progress"], {})
        with closing(sqlite3.connect(database)) as con:
            columns = {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
        self.assertTrue({"progress_json", "outcome_json"} <= columns)


class BackgroundOutcomeAndHydrationTests(unittest.TestCase):
    def test_failed_adoption_still_allows_guarded_hydration_of_clean_view(self):
        from unittest.mock import MagicMock, patch
        from tailoring import phase9f_background as background
        from tailoring import phase9f_background_ui as ui

        state = {"tailored_generation_id_7": "same", "tailored_projects_result_7": {"old": True}}
        ui.remember_workspace_submission(state, 7, "job-a")
        job = {"id": "job-a", "result_generation_id": "same", "request": {},
               "operation": "fit_existing_draft", "status": "completed", "stage": "publishing",
               "submitted": 1, "started": 2, "ended": 3, "progress": {}, "stage_seconds": None,
               "outcome": {}}
        st = MagicMock(session_state=state)
        st.button.return_value = False
        with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue"),
              patch.object(ui, "latest_job", return_value=job),
              patch.object(ui, "_adopt_already_restored_result", return_value=False),
              patch.object(background, "restore_completed_result") as restore):
            ui._render_job(7, lambda *_: None)
        restore.assert_called_once()

    def test_saved_fitted_generation_restores_final_document_sections(self):
        from unittest.mock import MagicMock, patch
        from tailoring.generation_controls_ui import restore_generation_to_session

        generated_projects = {"recommended_projects": [{"title": "Generated version"}]}
        generated_skills = {"skill_lines": [{"category": "Programming", "items": ["Python"]}]}
        final_projects = {"recommended_projects": [{"title": "Fitted version"}]}
        final_skills = {"skill_lines": [{"category": "Programming", "items": ["C++"]}]}
        generation = {
            "generation_id": "fitted-result",
            "projects": generated_projects,
            "skills": generated_skills,
            "fit_result": {"tailored_projects_used": final_projects,
                           "tailored_skills_used": final_skills, "page_count": 1},
        }
        state = {}
        with patch("tailoring.generation_controls_ui.st", MagicMock(session_state=state)):
            restore_generation_to_session(7, generation)
        self.assertEqual(state["tailored_projects_result_7"], final_projects)
        self.assertEqual(state["tailored_skills_result_7"], final_skills)
        self.assertEqual(state["tailored_generation_id_7"], "fitted-result")

    def test_exact_saved_generation_is_recognized_without_overwriting_the_view(self):
        from tailoring.phase9f_background_ui import _workspace_matches_saved_generation

        generation = {
            "generation_id": "result",
            "projects": {"recommended_projects": [{"title": "Saved"}]},
            "skills": {"skill_lines": [{"category": "Programming", "items": ["Python"]}]},
            "fit_result": None,
        }
        state = {
            "tailored_generation_id_7": "result",
            "tailored_projects_result_7": generation["projects"],
            "tailored_skills_result_7": generation["skills"],
        }
        self.assertTrue(_workspace_matches_saved_generation(state, 7, generation))
        edited = {**state, "tailored_projects_result_7": {"recommended_projects": [{"title": "Edited"}]}}
        self.assertFalse(_workspace_matches_saved_generation(edited, 7, generation))

    def test_already_restored_result_is_adopted_without_rehydrating_or_overwriting(self):
        from unittest.mock import MagicMock, patch
        from tailoring import phase9f_background as background
        from tailoring import phase9f_background_ui as ui

        generation = {
            "generation_id": "result",
            "projects": {"recommended_projects": [{"title": "Saved"}]},
            "skills": {"skill_lines": []},
            "fit_result": None,
        }
        state = {
            "tailored_generation_id_7": "result",
            "tailored_projects_result_7": generation["projects"],
            "tailored_skills_result_7": generation["skills"],
        }
        job = {"id": "job-a", "result_generation_id": "result",
               "request": {"generate_only": True}, "operation": "projects_skills",
               "status": "completed", "stage": "publishing", "submitted": 1,
               "started": 2, "ended": 3, "progress": {}, "stage_seconds": None,
               "outcome": {}}
        st = MagicMock(session_state=state)
        st.button.return_value = False
        with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue"),
              patch.object(ui, "latest_job", return_value=job),
              patch.object(background, "load_completed_result", return_value=generation) as load,
              patch.object(background, "restore_completed_result") as restore):
            ui._render_job(7, lambda *_: self.fail("Already restored output must not be overwritten."))
        load.assert_called_once_with(7, "job-a")
        restore.assert_not_called()
        self.assertEqual(state["background_loaded_7"]["generation_id"], "result")
        self.assertIn("Completed — result loaded in this Application Session and up to date.",
                      [call.args[0] for call in st.success.call_args_list])

    def test_equal_scores_do_not_hide_changed_content(self):
        from tailoring.phase9f_background import _comparison

        before = {"projects_sha256": "old", "skills_sha256": "same", "scores": {"job_match": 44}}
        after = {"projects_sha256": "new", "skills_sha256": "same", "scores": {"job_match": 44}}
        result = _comparison(before, after)
        self.assertEqual(result["projects"], "changed")
        self.assertEqual(result["skills"], "unchanged")
        self.assertEqual(result["score_comparison"], "unchanged")

    def test_exact_result_reuse_is_reported_separately_from_content_change(self):
        from tailoring.phase9f_background import _generation_summary, _comparison

        generation = {"generation_id": "same", "projects": {"recommended_projects": []},
                      "skills": {"skill_lines": []}, "fit_result": {"job_match_score": 42,
                      "fit_one_page": True, "page_count": 1}}
        before = _generation_summary(generation)
        after = _generation_summary(generation)
        self.assertEqual(_comparison(before, after)["projects"], "unchanged")
        self.assertEqual(_comparison(before, after)["score_comparison"], "unchanged")

    def test_auto_hydration_requires_same_clean_session_view(self):
        from tailoring.phase9f_background_ui import remember_workspace_submission, _may_auto_hydrate

        state = {"tailored_generation_id_7": "before",
                 "tailored_projects_result_7": {"recommended_projects": [{"title": "Fixture"}]},
                 "tailored_skills_result_7": {"skill_lines": []},
                 "phase9e1_workspace_version_7": "before",
                 "background_delete_confirmation_7": True}
        remember_workspace_submission(state, 7, "job-a")
        job = {"id": "job-a"}
        self.assertEqual(_may_auto_hydrate(state, 7, job), (True, ""))
        self.assertTrue(state["background_delete_confirmation_7"])
        state["tailored_projects_result_7"]["recommended_projects"][0]["title"] = "Unsaved edit"
        allowed, reason = _may_auto_hydrate(state, 7, job)
        self.assertFalse(allowed)
        self.assertIn("workspace changed", reason)

    def test_historical_selection_and_other_browser_session_require_manual_load(self):
        from tailoring.phase9f_background_ui import remember_workspace_submission, _may_auto_hydrate

        state = {"tailored_generation_id_7": "newer"}
        remember_workspace_submission(state, 7, "job-a")
        state["phase9e1_workspace_version_7"] = "older-history"
        self.assertFalse(_may_auto_hydrate(state, 7, {"id": "job-a"})[0])
        self.assertFalse(_may_auto_hydrate({}, 7, {"id": "job-a"})[0])

    def test_durable_baseline_allows_clean_other_session_and_empty_refresh(self):
        from tailoring.phase9f_background_ui import workspace_view_fingerprint, _may_auto_hydrate

        clean = {"tailored_generation_id_7": "generation-before",
                 "tailored_projects_result_7": {"recommended_projects": [{"title": "Fixture"}]},
                 "tailored_skills_result_7": {"skill_lines": []}}
        job = {"id": "completed-job", "request": {
            "baseline_generation_id": "generation-before",
            "workspace_view_fingerprint": workspace_view_fingerprint(clean, 7),
        }}
        self.assertEqual(_may_auto_hydrate(clean, 7, job), (True, ""))
        self.assertEqual(_may_auto_hydrate({}, 7, job), (True, ""))

    def test_durable_baseline_preserves_edits_and_historical_selection(self):
        from tailoring.phase9f_background_ui import workspace_view_fingerprint, _may_auto_hydrate

        clean = {"tailored_generation_id_7": "generation-before",
                 "tailored_projects_result_7": {"recommended_projects": [{"title": "Fixture"}]}}
        job = {"id": "completed-job", "request": {
            "baseline_generation_id": "generation-before",
            "workspace_view_fingerprint": workspace_view_fingerprint(clean, 7),
        }}
        edited = {**clean, "tailored_projects_result_7": {
            "recommended_projects": [{"title": "Unsubmitted edit"}]}}
        allowed, reason = _may_auto_hydrate(edited, 7, job)
        self.assertFalse(allowed)
        self.assertIn("workspace changed", reason)
        historical = {**clean, "phase9e1_workspace_version_7": "historical-generation"}
        allowed, reason = _may_auto_hydrate(historical, 7, job)
        self.assertFalse(allowed)
        self.assertIn("different résumé version", reason)

    def test_legacy_completed_job_without_durable_baseline_stays_manual(self):
        from tailoring.phase9f_background_ui import _may_auto_hydrate

        allowed, reason = _may_auto_hydrate({}, 7, {"id": "legacy-job", "request": {}})
        self.assertFalse(allowed)
        self.assertIn("no durable workspace baseline", reason)

    def test_internal_progress_text_is_allowlisted_before_persistence(self):
        from tailoring.phase9f_background import _safe_progress_message

        message, metrics = _safe_progress_message(
            "Joint optimization: screened 8 skills and 11 bullets. 4 distinct candidates queued, 2 evaluated."
        )
        self.assertEqual(metrics["candidates_evaluated"], 2)
        self.assertIn("4 candidates queued", message)
        unknown, no_metrics = _safe_progress_message("Sensitive example résumé wording must not be recorded")
        self.assertNotIn("Sensitive", unknown)
        self.assertEqual(no_metrics, {})

    def test_completed_clean_workspace_triggers_guarded_hydration_once(self):
        from unittest.mock import ANY, MagicMock, patch
        from tailoring import phase9f_background as background
        from tailoring import phase9f_background_ui as ui

        state = {"tailored_generation_id_7": "before",
                 "tailored_projects_result_7": {"recommended_projects": [{"title": "Fixture"}]}}
        ui.remember_workspace_submission(state, 7, "job-a")
        st = MagicMock(session_state=state)
        st.button.return_value = False
        job = {"id": "job-a", "application_id": 7, "request": {"generate_only": True},
               "operation": "projects_skills", "status": "completed", "stage": "publishing",
               "submitted": 1, "started": 2, "ended": 3, "result_generation_id": "result",
               "progress": {}, "stage_seconds": None, "outcome": {}}
        with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue"),
              patch.object(ui, "latest_job", return_value=job),
              patch.object(background, "restore_completed_result") as restore):
            ui._render_job(7, lambda *_: None)
        restore.assert_called_once_with(st, 7, "job-a", ANY)
        st.rerun.assert_called_once_with(scope="app")

    def test_changed_workspace_does_not_auto_hydrate(self):
        from unittest.mock import MagicMock, patch
        from tailoring import phase9f_background as background
        from tailoring import phase9f_background_ui as ui

        state = {"tailored_generation_id_7": "before",
                 "tailored_projects_result_7": {"recommended_projects": [{"title": "Fixture"}]}}
        ui.remember_workspace_submission(state, 7, "job-a")
        state["tailored_projects_result_7"]["recommended_projects"][0]["title"] = "Unsaved edit"
        st = MagicMock(session_state=state)
        st.button.return_value = False
        job = {"id": "job-a", "application_id": 7, "request": {"generate_only": True},
               "operation": "projects_skills", "status": "completed", "stage": "publishing",
               "submitted": 1, "started": 2, "ended": 3, "result_generation_id": "result",
               "progress": {}, "stage_seconds": None, "outcome": {}}
        with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue"),
              patch.object(ui, "latest_job", return_value=job),
              patch.object(background, "restore_completed_result") as restore):
            ui._render_job(7, lambda *_: None)
        restore.assert_not_called()
        self.assertTrue(any("workspace changed while this job ran" in str(call.args[0]).lower()
                            for call in st.info.call_args_list))
        st.button.assert_called_once_with("Load background result", key="background_load_job-a")

    def test_completed_without_result_identity_explains_unavailable_result(self):
        from unittest.mock import MagicMock, patch
        from tailoring import phase9f_background_ui as ui

        job = {"id": "job-no-result", "application_id": 7, "operation": "generate_fit",
               "status": "completed", "stage": "publishing", "submitted": 1,
               "started": 2, "ended": 3, "result_generation_id": None}
        st = MagicMock(session_state={})
        with patch.object(ui, "st", st), patch.object(ui, "workspace_queue"), \
                patch.object(ui, "latest_job", return_value=job):
            ui._render_job(7, lambda *_: None)
        self.assertTrue(any("Completed — result unavailable" in str(call.args[0])
                            for call in st.warning.call_args_list))
        self.assertTrue(any("Completed at" in str(call.args[0]) and "result can be attached" in str(call.args[0])
                            for call in st.caption.call_args_list))

    def test_completion_timestamp_is_reported_without_fabricating_missing_time(self):
        from tailoring.phase9f_background_ui import _completion_time_label

        self.assertNotEqual(_completion_time_label(1_700_000_000), "unavailable")
        self.assertEqual(_completion_time_label(None), "unavailable")


if __name__ == "__main__":
    unittest.main()
