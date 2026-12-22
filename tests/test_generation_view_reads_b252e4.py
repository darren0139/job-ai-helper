from pathlib import Path
from contextlib import closing
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from database import tailoring_generation_control as control
from database import tailoring_version_manager as storage
from tailoring import generation_view_reads as views
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


class GenerationViewReadsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(isolated_test_directory()))
        self.path = self.root / "generations.sqlite"
        self.enterContext(patch.object(storage, "DB_PATH", self.path))
        control.init_tailoring_generation_control()
        self.state = {}
        self.addCleanup(lambda: self.state.pop(views._SESSION_KEY, None))
        self.enterContext(patch.object(views, "st", new=type("FakeStreamlit", (), {"session_state": self.state})))
        self.enterContext(patch.object(views, "get_script_run_ctx", return_value=SimpleNamespace(fragment_ids_this_run=None)))

    def save(self, app_id, generation_id):
        storage.save_application_tailoring_generation(
            application_id=app_id, generation_id=generation_id, projects={"heavy": ["x"] * 200},
            fit_result={"fit_one_page": True, "page_count": 1, "diagnostics": ["trace"] * 200},
            generation_settings={"phase9e_binding": {"decision_fingerprint": "frozen"}},
        )

    def test_navigation_preferences_are_scoped_to_workspace_identity(self):
        from tailoring.phase9f_navigation_state import application_view, bind_workspace_view

        bind_workspace_view(self.state, self.path)
        application_view(self.state, 1)["cache_inspect"] = True
        self.state["phase8_inspection_b230a3_1"] = {"selected": "old"}
        self.assertFalse(bind_workspace_view(self.state, self.path))
        self.assertTrue(application_view(self.state, 1)["cache_inspect"])
        self.assertTrue(bind_workspace_view(self.state, self.root / "other.sqlite"))
        self.assertEqual(application_view(self.state, 1), {})
        self.assertNotIn("phase8_inspection_b230a3_1", self.state)

    def test_unknown_and_fragment_contexts_read_fresh(self):
        self.save(1, "old")
        views.begin_generation_view_reads()
        with patch.object(views, "list_tailoring_generation_summaries",
                          wraps=control.list_tailoring_generation_summaries) as projected:
            self.assertTrue(views.display_generations(1, full_reader=control.list_tailoring_generations)[0]["_display_summary"])
            contexts = (None, SimpleNamespace(), SimpleNamespace(current_fragment_id="legacy"),
                        SimpleNamespace(fragment_ids_this_run=["known-fragment"]))
            for ctx in contexts:
                with self.subTest(ctx=ctx), patch.object(views, "get_script_run_ctx", return_value=ctx):
                    rows = views.display_generations(1, full_reader=control.list_tailoring_generations)
                    self.assertIn("heavy", rows[0]["projects"])
                    self.assertNotIn("_display_summary", rows[0])
            projected.assert_called_once_with(1)

    def test_projection_parity_and_render_scoped_reuse(self):
        self.save(1, "first")
        self.save(1, "second")
        self.save(2, "other")
        views.begin_generation_view_reads()
        with patch.object(views, "list_tailoring_generation_summaries",
                          wraps=control.list_tailoring_generation_summaries) as load:
            for _ in range(12):
                rows = views.display_generations(1, full_reader=control.list_tailoring_generations)
                self.assertEqual([row["generation_id"] for row in rows], ["second", "first"])
                self.assertTrue(rows[0]["fit_result"]["fit_one_page"] is True)
                self.assertIsNone(rows[0]["projects"])
                rows[0]["generation_settings"]["phase9e_binding"]["decision_fingerprint"] = "mutated"
            self.assertEqual(load.call_count, 1)
            self.assertEqual(views.display_generations(2, full_reader=control.list_tailoring_generations)[0]["generation_id"], "other")
            views.begin_generation_view_reads()
            self.assertEqual(views.display_generations(1, full_reader=control.list_tailoring_generations)[0]["generation_settings"]["phase9e_binding"]["decision_fingerprint"], "frozen")
            self.assertEqual(load.call_count, 2)
        self.assertIn("diagnostics", control.get_tailoring_generation(1, "second")["fit_result"])

    def test_existing_legacy_and_incomplete_rows_keep_their_selection_semantics(self):
        self.save(1, "legacy")
        storage.save_application_tailoring_generation(
            application_id=1, generation_id="unfitted",
            generation_settings={"phase9f_f_normal_lifecycle": {
                "lifecycle_version": control.PHASE9F_F_NORMAL_LIFECYCLE_VERSION,
                "generation_status": "incomplete",
            }},
        )
        full = control.list_tailoring_generations(1)
        summary = control.list_tailoring_generation_summaries(1)
        for left, right in zip(full, summary, strict=True):
            self.assertEqual(left["generation_id"], right["generation_id"])
            self.assertEqual(isinstance(left["fit_result"], dict), isinstance(right["fit_result"], dict))
            self.assertEqual(control.is_phase9f_normal_generation_approvable(left),
                             control.is_phase9f_normal_generation_approvable(right))

    def test_write_archive_delete_and_workspace_switch_invalidate_display_only_snapshot(self):
        self.save(1, "draft")
        views.begin_generation_view_reads()

        def summaries():
            return views.display_generations(1, full_reader=control.list_tailoring_generations)

        self.assertEqual(summaries()[0]["status"], "draft")
        control.archive_tailoring_generation(1, "draft")
        self.assertEqual(summaries()[0]["status"], "archived")
        with patch.object(storage, "DB_PATH", self.root / "other.sqlite"):
            self.assertEqual(summaries(), [])
        self.save(1, "new")
        self.assertEqual(len(summaries()), 2)
        storage.delete_application_tailoring_generations(1)
        self.assertEqual(summaries(), [])

    def test_external_workspace_edit_invalidates_catalogue_on_return(self):
        self.save(1, "draft")
        views.begin_generation_view_reads()
        with patch.object(views, "list_tailoring_generation_summaries",
                          wraps=control.list_tailoring_generation_summaries) as load:
            self.assertEqual(views.display_generations(1, full_reader=control.list_tailoring_generations)[0]["fit_result"]["page_count"], 1)
            with closing(sqlite3.connect(self.path)) as writer, writer:
                writer.execute("UPDATE application_tailoring_versions SET fit_result_json=? WHERE generation_id=?",
                               ('{"page_count":2}', "draft"))
            views.begin_generation_view_reads()
            self.assertEqual(views.display_generations(1, full_reader=control.list_tailoring_generations)[0]["fit_result"]["page_count"], 2)
            self.assertEqual(load.call_count, 2)

    def test_workspace_hydrates_the_selected_generation_and_keeps_history_projected(self):
        from tailoring import phase9e1_resume_workspace_ui as workspace

        self.save(1, "open")
        self.save(1, "history")
        views.begin_generation_view_reads()
        self.state["tailored_generation_id_1"] = "open"
        with patch.object(workspace, "st", views.st):
            result = workspace._get_resume_workspace_context_for_decision(1, None)
        self.assertEqual(result["loaded_generation"]["generation_id"], "open")
        self.assertIn("heavy", result["loaded_generation"]["projects"])
        self.assertFalse(result["loaded_generation"].get("_display_summary"))
        history = next(row for row in result["browsable_versions"] if row["generation_id"] == "history")
        self.assertTrue(history["_display_summary"])
        self.assertIsNone(history["projects"])


class InstalledStreamlitGenerationViewTests(unittest.TestCase):
    def test_full_workspace_navigation_and_fragment_reads(self):
        from streamlit.runtime.fragment import MemoryFragmentStorage
        from streamlit.runtime.scriptrunner import RerunData
        from streamlit.testing.v1 import AppTest, local_script_runner

        directory = Path(self.enterContext(isolated_test_directory()))
        self.enterContext(patch.object(storage, "DB_PATH", directory / "generations.sqlite"))
        control.init_tailoring_generation_control()
        for app_id in (1, 2):
            storage.save_application_tailoring_generation(
                application_id=app_id, generation_id=f"draft-{app_id}", projects={"synthetic": True},
            )
        script = """
import streamlit as st
from database.tailoring_generation_control import list_tailoring_generations
from tailoring.generation_view_reads import begin_generation_view_reads, display_generations
from tailoring.phase9e1_resume_workspace_ui import _get_resume_workspace_context_for_decision

begin_generation_view_reads()
st.session_state["full_runs"] = st.session_state.get("full_runs", 0) + 1
page = st.radio("Page", ["Application Sessions", "Tracker", "Cache"], key="page")
if page != "Application Sessions":
    st.stop()
application = st.radio("Application", [1, 2], key="application")
st.session_state[f"tailored_generation_id_{application}"] = f"draft-{application}"
for _ in range(12):
    rows = display_generations(application, full_reader=list_tailoring_generations)
    assert rows[0]["_display_summary"]
workspace = _get_resume_workspace_context_for_decision(application, None)
assert workspace["loaded_generation"]["projects"] == {"synthetic": True}

@st.fragment
def generation_panel():
    if st.checkbox("Read inside fragment"):
        rows = display_generations(application, full_reader=list_tailoring_generations)
        st.write(rows[0]["status"])

generation_panel()
"""
        fragments = MemoryFragmentStorage()
        with (patch.object(local_script_runner, "MemoryFragmentStorage", return_value=fragments),
              patch.object(views, "list_tailoring_generation_summaries",
                           wraps=control.list_tailoring_generation_summaries) as projected,
              patch.object(control, "list_tailoring_generations", wraps=control.list_tailoring_generations) as full):
            app = AppTest.from_string(script).run(timeout=45)
            self.addCleanup(lambda: app.session_state[views._SESSION_KEY].close()
                            if views._SESSION_KEY in app.session_state else None)
            self.assertFalse(app.exception)
            projected.assert_called_once_with(1)
            full.assert_not_called()
            for page in ("Tracker", "Cache"):
                app.radio(key="page").set_value(page).run(timeout=45)
                app.radio(key="page").set_value("Application Sessions").run(timeout=45)
                self.assertFalse(app.exception)
                projected.assert_called_once_with(1)
                full.assert_not_called()
            app.radio(key="application").set_value(2).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual([call.args for call in projected.call_args_list], [(1,), (2,)])
            full.assert_not_called()
            app.radio(key="application").set_value(1).run(timeout=45)
            app.radio(key="application").set_value(2).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual(projected.call_count, 2)

            control.archive_tailoring_generation(2, "draft-2")
            fragment_id, = fragments._fragments
            app.checkbox[0].check()
            with patch.object(local_script_runner, "RerunData", side_effect=lambda **kwargs: RerunData(
                              fragment_id_queue=[fragment_id], **kwargs)):
                app.run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["full_runs"], 8)
            self.assertEqual(app.markdown[0].value, "archived")
            self.assertEqual(projected.call_count, 2)
            full.assert_called_once_with(2)
