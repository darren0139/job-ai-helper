from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import MagicMock, Mock, patch
import pandas as pd
from tailoring import application_tracker_ui as ui


def rows():
    return [
        dict(tracked_job_id=90, application_id=7, source_type="application_session", company="NCS", job_title="Data Engineer", created_at="2026-09-15T09:10:00", applied_at=None, completed_at=None, updated_at="2026-12-01", overall_score=47, status="not_applied"),
        dict(tracked_job_id=91, application_id=8, source_type="application_session", company="NCS", job_title="Software Engineer", created_at="2026-09-14", applied_at="2026-10-01", completed_at="2026-10-15", updated_at="2026-12-02", overall_score=30, applied=True, completed=True, status="rejected"),
        dict(tracked_job_id=92, application_id=None, source_type="manual", company="Other Co", job_title="Analyst", created_at=None, applied_at=None, completed_at=None, updated_at="2026-11-01", overall_score=None, status="not_applied"),
    ]


def ids(records):
    return [r["tracked_job_id"] for r in records]


class TrackerInlineFilterTests(unittest.TestCase):
    def test_older_than_boundary_is_strict(self):
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), period="Older than 90 days", today=date(2026,12,14))), [91])

    def test_custom_before_after_and_inclusive_between(self):
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), period="Before", start=date(2026,9,15))), [91])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), period="After", start=date(2026,9,14))), [90])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), period="Between", start=date(2026,9,14), end=date(2026,9,15))), [90,91])
        with self.assertRaises(ValueError):
            ui._filter_tracker_rows(rows(), period="Between", start=date(2026,9,15), end=date(2026,9,14))

    def test_missing_dates_and_other_date_fields(self):
        self.assertEqual(ids(ui._filter_tracker_rows(rows())), [90,91,92])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), date_field="Applied Date", period="After", start=date(2026,9,1))), [91])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), date_field="Completed Date", period="After", start=date(2026,9,1))), [91])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), date_field="Last Updated", period="Before", start=date(2026,12,1))), [92])

    def test_combined_search_source_status_score(self):
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), search="NCS software 8", statuses=["Rejected"], source="Application Session", score_max=40, period="Older than 30 days", today=date(2026,12,14))), [91])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), source="Manual", include_unscored=False)), [])
        self.assertEqual(ids(ui._filter_tracker_rows(rows(), source="Manual")), [92])

    def test_selection_does_not_change_tracking_and_survives_sorting(self):
        original = ui.tracker_rows_to_dataframe(rows())
        edited = original.iloc[::-1].copy()
        edited.insert(0,"select_job",[True,False,True])
        selected, clean = ui._selection_from_editor(original, edited)
        self.assertEqual(set(selected), {90,92})
        self.assertFalse(ui.tracker_has_unsaved_changes(original, clean))
        self.assertNotIn("select_job", clean.columns)
        self.assertEqual(clean["tracked_job_id"].tolist(), [90,91,92])

    def test_bad_editor_id_set_is_rejected(self):
        original = pd.DataFrame({"tracked_job_id":[1,2]})
        for actual in ([1,1], [1,3], [1]):
            with self.assertRaises(ValueError):
                ui._selection_from_editor(original, pd.DataFrame({"tracked_job_id":actual,"select_job":[True]*len(actual)}))

    def test_merge_preview_preserves_hidden_jobs_and_drops_ui_columns(self):
        data = rows()
        preview = ui.tracker_rows_to_dataframe(data[:1])
        preview.loc[0,"notes"] = "changed"
        preview["select_job"] = True
        full = ui._merge_tracker_preview(data, preview)
        self.assertEqual(full["tracked_job_id"].tolist(), [90,91,92])
        self.assertEqual(full["notes"].tolist(), ["changed", "", ""])
        self.assertNotIn("select_job", full.columns)
        self.assertEqual(len(ui._merge_tracker_preview(data, pd.DataFrame())), 3)

    def test_save_only_changed_visible_rows(self):
        original = ui.tracker_rows_to_dataframe(rows()[:2])
        edited = original.copy()
        edited.loc[1,"notes"] = "only this"
        changed = ui._changed_tracker_rows(original, edited)
        self.assertEqual(changed["tracked_job_id"].tolist(), [91])

    def test_seed_scoped_to_membership_order_and_epoch(self):
        fake = Mock()
        fake.session_state = {}
        with patch.object(ui,"st",fake):
            data = rows()
            visible = data[:2]
            original_key = ui._tracker_editor_key(visible,False)
            ui._reset_tracker_selection(False,[90,91],visible)
            self.assertEqual(ui._selection_seed(visible,False),[90,91])
            self.assertEqual(ui._selection_seed(visible[::-1],False),[])
            self.assertEqual(ui._selection_seed(data,False),[])
            self.assertEqual(ui._selection_seed(visible,True),[])
            self.assertNotEqual(original_key,ui._tracker_editor_key(visible,False))
            ui._reset_tracker_selection(False)
            self.assertEqual(ui._selection_seed(visible,False),[])


class TrackerBulkActionTests(unittest.TestCase):
    def test_bulk_uses_application_ids_and_preserves_callback(self):
        data = rows()
        callback = Mock(return_value="deleted")
        with patch.object(ui,"list_application_tracking_rows",return_value=data):
            result = ui._dispatch_tracker_action(data,[91,90],"delete_session",archived=False,delete_session=callback,delete_local_files=True)
        self.assertEqual([c.args for c in callback.call_args_list],[(8,True),(7,True)])
        self.assertIn("Deleted 2",result)

    def test_bulk_preflight_rejects_manual_hidden_or_stale_before_any_delete(self):
        data = rows()
        callback = Mock()
        with patch.object(ui,"list_application_tracking_rows",return_value=data[:2]):
            for selected in ([90,92],[90,999],[90,90],[True]):
                with self.assertRaises(ValueError):
                    ui._dispatch_tracker_action(data,selected,"delete_session",archived=False,delete_session=callback)
        with patch.object(ui,"list_application_tracking_rows",return_value=data[:1]):
            with self.assertRaises(ValueError):
                ui._dispatch_tracker_action(data,[90,91],"delete_session",archived=False,delete_session=callback)
        callback.assert_not_called()

    def test_bulk_stops_at_failure_reports_unattempted(self):
        data = rows()[:2] + [dict(rows()[0],tracked_job_id=93,application_id=9)]
        callback = Mock(side_effect=["deleted", RuntimeError("failed cleanup"), "must not run"])
        with patch.object(ui,"list_application_tracking_rows",return_value=data):
            with self.assertRaisesRegex(ui._TrackerBulkFailure,r"Completed App IDs: \[7\].*Failed App #8.*Not attempted: \[9\]"):
                ui._dispatch_tracker_action(data,[90,91,93],"delete_session",archived=False,delete_session=callback)
        self.assertEqual(callback.call_count,2)

    def test_bulk_rechecks_identity_before_each_callback(self):
        data = rows()[:2]
        changed = [data[0],dict(data[1],application_id=999)]
        callback = Mock(return_value="deleted")
        with patch.object(ui,"list_application_tracking_rows",side_effect=[data,data,changed]):
            with self.assertRaisesRegex(ui._TrackerBulkFailure,"Failed App #8"):
                ui._dispatch_tracker_action(data,[90,91],"delete_session",archived=False,delete_session=callback)
        callback.assert_called_once_with(7,False)

    def test_archived_bulk_and_manual_archive_route_to_existing_backend(self):
        data = rows()
        with patch.object(ui,"manage_tracked_jobs",return_value=2) as manage:
            self.assertEqual(ui._dispatch_tracker_action(data,[90,92],"restore",archived=True),"Restored 2 tracked job(s).")
            manage.assert_called_once_with([90,92],action="restore",expected_archived=True)

    def test_action_button_and_confirmation_are_both_required(self):
        fake = MagicMock()
        fake.session_state = {}
        fake.columns.side_effect = lambda n: [MagicMock() for _ in range(n)]
        fake.button.side_effect = lambda label, **kwargs: label.startswith("Delete Selected")
        fake.form_submit_button.return_value = True
        fake.checkbox.return_value = False
        with patch.object(ui,"st",fake), patch.object(ui,"_dispatch_tracker_action",return_value="Deleted") as dispatch:
            ui._render_tracker_management(rows(),archived=False,disabled=False,delete_session=Mock(),selected_ids=[90])
            dispatch.assert_not_called()
            fake.button.return_value = False
            fake.button.side_effect = None
            fake.checkbox.side_effect = [False, True]
            ui._render_tracker_management(rows(),archived=False,disabled=False,delete_session=Mock(),selected_ids=[90])
            self.assertEqual(dispatch.call_args.args[1:3], ([90],"delete_session"))
            fake.rerun.assert_called_once()

    def test_changed_selection_invalidates_pending_confirmation(self):
        fake = MagicMock()
        fake.session_state = {}
        fake.columns.side_effect = lambda n: [MagicMock() for _ in range(n)]
        fake.button.side_effect = lambda label, **kwargs: label.startswith("Delete Selected")
        fake.form_submit_button.return_value = False
        with patch.object(ui,"st",fake), patch.object(ui,"_dispatch_tracker_action") as dispatch:
            ui._render_tracker_management(rows(),archived=False,disabled=False,delete_session=Mock(),selected_ids=[90])
            fake.form.reset_mock()
            fake.button.side_effect = None
            fake.button.return_value = False
            fake.form_submit_button.return_value = True
            fake.checkbox.return_value = True
            ui._render_tracker_management(rows(),archived=False,disabled=False,delete_session=Mock(),selected_ids=[91])
            fake.form.assert_not_called()
            dispatch.assert_not_called()

    def test_management_requires_selection_and_clean_editor(self):
        with patch.object(ui,"st") as st, patch.object(ui,"_dispatch_tracker_action") as dispatch:
            ui._render_tracker_management(rows(),archived=False,disabled=True,delete_session=None,selected_ids=[90])
            ui._render_tracker_management(rows(),archived=False,disabled=False,delete_session=None,selected_ids=[])
            st.form.assert_not_called()
            dispatch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
