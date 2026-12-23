"""B2.30a.3: presentation-only Phase 8 version selection and labels."""

from collections.abc import Mapping

VERSION = "b230a3-phase8-version-selection-v1"


def selection_state(previous, eligible_ids, preferred_id="", approved_id=""):
    """Follow a changed eligible preferred target; otherwise retain inspection.

    A missing preferred target is not evidence that the newest row is active.
    No database or workspace generation is changed by inspecting a version.
    """
    ids = tuple(str(x) for x in eligible_ids)
    preferred = str(preferred_id or "")
    approved = str(approved_id or "")
    target = preferred if preferred in ids else approved if approved in ids else ""
    previous = previous if isinstance(previous, Mapping) else {}
    old = previous.get("selected")
    if target and previous.get("target") != target:
        selected = target
    elif old in ids:
        selected = old
    else:
        selected = target or (ids[0] if ids else "")
    return {"target": target, "selected": selected}


def record_selection(session, state_key, widget_key, eligible_ids):
    """Callback runs before the next render, not after widget creation."""
    state = session.get(state_key)
    value = session.get(widget_key)
    if isinstance(state, Mapping) and value in eligible_ids:
        session[state_key] = {**state, "selected": value}


def return_to_preferred(session, state_key, target):
    state = session.get(state_key)
    if isinstance(state, Mapping) and state.get("target") == target:
        session[state_key] = {**state, "selected": target}


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def saved_fit_labels(state):
    """Use immutable generation fit settings, never the live UI controls."""
    settings = _mapping(state.get("generation_settings"))
    lifecycle = _mapping(settings.get("phase9f_f_normal_lifecycle"))
    fit = _mapping(lifecycle.get("fit"))
    saved = _mapping(fit.get("settings"))
    if not saved:
        return ("Not recorded", "Not recorded", "Not recorded")
    effort = saved.get("joint_optimization_effort", "fast")
    effort_label = {"fast": "Fast", "balanced": "Balanced", "thorough": "Thorough",
                    "extended": "Extended", "custom": "Custom"}.get(effort, "Not recorded")
    mode = saved.get("joint_screening_mode")
    if effort in ("extended", "custom") or mode == "complete":
        screening = "Complete pool"
    elif effort in ("balanced", "thorough") and mode in (None, "shortlist"):
        screening = "Saved shortlist"
    elif effort == "fast":
        screening = "Not applicable"
    else:
        screening = "Not recorded"
    skills = {"balanced": "Balanced", "preserve_supported": "Preserve all supported",
              "full_pool_optimized": "Full-pool optimized", "jd_focused": "JD-focused", "manual": "Manual", "legacy": "Keep generated selection (legacy)"}
    return effort_label, screening, skills.get(saved.get("adaptive_skills_mode"), "Not recorded")


def receipt_is_selected(receipt, generation_id):
    return (isinstance(receipt, Mapping) and bool(generation_id)
            and str(receipt.get("generation_id") or "") == str(generation_id))
