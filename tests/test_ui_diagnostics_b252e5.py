from contextlib import redirect_stdout
from io import StringIO
import os
import unittest
from unittest.mock import patch

from tailoring import ui_timing as timing


class DiagnosticTests(unittest.TestCase):
    def test_defaults_and_environment_precedence_are_independent(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(timing.effective_diagnostics({}), (False, None, False))
            prefs = {"enabled": True, "timing": True, "profile": "saved_score_projection", "file": True}
            self.assertEqual(timing.effective_diagnostics(prefs), (True, "saved_score_projection", True))
            with patch.dict(os.environ, {timing.TIMING_ENV: "0", timing.PROFILE_ENV: "cache_global_page"}):
                self.assertEqual(timing.effective_diagnostics(prefs), (False, "cache_global_page", True))
            with patch.dict(os.environ, {timing.TIMING_ENV: "1", timing.PROFILE_ENV: ""}):
                self.assertEqual(timing.effective_diagnostics({"enabled": False}), (True, None, False))
                self.assertEqual(timing.effective_diagnostics(prefs), (True, None, True))

    def test_log_is_bounded_rotates_and_can_be_cleared_without_touching_other_state(self):
        state = {"other": "keep"}
        self.addCleanup(timing.clear_diagnostic_log, state)
        with patch.object(timing, "MAX_LOG_BYTES", 24):
            timing._write_log(state, b"old line 1\n")
            timing._write_log(state, b"old line 2\n")
            self.assertEqual(len(timing.read_diagnostic_log(state)), 22)
            timing._write_log(state, b"new line\n")
            self.assertEqual(timing.read_diagnostic_log(state), b"new line\n")
            timing._write_log(state, b"a" * 25)
            self.assertEqual(timing.read_diagnostic_log(state), b"new line\n")
            timing.clear_diagnostic_log(state)
        self.assertEqual(state, {"other": "keep"})

    def test_disabled_path_creates_no_clock_profile_or_file(self):
        state = {}
        with (patch.dict(os.environ, {}, clear=True), patch.object(timing, "_session_state", return_value=state),
              patch.object(timing, "perf_counter", side_effect=AssertionError("clock used")),
              patch.object(timing, "_report", side_effect=AssertionError("logging used"))):
            self.assertEqual(timing.timed_ui_call("cache_global_page", lambda: 12), 12)
            self.assertFalse(timing.ui_timing_event("generation_view_catalogue", "result=reused"))
            self.assertEqual(state, {})

    def test_local_file_failure_leaves_terminal_diagnostics_available(self):
        state = {timing.PREFERENCES_KEY: {"enabled": True, "timing": True, "file": True}}
        output = StringIO()
        with (patch.dict(os.environ, {}, clear=True), patch.object(timing, "_session_state", return_value=state),
              patch.object(timing, "_DiagnosticLog", side_effect=OSError("private path")), redirect_stdout(output)):
            self.assertEqual(timing.timed_ui_call("cache_global_page", lambda: 12), 12)
        self.assertTrue(state[timing.LOG_ERROR_KEY])
        self.assertIn("elapsed_ms=", output.getvalue())
        self.assertNotIn("private path", output.getvalue())

    def test_profile_only_capture_is_one_shot_and_releases_after_exception(self):
        import sys

        state = {timing.PREFERENCES_KEY: {"enabled": True, "profile": "cache_global_page"}}
        output = StringIO()

        def fail():
            raise ValueError("fixture private payload")

        with (patch.dict(os.environ, {}, clear=True), patch.object(timing, "_session_state", return_value=state),
              redirect_stdout(output)):
            timing.timed_ui_call("saved_score_projection", lambda: None)
            self.assertEqual(output.getvalue(), "")
            with self.assertRaises(ValueError):
                timing.timed_ui_call("cache_global_page", fail)
            self.assertIsNone(sys.getprofile())
            captured = output.getvalue()
            self.assertIn("profile=cumulative", captured)
            self.assertNotIn("fixture private payload", captured)
            timing.timed_ui_call("cache_global_page", lambda: None)
            self.assertEqual(output.getvalue(), captured)

    def test_installed_streamlit_runtime_activation_navigation_profile_and_export(self):
        from streamlit.testing.v1 import AppTest

        script = """
import streamlit as st
from tailoring.ui_diagnostics_settings import render_debug_diagnostics
from tailoring.ui_timing import timed_ui_call
page = st.radio("Page", ["Settings", "Other"], key="page")
if page == "Settings":
    _, show = render_debug_diagnostics(st)
    st.caption(f"Debug text visible: {show}")
timed_ui_call("cache_global_page", lambda secret: sum(range(3)), "fixture-private-resume")
"""
        app = AppTest.from_string(script)
        output = StringIO()
        with patch.dict(os.environ, {timing.TIMING_ENV: "0", timing.PROFILE_ENV: ""}):
            # Explicit environment disable is exercised without global process changes.
            with redirect_stdout(output):
                app.run(timeout=45)
                app.toggle(key="debug_diagnostics_enabled").set_value(True).run(timeout=45)
                app.toggle(key="debug_diagnostics_timing").set_value(True).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertNotIn("ui_timing", output.getvalue())
            self.assertTrue(any("Environment" in item.value and "timing · Off" in item.value for item in app.caption))

        with patch.dict(os.environ):
            os.environ.pop(timing.TIMING_ENV, None)
            os.environ.pop(timing.PROFILE_ENV, None)
            with redirect_stdout(output):
                app.toggle(key="debug_diagnostics_file").set_value(True).run(timeout=45)
                app.selectbox(key="debug_diagnostics_profile").set_value("cache_global_page").run(timeout=45)
                app.radio(key="page").set_value("Other").run(timeout=45)
                app.radio(key="page").set_value("Settings").run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(app.toggle(key="debug_diagnostics_enabled").value)
                self.assertTrue(app.toggle(key="debug_diagnostics_timing").value)
                self.assertEqual(app.selectbox(key="debug_diagnostics_profile").value, "cache_global_page")
                self.assertIn("stage=cache_global_page", output.getvalue())
                reports = output.getvalue().count("profile=cumulative")
                self.assertGreater(reports, 0)
                self.assertLessEqual(reports, 15)
                next(b for b in app.button if b.label == "Prepare diagnostic log download").click().run(timeout=45)
                self.assertEqual(output.getvalue().count("profile=cumulative"), reports)
                self.assertTrue(app.get("download_button"))
                self.assertIn(b"stage=cache_global_page", app.session_state["_ui_diagnostic_download"])
                self.assertNotIn(b"fixture-private-resume", app.session_state["_ui_diagnostic_download"])
                app.toggle(key="debug_diagnostics_enabled").set_value(False).run(timeout=45)
                before = output.getvalue()
                next(b for b in app.button if b.label == "Clear diagnostic log").click().run(timeout=45)
                self.assertEqual(output.getvalue(), before)
                self.assertNotIn(timing.LOG_KEY, app.session_state)
                self.assertNotIn("_ui_diagnostic_download", app.session_state)
            fresh = AppTest.from_string(script).run(timeout=45)
            self.assertFalse(fresh.toggle(key="debug_diagnostics_enabled").value)
            self.assertFalse(fresh.toggle(key="debug_diagnostics_timing").value)
            self.assertIsNone(fresh.selectbox(key="debug_diagnostics_profile").value)
