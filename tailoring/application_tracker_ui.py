from __future__ import annotations

from datetime import date
from typing import Any, Callable

import altair as alt
import pandas as pd
import streamlit as st

from database.application_tracking_manager import (
    STATUS_LABELS,
    STATUS_OPTIONS,
    add_manual_tracked_job,
    list_application_status_history,
    list_application_tracking_rows,
    manage_tracked_jobs,
    normalise_status,
    status_label,
    update_application_tracking,
)
from tailoring.application_tracker_export import (
    build_application_tracker_workbook,
)


DISPLAY_STATUS_OPTIONS = [STATUS_LABELS[value] for value in STATUS_OPTIONS]
STATUS_CHART_TYPES = ("Bar", "Donut")
WEEKLY_CHART_TYPES = ("Line", "Bar")
COHORT_CHART_TYPES = ("Stacked Bar", "Grouped Bar")
HISTORY_CHART_TYPES = ("Line", "Stacked Bar")


def _to_date(value: Any) -> date | None:
    if value is None:
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


def _to_iso_date(value: Any) -> str | None:
    resolved = _to_date(value)
    return resolved.isoformat() if resolved else None


def tracker_rows_to_dataframe(
    rows: list[dict[str, Any]],
) -> pd.DataFrame:
    records = []
    for row in rows:
        records.append(
            {
                "tracked_job_id": int(row["tracked_job_id"]),
                "application_id": row.get("application_id"),
                "company": row.get("company") or "",
                "job_title": row.get("job_title") or "",
                "location": row.get("location") or "",
                "overall_score": row.get("overall_score"),
                "applied": bool(row.get("applied")),
                "applied_at": _to_date(row.get("applied_at")),
                "status": status_label(row.get("status")),
                "completed": bool(row.get("completed")),
                "completed_at": _to_date(row.get("completed_at")),
                "notes": row.get("notes") or "",
                "job_url": row.get("job_url") or "",
                "source_type": row.get("source_type") or "",
            }
        )
    return pd.DataFrame(records)


def compute_tracker_metrics(
    rows: list[dict[str, Any]] | pd.DataFrame,
) -> dict[str, int]:
    frame = (
        rows.copy()
        if isinstance(rows, pd.DataFrame)
        else tracker_rows_to_dataframe(rows)
    )
    if frame.empty:
        return {
            "tracked": 0,
            "applied": 0,
            "active": 0,
            "interviews": 0,
            "offers": 0,
            "completed": 0,
        }

    statuses = frame["status"].astype(str)
    applied = frame["applied"].fillna(False).astype(bool)
    completed = frame["completed"].fillna(False).astype(bool)
    active = applied & ~completed & ~statuses.isin(["Rejected", "Withdrawn"])
    return {
        "tracked": int(len(frame)),
        "applied": int(applied.sum()),
        "active": int(active.sum()),
        "interviews": int((statuses == "Interview").sum()),
        "offers": int((statuses == "Offer").sum()),
        "completed": int(completed.sum()),
    }


def _comparable_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.copy()
    comparable = frame.copy()
    for column in ("applied_at", "completed_at"):
        comparable[column] = comparable[column].map(
            lambda value: _to_iso_date(value) or ""
        )
    comparable["application_id"] = comparable["application_id"].map(
        lambda value: "" if pd.isna(value) else str(int(value))
    )
    comparable["overall_score"] = comparable["overall_score"].map(
        lambda value: "" if pd.isna(value) else str(int(value))
    )
    comparable = comparable.fillna("")
    return comparable.sort_values("tracked_job_id").reset_index(drop=True)


def tracker_has_unsaved_changes(
    original: pd.DataFrame,
    edited: pd.DataFrame,
) -> bool:
    left = _comparable_frame(original)
    right = _comparable_frame(edited)
    if list(left.columns) != list(right.columns):
        return True
    return not left.equals(right)



def normalise_tracker_editor_lifecycle(
    original: pd.DataFrame,
    edited: pd.DataFrame,
) -> pd.DataFrame:
    # Resolve the effective lifecycle state implied by the latest edit.
    normalized = edited.copy()
    if normalized.empty:
        return normalized

    originals: dict[int, dict[str, Any]] = {}
    for row in original.to_dict(orient="records"):
        originals[int(row["tracked_job_id"])] = row

    for index, row in normalized.iterrows():
        tracked_job_id = int(row["tracked_job_id"])
        prior = originals.get(tracked_job_id, {})

        applied = bool(row.get("applied"))
        prior_applied = bool(prior.get("applied"))
        status = status_label(row.get("status"))
        prior_status = status_label(prior.get("status") or "Not Applied")
        applied_at = _to_date(row.get("applied_at"))

        applied_changed = applied != prior_applied
        status_changed = status != prior_status

        if status_changed:
            if status == "Not Applied":
                applied = False
                applied_at = None
            else:
                applied = True
                if applied_at is None:
                    applied_at = date.today()
        elif applied_changed:
            if applied:
                if status == "Not Applied":
                    status = "Applied"
                if applied_at is None:
                    applied_at = date.today()
            else:
                status = "Not Applied"
                applied_at = None
        else:
            if status != "Not Applied":
                applied = True
                if applied_at is None:
                    applied_at = date.today()
            elif applied:
                status = "Applied"
                if applied_at is None:
                    applied_at = date.today()

        normalized.at[index, "applied"] = applied
        normalized.at[index, "applied_at"] = applied_at
        normalized.at[index, "status"] = status

    return normalized

def _persist_editor_frame(frame: pd.DataFrame) -> int:
    updated = 0
    for row in frame.to_dict(orient="records"):
        update_application_tracking(
            tracked_job_id=int(row["tracked_job_id"]),
            applied=bool(row.get("applied")),
            applied_at=_to_iso_date(row.get("applied_at")),
            status=normalise_status(row.get("status")),
            completed=bool(row.get("completed")),
            completed_at=_to_iso_date(row.get("completed_at")),
            notes=str(row.get("notes") or ""),
        )
        updated += 1
    return updated


def _render_tracker_tab(rows, *, all_rows, delete_session=None, proposed_filters=None):
    st.caption("Select jobs directly in the table. Filters affect selection and table editing only; analytics and Excel include all active jobs.")
    original = tracker_rows_to_dataframe(rows)
    selected = []
    changed = False
    effective_edited = original
    if not rows:
        st.info("No jobs match the current filters.")
    else:
        frame = original.copy()
        created = {int(r["tracked_job_id"]): _to_date(r.get("created_at")) for r in rows}
        frame.insert(1, "created_date", frame["tracked_job_id"].map(created))
        seed = _selection_seed(rows, False)
        frame.insert(0, "select_job", frame["tracked_job_id"].isin(seed))
        edited = st.data_editor(
            frame,
            column_config={
                "select_job": st.column_config.CheckboxColumn("Select", default=False, required=True, help="Select for archive or deletion; nothing is deleted until confirmed."),
                "tracked_job_id": None,
                "created_date": st.column_config.DateColumn("Created Date", format="DD MMM YYYY"),
                "application_id": st.column_config.NumberColumn("Application ID", format="%d"),
                "company": st.column_config.TextColumn("Company"),
                "job_title": st.column_config.TextColumn("Role"),
                "location": st.column_config.TextColumn("Location"),
                "overall_score": st.column_config.NumberColumn("Match Score", format="%d"),
                "applied": st.column_config.CheckboxColumn("Applied"),
                "applied_at": st.column_config.DateColumn("Applied Date", format="DD MMM YYYY", help="If Applied is checked and this is blank, saving defaults it to today."),
                "status": st.column_config.SelectboxColumn("Status", options=DISPLAY_STATUS_OPTIONS, required=True),
                "completed": st.column_config.CheckboxColumn("Complete"),
                "completed_at": st.column_config.DateColumn("Completed Date", format="DD MMM YYYY"),
                "notes": st.column_config.TextColumn("Notes"),
                "job_url": st.column_config.LinkColumn("Job URL"),
                "source_type": st.column_config.TextColumn("Source"),
            },
            column_order=["select_job", "application_id", "company", "job_title", "created_date", "location", "overall_score", "applied", "applied_at", "status", "completed", "completed_at", "notes", "job_url", "source_type"],
            disabled=["tracked_job_id", "created_date", "application_id", "company", "job_title", "location", "overall_score", "job_url", "source_type"],
            num_rows="fixed", hide_index=True, width="stretch", key=_tracker_editor_key(rows, False),
        )
        selected, edited = _selection_from_editor(original, edited.drop(columns=["created_date"]))
        effective_edited = normalise_tracker_editor_lifecycle(original, edited)
        if tracker_has_unsaved_changes(edited, effective_edited):
            st.caption("Lifecycle preview normalized automatically. Save Changes to persist it.")
        changed = tracker_has_unsaved_changes(original, effective_edited)
    # Filter application and selection-reset operations never silently discard unsaved edits.
    if proposed_filters is not None:
        if changed:
            st.warning("Save Tracker changes before applying or resetting filters. Current filters are unchanged.")
        else:
            try:
                _filter_tracker_rows(all_rows, **proposed_filters)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state["tracker_filters_v12"] = proposed_filters
                st.session_state["tracker_filter_epoch_v12"] = st.session_state.get("tracker_filter_epoch_v12", 0) + 1
                _reset_tracker_selection(False)
                _reset_tracker_selection(True)
                st.rerun()
    _selection_buttons(rows, selected, archived=False, disabled=changed)
    save_col, export_col = st.columns(2)
    with save_col:
        if st.button("Save Changes", type="primary", width="stretch", disabled=not changed):
            count = _persist_editor_frame(_changed_tracker_rows(original, effective_edited))
            st.session_state["application_tracker_flash"] = f"Saved {count} tracked job row(s)."
            _reset_tracker_selection(False)
            st.rerun()
    with export_col:
        history = list_application_status_history([int(r["tracked_job_id"]) for r in all_rows])
        workbook = build_application_tracker_workbook(all_rows, history)
        st.download_button("Export Excel", data=workbook, file_name="job_application_tracker.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch", disabled=changed, help="Exports all active jobs, not just filtered rows. Save changes first.")
    if changed:
        st.info("Save table edits before changing filters, bulk selection, exporting or managing jobs. Analytics includes the effective unsaved edits.")
    _render_tracker_management(rows, archived=False, disabled=changed, delete_session=delete_session, selected_ids=selected)
    return _merge_tracker_preview(all_rows, effective_edited), changed


def _changed_tracker_rows(original, edited):
    if original.empty:
        return edited.copy()
    baseline = original.set_index("tracked_job_id", drop=False)
    changed = []
    for _, row in edited.iterrows():
        job_id = int(row["tracked_job_id"])
        if tracker_has_unsaved_changes(baseline.loc[[job_id]].reset_index(drop=True), edited.loc[edited["tracked_job_id"] == job_id].reset_index(drop=True)):
            changed.append(job_id)
    return edited[edited["tracked_job_id"].isin(changed)]


def _render_archived_tracker(rows, *, disabled, delete_session):
    if not rows:
        st.info("No archived jobs match the current filters.")
        return
    original = tracker_rows_to_dataframe(rows)
    frame = original[["tracked_job_id", "application_id", "company", "job_title", "status", "applied_at", "notes"]].copy()
    created = {int(r["tracked_job_id"]): _to_date(r.get("created_at")) for r in rows}
    frame["created_date"] = frame["tracked_job_id"].map(created)
    frame.insert(0, "select_job", frame["tracked_job_id"].isin(_selection_seed(rows, True)))
    edited = st.data_editor(frame, column_config={"select_job": st.column_config.CheckboxColumn("Select", default=False, required=True), "tracked_job_id": None, "created_date": st.column_config.DateColumn("Created Date", format="DD MMM YYYY")}, disabled=[c for c in frame.columns if c != "select_job"] + (["select_job"] if disabled else []), num_rows="fixed", hide_index=True, width="stretch", key=_tracker_editor_key(rows, True))
    selected, _ = _selection_from_editor(frame.drop(columns=["select_job"]), edited)
    _selection_buttons(rows, selected, archived=True, disabled=disabled)
    _render_tracker_management(rows, archived=True, disabled=disabled, delete_session=delete_session, selected_ids=selected)


def _render_add_job_tab() -> None:
    st.caption(
        "Add a job directly to the tracker without creating a fake résumé "
        "Application Session. You can analyse or tailor it later."
    )

    with st.form("application_tracker_add_job_form", clear_on_submit=True):
        company = st.text_input("Company")
        role = st.text_input("Role")
        location = st.text_input("Location")
        job_url = st.text_input("Job URL")
        job_description = st.text_area(
            "Job description",
            height=240,
            placeholder="Paste the JD here if you want it stored with the tracked job.",
        )

        left, right = st.columns(2)
        with left:
            applied = st.checkbox("Already applied", value=False)
            applied_date = st.date_input(
                "Applied date",
                value=None,
                help="Leave blank if you have not applied.",
            )
        with right:
            status = st.selectbox(
                "Current status",
                DISPLAY_STATUS_OPTIONS,
                index=0,
            )
            completed = st.checkbox("Complete / closed", value=False)
            completed_date = st.date_input(
                "Completed date",
                value=None,
            )

        notes = st.text_area("Notes", height=100)

        submitted = st.form_submit_button(
            "Add Job",
            type="primary",
            width="stretch",
        )

    if not submitted:
        return

    try:
        tracked_job_id = add_manual_tracked_job(
            company=company,
            job_title=role,
            location=location,
            job_url=job_url,
            job_description=job_description,
            applied=applied,
            applied_at=applied_date,
            status=normalise_status(status),
            completed=completed,
            completed_at=completed_date,
            notes=notes,
        )
    except ValueError as exc:
        st.error(str(exc))
        return

    st.session_state["application_tracker_flash"] = (
        f"Added tracked job #{tracked_job_id}: {role.strip()} @ {company.strip()}."
    )
    st.rerun()


def _analytics_frame(
    rows: list[dict[str, Any]],
    preview_frame: pd.DataFrame | None = None,
) -> pd.DataFrame:
    frame = (
        preview_frame.copy()
        if isinstance(preview_frame, pd.DataFrame)
        else tracker_rows_to_dataframe(rows)
    )
    if frame.empty:
        return frame

    companies = sorted(
        value for value in frame["company"].dropna().unique().tolist()
        if str(value).strip()
    )
    statuses = DISPLAY_STATUS_OPTIONS

    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        selected_companies = st.multiselect(
            "Company",
            options=companies,
            default=[],
            placeholder="All companies",
            key="tracker_analytics_company_filter",
        )
    with filter_col2:
        selected_statuses = st.multiselect(
            "Status",
            options=statuses,
            default=[],
            placeholder="All statuses",
            key="tracker_analytics_status_filter",
        )

    if selected_companies:
        frame = frame[frame["company"].isin(selected_companies)]
    if selected_statuses:
        frame = frame[frame["status"].isin(selected_statuses)]

    applied_dates = pd.to_datetime(frame["applied_at"], errors="coerce")
    valid_dates = applied_dates.dropna()
    if not valid_dates.empty:
        min_date = valid_dates.min().date()
        max_date = valid_dates.max().date()
        chosen = st.date_input(
            "Applied date range",
            value=(min_date, max_date),
            key="tracker_analytics_date_range",
        )
        if isinstance(chosen, tuple) and len(chosen) == 2:
            start_date, end_date = chosen
            mask = (
                applied_dates.isna()
                | (
                    (applied_dates.dt.date >= start_date)
                    & (applied_dates.dt.date <= end_date)
                )
            )
            frame = frame[mask]

    return frame


def _status_counts(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["Status", "Applications"])
    return (
        frame["status"]
        .value_counts()
        .rename_axis("Status")
        .reset_index(name="Applications")
    )


def _weekly_applied(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["Week", "Applications"])
    working = frame.copy()
    working["applied_date"] = pd.to_datetime(
        working["applied_at"],
        errors="coerce",
    )
    working = working[working["applied_date"].notna()]
    if working.empty:
        return pd.DataFrame(columns=["Week", "Applications"])
    working["Week"] = (
        working["applied_date"]
        .dt.to_period("W-MON")
        .apply(lambda period: period.start_time.date().isoformat())
    )
    return (
        working.groupby("Week", as_index=False)
        .size()
        .rename(columns={"size": "Applications"})
    )


def _weekly_cohort(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["Week", "Status", "Applications"])
    working = frame.copy()
    working["applied_date"] = pd.to_datetime(
        working["applied_at"],
        errors="coerce",
    )
    working = working[working["applied_date"].notna()]
    if working.empty:
        return pd.DataFrame(columns=["Week", "Status", "Applications"])
    working["Week"] = (
        working["applied_date"]
        .dt.to_period("W-MON")
        .apply(lambda period: period.start_time.date().isoformat())
    )
    return (
        working.groupby(["Week", "status"], as_index=False)
        .size()
        .rename(
            columns={
                "status": "Status",
                "size": "Applications",
            }
        )
    )


def _history_weekly(
    tracked_job_ids: list[int],
) -> pd.DataFrame:
    history = list_application_status_history(tracked_job_ids)
    if not history:
        return pd.DataFrame(columns=["Week", "Status", "Transitions"])

    frame = pd.DataFrame(history)
    frame["occurred"] = pd.to_datetime(frame["occurred_at"], errors="coerce")
    frame = frame[frame["occurred"].notna()].copy()
    if frame.empty:
        return pd.DataFrame(columns=["Week", "Status", "Transitions"])

    frame["Week"] = (
        frame["occurred"]
        .dt.to_period("W-MON")
        .apply(lambda period: period.start_time.date().isoformat())
    )
    frame["Status"] = frame["to_status"].map(status_label)
    return (
        frame.groupby(["Week", "Status"], as_index=False)
        .size()
        .rename(columns={"size": "Transitions"})
    )


def _render_analytics_tab(
    rows: list[dict[str, Any]],
    preview_frame: pd.DataFrame | None = None,
) -> None:
    st.caption(
        "Charts use the effective Tracker preview, including unsaved lifecycle edits. "
        "Status-history charts still use persisted transition events."
    )

    frame = _analytics_frame(rows, preview_frame=preview_frame)
    if frame.empty:
        st.info("No tracked jobs match the current filters.")
        return

    metrics = compute_tracker_metrics(frame)
    columns = st.columns(6)
    labels = [
        ("Tracked", "tracked"),
        ("Applied", "applied"),
        ("Active", "active"),
        ("Interviews", "interviews"),
        ("Offers", "offers"),
        ("Completed", "completed"),
    ]
    for column, (label, key) in zip(columns, labels):
        column.metric(label, metrics[key])

    status_counts = _status_counts(frame)
    st.subheader("Status distribution")
    status_chart_type = st.radio(
        "Status chart type",
        STATUS_CHART_TYPES,
        horizontal=True,
        key="tracker_status_chart_type",
        label_visibility="collapsed",
    )
    if status_chart_type == "Donut":
        status_chart = (
            alt.Chart(status_counts)
            .mark_arc(innerRadius=55)
            .encode(
                theta=alt.Theta("Applications:Q"),
                color=alt.Color("Status:N", legend=alt.Legend(title=None)),
                tooltip=["Status:N", "Applications:Q"],
            )
            .properties(height=320)
        )
    else:
        status_chart = (
            alt.Chart(status_counts)
            .mark_bar()
            .encode(
                x=alt.X("Applications:Q", title="Applications"),
                y=alt.Y(
                    "Status:N",
                    title=None,
                    sort="-x",
                    axis=alt.Axis(labelLimit=220),
                ),
                tooltip=["Status:N", "Applications:Q"],
            )
            .properties(height=max(220, len(status_counts) * 38))
        )
    st.altair_chart(status_chart, width="stretch")

    weekly = _weekly_applied(frame)
    st.subheader("Applications by week")
    weekly_chart_type = st.radio(
        "Weekly applications chart type",
        WEEKLY_CHART_TYPES,
        horizontal=True,
        key="tracker_weekly_chart_type",
        label_visibility="collapsed",
    )
    if weekly.empty:
        st.info("Add or edit Applied Dates to build the weekly trend.")
    else:
        weekly_base = alt.Chart(weekly).encode(
            x=alt.X(
                "Week:T",
                title="Week",
                axis=alt.Axis(format="%d %b"),
            ),
            y=alt.Y(
                "Applications:Q",
                title="Applications",
                axis=alt.Axis(tickMinStep=1),
            ),
            tooltip=[
                alt.Tooltip("Week:T", title="Week", format="%d %b %Y"),
                "Applications:Q",
            ],
        )
        weekly_chart = (
            weekly_base.mark_bar()
            if weekly_chart_type == "Bar"
            else weekly_base.mark_line(point=True)
        ).properties(height=300)
        st.altair_chart(weekly_chart, width="stretch")

    cohort = _weekly_cohort(frame)
    st.subheader("Weekly application cohorts")
    cohort_chart_type = st.radio(
        "Cohort chart type",
        COHORT_CHART_TYPES,
        horizontal=True,
        key="tracker_cohort_chart_type",
        label_visibility="collapsed",
    )
    st.caption(
        "Groups jobs by application week and current status. Choose stacked "
        "for composition or grouped for side-by-side comparison."
    )
    if cohort.empty:
        st.info("Applied dates are needed for the weekly cohort chart.")
    else:
        cohort_base = alt.Chart(cohort).mark_bar()
        if cohort_chart_type == "Grouped Bar":
            cohort_chart = cohort_base.encode(
                x=alt.X(
                    "Week:T",
                    title="Application week",
                    axis=alt.Axis(format="%d %b"),
                ),
                xOffset=alt.XOffset("Status:N"),
                y=alt.Y(
                    "Applications:Q",
                    title="Applications",
                    axis=alt.Axis(tickMinStep=1),
                ),
                color=alt.Color("Status:N", legend=alt.Legend(title=None)),
                tooltip=[
                    alt.Tooltip("Week:T", format="%d %b %Y"),
                    "Status:N",
                    "Applications:Q",
                ],
            )
        else:
            cohort_chart = cohort_base.encode(
                x=alt.X(
                    "Week:T",
                    title="Application week",
                    axis=alt.Axis(format="%d %b"),
                ),
                y=alt.Y(
                    "Applications:Q",
                    title="Applications",
                    stack="zero",
                    axis=alt.Axis(tickMinStep=1),
                ),
                color=alt.Color("Status:N", legend=alt.Legend(title=None)),
                tooltip=[
                    alt.Tooltip("Week:T", format="%d %b %Y"),
                    "Status:N",
                    "Applications:Q",
                ],
            )
        st.altair_chart(cohort_chart.properties(height=320), width="stretch")

    tracked_job_ids = [
        int(value)
        for value in frame["tracked_job_id"].tolist()
    ]
    history = _history_weekly(tracked_job_ids)
    st.subheader("Pipeline stage changes over time")
    history_chart_type = st.radio(
        "Pipeline history chart type",
        HISTORY_CHART_TYPES,
        horizontal=True,
        key="tracker_history_chart_type",
        label_visibility="collapsed",
    )
    st.caption(
        "This event view records persisted status changes. Historical transitions "
        "that happened before V2 cannot be reconstructed exactly."
    )
    if history.empty:
        st.info("No status transitions have been recorded yet.")
    else:
        history_base = alt.Chart(history).encode(
            x=alt.X(
                "Week:T",
                title="Week",
                axis=alt.Axis(format="%d %b"),
            ),
            y=alt.Y(
                "Transitions:Q",
                title="Status changes",
                axis=alt.Axis(tickMinStep=1),
            ),
            color=alt.Color("Status:N", legend=alt.Legend(title=None)),
            tooltip=[
                alt.Tooltip("Week:T", format="%d %b %Y"),
                "Status:N",
                "Transitions:Q",
            ],
        )
        history_chart = (
            history_base.mark_bar()
            if history_chart_type == "Stacked Bar"
            else history_base.mark_line(point=True)
        ).properties(height=320)
        st.altair_chart(history_chart, width="stretch")


def _tracker_rows_key(rows: list[dict[str, Any]]) -> str:
    # Streamlit data_editor changes are positional: never replay an old edit
    # on another job after rows have been removed, restored or reordered.
    import hashlib

    ordered_ids = ",".join(str(int(row["tracked_job_id"])) for row in rows)
    return hashlib.sha256(ordered_ids.encode("ascii")).hexdigest()[:20]


# V1.2: UI-only filtering and identity-bound management.
_TRACKER_DATE_FIELDS = {"Created Date": "created_at", "Applied Date": "applied_at", "Completed Date": "completed_at", "Last Updated": "updated_at"}
_TRACKER_AGE_OPTIONS = ("All dates", "Older than 7 days", "Older than 14 days", "Older than 30 days", "Older than 60 days", "Older than 90 days", "Older than 180 days", "Older than 365 days", "Before", "After", "Between")


def _filter_tracker_rows(rows, *, search="", date_field="Created Date", period="All dates",
                         start=None, end=None, statuses=(), source="All sources",
                         score_min=0, score_max=100, include_unscored=True, today=None):
    from datetime import timedelta
    if date_field not in _TRACKER_DATE_FIELDS or period not in _TRACKER_AGE_OPTIONS:
        raise ValueError("Invalid date filter.")
    if source not in ("All sources", "Manual", "Application Session") or not 0 <= score_min <= score_max <= 100:
        raise ValueError("Invalid source or match-score range.")
    if period in ("Before", "After", "Between") and start is None:
        raise ValueError("Choose a date.")
    if period == "Between" and (end is None or start > end):
        raise ValueError("Choose an ordered date range.")
    today = today or date.today()
    terms = str(search).casefold().split()
    wanted_statuses = {normalise_status(value) for value in statuses}
    result = []
    for row in rows:
        haystack = " ".join(str(row.get(k) or "") for k in ("application_id", "tracked_job_id", "company", "job_title")).casefold()
        if not all(term in haystack for term in terms):
            continue
        if wanted_statuses and normalise_status(row.get("status")) not in wanted_statuses:
            continue
        if source != "All sources" and row.get("source_type") != {"Manual": "manual", "Application Session": "application_session"}[source]:
            continue
        score = row.get("overall_score")
        if score is None or pd.isna(score):
            if not include_unscored:
                continue
        elif not score_min <= float(score) <= score_max:
            continue
        if period != "All dates":
            value = _to_date(row.get(_TRACKER_DATE_FIELDS[date_field]))
            if value is None:
                continue
            if period.startswith("Older than") and not value < today - timedelta(days=int(period.split()[2])):
                continue
            if period == "Before" and not value < start:
                continue
            if period == "After" and not value > start:
                continue
            if period == "Between" and not start <= value <= end:
                continue
        result.append(row)
    return result


def _tracker_filter_controls():
    """Collect a proposed filter; caller commits it only after checking editor dirtiness."""
    active = st.session_state.get("tracker_filters_v12", {})
    epoch = st.session_state.get("tracker_filter_epoch_v12", 0)
    with st.expander("Filter applications", expanded=True):
        with st.form(f"tracker_filters_v12_{epoch}"):
            search = st.text_input("Search company, role or Application ID", value=active.get("search", ""))
            c1, c2 = st.columns(2)
            fields = list(_TRACKER_DATE_FIELDS)
            with c1:
                field = st.selectbox("Date field", fields, index=fields.index(active.get("date_field", fields[0])))
            with c2:
                period = st.selectbox("Application age / date range", _TRACKER_AGE_OPTIONS, index=_TRACKER_AGE_OPTIONS.index(active.get("period", "All dates")))
            c1, c2 = st.columns(2)
            with c1:
                start = st.date_input("Custom date / range start", value=active.get("start") or date.today())
            with c2:
                end = st.date_input("Range end (Between only)", value=active.get("end") or date.today())
            st.caption("Older than and Before exclude the cutoff day; After excludes the chosen day. Between includes both dates. Missing dates are excluded only when a date filter is active.")
            c1, c2 = st.columns(2)
            with c1:
                statuses = st.multiselect("Status (empty = all)", DISPLAY_STATUS_OPTIONS, default=active.get("statuses", []))
            with c2:
                sources = ["All sources", "Manual", "Application Session"]
                source = st.selectbox("Source", sources, index=sources.index(active.get("source", sources[0])))
            score_min, score_max = st.slider("Match score", 0, 100, (active.get("score_min", 0), active.get("score_max", 100)))
            include_unscored = st.checkbox("Include jobs without a match score", value=active.get("include_unscored", True))
            c1, c2 = st.columns(2)
            with c1:
                apply = st.form_submit_button("Apply filters", width="stretch")
            with c2:
                reset = st.form_submit_button("Reset filters", width="stretch")
    proposed = dict(search=search, date_field=field, period=period, start=start, end=end, statuses=statuses,
                    source=source, score_min=score_min, score_max=score_max, include_unscored=include_unscored)
    return active, ({} if reset else proposed if apply else None)


def _selection_from_editor(original, edited):
    """Read selection by stable tracker ID, never display position."""
    expected = [int(value) for value in original["tracked_job_id"]]
    actual = [int(value) for value in edited["tracked_job_id"]]
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise ValueError("Tracker rows changed. Refresh before selecting or saving.")
    selected = [int(row["tracked_job_id"]) for row in edited.to_dict("records") if not pd.isna(row.get("select_job")) and row.get("select_job") == True]
    clean = edited.drop(columns=["select_job"]).set_index("tracked_job_id", drop=False).loc[expected].reset_index(drop=True)
    return selected, clean


def _merge_tracker_preview(all_rows, filtered_preview):
    """Preserve unfiltered analytics and overlay only visible unsaved tracking edits."""
    all_frame = tracker_rows_to_dataframe(all_rows)
    if all_frame.empty or filtered_preview.empty:
        return all_frame
    if filtered_preview["tracked_job_id"].duplicated().any():
        raise ValueError("Duplicate preview identity.")
    full = all_frame.set_index("tracked_job_id", drop=False)
    subset = filtered_preview.set_index("tracked_job_id", drop=False)
    if not subset.index.isin(full.index).all():
        raise ValueError("Unknown preview identity.")
    for col in ("applied", "applied_at", "status", "completed", "completed_at", "notes"):
        if col in subset.columns:
            full.loc[subset.index, col] = subset[col]
    return full.reset_index(drop=True)


def _reset_tracker_selection(archived, ids=(), rows=()):
    suffix = int(archived)
    st.session_state[f"tracker_selected_seed_v12_{suffix}"] = (_tracker_rows_key(rows), list(ids))
    key = f"tracker_editor_epoch_v12_{suffix}"
    st.session_state[key] = st.session_state.get(key, 0) + 1


def _selection_seed(rows, archived):
    fingerprint, ids = st.session_state.get(f"tracker_selected_seed_v12_{int(archived)}", (None, []))
    return ids if fingerprint == _tracker_rows_key(rows) else []


def _tracker_editor_key(rows, archived):
    suffix = int(archived)
    return f"tracker_inline_v12_{suffix}_{_tracker_rows_key(rows)}_{st.session_state.get('tracker_filter_epoch_v12', 0)}_{st.session_state.get('tracker_editor_epoch_v12_'+str(suffix), 0)}"


def _selection_buttons(rows, selected, *, archived, disabled):
    st.caption(f"{len(rows)} matching jobs · {len(selected)} selected")
    c1, c2 = st.columns(2)
    with c1:
        if st.button(f"Select all filtered ({len(rows)})", key=f"tracker_all_v12_{archived}", disabled=disabled or not rows, width="stretch"):
            _reset_tracker_selection(archived, [int(r["tracked_job_id"]) for r in rows], rows)
            st.rerun()
    with c2:
        if st.button("Clear selection", key=f"tracker_clear_v12_{archived}", disabled=disabled or not selected, width="stretch"):
            _reset_tracker_selection(archived)
            st.rerun()


class _TrackerBulkFailure(RuntimeError):
    pass


def _dispatch_tracker_action(rows, selected_ids, action, *, archived, delete_session=None, delete_local_files=False):
    if not selected_ids or any(type(i) is not int or i <= 0 for i in selected_ids) or len(set(selected_ids)) != len(selected_ids):
        raise ValueError("Select one or more distinct tracked jobs.")
    visible = {int(row["tracked_job_id"]): row for row in rows}
    if any(i not in visible for i in selected_ids):
        raise ValueError("Tracker selection changed. Refresh and select again.")
    if action == "delete_session":
        if delete_session is None:
            raise ValueError("Session deletion is unavailable.")
        def verify(current, job_id):
            expected = visible[job_id]
            latest = current.get(job_id)
            app_id = expected.get("application_id")
            if (app_id is None or expected.get("source_type") != "application_session" or latest is None
                    or latest.get("application_id") != app_id or latest.get("source_type") != "application_session"):
                raise ValueError("Select only current session-linked jobs. Refresh and select again.")
            return int(app_id)
        def current_rows():
            return {int(r["tracked_job_id"]): r for r in list_application_tracking_rows(archived=archived)}
        current = current_rows()
        app_ids = [verify(current, i) for i in selected_ids]
        if len(set(app_ids)) != len(app_ids):
            raise ValueError("Duplicate Application Session identity.")
        completed = []
        messages = []
        for index, job_id in enumerate(selected_ids):
            try:
                app_id = verify(current_rows(), job_id)
                messages.append(delete_session(app_id, delete_local_files))
                completed.append(app_id)
            except Exception as exc:
                # Existing shared cleanup spans multiple stores and is not transactional.
                # Stop rather than silently continuing or retrying a possibly partial deletion.
                raise _TrackerBulkFailure(
                    f"Completed App IDs: {completed or 'none'}. Failed App #{app_ids[index]} "
                    f"(may be partially deleted): {type(exc).__name__}: {exc}. "
                    f"Not attempted: {app_ids[index+1:] or 'none'}. Inspect before retrying."
                ) from exc
        if len(completed) == 1:
            return messages[0]
        return f"Deleted {len(completed)} Application Sessions: " + ", ".join(f"#{i}" for i in completed) + ". " + ("App-owned file cleanup requested." if delete_local_files else "Local résumé files kept.")
    if delete_local_files:
        raise ValueError("Local file cleanup is only available for full session deletion.")
    count = manage_tracked_jobs(selected_ids, action=action, expected_archived=archived)
    verb = {"archive": "Archived", "restore": "Restored", "delete_manual": "Deleted"}[action]
    return f"{verb} {count} tracked job(s)."


def _render_tracker_management(rows, *, archived, disabled, delete_session, selected_ids=None):
    pending_key = f"tracker_pending_action_v12_{int(archived)}"
    if not rows or not selected_ids or disabled:
        st.session_state.pop(pending_key, None)
        if disabled and rows:
            st.info("Save Tracker changes before archiving, restoring or deleting jobs.")
        return
    visible = {int(r["tracked_job_id"]): r for r in rows}
    if not set(selected_ids).issubset(visible):
        st.error("Selection changed. Clear and select again.")
        return
    selected = [visible[i] for i in selected_ids]
    actions = {"restore" if archived else "archive": "Restore selected jobs" if archived else "Archive / remove from Tracker only"}
    if all(r.get("application_id") is None and r.get("source_type") == "manual" for r in selected):
        actions["delete_manual"] = "Permanently delete selected manual jobs"
    if delete_session is not None and all(r.get("application_id") is not None and r.get("source_type") == "application_session" for r in selected):
        actions["delete_session"] = "Permanently delete entire Application Sessions"
    identity = _tracker_rows_key(selected)
    key = f"{_tracker_editor_key(rows, archived)}_{identity}"
    st.subheader(f"Manage selected jobs ({len(selected)})")
    if len(actions) == 1:
        st.caption("Mixed manual and linked jobs can be archived/restored together. For permanent deletion, select one source type at a time.")
    # Separate explicit action buttons; selecting a row never opens a destructive confirmation.
    pending = st.session_state.get(pending_key)
    if not pending or pending[0] != key or pending[1] not in actions:
        st.session_state.pop(pending_key, None)
        pending = None
    cols = st.columns(len(actions))
    for col, choice in zip(cols, actions):
        with col:
            label = "Restore" if choice == "restore" else "Archive" if choice == "archive" else "Delete Selected"
            if st.button(f"{label} ({len(selected)})", key=key+"_choose_"+choice, width="stretch"):
                pending = (key, choice)
                st.session_state[pending_key] = pending
    if pending is None:
        return
    action = pending[1]
    if st.button("Cancel action", key=key+"_cancel"):
        st.session_state.pop(pending_key, None)
        st.rerun()
        return
    if action == "delete_session":
        st.warning("Permanent deletion removes the Application Sessions and associated saved records. Bulk cleanup stops on the first failure; it is not atomic.")
    elif action == "delete_manual":
        st.warning("Permanent deletion removes these manual jobs and their tracking history.")
    else:
        st.caption("Archive and restore preserve Application Sessions and tracking history.")
    with st.expander("Review exact selection", expanded=action.startswith("delete")):
        st.dataframe(pd.DataFrame([{"Tracker ID": r["tracked_job_id"], "Application ID": r.get("application_id"), "Company": r.get("company"), "Role": r.get("job_title"), "Status": status_label(r.get("status"))} for r in selected]), hide_index=True, width="stretch")
    with st.form(key+"_"+action, clear_on_submit=True):
        delete_files = st.checkbox("Also delete app-owned résumé and generated DOCX/PDF files", value=False) if action == "delete_session" else False
        confirmed = st.checkbox(f"I confirm this action for exactly {len(selected)} selected job(s).", value=False)
        submitted = st.form_submit_button(f"{actions[action]} ({len(selected)})", type="primary")
    if not submitted:
        return
    if not confirmed:
        st.warning("Confirm the action before continuing.")
        return
    try:
        message = _dispatch_tracker_action(rows, selected_ids, action, archived=archived, delete_session=delete_session, delete_local_files=delete_files)
    except ValueError as exc:
        st.error(str(exc))
        return
    except _TrackerBulkFailure as exc:
        st.session_state["tracker_management_error_v12"] = str(exc)
    else:
        st.session_state["application_tracker_flash"] = message
    st.session_state.pop(pending_key, None)
    _reset_tracker_selection(archived)
    st.rerun()




def render_application_tracker(*, delete_session: Callable[[int, bool], str] | None = None) -> None:
    st.header("Application Tracker")
    st.caption("Track real-world job applications independently from résumé preparation. SQLite remains the source of truth for the table, analytics, and Excel export.")
    flash = st.session_state.pop("application_tracker_flash", "")
    if flash:
        st.success(flash)
    error = st.session_state.pop("tracker_management_error_v12", "")
    if error:
        st.error(error)
    rows = list_application_tracking_rows()
    archived_rows = list_application_tracking_rows(archived=True)
    filters, proposed = _tracker_filter_controls()
    visible = _filter_tracker_rows(rows, **filters)
    visible_archived = _filter_tracker_rows(archived_rows, **filters)
    st.caption(f"Active: {len(visible)} of {len(rows)} · Archived: {len(visible_archived)} of {len(archived_rows)} · Filters apply to both tables.")
    tracker_tab, add_tab, analytics_tab, archive_tab = st.tabs(["Tracker", "Add Job / JD", "Analytics", "Archived"])
    with tracker_tab:
        analytics_preview, unsaved = _render_tracker_tab(visible, all_rows=rows, delete_session=delete_session, proposed_filters=proposed)
    with add_tab:
        if unsaved:
            st.info("Save Tracker changes before adding a job to avoid losing edits when the table changes.")
        else:
            _render_add_job_tab()
    with analytics_tab:
        _render_analytics_tab(rows, preview_frame=analytics_preview)
    with archive_tab:
        st.caption("Archived jobs retain history and are excluded from active analytics and Excel export.")
        _render_archived_tracker(visible_archived, disabled=unsaved, delete_session=delete_session)
