from __future__ import annotations

import ast
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from database import application_tracking_manager as manager


class TrackerManagementDBTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        old_path = manager.DB_PATH
        self.addCleanup(setattr, manager, "DB_PATH", old_path)
        manager.DB_PATH = Path(self.temp.name) / "applications.db"
        with closing(sqlite3.connect(manager.DB_PATH)) as db, db:
            db.execute("CREATE TABLE applications (id INTEGER PRIMARY KEY, company TEXT, job_title TEXT, overall_score INTEGER, created_at TEXT, updated_at TEXT)")
            db.execute("INSERT INTO applications VALUES (1, 'Linked Co', 'Engineer', 80, '2026-09-01', '2026-09-01')")
        self.linked = manager.list_application_tracking_rows()[0]["tracked_job_id"]
        self.manual = manager.add_manual_tracked_job(company="Manual Co", job_title="Engineer")
        for job in (self.linked, self.manual):
            manager.update_application_tracking(tracked_job_id=job, applied=True,
                applied_at="2026-09-02", status="interview", completed=False, notes="keep me")

    def ids(self, archived=False):
        return {row["tracked_job_id"] for row in manager.list_application_tracking_rows(archived=archived)}

    def sql(self, query, args=()):
        with closing(sqlite3.connect(manager.DB_PATH)) as db, db:
            return db.execute(query, args).fetchall()

    def test_archive_linked_survives_sync_and_keeps_history_and_session(self):
        before = manager.list_application_status_history([self.linked])
        self.assertTrue(before)
        self.assertEqual(manager.manage_tracked_jobs([self.linked], action="archive"), 1)
        for _ in range(3):
            manager.init_application_tracking_schema()
            self.assertEqual(self.ids(), {self.manual})
            self.assertEqual(self.ids(True), {self.linked})
        self.assertEqual(manager.list_application_status_history([self.linked]), before)
        self.assertEqual(self.sql("SELECT id FROM applications"), [(1,)])
        archived = manager.list_application_tracking_rows(archived=True)[0]
        self.assertEqual(archived["notes"], "keep me")
        self.assertIsNotNone(archived["archived_at"])

    def test_restore_preserves_identity_and_tracking(self):
        manager.manage_tracked_jobs([self.linked, self.manual], action="archive")
        self.assertEqual(self.ids(), set())
        self.assertEqual(manager.manage_tracked_jobs([self.linked, self.manual], action="restore", expected_archived=True), 2)
        self.assertEqual(self.ids(), {self.linked, self.manual})
        self.assertEqual(self.ids(True), set())
        for row in manager.list_application_tracking_rows():
            self.assertEqual(row["status"], "interview")
            self.assertEqual(row["notes"], "keep me")
            self.assertIsNone(row["archived_at"])

    def test_manual_delete_removes_all_owned_tracking_rows_only(self):
        self.assertEqual(manager.manage_tracked_jobs([self.manual], action="delete_manual"), 1)
        self.assertEqual(self.ids(), {self.linked})
        for table, column in (("tracked_jobs", "id"), ("application_tracking", "tracked_job_id"), ("application_status_history", "tracked_job_id")):
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (self.manual,)), [(0,)])
        self.assertTrue(manager.list_application_status_history([self.linked]))
        self.assertEqual(self.sql("SELECT id FROM applications"), [(1,)])

    def test_archived_manual_can_be_deleted(self):
        manager.manage_tracked_jobs([self.manual], action="archive")
        manager.manage_tracked_jobs([self.manual], action="delete_manual", expected_archived=True)
        self.assertEqual(self.ids(True), set())
        self.assertEqual(self.ids(), {self.linked})

    def test_mixed_permanent_delete_is_rejected_atomically(self):
        with self.assertRaises(ValueError):
            manager.manage_tracked_jobs([self.manual, self.linked], action="delete_manual")
        self.assertEqual(self.ids(), {self.manual, self.linked})
        self.assertTrue(manager.list_application_status_history([self.manual]))

    def test_stale_selection_is_rejected_atomically(self):
        with self.assertRaises(ValueError):
            manager.manage_tracked_jobs([self.manual, 999999], action="archive")
        self.assertEqual(self.ids(), {self.manual, self.linked})
        manager.manage_tracked_jobs([self.linked], action="archive")
        with self.assertRaises(ValueError):
            manager.manage_tracked_jobs([self.manual, self.linked], action="archive")
        self.assertEqual(self.ids(), {self.manual})

    def test_invalid_action_and_empty_selection(self):
        for ids, action in (([], "archive"), ([self.manual], "unknown"), ([True], "archive")):
            with self.assertRaises(ValueError):
                manager.manage_tracked_jobs(ids, action=action)
        self.assertEqual(self.ids(), {self.manual, self.linked})

    def test_full_session_cleanup_can_remove_archived_tracking(self):
        manager.manage_tracked_jobs([self.linked], action="archive")
        self.assertEqual(manager.delete_application_tracking(1), 1)
        # Existing session deletion follows tracking cleanup. Simulate that step.
        with closing(sqlite3.connect(manager.DB_PATH)) as db, db:
            db.execute("DELETE FROM applications WHERE id = 1")
        self.assertEqual(self.ids(), {self.manual})
        self.assertEqual(self.ids(True), set())
        self.assertEqual(manager.list_application_status_history([self.linked]), [])

    def test_upgrade_existing_v2_schema_is_idempotent(self):
        with closing(sqlite3.connect(manager.DB_PATH)) as db, db:
            db.execute("ALTER TABLE tracked_jobs DROP COLUMN archived_at")
        for _ in range(2):
            manager.init_application_tracking_schema()
        self.assertEqual(self.ids(), {self.linked, self.manual})
        self.assertEqual(self.ids(True), set())
        self.assertTrue(manager.list_application_status_history([self.manual]))

    def test_active_export_and_history_exclude_archived_rows(self):
        from tailoring.application_tracker_export import build_application_tracker_workbook
        from openpyxl import load_workbook
        from io import BytesIO
        manager.manage_tracked_jobs([self.linked], action="archive")
        rows = manager.list_application_tracking_rows()
        history = manager.list_application_status_history([r["tracked_job_id"] for r in rows])
        self.assertEqual({h["tracked_job_id"] for h in history}, {self.manual})
        book = load_workbook(BytesIO(build_application_tracker_workbook(rows, history)), read_only=True)
        try:
            values = [str(v) for sheet in book for row in sheet.values for v in row if v is not None]
            self.assertIn("Manual Co", values)
            self.assertNotIn("Linked Co", values)
        finally:
            book.close()


class TrackerManagementUiTests(unittest.TestCase):
    def test_row_key_changes_with_order_and_membership(self):
        from tailoring.application_tracker_ui import _tracker_rows_key
        a, b = {"tracked_job_id": 1}, {"tracked_job_id": 2}
        self.assertNotEqual(_tracker_rows_key([a, b]), _tracker_rows_key([b, a]))
        self.assertNotEqual(_tracker_rows_key([a, b]), _tracker_rows_key([b]))

    def test_full_session_deletion_uses_verified_application_id_not_tracker_id(self):
        from tailoring import application_tracker_ui as ui
        rows = [{"tracked_job_id": 9, "application_id": 2, "source_type": "application_session"}]
        callback = Mock(return_value="Session deleted.")
        with patch.object(ui, "list_application_tracking_rows", return_value=rows):
            self.assertEqual(ui._dispatch_tracker_action(rows, [9], "delete_session", archived=False, delete_session=callback), "Session deleted.")
        callback.assert_called_once_with(2, False)

    def test_full_session_rejects_stale_manual_or_bulk_selection(self):
        from tailoring import application_tracker_ui as ui
        rows = [{"tracked_job_id": 9, "application_id": 2, "source_type": "application_session"},
                {"tracked_job_id": 10, "application_id": None, "source_type": "manual"}]
        callback = Mock()
        with patch.object(ui, "list_application_tracking_rows", return_value=[]):
            for selected in ([9], [10], [9, 10], [999]):
                with self.assertRaises(ValueError):
                    ui._dispatch_tracker_action(rows, selected, "delete_session", archived=False, delete_session=callback)
        callback.assert_not_called()

    def test_unsaved_edits_block_management_and_shared_cleanup_is_wired(self):
        from tailoring import application_tracker_ui as ui
        with patch.object(ui, "st") as st, patch.object(ui, "manage_tracked_jobs") as manage:
            ui._render_tracker_management([{"tracked_job_id": 1}], archived=False, disabled=True, delete_session=None)
            st.form.assert_not_called()
            manage.assert_not_called()
        tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8-sig"))
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_delete_application_session_from_ui")
        names = {n.func.id for n in ast.walk(helper) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        for expected in ("delete_application_session", "delete_application_tracking", "unlink_job_description_from_application", "cleanup_application_resume_files", "reset_current_application"):
            self.assertIn(expected, names)
        self.assertTrue(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "render_application_tracker" and any(k.arg == "delete_session" and isinstance(k.value, ast.Name) and k.value.id == helper.name for k in n.keywords) for n in ast.walk(tree)))


    def test_shared_cleanup_preserves_order_and_optional_local_files(self):
        from types import SimpleNamespace
        tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8-sig"))
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_delete_application_session_from_ui")
        call_order = [
            "unlink_job_description_from_application",
            "delete_job_description_from_chroma",
            "delete_application_analysis_versions",
            "delete_application_tailoring_verifications",
            "delete_application_evidence_opportunities",
            "delete_application_generation_control",
            "delete_application_tailoring_generations",
            "delete_phase9f_tailoring_execution",
            "delete_phase9f_application_execution",
            "delete_phase9f_application_confirmation",
            "delete_application_blueprint_decisions",
            "delete_application_resume_results",
            "delete_application_cover_letters",
            "delete_application_tracking",
            "delete_application_session",
            "cleanup_application_resume_files",
            "reset_current_application",
        ]
        calls = []
        def make_mock(name):
            def record(*args, **kwargs):
                calls.append((name, args, kwargs))
                if name == "unlink_job_description_from_application":
                    return {"deleted_canonical_job": False}
                if name == "cleanup_application_resume_files":
                    return {"deleted_file_count": 2}
            return record
        env = {name: make_mock(name) for name in call_order}
        env["st"] = SimpleNamespace(session_state={"current_application_id": 42, "pending_delete_application_id": 42})
        exec(compile(ast.Module(body=[helper], type_ignores=[]), "<shared-cleanup>", "exec"), env)
        delete = env[helper.name]
        message = delete(42, False)
        self.assertEqual([c[0] for c in calls], [n for n in call_order if n not in {"delete_job_description_from_chroma", "cleanup_application_resume_files"}])
        self.assertIn("kept", message)
        self.assertNotIn("pending_delete_application_id", env["st"].session_state)
        calls.clear()
        env["st"].session_state["current_application_id"] = 7
        message = delete(42, True)
        self.assertEqual([c[0] for c in calls], [n for n in call_order if n not in {"delete_job_description_from_chroma", "reset_current_application"}])
        self.assertEqual(calls[-1][1], (42,))
        self.assertTrue(calls[-1][2]["delete_saved_resume"])
        self.assertTrue(calls[-1][2]["delete_generated_outputs"])
        self.assertIn("2 local", message)


if __name__ == "__main__":
    unittest.main()
