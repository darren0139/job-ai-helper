"""Streamlit display and handoff controls for browser JD captures."""

from __future__ import annotations

import json

import streamlit as st

from browser_integration.streamlit_runtime import (
    ensure_streamlit_browser_bridge,
    rotate_streamlit_browser_bridge_token,
)
from browser_integration.tailor_resume_handoff import (
    apply_browser_capture_tailor_resume_handoff,
)
from database.browser_capture_manager import (
    clear_pending_browser_job_captures,
    list_browser_job_captures,
)
from job_discovery.browser_capture_ingest import (
    ingest_browser_capture_to_job_finder,
)


def _capture_label(item: dict) -> str:
    title = str(item.get("job_title") or "Untitled job").strip()
    company = str(item.get("company") or "Unknown company").strip()
    return f"#{item.get('id')} — {title} — {company}"


def _capture_mode(item: dict) -> str:
    value = str(item.get("capture_mode") or "automatic").strip().casefold()
    return value or "automatic"


def _saved_capture_payload(item: dict) -> dict:
    try:
        value = json.loads(str(item.get("payload_json") or "{}"))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _render_browser_bridge_status() -> None:
    st.subheader("Browser Integration")
    resource = ensure_streamlit_browser_bridge()

    if not resource.running or resource.runtime is None:
        st.error(resource.error or "Local browser bridge is not running.")
        st.caption(
            "If the bridge port is occupied or reserved by Windows, stop any old "
            "manual bridge or set JOB_AI_HELPER_BROWSER_BRIDGE_PORT to a free port "
            "before restarting Streamlit. Use the same URL in the browser extension."
        )
        return

    runtime = resource.runtime
    st.success("Local browser bridge is running automatically.")
    status_col, address_col = st.columns(2)
    status_col.write("**Status:** running")
    address_col.write(f"**Bridge:** {runtime.url}")

    with st.expander("Extension pairing", expanded=False):
        st.caption(
            "Pair once by copying this local token into the Job AI Helper "
            "browser extension. The token remains stable across Streamlit "
            "restarts. Chrome, Edge, and Firefox store their pairing separately."
        )
        st.code(runtime.token)
        st.warning(
            "Regenerating the token disconnects the currently paired extension "
            "until the new token is pasted into it."
        )
        if st.button(
            "Regenerate pairing token",
            key="browser_bridge_rotate_pairing_token",
        ):
            try:
                rotate_streamlit_browser_bridge_token()
            except Exception as exc:
                st.error(f"Could not regenerate the pairing token: {exc}")
            else:
                st.success("Pairing token regenerated.")
                st.rerun()


def render_browser_capture_inbox() -> None:
    _render_browser_bridge_status()

    st.subheader("Browser JD Queue")
    st.caption(
        "Single-tab and batch browser captures land here as pending source "
        "artifacts. Batch capture itself makes no model calls; analysis still "
        "happens explicitly through the existing Tailor Resume workflow."
    )

    st.button(
        "Refresh Browser JD Queue",
        key="browser_jd_queue_refresh",
        help=(
            "Reload this Streamlit page so captures written by the browser "
            "extension appear immediately."
        ),
    )

    captures = list_browser_job_captures(limit=20, status="pending")

    if captures:
        with st.expander("Queue maintenance", expanded=False):
            st.caption(
                "Clear pending captures from this queue without deleting their "
                "local audit/history rows. Cleared rows are retained with status "
                "'cleared'. New captures will continue using new database IDs."
            )
            clear_confirmed = st.checkbox(
                "I understand this will clear every pending browser capture.",
                key="browser_jd_clear_pending_queue_confirm",
            )
            if st.button(
                "Clear pending queue",
                disabled=not clear_confirmed,
                key="browser_jd_clear_pending_queue",
            ):
                cleared_count = clear_pending_browser_job_captures()
                st.session_state.pop(
                    "browser_jd_capture_inbox_selection",
                    None,
                )
                st.success(
                    f"Cleared {cleared_count} pending browser capture(s)."
                )
                st.rerun()
    if not captures:
        st.info(
            "No browser JD captures yet. Extract a job page with the Job AI "
            "Helper browser extension, then choose 'Save JD to Job AI Helper'."
        )
        return

    queue_rows = [
        {
            "ID": int(item["id"]),
            "Job": str(item.get("job_title") or "Untitled job"),
            "Company": str(item.get("company") or "Unknown company"),
            "Site": str(item.get("source_host") or ""),
            "Mode": (
                "Manual selection"
                if _capture_mode(item) == "user_selection"
                else "Automatic"
            ),
            "Extraction": str(item.get("extraction_strategy") or "unknown"),
            "Captured": str(
                item.get("captured_at")
                or item.get("last_received_at")
                or ""
            ),
        }
        for item in captures
    ]
    st.dataframe(
        queue_rows,
        width="stretch",
        hide_index=True,
    )
    st.caption(
        f"{len(captures)} pending browser capture(s). Choose one below when "
        "you are ready to analyze/tailor it."
    )

    by_id = {int(item["id"]): item for item in captures}
    selected_id = st.selectbox(
        "Captured job",
        options=list(by_id),
        format_func=lambda capture_id: _capture_label(by_id[capture_id]),
        key="browser_jd_capture_inbox_selection",
    )
    item = by_id[int(selected_id)]

    col1, col2 = st.columns(2)
    with col1:
        st.write(f"**Status:** {item.get('status') or 'pending'}")
        st.write(
            f"**Extraction:** {item.get('extraction_strategy') or 'unknown'}"
        )
    with col2:
        st.write(
            f"**Captured:** {item.get('captured_at') or item.get('last_received_at') or ''}"
        )
        st.write(
            f"**Site adapter:** {item.get('site_adapter') or 'generic'}"
        )

    source_url = str(item.get("source_url") or "").strip()
    if source_url:
        st.write(f"**Source URL:** {source_url}")

    capture_mode = _capture_mode(item)
    if capture_mode == "user_selection":
        st.warning(
            "Manual selection: this capture is withheld from automatic Job Finder indexing. "
            "Use it in Tailor Resume as an explicit analysis override, "
            "or deliberately promote it below for supported sources."
        )
        site_adapter = str(item.get("site_adapter") or "").strip().casefold()
        if site_adapter in {"fastjobs", "workjio"}:
            if st.button(
                "Promote selection to Job Finder",
                key=f"browser_jd_promote_selection_{selected_id}",
            ):
                payload = _saved_capture_payload(item)
                if not payload:
                    st.error("Stored browser capture payload could not be read.")
                else:
                    receipt = ingest_browser_capture_to_job_finder(
                        payload,
                        item,
                        allow_user_selection=True,
                    )
                    if receipt.get("status") == "indexed":
                        st.success(
                            "Manual selection promoted to Job Finder by explicit action."
                        )
                        st.json(receipt)
                    else:
                        st.warning(
                            "Manual selection was not promoted to Job Finder."
                        )
                        st.json(receipt)
        else:
            st.caption(
                "This source has no automatic Job Finder promotion path; the "
                "manual selection remains a Browser JD Queue/Tailor Resume artifact."
            )

    st.text_area(
        "Clean JD text",
        value=str(item.get("jd_text") or ""),
        height=340,
        key=f"browser_jd_clean_text_{selected_id}",
        disabled=True,
    )

    st.button(
        "Use in Tailor Resume",
        type="primary",
        width="stretch",
        key=f"browser_jd_use_in_tailor_resume_{selected_id}",
        on_click=apply_browser_capture_tailor_resume_handoff,
        args=(st.session_state, int(selected_id)),
    )
    st.caption(
        "This switches Tailor Resume to the browser-capture source and preselects "
        "this exact capture. It does not call a model or create an application session."
    )

    posting_notes_json = str(item.get("posting_notes_json") or "").strip()
    if posting_notes_json and posting_notes_json != "[]":
        with st.expander("Posting/application notes excluded from JD matching"):
            st.code(posting_notes_json, language="json")

    tracking_tags_json = str(
        item.get("discarded_tracking_tags_json") or ""
    ).strip()
    if tracking_tags_json and tracking_tags_json != "[]":
        with st.expander("Discarded recruiting/tracking tags"):
            st.code(tracking_tags_json, language="json")

    raw_page = str(item.get("raw_page_text") or "")
    if raw_page:
        with st.expander("Raw browser page capture"):
            st.text_area(
                "Raw visible text",
                value=raw_page,
                height=260,
                key=f"browser_jd_raw_text_{selected_id}",
                disabled=True,
            )
