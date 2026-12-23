"""Headless adapters for the existing Phase 9F tailoring entry points."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from time import perf_counter

from database import phase9f_tailoring_execution_manager as manager
from database.phase9f_background_jobs import BackgroundFailure, BackgroundJobs, BackgroundJobStopped, start_worker
from tailoring.evidence_intelligence_cache import CACHE_PATH, workspace_profile_identity
from tailoring.evidence_cache_lifecycle import DEFAULTS, enabled, load_settings, native_enabled, workspace_enabled
from tailoring.fit_execution_control import FitInterrupted
from tailoring.ui_timing import ui_timing_event


def workspace_queue():
    return BackgroundJobs(manager.base_manager.DB_PATH)


def load_completed_result(application_id, job_id):
    queue = workspace_queue()
    request, generation_id = queue.completed_request(application_id, job_id)
    if request is None:
        raise BackgroundResultUnavailable("This completed result is no longer available.")
    try:
        current = _context(queue, application_id)
    except (ValueError, RuntimeError) as exc:
        raise BackgroundResultUnavailable(
            "The current workspace context could not be validated. Inspect the saved draft in Résumé Workspace."
        ) from exc
    # Execution-only settings govern running a job. Changing them must not prevent
    # viewing an already saved result. Source and policy identities still apply.
    identities = ("profile", "execution_id", "execution_fingerprint", "live_fingerprint",
                  "scoring_policy", "render_policy")
    if any(current.get(key) != request["context"].get(key) for key in identities):
        raise BackgroundResultUnavailable("The source or policy changed. Open the saved draft in Résumé Workspace.")
    execution = manager.get_phase9f_tailoring_execution(application_id)
    generation = manager.get_tailoring_generation(application_id, generation_id)
    if not generation or generation.get("application_id") != application_id or generation.get("generation_id") != generation_id or not manager._normal_generation_matches_context(
        execution=execution, generation=generation,
    ) or generation.get("status") not in ("draft", "approved"):
        raise BackgroundResultUnavailable("The saved generation no longer belongs to the current workspace scope.")
    if not request.get("generate_only") and not isinstance(generation.get("fit_result"), dict):
        raise BackgroundResultUnavailable("The completed job has no saved fitting result. Open the saved draft to inspect it.")
    if not request.get("generate_only"):
        fit = generation["fit_result"]
        path = Path(str(fit.get("docx_path") or ""))
        if not path.is_file():
            raise BackgroundResultUnavailable("The saved fitted DOCX is missing. Open Résumé Workspace to inspect the draft.")
        recorded = (fit.get("portfolio_quality_b1_final_audit") or {}).get("docx_sha256")
        if recorded and sha256(path.read_bytes()).hexdigest() != recorded:
            raise BackgroundResultUnavailable("The saved fitted DOCX differs from its recorded identity.")
    return generation


class BackgroundResultUnavailable(ValueError):
    """A user-facing explanation that contains no private request content."""


def restore_completed_result(st, application_id, job_id, restore):
    """Use the normal workspace hydrator without scheduling a new comparison."""
    generation = load_completed_result(application_id, job_id)
    request, _ = workspace_queue().completed_request(application_id, job_id)
    restore(application_id, generation)
    generation_id = generation["generation_id"]
    kind = "generated" if request["generate_only"] else "fitted"
    st.session_state[f"background_loaded_{application_id}"] = {
        "job_id": job_id, "generation_id": generation_id, "kind": kind,
    }
    st.session_state[f"background_workspace_selection_{application_id}"] = generation_id
    try:
        from tailoring.phase9f_background_ui import workspace_view_fingerprint
        st.session_state[f"background_loaded_{application_id}"]["view_fingerprint"] = (
            workspace_view_fingerprint(st.session_state, application_id)
        )
    except (AttributeError, TypeError, ValueError):
        # Hydration has succeeded; an unavailable UI comparison stays explicit.
        pass
    st.session_state.pop(f"phase9f_auto_bestof_pending_{application_id}", None)
    if kind == "fitted":
        mode = request.get("optimizer_mode")
        from tailoring.phase9f_automatic_bestof_v30_ui import ACTIVE_MODES
        if mode in ACTIVE_MODES:
            st.session_state[f"phase9f_auto_bestof_run_mode_{application_id}"] = {
                "generation_id": generation_id, "mode": mode,
            }
            st.session_state[f"background_open_bestof_{application_id}"] = generation_id
    return generation


def _context(queue, application_id):
    if workspace_queue().workspace != queue.workspace:
        raise ValueError("Background workspace changed.")
    prepared = manager.prepare_phase9f_tailoring_execution(application_id)
    execution = manager.get_phase9f_tailoring_execution(application_id)
    if not manager.is_phase9f_normal_lifecycle_execution(execution):
        raise ValueError("Background tailoring requires a current normal Phase 9F execution.")
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from llm import API_RETRY_ATTEMPTS, JSON_CORRECTION_ATTEMPTS, REQUEST_TIMEOUT_SECONDS

    cache_settings = load_settings(CACHE_PATH)
    return {
        "profile": workspace_profile_identity(queue.workspace),
        "execution_id": execution["execution_id"],
        "execution_fingerprint": execution["execution_fingerprint"],
        "live_fingerprint": prepared["execution_fingerprint"],
        "scoring_policy": SCORING_VERSION,
        "render_policy": manager.PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION,
        "cache_settings": cache_settings,
        "effective_evidence_cache": {name: workspace_enabled(cache_settings) and enabled(cache_settings, name)
                                     for name in DEFAULTS},
        "effective_native_cache": {name: native_enabled(cache_settings, name)
                                   for name in ("pdf_cache", "layout_cache")},
        "provider_configuration": manager.fingerprint_value({
            "timeout": REQUEST_TIMEOUT_SECONDS,
            "api_retries": API_RETRY_ATTEMPTS,
            "json_attempts": JSON_CORRECTION_ATTEMPTS,
            "routing": {key: os.environ.get(key) for key in (
                "OLLAMA_API_BASE", "ANALYSIS_REASONING_EFFORT", "REASONING_EFFORT", "LLM_SEED",
            )},
        }),
    }


def _draft_identity(application_id, generation_id):
    draft = manager.get_tailoring_generation(application_id, generation_id)
    if not draft:
        raise ValueError("The selected generation is unavailable.")
    return manager.fingerprint_value({
        key: draft.get(key) for key in ("projects", "skills", "status")
    })


def _owned_generation_id(application_id, generation):
    if generation.get("application_id") != application_id or not generation.get("generation_id"):
        raise ValueError("The result does not belong to the requested application.")
    return generation["generation_id"]


def _safe_progress_message(message):
    """Map internal callbacks to content-free user-visible progress text."""
    value = str(message or "")
    match = re.search(r"rendering candidate (\d+) of at most (\d+)", value, re.IGNORECASE)
    if match:
        return f"Joint optimization is rendering candidate {match.group(1)} of at most {match.group(2)}.", {
            "native_render_requests": int(match.group(1)), "native_render_limit": int(match.group(2)),
        }
    match = re.search(r"screened (\d+) skills and (\d+) bullets\.\s*(\d+) distinct candidates queued,\s*(\d+) evaluated",
                      value, re.IGNORECASE)
    if match:
        skills, bullets, queued, evaluated = (int(item) for item in match.groups())
        return (f"Joint optimizer screened {skills} skills and {bullets} bullets; "
                f"{queued} candidates queued, {evaluated} evaluated."), {
                    "skills_screened": skills, "bullets_screened": bullets,
                    "candidates_queued": queued, "candidates_evaluated": evaluated,
                }
    lower = value.lower()
    if lower.startswith("joint optimization: verifying"):
        return "Joint optimization is verifying the exact fitted incumbent.", {}
    if lower.startswith("joint optimization: verified challenger"):
        return "A verified optimizer challenger was selected.", {}
    if lower.startswith("joint optimization: retained"):
        return "The verified incumbent résumé was retained.", {}
    if lower.startswith("joint optimization: held"):
        return "The normal fitted résumé was retained after guarded optimization.", {}
    if lower.startswith("b2.37b: retained"):
        return "Historical best-draft protection retained a compatible incumbent.", {}
    if lower.startswith("persistent render cache:"):
        return "Native rendering cache results were recorded.", {}
    known = {
        "frozen evidence pool prepared": "Frozen Evidence Library and Base inputs are prepared.",
        "project selection stage started": "Selecting and generating project evidence.",
        "project selection stage completed": "Project evidence was saved; preparing Skills.",
        "skills selection stage started": "Selecting and generating skills.",
        "skills selection stage completed": "Skills were saved.",
        "compatible saved projects and skills generation reused": "A compatible saved Projects + Skills generation was reused.",
        "preparing frozen source and fitting input": "Preparing frozen source and fitting input.",
        "checking compatible warm-start": "Checking compatible warm-start evidence.",
        "initial native fitting started": "Initial native fitting started.",
        "initial native fitting completed": "Initial native fitting completed.",
        "auditing fitted achievement uniqueness": "Auditing fitted achievement uniqueness.",
        "portfolio comparison started": "Comparing a bounded portfolio alternative.",
        "joint optimization started": "Joint optimization started.",
        "final evidence and document verification started": "Checking final evidence and document identity.",
        "fitting and verification completed": "Fitting and verification completed.",
    }
    for prefix, safe in known.items():
        if lower.startswith(prefix):
            return safe, {}
    return "Tailoring is continuing through a verified execution stage.", {}


def _content_digest(value):
    if value is None:
        return ""
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return sha256(encoded.encode("utf-8")).hexdigest()


def _artifact_digest(fit, key):
    path = Path(str((fit or {}).get(key) or ""))
    try:
        return sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
    except OSError:
        return ""


def _score_values(value):
    found = {}
    def visit(node, prefix="", depth=0):
        if len(found) >= 32 or depth > 2:
            return
        if isinstance(node, dict):
            for key, child in node.items():
                name = f"{prefix}.{key}" if prefix else str(key)
                label = str(key).lower()
                if isinstance(child, (int, float)) and not isinstance(child, bool) and any(
                    token in label for token in ("score", "coverage", "match")
                ):
                    found[name[:90]] = float(child)
                elif isinstance(child, dict) and (
                    any(token in label for token in ("score", "coverage", "match", "verification", "preservation"))
                    or (depth == 0 and label in {"phase8", "final_audit", "native_audit"})
                ):
                    visit(child, name, depth + 1)
    visit(value)
    return found


def _generation_summary(generation):
    if not isinstance(generation, dict):
        return {}
    fit = generation.get("fit_result") if isinstance(generation.get("fit_result"), dict) else {}
    layout_keys = ("fit_one_page", "page_count", "page_utilization", "layout_fingerprint",
                   "rendered_page_count", "paragraph_height")
    layout = {key: fit[key] for key in layout_keys if key in fit}
    project_payload = generation.get("projects")
    rows = project_payload.get("recommended_projects") if isinstance(project_payload, dict) else None
    project_identity = []
    bullet_content = []
    if isinstance(rows, list):
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            project_identity.append({"project_id": row.get("project_id") or row.get("key") or index,
                                     "title": row.get("display_title") or row.get("title") or ""})
            bullets = next((row.get(key) for key in ("draft_bullets", "tailored_bullets", "bullets")
                            if isinstance(row.get(key), list)), [])
            bullet_content.append([item if isinstance(item, str) else _stable_json_value(item) for item in bullets])
    else:
        project_identity = project_payload
        bullet_content = project_payload
    return {
        "generation_id": str(generation.get("generation_id") or ""),
        "projects_sha256": _content_digest(project_identity),
        "bullets_sha256": _content_digest(bullet_content),
        "skills_sha256": _content_digest(generation.get("skills")),
        "docx_sha256": _artifact_digest(fit, "docx_path"),
        "pdf_sha256": _artifact_digest(fit, "pdf_path"),
        "layout_sha256": _content_digest(layout) if layout else "",
        "scores": _score_values(fit),
        "retained_selected_base": bool(fit.get("retained_selected_base")),
        "cache_status": str(generation.get("cache_status") or ""),
    }


def _stable_json_value(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _stable_json_value(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    if isinstance(value, (list, tuple)):
        return [_stable_json_value(item) for item in value]
    return str(type(value).__name__)


def _comparison(before, after, *, generate_only=False):
    changes = {}
    for key, label in (("projects_sha256", "projects"), ("bullets_sha256", "bullets"),
                       ("skills_sha256", "skills"),
                       ("docx_sha256", "document"), ("layout_sha256", "layout")):
        if generate_only and label in ("document", "layout"):
            changes[label] = "not applicable"
        elif before.get(key) and after.get(key):
            changes[label] = "unchanged" if before[key] == after[key] else "changed"
        else:
            changes[label] = "not compared"
    left, right = before.get("scores") or {}, after.get("scores") or {}
    pairs = {name: {"before": left[name], "after": right[name], "delta": right[name] - left[name]}
             for name in sorted(left.keys() & right.keys())}
    changes["scores"] = pairs
    changes["score_comparison"] = (
        "unchanged" if pairs and all(item["delta"] == 0 for item in pairs.values()) else
        "changed" if pairs else "unavailable"
    )
    return changes


def _numeric_counters(value, *, limit=32):
    found = {}
    def visit(node, prefix=""):
        if len(found) >= limit:
            return
        if isinstance(node, dict):
            for key, child in node.items():
                name = f"{prefix}.{key}" if prefix else str(key)
                if isinstance(child, (int, float)) and not isinstance(child, bool):
                    found[name[:100]] = child
                elif isinstance(child, dict):
                    visit(child, name)
                if len(found) >= limit:
                    break
    visit(value)
    return found


@contextmanager
def _publication_scope(queue, job, validate):
    """Compare relevant rows across validation and the BEGIN IMMEDIATE write."""
    with closing(sqlite3.connect(queue.workspace.as_uri() + "?mode=ro", uri=True)) as observer:
        def snapshot():
            observer.execute("BEGIN")
            try:
                return _publication_dependencies(observer, job["application_id"])
            finally:
                observer.rollback()

        before = snapshot()
        validate()

        def before_write():
            # The application writer holds BEGIN IMMEDIATE when this runs.
            after = snapshot()
            changed = sorted(name for name in before.keys() | after.keys()
                             if before.get(name) != after.get(name))
            if changed:
                raise BackgroundFailure("publication_dependencies_changed", ", ".join(changed))

        with queue.publication(job):
            yield before_write


def _publication_dependencies(connection, application_id):
    """Watch mutable authorities used by Phase 9F and their selected versions."""
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    scoped = {
        "applications": ("id", "report_json,initial_resume_analysis_id,initial_analysis_id,entry_binding_json"),
        "application_job_links": ("application_id", "job_description_id,source_version_id"),
        "application_blueprint_binding_state": ("application_id", "current_decision_id,current_decision_fingerprint"),
        "application_blueprint_scope_activation_state": ("application_id", "active_decision_id,active_decision_fingerprint"),
        "phase9f_active_revision": ("application_id", "*"),
        "phase9f_application_confirmations": ("application_id", "*"),
        "phase9f_confirmation_revisions": ("application_id", "*"),
        "phase9f_tailoring_executions": ("application_id", "execution_id,execution_fingerprint,source_artifact_json,evidence_snapshot_fingerprint,section_scope_fingerprint"),
        "phase9f_execution_revisions": ("application_id", "execution_id,execution_fingerprint,source_artifact_json,evidence_snapshot_fingerprint,section_scope_fingerprint"),
        "application_tailoring_preferences": ("application_id", "approved_generation_id,lock_projects,lock_skills"),
    }
    result = {}
    for table, (key, columns) in scoped.items():
        if table in tables:
            available = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
            projection = (",".join(name for name in columns.split(",") if name in available)
                          if columns != "*" else columns)
            if projection:
                result[table] = tuple(connection.execute(
                    f"SELECT {projection} FROM {table} WHERE {key}=? ORDER BY rowid", (application_id,)
                ))
    for table, (link, condition) in {
        "job_description_versions": ("application_job_links", "src.job_description_id=link.job_description_id AND src.source_version_id=link.source_version_id"),
        "job_description_version_availability": ("application_job_links", "src.job_description_id=link.job_description_id AND src.source_version_id=link.source_version_id"),
        "application_blueprint_decisions": ("application_blueprint_binding_state", "src.decision_id=link.current_decision_id"),
    }.items():
        if {table, link} <= tables:
            result[table] = tuple(connection.execute(
                f"SELECT src.* FROM {table} src JOIN {link} link ON {condition} WHERE link.application_id=?",
                (application_id,),
            ))
    if {"application_analysis_versions", "applications"} <= tables:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(applications)")}
        selectors = [f"app.{key}" for key in ("initial_analysis_id", "initial_resume_analysis_id") if key in columns]
        if selectors:
            result["initial_receipt"] = tuple(connection.execute(
                "SELECT v.analysis_id,v.report_json,v.status FROM application_analysis_versions v "
                "JOIN applications app ON app.id=v.application_id "
                f"WHERE app.id=? AND v.analysis_id IN ({','.join(selectors)}) ORDER BY v.analysis_id",
                (application_id,),
            ))
    for table in ("global_blueprint_versions", "global_blueprint_availability"):
        if {table, "application_blueprint_decisions", "application_blueprint_binding_state"} <= tables:
            result[table] = tuple(connection.execute(
                f"SELECT src.* FROM {table} src "
                "JOIN application_blueprint_decisions d ON d.selected_blueprint_id=src.blueprint_id "
                "JOIN application_blueprint_binding_state b ON b.current_decision_id=d.decision_id "
                "WHERE b.application_id=?", (application_id,),
            ))
    for table in ("user_evidence", "global_master_resume_state"):
        if table in tables:
            result[table] = tuple(connection.execute(f"SELECT * FROM {table} ORDER BY rowid"))
    return result


def submit_tailoring(application_id, *, generation_id="", baseline_generation_id="", fit_settings=None,
                     generation_settings=None, model=None, optimizer_mode=None,
                     bypass=False, generate_only=False, acknowledge_retry=False,
                     submission_action=None, paid_acknowledged=False,
                     workspace_view_fingerprint=""):
    expected_action = "projects_skills" if generate_only else "generate_fit"
    if submission_action != expected_action:
        raise ValueError("An explicit matching submission action is required.")
    if not generation_id and paid_acknowledged is not True:
        raise ValueError("Acknowledge paid generation before submitting.")
    started = perf_counter()
    queue = workspace_queue()
    if not generation_id and not model:
        raise ValueError("Select a generation model before submitting.")
    request = {
        "context": _context(queue, application_id),
        "generation_id": generation_id,
        "baseline_generation_id": str(baseline_generation_id or ""),
        "workspace_view_fingerprint": str(workspace_view_fingerprint or ""),
        "draft": _draft_identity(application_id, generation_id) if generation_id else None,
        "fit_settings": manager._canonical_fit_settings(fit_settings),
        "generation_settings": manager._canonical_generation_settings(generation_settings),
        "model": model,
        "optimizer_mode": optimizer_mode,
        "bypass": bool(bypass),
        "generate_only": bool(generate_only),
        "acknowledge_retry": bool(acknowledge_retry),
        "submission": {"action": submission_action, "paid_acknowledged": paid_acknowledged is True},
    }
    job = queue.submit(application_id, request)
    start_worker(queue, execute_tailoring)
    ui_timing_event("background_tailoring_submit", f"elapsed_seconds={perf_counter()-started:.3f}")
    return job


def execute_tailoring(queue, job):
    with queue.cancellation_probe(job) as cancelled:
        return _execute_tailoring(queue, job, cancelled)


def _execute_tailoring(queue, job, cancelled):
    application_id = job["application_id"]
    request = job["request"]
    generation_id = request["generation_id"]
    operation = "projects_skills" if request.get("generate_only") else (
        "fit_existing_draft" if generation_id else "generate_fit"
    )
    planned = ["Validate source and policy"]
    if not generation_id:
        planned.append("Generate Projects + Skills")
    if not request.get("generate_only"):
        planned.extend(["Initial native fitting", "Achievement uniqueness and evidence checks"])
        if (request.get("fit_settings") or {}).get("joint_optimization_effort"):
            planned.append("Joint optimization and verification")
        if request.get("optimizer_mode"):
            planned.append("Automatic Best-of")
    planned.append("Publish selected result")
    completed = []

    def report(message, *, metrics=None, force=False):
        queue.progress(job, message=message, completed=completed,
                       pending=[stage for stage in planned if stage not in completed],
                       metrics=metrics, force=force)

    def optimizer_progress(message):
        safe_message, metrics = _safe_progress_message(message)
        report(safe_message, metrics=metrics)

    if not generation_id:
        submission = request.get("submission") or {}
        expected = "projects_skills" if request.get("generate_only") else "generate_fit"
        if submission.get("action") != expected or submission.get("paid_acknowledged") is not True:
            raise BackgroundFailure("submission_acknowledgement_required")

    def validate():
        if cancelled():
            raise BackgroundJobStopped("cancelled")
        current = _context(queue, application_id)
        changed = sorted(key for key in current if current[key] != request["context"].get(key))
        if changed:
            raise BackgroundFailure("request_dependencies_changed", ", ".join(changed))

    validate()
    completed.append("Validate source and policy")
    report("Source, policy and execution identities validated.", force=True)
    generated = None
    baseline_id = str(request.get("baseline_generation_id") or generation_id or "")
    baseline_generation = manager.get_tailoring_generation(application_id, baseline_id) if baseline_id else None
    before_summary = _generation_summary(baseline_generation)
    if generation_id:
        if _draft_identity(application_id, generation_id) != request["draft"]:
            raise BackgroundFailure("submitted_draft_changed")
    else:
        from llm import _COMPLETION_BOUNDARY, drain_call_ledger, reset_call_ledger, summarise_call_usage

        queue.stage(job, "generating")
        report("Generating or reusing the authenticated Projects + Skills draft.", force=True)
        token = _COMPLETION_BOUNDARY.set(validate)
        reset_call_ledger()
        try:
            generated = manager.run_phase9f_normal_generation(
                application_id=application_id,
                generation_settings=request["generation_settings"],
                generation_model=request["model"],
                check_boundary=validate,
                publication_scope=lambda: _publication_scope(queue, job, validate),
                acknowledge_uncertain_model_retry=request.get("acknowledge_retry", False),
                progress_callback=optimizer_progress,
            )
        finally:
            _COMPLETION_BOUNDARY.reset(token)
            partial = drain_call_ledger()
            if partial:
                queue.record_partial_usage(job, summarise_call_usage(partial))
        generation_id = _owned_generation_id(application_id, generated["generation"])
        completed.append("Generate Projects + Skills")
        report("Projects and Skills are saved for this generation.", force=True)
        validate()
    if request["generate_only"]:
        result_generation = (generated or {}).get("generation") or manager.get_tailoring_generation(
            application_id, generation_id
        )
        after_summary = _generation_summary(result_generation)
        generation_created = bool(
            (generated or {}).get("cache_status") != "exact_normal_generation_reused"
            and generation_id != baseline_id
        )
        queue.stage(job, "publishing")
        completed.append("Publish selected result")
        report("Generated Projects + Skills draft is saved and ready to review.", force=True)
        queue.record_outcome(job, {
            "operation": operation,
            "generation": {"reuse_status": (generated or {}).get("cache_status") or "new generation",
                           "created": generation_created, "baseline_generation_id": baseline_id or None,
                           "result_generation_id": generation_id},
            "changes": _comparison(before_summary, after_summary, generate_only=True),
            "automatic_best_of": {"status": "not_applicable"},
        })
        return generation_id
    queue.stage(job, "fitting")
    completed.append("Generate Projects + Skills") if "Generate Projects + Skills" in planned and generated else None
    report("Preparing the saved draft for initial native fitting.", force=True)
    source_generation = manager.get_tailoring_generation(application_id, generation_id)
    before_summary = _generation_summary(baseline_generation or source_generation)
    try:
        fitted = manager.run_phase9f_normal_fit(
            application_id=application_id, generation_id=generation_id,
            fit_settings=request["fit_settings"], bypass_evidence_cache=request["bypass"],
            joint_progress=optimizer_progress,
            publication_scope=lambda: _publication_scope(queue, job, validate),
            cancel_requested=cancelled,
        )
    except FitInterrupted as exc:
        if exc.reason == "cancelled":
            raise BackgroundJobStopped("cancelled") from exc
        raise
    validate()
    result = fitted["generation"]
    result_id = _owned_generation_id(application_id, result)
    fit_result = result.get("fit_result") if isinstance(result.get("fit_result"), dict) else {}
    completed.extend(["Initial native fitting", "Achievement uniqueness and evidence checks"])
    joint_receipt = fit_result.get("b228_live_joint")
    if "Joint optimization and verification" in planned:
        completed.append("Joint optimization and verification")
    best_of = {"status": "not_requested"}
    if request.get("optimizer_mode") and (result.get("fit_result") or {}).get("fit_one_page") is True:
        if not result["fit_result"].get("retained_selected_base"):
            queue.stage(job, "best_of")
            report("Automatic Best-of comparison started.", force=True)
            best_of = _run_bestof(queue, job, result, validate)
        else:
            best_of = {"status": "skipped", "reason": "historical_best_draft_retained"}
        completed.append("Automatic Best-of")
    elif request.get("optimizer_mode"):
        best_of = {"status": "skipped", "reason": "fitted_document_not_verified_one_page"}
        completed.append("Automatic Best-of")
    else:
        best_of = {"status": "not_requested"}
    validate()
    queue.stage(job, "publishing")
    completed.append("Publish selected result")
    report("Final selected generation is saved and ready for review.", force=True)
    after_summary = _generation_summary(result)
    cache_status = (generated or {}).get("cache_status") or "existing submitted draft"
    created = bool(generated and cache_status != "exact_normal_generation_reused"
                   and result_id != baseline_id)
    historical_retained = bool(fit_result.get("retained_selected_base")
                               or fitted.get("cache_status") == "compatible_verified_draft_retained")
    recorded_cache = fit_result.get("evidence_intelligence_cache") or (joint_receipt or {}).get(
        "evidence_intelligence_cache") or {}
    queue.record_outcome(job, {
        "operation": operation,
        "generation": {"reuse_status": cache_status, "created": created,
                       "baseline_generation_id": baseline_id or None, "result_generation_id": result_id},
        "changes": _comparison(before_summary, after_summary),
        "historical_best_retained": historical_retained,
        "automatic_best_of": best_of,
        "optimizer": {"receipt_available": isinstance(joint_receipt, dict),
                      "native_render_requests": (joint_receipt or {}).get("render_requests"),
                      "recorded_metrics": _numeric_counters(joint_receipt or {})},
        "cache": _numeric_counters(recorded_cache),
        "native_render": _numeric_counters(fit_result.get("b230_native_render_cache") or {}),
    })
    return result_id


def _run_bestof(queue, job, generation, validate):
    from database.phase9f_bestof_review_state import save_bestof_display_receipt
    from tailoring.phase9f_bestof_trial import execute_bestof_trial
    from tailoring.phase9f_certified_selection_v36 import build_certified_optimization
    from tailoring.phase9f_final_evidence_comparison_v2_4 import build_final_evidence_audit, _docx_path
    from tailoring.phase9f_joint_resume_optimizer_v2_6 import build_joint_optimization
    from tailoring.phase9f_optimizer_cache_v312b214b3 import active_identity, display_context, display_scope
    from tailoring.phase9f_project_bullet_sources_v2_3 import _bound_candidate_sources
    from tailoring.phase9f_same_work_selection_v37 import build_same_work_optimization

    application_id = job["application_id"]
    generation_id = generation["generation_id"]
    mode = job["request"]["optimizer_mode"]
    optimizer = {"v37-same-work": build_same_work_optimization,
                 "v35-relevance": build_certified_optimization,
                 "v26-fixed": build_joint_optimization}[mode]
    validate()
    execution = manager.get_phase9f_tailoring_execution(application_id)
    prepared = manager._prepare_frozen_phase8_context(execution)
    baseline = prepared["baseline_report"]
    jd = str(baseline.get("raw_jd_text") or "")
    sources, _ = _bound_candidate_sources(execution, prepared["decision"])
    if sources is None:
        return {"status": "skipped", "reason": "authenticated_source_pool_unavailable"}
    projects, fit = generation["projects"], generation["fit_result"]
    root = Path.cwd()
    audit = build_final_evidence_audit(projects, fit, sources, repo_root=root,
                                      application_id=application_id, expected_generation_id=generation_id)
    docx, _ = _docx_path(fit, root, application_id)
    if docx is None or not audit.get("verified"):
        return {"status": "skipped", "reason": "final_document_audit_unavailable"}
    identity = active_identity(jd)
    scope = display_scope(application_id=application_id, generation_id=generation_id,
                          audit=audit, projects=projects, fit=fit, baseline_report=baseline,
                          raw_jd_text=jd, identity=identity)
    if not scope:
        return {"status": "skipped", "reason": "best_of_scope_ineligible"}
    result = execute_bestof_trial(
        mode=mode, docx=docx, generation=generation, optimizer=optimizer, audit=audit,
        fit=fit, projects=projects, baseline_report=baseline, raw_jd_text=jd, repo_root=root,
        execution=execution, application_id=application_id, live_identity=identity,
        check_boundary=validate,
    )
    validate()
    with queue.publication(job):
        save_bestof_display_receipt(
            application_id=application_id, generation_id=generation_id,
            context=display_context(scope, mode, False, False), docx_sha256=audit["docx_sha256"],
            raw_jd_text=jd, scorer_version=str(identity.get("scoring_version") or ""), run_mode=mode,
            mode_receipt={"generation_id": generation_id, "mode": mode}, result=result,
        )
    status = str(result.get("status") or "completed") if isinstance(result, dict) else "completed"
    if status not in {"verified", "withheld", "no_challenger", "needs_review", "unavailable", "not_run", "completed"}:
        status = "completed"
    winner = str(result.get("winner") or "") if isinstance(result, dict) else ""
    if winner not in {"existing_final", "candidate", "challenger", "existing"}:
        winner = ""
    queue.progress(job, message="Automatic Best-of receipt was saved.",
                   metrics={"best_of_receipt_saved": True}, force=True)
    return {"status": status, "winner": winner, "reason": "saved_receipt_contains_details", "receipt_saved": True}
