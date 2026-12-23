"""Background result hydration and explicit submission regressions."""
from types import SimpleNamespace
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import unittest
from unittest.mock import patch

from tailoring import phase9f_background as background


class BackgroundHydrationTests(unittest.TestCase):
    def test_view_ignores_execution_only_settings_but_rejects_changed_source(self):
        context = dict(profile="p", execution_id="e", execution_fingerprint="f",
                       live_fingerprint="l", scoring_policy="s", render_policy="r")
        queue = SimpleNamespace(completed_request=lambda *_: ({"context": {**context, "cache_settings": "old"},
                                                              "generate_only": True}, "g"))
        generation = {"application_id": 1, "generation_id": "g", "status": "draft"}
        with (patch.object(background, "workspace_queue", return_value=queue),
              patch.object(background, "_context", return_value={**context, "cache_settings": "new"}) as current,
              patch.object(background.manager, "get_phase9f_tailoring_execution", return_value={}),
              patch.object(background.manager, "get_tailoring_generation", return_value=generation),
              patch.object(background.manager, "_normal_generation_matches_context", return_value=True)):
            self.assertEqual(background.load_completed_result(1, "job"), generation)
            current.return_value = {**context, "live_fingerprint": "changed"}
            with self.assertRaises(background.BackgroundResultUnavailable):
                background.load_completed_result(1, "job")

    def test_loading_fitted_result_does_not_arm_a_new_trial(self):
        state = {"phase9f_auto_bestof_pending_1": "old"}
        generation = {"generation_id": "g"}
        queue = SimpleNamespace(completed_request=lambda *_: ({"generate_only": False,
                                                               "optimizer_mode": "v37-same-work"}, "g"))
        calls = []
        with (patch.object(background, "load_completed_result", return_value=generation),
              patch.object(background, "workspace_queue", return_value=queue)):
            background.restore_completed_result(SimpleNamespace(session_state=state), 1, "job",
                                                lambda *args: calls.append(args))
        self.assertEqual(calls, [(1, generation)])
        self.assertNotIn("phase9f_auto_bestof_pending_1", state)
        self.assertEqual(state["background_open_bestof_1"], "g")
        self.assertEqual(state["background_loaded_1"]["kind"], "fitted")

    def test_paid_generation_requires_matching_explicit_submission(self):
        with patch.object(background, "workspace_queue") as queue:
            for args in ({"model": "fixture"},
                         {"model": "fixture", "submission_action": "projects_skills"},
                         {"model": "fixture", "submission_action": "generate_fit"}):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    background.submit_tailoring(1, **args)
            queue.assert_not_called()

    def test_legacy_queued_paid_request_cannot_start_generation(self):
        with self.assertRaisesRegex(Exception, "submission_acknowledgement_required"):
            background._execute_tailoring(None, {"application_id": 1, "request": {
                "generation_id": "", "generate_only": True}}, lambda: False)

    def test_loaded_version_replaces_remembered_picker_only_when_current(self):
        from tailoring.phase9e1_resume_workspace_ui import apply_background_workspace_selection
        from tailoring.phase9f_navigation_state import STATE_KEY
        key = "phase9e1_workspace_version_1"
        state = {key: "old", "background_workspace_selection_1": "new"}
        apply_background_workspace_selection(state, 1, {"old", "new"}, "new")
        self.assertEqual(state[key], "new")
        self.assertEqual(state[STATE_KEY][key]["value"], "new")
        state["background_workspace_selection_1"] = "deleted"
        apply_background_workspace_selection(state, 1, {"old", "new"}, "deleted")
        self.assertEqual(state[key], "new")


class RepresentativeStagingTests(unittest.TestCase):
    def test_representative_staging_copies_and_rebases_only_the_clone(self):
        from tests.test_b247a_cross_profile_benchmark import isolated_test_directory
        from tools.b254_background_browser import stage_workspace

        root = Path(self.enterContext(isolated_test_directory())).resolve()
        original = root / "source"
        clone = root / "clone"
        original.mkdir()
        clone.mkdir()
        document = original / "history" / "saved.docx"
        document.parent.mkdir()
        document.write_bytes(b"synthetic artifact")
        database = original / "source.db"
        with closing(sqlite3.connect(database)) as con, con:
            con.execute("CREATE TABLE application_tailoring_versions (application_id INTEGER, "
                        "generation_id TEXT, docx_path TEXT, pdf_path TEXT, fit_result_json TEXT)")
            con.execute("INSERT INTO application_tailoring_versions VALUES (?,?,?,?,?)",
                        (1, "draft", str(document), None, json.dumps({"docx_path": str(document)})))
        database_bytes = database.read_bytes()
        stage_workspace(database, clone, [1], original, rebase_artifacts=True)
        with closing(sqlite3.connect(clone / "data/applications.db")) as con:
            path, fit = con.execute("SELECT docx_path,fit_result_json FROM application_tailoring_versions").fetchone()
        self.assertEqual(Path(path), clone / "history" / "saved.docx")
        self.assertEqual(path, json.loads(fit)["docx_path"])
        self.assertEqual(Path(path).read_bytes(), document.read_bytes())
        self.assertEqual(database.read_bytes(), database_bytes)
