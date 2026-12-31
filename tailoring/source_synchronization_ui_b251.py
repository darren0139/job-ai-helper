"""B2.51 source synchronization panel for existing Application Sessions."""
from __future__ import annotations

from database.source_synchronization_b251 import (
    preview_source_synchronization,
    synchronize_evidence_sources,
    synchronize_current_master,
)


def render_source_synchronization(st, *, application_id: int) -> None:
    preview = preview_source_synchronization(int(application_id))
    is_changed = bool(preview.get("changes")
                      or preview.get("master_update")
                      or preview.get("blueprint_update"))
    with st.expander("Source synchronization (B2.51)", expanded=is_changed):
        st.caption(
            "Compare the Evidence Library with the active frozen tailoring execution. "
            "Synchronizing creates a new working revision; older DOCX/PDF "
            "generations, approvals, and evidence snapshots are not overwritten."
        )
        if preview.get("master_update"):
            st.warning(
                "A newer Master Résumé exists. It is not automatically substituted "
                "for the historical confirmed Base."
            )
            if preview.get("bound_source_type") == "base_resume":
                master_approval = st.checkbox(
                    "Reconfirm this session using the newest Master Résumé",
                    key=f"b251_master_approval_{int(application_id)}",
                    value=False,
                )
                if st.button(
                    "Synchronize Master Résumé",
                    key=f"b251_master_sync_{int(application_id)}",
                    disabled=not master_approval,
                ):
                    try:
                        synchronize_current_master(
                            int(application_id), preview=preview,
                            explicitly_confirmed=True,
                        )
                        from database.db_manager import get_application_by_id
                        saved = get_application_by_id(int(application_id))
                        if saved and isinstance(saved.get("report"), dict):
                            st.session_state["latest_report"] = saved["report"]
                        st.success("New Master source revision created; historical documents preserved.")
                        st.rerun()
                    except (ValueError, RuntimeError, KeyError) as exc:
                        st.error("Master synchronization refused: " + str(exc))
            else:
                st.caption(
                    "This session uses a Blueprint rather than the Master. "
                    "Review Step 3 to explicitly select an appropriate new Base."
                )
        if preview.get("blueprint_update"):
            st.warning(
                "The selected Blueprint version is no longer active. "
                "Review Step 3 and explicitly bind a current source."
            )
        changes = preview.get("changes") or []
        if changes:
            st.write("**Evidence Library changes**")
            st.table([
                {"ID": item["id"], "Project": item["title"],
                 "Change": item["change"]}
                for item in changes
            ])
        if preview.get("status") == "current" and not is_changed:
            st.success("The current working Evidence Library snapshot is up to date.")
        elif not changes:
            st.info(preview.get("reason") or
                    "No frozen comparison snapshot is available.")
        else:
            st.info(preview.get("reason") or
                    "Review the source changes before proceeding.")

        if preview.get("can_sync"):
            confirm = st.checkbox(
                "Create a new current working revision with these evidence changes",
                key=f"b251_confirm_{int(application_id)}",
                value=False,
            )
            if st.button(
                "Synchronize Evidence Library",
                key=f"b251_sync_{int(application_id)}",
                disabled=not confirm,
                type="primary",
            ):
                try:
                    result = synchronize_evidence_sources(
                        int(application_id),
                        preview=preview,
                        explicitly_confirmed=True,
                    )
                    from database.db_manager import get_application_by_id
                    saved = get_application_by_id(int(application_id))
                    if saved and isinstance(saved.get("report"), dict):
                        st.session_state["latest_report"] = saved["report"]
                    st.success(
                        "Source synchronization created a new confirmation and "
                        "fresh evidence execution. Historical generations are unchanged."
                    )
                    st.rerun()
                except (ValueError, RuntimeError, KeyError) as exc:
                    st.error(
                        "Source synchronization was not completed: " + str(exc)
                    )
                    st.info(
                        "No existing generation was overwritten. Reload the "
                        "session and review source status before trying again."
                    )
