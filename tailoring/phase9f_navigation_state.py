"""Session-only editable preferences, independent of Streamlit widget cleanup.

These values are never analysis, confirmation, generation or approval authority.
Consumers must still validate current input/ranking/source fingerprints.
"""
from __future__ import annotations

from typing import Any, Callable
from pathlib import Path

STATE_KEY = "phase9f_navigation_preferences"
MAX_PREFERENCES = 64
WORKSPACE_KEY = "_phase9f_navigation_workspace"


def workspace_identity(database):
    path = Path(database).resolve()
    try:
        stat = path.stat()
        return str(path), stat.st_dev, stat.st_ino
    except OSError:
        return str(path), None, None


def bind_workspace_view(state, database):
    identity = workspace_identity(database)
    previous = state.get(WORKSPACE_KEY)
    state[WORKSPACE_KEY] = identity
    if previous is not None and previous != identity:
        state.pop(STATE_KEY, None)
        for key in list(state):
            if key.startswith(("phase8_inspection_", "phase8_generation_", "app_cache_", "cache_entries_")):
                state.pop(key, None)
        return True
    return False


def application_view(state, application_id, *, workspace=None):
    """Return the saved display settings for an application, separate from widget state."""
    preferences = state.setdefault(STATE_KEY, {})
    identity = workspace if workspace is not None else state.get(WORKSPACE_KEY)
    key = f"_application_view:{identity!r}:{application_id}"
    record = preferences.pop(key, {"value": {}})
    preferences[key] = record
    while len(preferences) > MAX_PREFERENCES:
        preferences.pop(next(iter(preferences)))
    return record["value"]


def view_expander(st, application_id, label, *, key, preference, workspace=None):
    view = application_view(st.session_state, application_id, workspace=workspace)
    panel = st.expander(label, key=key, expanded=view.get(preference, preference == "cache_summary"), on_change="rerun")
    if panel.open and not view.get(preference, preference == "cache_summary") and preference in ("cache_summary", "score_results", "verification_results"):
        view["last_section"] = {
            "cache_summary": "execution-cache",
            "score_results": "saved-results",
            "verification_results": "verify-resume",
        }[preference]
    view[preference] = bool(panel.open)
    return panel


def view_tabs(st, application_id, labels, *, key, preference):
    view = application_view(st.session_state, application_id)
    selected = view.get(preference)
    tabs = st.tabs(labels, default=selected if selected in labels else labels[0],
                   key=key, on_change="rerun")
    view[preference] = next((label for label, tab in zip(labels, tabs) if tab.open), labels[0])
    if selected is not None and selected != view[preference]:
        view["last_section"] = "fitting-and-saved-results"
    return tabs


def _remember(state: Any, key: str, scope: str, identity: Callable | None) -> None:
    value = state.get(key)
    token = identity(value) if identity is not None and value is not None else value
    preferences = dict(state.get(STATE_KEY) or {})
    preferences.pop(key, None)
    preferences[key] = {"scope": scope, "value": token}
    while len(preferences) > MAX_PREFERENCES:
        preferences.pop(next(iter(preferences)))
    state[STATE_KEY] = preferences


def navigation_selectbox(st: Any, label: str, options: Any, *, key: str,
                         scope: str = "", identity: Callable | None = None,
                         **kwargs: Any) -> Any:
    """Restore an available identity using fresh option records, never old rows."""
    options = list(options)
    state = st.session_state
    remembered = (state.get(STATE_KEY) or {}).get(key, {})
    token_of = identity or (lambda value: value)
    has_preference = key in state or (
        remembered.get("scope") == scope and "value" in remembered
    )
    if key in state:
        current = state[key]
        token = token_of(current) if current is not None else None
    elif remembered.get("scope") == scope:
        token = remembered.get("value")
    else:
        token = None
    matches = [value for value in options if token_of(value) == token] if has_preference else []
    # Scope changes invalidate a live widget as well as its durable preference.
    scope_changed = bool(remembered and remembered.get("scope") != scope)
    if matches and not scope_changed:
        state[key] = matches[0]
    elif key in state:
        del state[key]
    # Streamlit rejects a second widget default when the selected value was
    # already restored into Session State. Keep the caller's index only on
    # genuinely fresh/unset widgets (including invalidated ranking scopes).
    kwargs = dict(kwargs)
    if key in state:
        kwargs.pop("index", None)
    selected = st.selectbox(
        label, options, key=key, on_change=_remember,
        args=(state, key, scope, identity), **kwargs,
    )
    _remember(state, key, scope, identity)
    return selected


def navigation_text(st: Any, label: str, *, key: str, scope: str = "",
                    multiline: bool = False, **kwargs: Any) -> str:
    state = st.session_state
    remembered = (state.get(STATE_KEY) or {}).get(key, {})
    if key not in state and remembered.get("scope") == scope:
        if isinstance(remembered.get("value"), str):
            state[key] = remembered["value"]
    if key in state:
        kwargs.pop("value", None)
    widget = st.text_area if multiline else st.text_input
    value = widget(label, key=key, on_change=_remember,
                   args=(state, key, scope, None), **kwargs)
    _remember(state, key, scope, None)
    return value


def navigation_checkbox(st: Any, label: str, *, key: str, **kwargs: Any) -> bool:
    """Only for harmless view preferences, never confirmations/acknowledgments."""
    state = st.session_state
    remembered = (state.get(STATE_KEY) or {}).get(key, {})
    if key not in state and isinstance(remembered.get("value"), bool):
        state[key] = remembered["value"]
    if key in state:
        kwargs.pop("value", None)
    value = st.checkbox(label, key=key, on_change=_remember,
                        args=(state, key, "", None), **kwargs)
    _remember(state, key, "", None)
    return value
