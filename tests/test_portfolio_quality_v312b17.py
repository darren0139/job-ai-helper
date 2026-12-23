"""B1.7 progress, dispatch and trace contracts for the background fit path."""
from __future__ import annotations
import ast
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch


def calls(node, name):
    return [child for child in ast.walk(node) if isinstance(child, ast.Call)
            and (getattr(child.func, "id", None) == name
                 or getattr(child.func, "attr", None) == name)]

class B17ProgressUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.src = (root / "app.py").read_text(encoding="utf-8-sig")
        cls.worker = ast.parse((root / "tailoring/phase9f_background.py").read_text(encoding="utf-8"))
        cls.tree = ast.parse(cls.src)
        cls.buttons = [node for node in ast.walk(cls.tree)
            if isinstance(node, ast.If) and isinstance(node.test, ast.Call)
            and isinstance(node.test.func, ast.Attribute)
            and isinstance(node.test.func.value, ast.Name)
            and node.test.func.value.id == "st" and node.test.func.attr == "button"
            and any(isinstance(a, ast.Constant) and a.value == "Generate and Fit Tailored Resume DOCX"
                    for a in node.test.args)]

    def test_unique_normal_fit_and_status(self):
        self.assertEqual(len(self.buttons), 1)
        button = self.buttons[0]
        submission, = calls(button, "submit_tailoring")
        self.assertIn("submission_action='generate_fit'", ast.unparse(submission))
        self.assertEqual(calls(self.tree, "run_phase9f_normal_fit"), [])
        worker_fit, = calls(self.worker, "run_phase9f_normal_fit")
        self.assertEqual({keyword.arg for keyword in worker_fit.keywords},
                         {"application_id", "generation_id", "fit_settings",
                          "bypass_evidence_cache", "publication_scope", "cancel_requested", "joint_progress"})

    def test_no_fabricated_percentages_or_engine_changes(self):
        from tailoring import phase9f_background_ui as ui

        st = MagicMock(session_state={})
        st.button.return_value = False
        job = dict(id="job", application_id=7, request={"generation_id": "draft"}, status="running", stage="fitting",
                   submitted=100, started=102, ended=None, partial_usage=None,
                   error_code=None, result_generation_id=None, progress={}, stage_seconds=None)
        with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue"),
              patch.object(ui, "latest_job", return_value=job), patch.object(ui, "start_worker"),
              patch.object(ui, "time", return_value=127)):
            ui._render_job(7, Mock())
        self.assertTrue(any("Background tailoring · App 7 · Running · fitting · 25.0s" in call.args[0]
                            for call in st.caption.call_args_list))
        self.assertTrue(any("Progress updates automatically" in call.args[0]
                            for call in st.caption.call_args_list))
        st.progress.assert_not_called()

    def test_previous_trace_preserved(self):
        from tailoring import phase9f_background_ui as ui

        for status, generation, error in (("completed", "exact-generation", None),
                                          ("failed", None, "fit_failed")):
            with self.subTest(status=status):
                st = MagicMock(session_state={})
                st.button.return_value = False
                job = dict(id="job", application_id=7, request={"generation_id": "draft"},
                           status=status, stage="fitting", submitted=100,
                           started=102, ended=140, partial_usage=None, error_code=error,
                           result_generation_id=generation, progress={}, stage_seconds=None)
                queue = SimpleNamespace()
                with (patch.object(ui, "st", st), patch.object(ui, "workspace_queue", return_value=queue),
                      patch.object(ui, "latest_job", return_value=job) as latest,
                      patch.object(ui, "start_worker") as start):
                    ui._render_job(7, Mock())
                latest.assert_called_once_with(7)
                start.assert_not_called()
                self.assertTrue(any(f"Background tailoring · App 7 · {status.title()} · fitting · 38.0s" in call.args[0]
                                    for call in st.caption.call_args_list))
                if generation:
                    st.button.assert_called_once_with("Load background result", key="background_load_job")
                    st.error.assert_not_called()
                else:
                    st.error.assert_called_once()
                    st.button.assert_not_called()

if __name__ == "__main__":
    unittest.main()
