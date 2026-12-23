"""Application-specific progress, safe result hydration and completion feedback."""
import hashlib
import json
from pathlib import Path
import sqlite3
from datetime import datetime
from time import perf_counter, time

import streamlit as st

from database.phase9f_background_jobs import start_worker
from tailoring.phase9f_background import execute_tailoring, workspace_queue
from tailoring.ui_timing import PREFERENCES_KEY, ui_timing_event


@st.cache_resource
def resume_background_queue(workspace_path):
    """Reconcile the queue once when the server first renders its workspace."""
    queue = workspace_queue()
    if str(queue.workspace) != workspace_path:
        raise ValueError("Background workspace changed.")
    if queue.has_active_work():
        start_worker(queue, execute_tailoring)
    return True


def latest_job(application_id):
    started = perf_counter()
    job = workspace_queue().latest(application_id)
    ui_timing_event("background_tailoring_status", f"elapsed_seconds={perf_counter()-started:.3f}")
    return job


_WORKSPACE_KEYS = (
    "tailored_generation_id", "tailored_projects_result", "tailored_skills_result",
    "tailored_resume_fit_result", "tailored_resume_copy_path",
)


def _stable_session_value(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(key): _stable_session_value(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    if isinstance(value, (list, tuple)):
        return [_stable_session_value(item) for item in value]
    if isinstance(value, set):
        return sorted((_stable_session_value(item) for item in value), key=repr)
    return {"type": type(value).__name__}


def workspace_view_fingerprint(state, application_id):
    """Fingerprint the current editable result view without saving résumé text."""
    suffix = f"_{int(application_id)}"
    keys = [name + suffix for name in _WORKSPACE_KEYS]
    # Include app-scoped draft/editor/selection state that may represent an
    # unsaved edit. Widget state outside these names is not allowed to replace
    # an existing result unless the workspace view itself changed.
    keys.extend(sorted(str(key) for key in state.keys()
                       if suffix in str(key) and any(token in str(key).lower()
                                                     for token in ("edit", "override", "draft", "selected"))))
    projection = {key: _stable_session_value(state.get(key)) for key in sorted(set(keys)) if key in state}
    encoded = json.dumps(projection, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def remember_workspace_submission(state, application_id, job_id):
    """Remember a session-local clean-view baseline for guarded auto-hydration."""
    app_id = int(application_id)
    state[f"background_submission_view_{app_id}"] = {
        "job_id": str(job_id),
        "fingerprint": workspace_view_fingerprint(state, app_id),
        "generation_id": str(state.get(f"phase9e1_workspace_version_{app_id}") or
                              state.get(f"tailored_generation_id_{app_id}") or ""),
    }
    state.pop(f"background_hydration_attempted_{app_id}", None)


def _has_workspace_view(state, application_id):
    suffix = f"_{int(application_id)}"
    if any(name + suffix in state for name in _WORKSPACE_KEYS):
        return True
    return any(suffix in str(key) and any(token in str(key).lower()
                                           for token in ("edit", "override", "draft", "selected"))
               for key in state.keys())


def _may_auto_hydrate(state, application_id, job):
    app_id = int(application_id)
    baseline = state.get(f"background_submission_view_{app_id}") or {}
    same_session = baseline.get("job_id") == job.get("id")
    request = job.get("request") or {}
    if not same_session:
        durable_fingerprint = str(request.get("workspace_view_fingerprint") or "")
        if not durable_fingerprint:
            return False, "This result has no durable workspace baseline. Load it to attach it here."
        baseline = {
            "fingerprint": durable_fingerprint,
            "generation_id": str(request.get("baseline_generation_id") or request.get("generation_id") or ""),
        }
    selected_key = f"phase9e1_workspace_version_{app_id}"
    selected_now = str(state.get(selected_key) or state.get(f"tailored_generation_id_{app_id}") or "")
    baseline_generation = str(baseline.get("generation_id") or "")
    if baseline_generation and selected_now and selected_now != baseline_generation:
        return False, "A different résumé version is selected. It remains selected until you choose to load this result."
    if same_session or _has_workspace_view(state, app_id):
        if workspace_view_fingerprint(state, app_id) != baseline.get("fingerprint"):
            return False, "The workspace changed while this job ran. Review the saved result before loading it."
    elif not baseline.get("fingerprint"):
        return False, "The workspace changed while this job ran. Review the saved result before loading it."
    return True, ""


def _workspace_matches_saved_generation(state, application_id, generation):
    """Return whether the displayed application view is exactly a saved generation.

    Application navigation can restore the just-completed generation through the
    ordinary saved-session path before the background status card runs. In that
    case the result is already visible, but the submitting-session hydration
    marker is absent. Compare the restorable view with the authenticated saved
    generation before acknowledging it; never overwrite a view that differs.
    """
    generation_id = str((generation or {}).get("generation_id") or "")
    app_id = int(application_id)
    if not generation_id or str(
        state.get(f"phase9e1_workspace_version_{app_id}")
        or state.get(f"tailored_generation_id_{app_id}") or ""
    ) != generation_id:
        return False

    from tailoring.tailoring_generation_fingerprint import materialise_generation_for_display

    display = materialise_generation_for_display(generation)
    expected = {
        f"tailored_generation_id_{app_id}": generation_id,
        f"tailored_projects_result_{app_id}": display.get("projects"),
        f"tailored_skills_result_{app_id}": display.get("skills"),
        f"tailored_resume_fit_result_{app_id}": generation.get("fit_result"),
    }
    copy_path = str(generation.get("docx_path") or "").strip()
    if copy_path and Path(copy_path).is_file():
        expected[f"tailored_resume_copy_path_{app_id}"] = copy_path
    expected = {key: value for key, value in expected.items() if value is not None}
    return workspace_view_fingerprint(state, app_id) == workspace_view_fingerprint(expected, app_id)


def _adopt_already_restored_result(state, application_id, job):
    """Mark an exact, authenticated saved result as loaded without replacing it."""
    from tailoring.phase9f_background import load_completed_result

    app_id = int(application_id)
    result_id = str(job.get("result_generation_id") or "")
    selected_id = str(state.get(f"phase9e1_workspace_version_{app_id}")
                      or state.get(f"tailored_generation_id_{app_id}") or "")
    if not result_id or selected_id != result_id:
        return False
    generation = load_completed_result(app_id, job["id"])
    if not _workspace_matches_saved_generation(state, app_id, generation):
        return False
    state[f"background_loaded_{app_id}"] = {
        "job_id": job["id"],
        "generation_id": result_id,
        "kind": "generated" if (job.get("request") or {}).get("generate_only") else "fitted",
        "view_fingerprint": workspace_view_fingerprint(state, app_id),
    }
    state[f"background_workspace_selection_{app_id}"] = result_id
    return True


def _operation_name(job):
    return {
        "projects_skills": "Generate Projects + Skills",
        "fit_existing_draft": "Fit existing draft",
        "generate_fit": "Generate & Fit",
    }.get(job.get("operation"), "Tailoring")


def _completion_time_label(timestamp):
    try:
        return datetime.fromtimestamp(float(timestamp)).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    except (OverflowError, OSError, TypeError, ValueError):
        return "unavailable"


def _stage_plan(job):
    request = job.get("request") or {}
    if request.get("generate_only"):
        return ["Validate source and policy", "Generate Projects + Skills", "Save generated draft"]
    stages = ["Validate source and policy"]
    if not request.get("generation_id"):
        stages.append("Generate Projects + Skills")
    stages.extend(["Initial native fitting", "Achievement uniqueness and evidence checks"])
    fit_settings = request.get("fit_settings") or {}
    if fit_settings.get("joint_optimization_effort"):
        stages.append("Joint optimization and verification")
    if request.get("optimizer_mode"):
        stages.append("Automatic Best-of")
    stages.append("Publish selected result")
    return stages


def _render_stage_checklist(job):
    progress = job.get("progress") or {}
    completed = set(progress.get("completed_stages") or ())
    current = str(progress.get("message") or job.get("stage") or "Waiting for worker")
    pending = set(progress.get("pending_stages") or ())
    plan = _stage_plan(job)
    detail = current.lower()
    current_stage = None
    if "automatic best-of" in detail:
        current_stage = "Automatic Best-of"
    elif "joint optimization" in detail or "optimizer challenger" in detail:
        current_stage = "Joint optimization and verification"
    elif "achievement uniqueness" in detail:
        current_stage = "Achievement uniqueness and evidence checks"
    elif any(token in detail for token in ("native fitting", "warm-start", "portfolio comparison", "frozen source")):
        current_stage = "Initial native fitting"
    elif any(token in detail for token in ("project selection", "skills selection", "evidence pool", "projects + skills")):
        current_stage = "Generate Projects + Skills"
    elif "saved and ready" in detail:
        current_stage = "Publish selected result"
    elif "identities validated" in detail:
        current_stage = "Validate source and policy"
    if not completed and job.get("stage") in {"fitting", "best_of"}:
        completed.add("Validate source and policy")
        if "Generate Projects + Skills" in plan and job.get("stage") != "generating":
            completed.add("Generate Projects + Skills")
    with st.expander("Execution stages", expanded=job.get("ended") is None):
        for stage in plan:
            if stage in completed:
                st.markdown(f"✓ {stage}")
            elif stage == current_stage and job.get("ended") is None:
                st.markdown(f"⏳ {stage} — in progress")
            elif stage in pending:
                st.markdown(f"○ {stage}")
            else:
                st.markdown(f"· {stage}")
        st.caption(f"Current detail: {current}")


def _render_outcome(job):
    outcome = job.get("outcome") or {}
    if not outcome:
        st.caption("Detailed before-and-after comparison is unavailable for this execution.")
        return
    generation = outcome.get("generation") or {}
    changes = outcome.get("changes") or {}
    st.caption(
        f"Generation: {generation.get('reuse_status', 'not recorded')} · "
        f"new generation created: {generation.get('created', 'unknown')} · "
        f"result {str(job.get('result_generation_id') or '')[:8]}"
    )
    if changes:
        labels = (("projects", "Projects"), ("bullets", "Project bullets"), ("skills", "Skills"),
                  ("document", "Fitted document"), ("layout", "Layout"))
        st.write(" · ".join(f"{label}: {changes.get(key, 'not compared')}" for key, label in labels))
        score_changes = changes.get("scores") or {}
        if score_changes:
            pieces = []
            for name, pair in list(score_changes.items())[:8]:
                before, after = pair.get("before"), pair.get("after")
                delta = pair.get("delta")
                pieces.append(f"{name}: {before:g} → {after:g} ({delta:+g})")
            st.caption("Recorded score changes · " + " · ".join(pieces))
        elif changes.get("score_comparison") == "unchanged":
            st.caption("Recorded score values: unchanged.")
        else:
            st.caption("Score comparison unavailable; no score change is inferred.")
    if outcome.get("historical_best_retained") is True:
        st.info("Historical best-draft protection retained the incumbent fitted résumé.")
    best_of = outcome.get("automatic_best_of") or {}
    if best_of:
        st.caption(f"Automatic Best-of · {best_of.get('status', 'recorded')}"
                   + (f" · {best_of.get('reason')}" if best_of.get("reason") else ""))


def _render_job(application_id, restore, *, controls_blocked=None, poll=False):
    queue = workspace_queue()
    job = latest_job(application_id)
    if not job:
        return
    status = job["status"]
    active = job["ended"] is None
    if poll and not active:
        # Switch from the timed fragment to a static fragment once terminal.
        st.rerun(scope="app")
    if controls_blocked is not None and active != controls_blocked:
        st.rerun(scope="app")
    if active:
        start_worker(queue, execute_tailoring)
    submitted = float(job.get("submitted") or time())
    started = job.get("started")
    now = time()
    waited = max(0.0, (started or now) - submitted)
    elapsed = max(0.0, (job.get("ended") or now) - (started or submitted)) if started else 0.0
    operation = _operation_name(job)
    labels = {
        "queued": "Queued", "running": "Running", "cancellation_requested": "Cancellation requested",
        "cancelled": "Cancelled", "completed": "Completed", "failed": "Failed",
        "recovery_required": "Recovery required", "interrupted": "Interrupted",
    }
    with st.container(border=True):
        st.markdown(f"**{operation} · {labels.get(status, status.replace('_', ' ').title())}**")
        st.caption(f"Background tailoring · App {application_id} · {labels.get(status, status.title())} · "
                   f"{str(job.get('stage') or 'queued').replace('_', ' ')} · {elapsed:.1f}s")
        details = [f"Stage: {str(job.get('stage') or 'queued').replace('_', ' ')}"]
        if status == "queued":
            details.append(f"Queue position: {job.get('queue_position') or 'unknown'}")
            details.append(f"Waiting: {waited:.1f}s")
        elif started is not None:
            details.extend((f"Queue wait: {waited:.1f}s", f"Execution: {elapsed:.1f}s"))
        st.caption(" · ".join(details))
        progress = job.get("progress") or {}
        if progress.get("message"):
            st.info(progress["message"])
        if job.get("stage_seconds"):
            try:
                seconds = json.loads(job["stage_seconds"])
                st.caption("Completed stage time: " + " · ".join(
                    f"{str(name).replace('_', ' ')} {float(value):.1f}s" for name, value in seconds.items()
                ))
            except (TypeError, ValueError):
                pass
        metrics = progress.get("metrics") or {}
        if metrics:
            visible = [(name, value) for name, value in metrics.items()
                       if isinstance(value, (int, float, bool))]
            if visible:
                columns = st.columns(min(4, len(visible)))
                for column, (name, value) in zip(columns, visible):
                    column.metric(name.replace("_", " ").title(), value)
        _render_stage_checklist(job)
        if job.get("partial_usage"):
            try:
                usage = json.loads(job["partial_usage"])
                st.caption(f"Recorded provider calls: {usage.get('call_count', 'unavailable')}")
            except (TypeError, ValueError):
                st.caption("Provider-use summary is unavailable.")
        if status == "cancellation_requested":
            st.warning("Cancellation requested. The worker will stop at its next safe boundary.")
        if status in ("queued", "running"):
            label = "Cancel queued execution" if status == "queued" else "Cancel execution"
            if st.button(label, key=f"background_cancel_{job['id']}"):
                queue.cancel(application_id, job["id"])
                st.rerun(scope="app")
        elif status == "completed" and job.get("result_generation_id"):
            request = job.get("request") or {}
            generated_only = bool(request.get("generate_only"))
            ready = "generated Projects + Skills draft" if generated_only else "fitted résumé"
            st.success(f"Completed — {ready} is ready. Result generation {job['result_generation_id'][:8]}.")
            st.caption(f"Completed at {_completion_time_label(job.get('ended'))}.")
            _render_outcome(job)
            loaded = st.session_state.get(f"background_loaded_{application_id}") or {}
            same_loaded_result = (loaded.get("job_id") == job["id"] and
                                  loaded.get("generation_id") == job.get("result_generation_id") and
                                  st.session_state.get(f"tailored_generation_id_{application_id}") == job.get("result_generation_id"))
            already_selected = (not same_loaded_result and
                                str(st.session_state.get(f"phase9e1_workspace_version_{application_id}")
                                    or st.session_state.get(f"tailored_generation_id_{application_id}") or "")
                                == str(job.get("result_generation_id") or ""))
            selected_result_error = None
            adoption_key = f"background_adoption_attempted_{application_id}"
            if already_selected and st.session_state.get(adoption_key) != job["id"]:
                st.session_state[adoption_key] = job["id"]
                from tailoring.phase9f_background import BackgroundResultUnavailable
                try:
                    _adopt_already_restored_result(st.session_state, application_id, job)
                except BackgroundResultUnavailable as exc:
                    selected_result_error = str(exc)
                loaded = st.session_state.get(f"background_loaded_{application_id}") or {}
                same_loaded_result = (loaded.get("job_id") == job["id"] and
                                      loaded.get("generation_id") == job.get("result_generation_id") and
                                      st.session_state.get(f"tailored_generation_id_{application_id}") == job.get("result_generation_id"))
            loaded_fingerprint = loaded.get("view_fingerprint")
            view_matches_result = bool(same_loaded_result and loaded_fingerprint and
                                       loaded_fingerprint == workspace_view_fingerprint(
                                           st.session_state, application_id))
            attached = same_loaded_result and view_matches_result
            if attached:
                st.success("Completed — result loaded in this Application Session and up to date.")
            else:
                if selected_result_error:
                    st.warning(f"Completed — result unavailable: {selected_result_error}")
                if same_loaded_result:
                    st.warning("The saved result is selected, but this workspace has changed since it was loaded. "
                               "Your current edits are preserved until you explicitly reload the saved result.")
                auto_key = f"background_hydration_attempted_{application_id}"
                if not same_loaded_result and st.session_state.get(auto_key) != job["id"]:
                    allowed, reason = _may_auto_hydrate(st.session_state, application_id, job)
                    if allowed:
                        st.session_state[auto_key] = job["id"]
                        from tailoring.phase9f_background import BackgroundResultUnavailable, restore_completed_result
                        try:
                            restore_completed_result(st, application_id, job["id"], restore)
                        except BackgroundResultUnavailable as exc:
                            st.warning(f"Completed — result unavailable: {exc}")
                        else:
                            st.session_state.pop(f"background_submission_view_{application_id}", None)
                            st.rerun(scope="app")
                    else:
                        st.info("Completed — result is saved. " + reason)
                else:
                    st.caption("Completed — saved result is available; this workspace was not changed automatically.")
                load_label = "Reload saved background result" if same_loaded_result else "Load background result"
                if st.button(load_label, key=f"background_load_{job['id']}"):
                    from tailoring.phase9f_background import BackgroundResultUnavailable, restore_completed_result
                    try:
                        restore_completed_result(st, application_id, job["id"], restore)
                    except BackgroundResultUnavailable as exc:
                        st.warning(f"Completed — result unavailable: {exc}")
                    else:
                        st.session_state.pop(f"background_submission_view_{application_id}", None)
                        st.session_state[auto_key] = job["id"]
                        st.rerun(scope="app")
        elif status == "completed":
            reason = str(job.get("error_code") or "No final generation identity was recorded.")
            st.warning(f"Completed — result unavailable: {reason}")
            st.caption(f"Completed at {_completion_time_label(job.get('ended'))}. "
                       "The execution status is complete, but no saved result can be attached.")
        elif status == "cancelled":
            st.warning("The execution was cancelled. The previously displayed result is unchanged.")
        elif status in ("failed", "recovery_required", "interrupted"):
            failure = job.get("failure")
            if failure:
                dependencies = failure.get("changed_dependencies")
                st.error(str(failure.get("message") or "The background execution failed.")
                         + (f" Changed dependencies: {dependencies}." if dependencies else ""))
                if st.session_state.get(PREFERENCES_KEY, {}).get("enabled"):
                    st.download_button("Download sanitized background failure",
                                       json.dumps(failure, indent=2), "background-failure.json",
                                       "application/json", on_click="ignore", key=f"background_failure_{job['id']}")
            else:
                st.error(f"Background execution {labels.get(status, status.lower())}. "
                         "The previous résumé result was preserved; this attempt has no saved traceback.")
        if active:
            st.caption("Progress updates automatically while this Application Session is visible.")


@st.fragment(run_every=1.0, key="phase9f-background-status-poll")
def _polling_background_status(application_id, restore, controls_blocked=None):
    _render_job(application_id, restore, controls_blocked=controls_blocked, poll=True)


@st.fragment(key="phase9f-background-status-static")
def _static_background_status(application_id, restore, controls_blocked=None):
    _render_job(application_id, restore, controls_blocked=controls_blocked, poll=False)


def render_background_status(application_id, restore, *, controls_blocked=None):
    """Choose a one-second polling fragment only while this app has active work."""
    try:
        job = latest_job(application_id)
        if job and job.get("ended") is None:
            _polling_background_status(application_id, restore, controls_blocked)
        else:
            _static_background_status(application_id, restore, controls_blocked)
    except (ValueError, RuntimeError, sqlite3.Error) as exc:
        st.warning(f"Background tailoring status is unavailable ({type(exc).__name__}).")
