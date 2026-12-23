from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from database.phase9f_background_jobs import BackgroundJobs, start_worker
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


class BackgroundWorkerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(isolated_test_directory()))
        self.queue = BackgroundJobs(root / "workspace.db")

    def test_concurrent_submissions_and_claims_enforce_single_worker(self):
        barrier = Barrier(2)

        def submit():
            barrier.wait(5)
            return self.queue.submit(1, {"settings": [1]})

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [future.result(10) for future in
                             [pool.submit(submit), pool.submit(submit)]]
            self.assertEqual(first[0], second[0])
            self.assertEqual(sum(created for _, created in (first, second)), 1)
            self.queue.submit(2, {})

            def claim():
                barrier.wait(5)
                return self.queue.claim()

            claims = [future.result(10) for future in
                      [pool.submit(claim), pool.submit(claim)]]
        job, = [claim for claim in claims if claim]
        self.assertEqual(job["application_id"], 1)
        self.assertEqual(job["request"], {"settings": [1]})
        self.queue.finish(job, status="completed", result="fixture-1")
        self.assertEqual(self.queue.claim()["application_id"], 2)

    def test_worker_continues_during_foreground_actions_and_persists_result(self):
        running, release = Event(), Event()
        request = {"settings": ["frozen"]}
        self.queue.submit(1, request)
        request["settings"][0] = "edited"
        seen = []

        def execute(queue, job):
            seen.append(job)
            if job["application_id"] == 1:
                queue.stage(job, "fitting")
                running.set()
                if not release.wait(10):
                    raise TimeoutError()
            return f"fixture-{job['application_id']}"

        worker = start_worker(self.queue, execute)
        try:
            self.assertTrue(running.wait(5))
            other_session = BackgroundJobs(self.queue.workspace)
            self.assertEqual(other_session.latest(1)["stage"], "fitting")
            other_session.submit(2, {})
            self.assertEqual(other_session.latest(2)["status"], "queued")
            self.assertEqual(other_session.latest(1)["status"], "running")
        finally:
            release.set()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(seen[0]["request"], {"settings": ["frozen"]})
        self.assertEqual(self.queue.latest(1)["result_generation_id"], "fixture-1")
        self.assertEqual(self.queue.latest(2)["result_generation_id"], "fixture-2")

    def test_recovery_interrupts_abandoned_attempt_without_retry(self):
        self.queue.submit(1, {})
        self.queue.claim()
        self.queue.submit(2, {})
        self.queue.drain(lambda _, job: f"fixture-{job['application_id']}")
        self.assertEqual(self.queue.latest(1)["status"], "interrupted")
        self.assertEqual(self.queue.latest(2)["result_generation_id"], "fixture-2")

    def test_existing_draft_dispatch_and_dependency_publication_check(self):
        from tailoring import phase9f_background as adapter

        context = {"execution_id": "fixture"}
        with sqlite3.connect(self.queue.workspace) as connection:
            connection.execute("CREATE TABLE fixture(value INTEGER)")
        connection.close()
        request = {"context": context, "generation_id": "draft-1", "draft": "fingerprint",
                   "generate_only": False, "fit_settings": {"use_compact_before_delete": True},
                   "bypass": True}

        def fitter(**kwargs):
            self.assertEqual(kwargs["application_id"], 1)
            self.assertEqual(kwargs["generation_id"], "draft-1")
            self.assertTrue(kwargs["bypass_evidence_cache"])
            with kwargs["publication_scope"]() as before_write:
                before_write()
            return {"generation": {"generation_id": "fitted-1", "application_id": 1}}

        with patch.object(adapter, "_context", return_value=context), \
                patch.object(adapter, "_draft_identity", return_value="fingerprint"), \
                patch.object(adapter.manager, "run_phase9f_normal_fit", side_effect=fitter):
            self.queue.submit(1, request)
            self.queue.drain(adapter.execute_tailoring)
            self.assertEqual(self.queue.latest(1)["result_generation_id"], "fitted-1")
        with patch.object(adapter, "_context", side_effect=[context, {"execution_id": "stale"}]), \
                patch.object(adapter, "_draft_identity", return_value="fingerprint"), \
                patch.object(adapter.manager, "run_phase9f_normal_fit", side_effect=fitter):
            self.queue.submit(1, request)
            self.queue.drain(adapter.execute_tailoring)
            self.assertEqual(self.queue.latest(1)["status"], "failed")
            self.assertIsNone(self.queue.latest(1)["result_generation_id"])
        with patch.object(adapter, "_context", return_value=context), \
                patch.object(adapter, "_draft_identity", return_value="fingerprint"), \
                patch.object(adapter.manager, "run_phase9f_normal_fit",
                             return_value={"generation": {"generation_id": "wrong-app", "application_id": 2}}):
            self.queue.submit(1, request)
            self.queue.drain(adapter.execute_tailoring)
            self.assertEqual(self.queue.latest(1)["status"], "failed")
            self.assertIsNone(self.queue.latest(1)["result_generation_id"])

    def test_queued_cancel_is_application_scoped_and_releases_submission(self):
        self.queue.submit(1, {})
        active = self.queue.claim()
        job_id, _ = self.queue.submit(2, {})
        self.assertIsNone(self.queue.cancel(1, job_id))
        self.assertEqual(self.queue.cancel(2, job_id), "cancelled")
        self.assertEqual(self.queue.cancel(2, job_id), "cancelled")
        self.queue.finish(active, status="completed")
        self.assertIsNone(self.queue.claim())
        self.assertTrue(self.queue.submit(2, {})[1])

    def test_workspace_revision_fence_rejects_edit_after_validation(self):
        from tailoring.phase9f_background import _publication_scope

        with sqlite3.connect(self.queue.workspace) as workspace:
            workspace.execute("CREATE TABLE applications(id INTEGER PRIMARY KEY, report_json TEXT)")
            workspace.executemany("INSERT INTO applications VALUES (?, ?)", [(1, "{}"), (2, "{}")])
        workspace.close()
        self.queue.submit(1, {})
        job = self.queue.claim()
        with _publication_scope(self.queue, job, lambda: None) as check:
            with sqlite3.connect(self.queue.workspace) as workspace:
                workspace.execute("UPDATE applications SET report_json='other edit' WHERE id=2")
            workspace.close()
            check()
        with _publication_scope(self.queue, job, lambda: None) as check:
            with sqlite3.connect(self.queue.workspace) as workspace:
                workspace.execute("UPDATE applications SET report_json='own edit' WHERE id=1")
            workspace.close()
            with self.assertRaisesRegex(ValueError, "publication_dependencies_changed"):
                check()
        self.queue.finish(job, status="failed")

    def test_failure_diagnostics_preserve_origin_without_private_exception_text(self):
        self.queue.submit(1, {"context": {"execution_id": "fixture"}, "generation_id": "draft"})

        def fail(queue, job):
            queue.stage(job, "fitting")
            raise ValueError("private fixture content must not be recorded")

        self.queue.drain(fail)
        result = self.queue.latest(1)
        diagnostic = result["failure"]
        self.assertEqual(result["status"], "failed")
        self.assertEqual(diagnostic["stage"], "fitting")
        self.assertEqual(diagnostic["execution_id"], "fixture")
        self.assertEqual(diagnostic["exception"], "ValueError")
        self.assertFalse(diagnostic["paid_generation_requested"])
        self.assertEqual(diagnostic["traceback"][-1]["operation"], "fail")
        self.assertNotIn("private fixture content", json.dumps(diagnostic))

    def test_publication_fences_jd_base_evidence_and_scope_changes(self):
        from tailoring.phase9f_background import _publication_scope

        with sqlite3.connect(self.queue.workspace) as con:
            con.executescript("""
                CREATE TABLE applications(id INTEGER PRIMARY KEY, report_json TEXT);
                INSERT INTO applications VALUES (1, '{}');
                CREATE TABLE application_job_links(application_id INTEGER, job_description_id INTEGER,
                                                   source_version_id TEXT);
                INSERT INTO application_job_links VALUES (1, 10, 'v1');
                CREATE TABLE global_master_resume_state(revision TEXT);
                INSERT INTO global_master_resume_state VALUES ('v1');
                CREATE TABLE user_evidence(revision TEXT);
                INSERT INTO user_evidence VALUES ('v1');
                CREATE TABLE phase9f_active_revision(application_id INTEGER, revision TEXT);
                INSERT INTO phase9f_active_revision VALUES (1, 'v1');
            """)
        con.close()
        self.queue.submit(1, {})
        job = self.queue.claim()
        for statement in (
            "UPDATE application_job_links SET source_version_id='v2'",
            "UPDATE global_master_resume_state SET revision='v2'",
            "UPDATE user_evidence SET revision='v2'",
            "UPDATE phase9f_active_revision SET revision='v2'",
        ):
            with self.subTest(statement=statement):
                with _publication_scope(self.queue, job, lambda: None) as check:
                    with sqlite3.connect(self.queue.workspace) as con:
                        con.execute(statement)
                    con.close()
                    with self.assertRaisesRegex(ValueError, "publication_dependencies_changed"):
                        check()
        self.queue.finish(job, status="failed")

    def test_running_cancel_is_acknowledged_at_boundary_and_next_job_runs(self):
        entered, release = Event(), Event()
        first_id, _ = self.queue.submit(1, {})
        self.queue.submit(2, {})

        def execute(queue, job):
            if job["application_id"] == 1:
                entered.set()
                if not release.wait(10):
                    raise TimeoutError()
                with queue.publication(job):
                    self.fail("Cancelled worker reached publication")
            return "fitted"

        worker = start_worker(self.queue, execute)
        try:
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.queue.cancel(1, first_id), "cancellation_requested")
            self.assertTrue(worker.is_alive())
            self.assertFalse(self.queue.submit(1, {})[1])
        finally:
            release.set()
            worker.join(10)
        self.assertEqual(self.queue.latest(1)["status"], "cancelled")
        self.assertIsNone(self.queue.latest(1)["result_generation_id"])
        next_job = self.queue.latest(2)
        self.assertEqual(next_job["result_generation_id"], "fitted")
        self.assertEqual(self.queue.cancel(2, next_job["id"]), "completed")
        self.assertTrue(self.queue.submit(1, {})[1])

    def test_claim_and_cancel_race_has_one_consistent_outcome(self):
        job_id, _ = self.queue.submit(1, {})
        barrier = Barrier(2)

        def claim():
            barrier.wait(5)
            return self.queue.claim()

        def cancel():
            barrier.wait(5)
            return self.queue.cancel(1, job_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempt, request = pool.submit(claim), pool.submit(cancel)
            job, status = attempt.result(10), request.result(10)
        if job:
            self.assertEqual(status, "cancellation_requested")
            self.assertTrue(self.queue.stop_requested(job))
            self.queue.finish(job, status="completed", result="must-not-attach")
        else:
            self.assertEqual(status, "cancelled")
        self.assertEqual(self.queue.latest(1)["status"], "cancelled")
        self.assertIsNone(self.queue.latest(1)["result_generation_id"])

    def test_streamlit_navigation_and_second_session_cancel_live_worker(self):
        from streamlit.testing.v1 import AppTest
        from tailoring import phase9f_background_ui as ui

        script = """
import streamlit as st
from tailoring.phase9f_background_ui import render_background_status
page = st.radio("Page", ["Application", "Tracker"])
if page == "Application":
    render_background_status(1, lambda *_: None)
else:
    st.write("Tracker ready")
"""
        running, release = Event(), Event()
        self.queue.submit(1, {})

        def fit(queue, job):
            queue.stage(job, "fitting")
            running.set()
            if not release.wait(15):
                raise TimeoutError()
            with queue.publication(job):
                return "fitted-1"

        worker = start_worker(self.queue, fit)
        try:
            self.assertTrue(running.wait(5))
            with patch.object(ui, "workspace_queue", return_value=self.queue):
                app = AppTest.from_string(script).run()
                self.assertFalse(app.exception)
                app.radio[0].set_value("Tracker").run()
                self.assertEqual(app.markdown[0].value, "Tracker ready")
                self.assertTrue(worker.is_alive())
                second = AppTest.from_string(script).run()
                second.button[0].click().run()
                self.assertFalse(second.exception)
                self.assertEqual(self.queue.latest(1)["status"], "cancellation_requested")
                app.radio[0].set_value("Application").run()
            self.assertTrue(any("Cancellation requested" in item.value for item in app.warning))
        finally:
            release.set()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.queue.latest(1)["status"], "cancelled")

    def test_cancel_after_provider_response_preserves_usage_and_blocks_another_call(self):
        import llm
        from database.phase9f_background_jobs import BackgroundJobStopped

        job_id, _ = self.queue.submit(1, {})

        def execute(queue, job):
            def boundary():
                if queue.stop_requested(job):
                    raise BackgroundJobStopped("cancelled")

            def completion(**kwargs):
                queue.cancel(1, job_id)
                return object()

            def record(**kwargs):
                llm._CALL_LEDGER.set(({"usage": {"total_tokens": 10}},))

            token = llm._COMPLETION_BOUNDARY.set(boundary)
            llm.reset_call_ledger()
            try:
                with (patch.object(llm, "completion", side_effect=completion) as provider,
                      patch.object(llm, "_record_response_metadata", side_effect=record)):
                    llm._run_completion_with_retries(kwargs={}, route="analysis", requested_model="fixture")
                    with self.assertRaises(BackgroundJobStopped):
                        llm._run_completion_with_retries(kwargs={}, route="analysis", requested_model="fixture")
                    provider.assert_called_once()
                    queue.record_partial_usage(job, llm.summarise_call_usage(llm.drain_call_ledger()))
                boundary()
            finally:
                llm._COMPLETION_BOUNDARY.reset(token)

        self.queue.drain(execute)
        result = self.queue.latest(1)
        self.assertEqual(result["status"], "cancelled")
        self.assertIn('"total_tokens": 10', result["partial_usage"])
