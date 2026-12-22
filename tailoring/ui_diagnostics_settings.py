"""Application Settings controls for the existing UI diagnostic spans."""

import os

from tailoring import ui_timing


_FIELDS = {
    "enabled": ("debug_diagnostics_enabled", False),
    "timing": ("debug_diagnostics_timing", False),
    "profile": ("debug_diagnostics_profile", None),
    "file": ("debug_diagnostics_file", False),
    "show_resume": ("debug_diagnostics_resume", False),
}


def render_debug_diagnostics(st):
    """Return the master and display-only extracted text preferences."""
    state = st.session_state
    preferences = state.get(ui_timing.PREFERENCES_KEY, {})
    for field, (key, default) in _FIELDS.items():
        state.setdefault(key, preferences.get(field, default))

    def save_preferences():
        old = state.get(ui_timing.PREFERENCES_KEY, {})
        updated = {field: state[key] for field, (key, _) in _FIELDS.items()}
        if any(updated[field] != old.get(field) for field in ("enabled", "profile")):
            state.pop(ui_timing.PROFILE_USED_KEY, None)
        if updated["file"] != old.get("file"):
            state.pop(ui_timing.LOG_ERROR_KEY, None)
        state[ui_timing.PREFERENCES_KEY] = updated

    with st.expander("Debug & Diagnostics"):
        enabled = st.toggle("Enable debugging", key=_FIELDS["enabled"][0], on_change=save_preferences)
        st.toggle("UI performance timing", key=_FIELDS["timing"][0], disabled=not enabled,
                  on_change=save_preferences, help="Write elapsed times to the Streamlit terminal.")
        st.selectbox("Profiling target", [None, *ui_timing.PROFILE_TARGETS],
                     format_func=lambda stage: ui_timing.PROFILE_TARGETS.get(stage, "Off"),
                     key=_FIELDS["profile"][0], disabled=not enabled, on_change=save_preferences,
                     help="Search for a stage. Capture one invocation, independently of broad timing.")
        st.toggle("Record a local diagnostic log", key=_FIELDS["file"][0], disabled=not enabled,
                  on_change=save_preferences, help="Keep a temporary log for this session, up to 256 KiB.")
        show_resume = st.checkbox("Show debug resume text", key=_FIELDS["show_resume"][0], disabled=not enabled,
                                  on_change=save_preferences,
                                  help="Shows extracted résumé text on screen for parsing checks. It is excluded from the log.")
        timing, target, file_logging = ui_timing.effective_diagnostics(preferences)
        timing_source = f"Environment · {ui_timing.TIMING_ENV}" if ui_timing.TIMING_ENV in os.environ else "UI settings"
        profile_source = f"Environment · {ui_timing.PROFILE_ENV}" if ui_timing.PROFILE_ENV in os.environ else "UI settings"
        st.caption(f"Effective performance timing · {'On' if timing else 'Off'} · {timing_source}")
        target_label = ui_timing.PROFILE_TARGETS.get(target, "Environment-selected stage") if target else "Off"
        consumed = bool(target and state.get(ui_timing.PROFILE_USED_KEY) == target)
        profile_state = " (capture complete)" if consumed else " (armed)" if target else ""
        st.caption(f"Effective profiling · {target_label}{profile_state} · {profile_source}")
        st.caption(f"Effective local file logging · {'On' if file_logging else 'Off'} · UI settings")
        if consumed:
            st.button("Arm profiling again", on_click=lambda: state.pop(ui_timing.PROFILE_USED_KEY, None))
        if state.get(ui_timing.LOG_ERROR_KEY):
            st.caption("Local log unavailable. Terminal output remains available.")
        # Prepare a bounded snapshot only on demand, and discard it on clear.
        if st.button("Prepare diagnostic log download", disabled=ui_timing.LOG_KEY not in state):
            state["_ui_diagnostic_download"] = ui_timing.read_diagnostic_log(state)
        saved = state.get("_ui_diagnostic_download")
        if saved:
            st.download_button("Download diagnostic log", saved, "ui-diagnostics.log", "text/plain", on_click="ignore")

        def clear():
            ui_timing.clear_diagnostic_log(state)
            state.pop("_ui_diagnostic_download", None)

        st.button("Clear diagnostic log", on_click=clear, help="Clears the session file and prepared download.",
                  disabled=ui_timing.LOG_KEY not in state and not saved and not state.get(ui_timing.LOG_ERROR_KEY))
        st.caption("Startup tracing before settings are available uses environment variables. Existing cache diagnostics are separate.")
    return bool(enabled), bool(enabled and show_resume)
