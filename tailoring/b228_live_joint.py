"""Opt-in live B2.28d6 adoption adapter; relies on the validated native campaign."""
from __future__ import annotations
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from tailoring.b228h_settings import CUSTOM_MAXIMUM, EFFORTS, LEGACY_LIMITS as LIMITS

VERSION = 'b228d6-live-joint-v2'


def _digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def _identity(fit):
    return (str(Path(fit['docx_path']).resolve()), str(Path(fit['pdf_path']).resolve()),
            _digest(fit['docx_path']), _digest(fit['pdf_path']))


def _progress(callback, message):
    if callback is not None:
        try:
            callback(message)
        except Exception:
            pass  # UI feedback is not document authority.


def _skipped_restoration(fit, settings, reason):
    """Record a skipped pass against the exact retained artifact."""
    identity = _identity(fit)
    return {
        "version": "b250ef2-final-density-v2",
        "requested_mode": settings.get("page_density_mode") or "none",
        "effective_render_mode": fit.get("page_density_mode"),
        "adopted": False,
        "reason": reason,
        "render_requests": 0,
        "pre_restoration_docx_sha256": identity[2],
        "pre_restoration_pdf_sha256": identity[3],
        "final_docx_sha256": identity[2],
        "final_pdf_sha256": identity[3],
    }


def restore_live_joint_winner(*, source_projects, incumbent_fit, render, verify, bonus, settings, progress=None):
    """Reuse the native campaign for a bounded additive pass on an exact winner."""
    mode = settings.get("page_density_mode") or "none"
    receipt = {"version": "b250ef2-final-density-v2", "requested_mode": mode,
               "effective_render_mode": incumbent_fit.get("page_density_mode"), "adopted": False}
    if mode == "none":
        return incumbent_fit, {**receipt, "reason": "density_disabled", "render_requests": 0}
    if not settings.get("joint_source_pool"):
        return incumbent_fit, {**receipt, "reason": "authenticated_source_pool_unavailable", "render_requests": 0}
    from resume_builder.adaptive_skill_restoration import INITIAL_PROBES

    limit = settings.get("final_density_render_limit", INITIAL_PROBES * (2 if mode == "maximize" else 1))
    if type(limit) is not int or not 1 <= limit <= 24:
        return incumbent_fit, {**receipt, "reason": "invalid_final_restoration_budget", "render_requests": 0}
    budget = settings.get("joint_execution_budget")
    if budget is not None:
        from tailoring.fit_execution_control import FitInterrupted
        try:
            if not budget.admit("screening") or budget.remaining() < budget.estimate("incumbent_verification") + budget.estimate("screening") + budget.trial_cost():
                budget.reserve(False)
                return incumbent_fit, _skipped_restoration(incumbent_fit, settings, "insufficient_restoration_time")
        except FitInterrupted as exc:
            budget.reserve(False)
            return incumbent_fit, _skipped_restoration(incumbent_fit, settings, exc.reason)
        budget.begin_restoration()
    final_settings = {**settings, "joint_screening_mode": "complete", "joint_checkpoint": None,
                      "joint_initial_render_limit": min(INITIAL_PROBES, limit), "joint_max_render_limit": limit,
                      "joint_elapsed_limit_seconds": (budget.limit if budget is not None else max(180, limit * 30)), "final_density_restoration": True}
    winner, review = run_live_joint(
        source_projects=source_projects, incumbent_fit=incumbent_fit,
        render=lambda projects, skills, header, **kwargs: render(projects, skills, header, mode, **kwargs),
        verify=verify, bonus=bonus, settings=final_settings, effort="custom", progress=progress,
    )
    if budget is not None:
        budget.finish_restoration()
    receipt = {**review, **receipt, "adopted": review["adopted"], "render_requests": review.get("render_requests", 0),
               "effective_render_mode": winner.get("page_density_mode"),
               "pre_restoration_docx_sha256": _digest(incumbent_fit["docx_path"]),
               "pre_restoration_pdf_sha256": _digest(incumbent_fit["pdf_path"]),
               "final_docx_sha256": _digest(winner["docx_path"]),
               "final_pdf_sha256": _digest(winner["pdf_path"])}
    if not review["adopted"]:
        return incumbent_fit, receipt
    return winner, receipt


def restore_unique_fit_density(**kwargs):
    """Keep a post-repair restoration only if its exact document is still unique."""
    from tailoring.final_uniqueness_b249d import audit_fit

    incumbent = kwargs["incumbent_fit"]
    restored, receipt = restore_live_joint_winner(**kwargs)
    if not receipt.get("adopted"):
        return incumbent, receipt
    if (restored.get("generation_id") == incumbent.get("generation_id")
            and restored.get("fit_one_page") is True
            and restored.get("page_count") == 1
            and audit_fit(restored)["status"] == "checked"):
        return restored, receipt
    identity = _identity(incumbent)
    return incumbent, {**receipt, "adopted": False,
                       "reason": "post_repair_uniqueness_or_identity_failed",
                       "rejected_restoration_docx_sha256": receipt.get('final_docx_sha256'),
                       "rejected_restoration_pdf_sha256": receipt.get('final_pdf_sha256'),
                       "adopted_candidates": 0, "adopted_docx_sha256": None, "adopted_pdf_sha256": None,
                       "final_docx_sha256": identity[2], "final_pdf_sha256": identity[3]}


def run_live_joint(*, source_projects, incumbent_fit, render, verify, bonus,
                   settings, effort, progress=None, campaign=None, restore_render=None):
    """Return an exact verified fit result or the untouched incumbent plus a receipt.

    The normal-generation caller owns persistence; this adapter never approves,
    writes DB rows, calls a provider, or changes the underlying scorer.
    """
    incumbent = deepcopy(incumbent_fit)
    receipt = {'version': VERSION, 'effort': effort, 'status': 'hold_incumbent',
               'adopted': False, 'requires_normal_phase8_verification': True}
    complete = settings.get("joint_screening_mode") == "complete"
    if effort == "fast" or effort not in EFFORTS or (not complete and effort not in LIMITS):
        receipt['reason'] = 'fast_or_unsupported_effort'
        return incumbent, receipt
    if (settings.get('lock_projects') or settings.get('lock_skills')
            or settings.get('adaptive_projects_mode') == 'manual'
            or (complete and (settings.get('adaptive_skills_mode') == 'manual'
                              or (incumbent.get('tailored_skills_used', {}).get('adaptive_fit_selection') or {}).get('mode') == 'manual'))
            or not settings.get('allow_skills_compaction')
            or incumbent.get('margin_compaction_used')
            or incumbent.get('fit_one_page') is not True):
        receipt['reason'] = 'locked_sections_or_incompatible_fit'
        return incumbent, receipt
    if campaign is None:
        from tailoring.joint_gap_campaign_b228d5 import review as campaign
    rendered = {}
    limit = settings.get("joint_max_render_limit", LIMITS.get(effort, 0)) if complete else LIMITS[effort]
    if type(limit) is not int or not 1 <= limit <= CUSTOM_MAXIMUM:
        receipt["reason"] = "invalid_joint_render_budget"
        return incumbent, receipt
    count = 0
    base_id = None
    if complete and settings.get("joint_elapsed_limit_seconds") is not None:
        from tailoring.fit_execution_control import JointExecutionBudget
        if settings.get("joint_execution_budget") is None:
            settings = {**settings, "joint_execution_budget": JointExecutionBudget(
                settings["joint_elapsed_limit_seconds"], settings.get("cancel_requested"))}
    budget = settings.get("joint_execution_budget")
    try:
        base_id = _identity(incumbent)
        def render_trial(projects, skills, header, *, control=None):
            nonlocal count
            if count >= limit:
                raise ValueError('live_joint_request_limit')
            count += 1
            _progress(progress, f'Joint optimization: rendering candidate {count} of at most {limit}')
            if control is not None:
                control.check()
            kwargs = {"control": control} if settings.get("joint_controlled_render") else {}
            fit = deepcopy(render(projects, skills, header, **kwargs))
            if control is not None:
                control.check()
            if fit.get("fit_status") == "verification_failed":
                raise ValueError("renderer_timeout" if fit.get("libreoffice_timeout_count") else "renderer_failure")
            identity = _identity(fit)
            if set(identity[:2]) & set(base_id[:2]):
                raise ValueError('candidate_reused_incumbent_path')
            if identity in rendered:
                raise ValueError('candidate_duplicate_artifact_identity')
            if _identity(incumbent) != base_id:
                raise RuntimeError('incumbent_artifact_changed')
            rendered[identity] = fit
            return deepcopy(fit)
        _progress(progress, 'Joint optimization: verifying the exact fitted incumbent')
        shared = {"cancel_requested", "relationship_cache", "requirement_screening_cache", "joint_execution_budget"}
        search_settings = deepcopy({key: value for key, value in settings.items() if key not in shared})
        search_settings.update({key: settings[key] for key in shared if key in settings})
        if complete:
            search_settings["joint_restoration_available"] = bool(
                restore_render is not None and settings.get("joint_source_pool") and
                settings.get("page_density_mode") in ("balanced", "maximize") and
                not settings.get("final_density_restoration"))
            search_settings["joint_search_progress"] = lambda message: _progress(progress, message)
        result = campaign(source_projects=deepcopy(source_projects),
                          incumbent_fit=deepcopy(incumbent), render=render_trial,
                          verify=verify, bonus=bonus, settings=search_settings, limit=limit)
        receipt['campaign'] = result
        if budget is not None and not settings.get("final_density_restoration"):
            receipt["joint_scheduling"] = budget.receipt()
        receipt['render_requests'] = count
        receipt['adopted_candidates'] = 0
        if _identity(incumbent) != base_id:
            raise RuntimeError('incumbent_artifact_changed')
        interrupted = result.get("stop_reason") in {"elapsed_time_budget_exhausted", "cancelled"}
        from tailoring.b35_packing_telemetry import restoration_observation
        def record_restoration(before):
            if budget is not None and not settings.get("final_density_restoration"):
                if budget.restoration_started is None:
                    budget.reserve(False)
                receipt["joint_scheduling"] = budget.receipt()
            if not settings.get("final_density_restoration"):
                receipt["b35_restoration_observation"] = restoration_observation(
                    result, receipt.get("final_restoration"), restore_render is not None,
                    settings.get("page_density_mode"), before.get("page_density_mode"))
        def restoration_settings():
            from resume_builder.adaptive_skill_restoration import INITIAL_PROBES
            configured = settings.get("final_density_render_limit", INITIAL_PROBES * (2 if settings.get("page_density_mode") == "maximize" else 1))
            if type(configured) is not int or not 1 <= configured <= 24:
                return settings  # The restoration authority reports the invalid setting.
            return {**settings, "final_density_render_limit": min(configured, limit - count)}
        best = result.get('best_feasible') or {}
        if result.get('status') != 'review_available' or not best:
            receipt['reason'] = result.get('stop_reason') or 'no_verified_challenger'
            # A reverified historical winner can be the incumbent without
            # having received the current requested density pass.
            requested = settings.get("page_density_mode")
            if not interrupted and restore_render is not None and count < limit and requested not in (None, "none", incumbent.get("page_density_mode")):
                retained, restoration = restore_live_joint_winner(
                    source_projects=source_projects, incumbent_fit=incumbent, render=restore_render,
                    verify=verify, bonus=bonus, settings=restoration_settings(), progress=progress,
                )
                receipt["final_restoration"] = restoration
                if restoration["adopted"]:
                    receipt.update(status="adopted_verified_density_restoration", adopted=True,
                                   adopted_candidates=1, reason=restoration["reason"],
                                   incumbent_docx_sha256=base_id[2], incumbent_pdf_sha256=base_id[3],
                                   adopted_docx_sha256=restoration["adopted_docx_sha256"],
                                   adopted_pdf_sha256=restoration["adopted_pdf_sha256"])
                record_restoration(incumbent)
                return deepcopy(retained), receipt
            if (not settings.get("final_density_restoration")
                    and requested not in (None, "none", incumbent.get("page_density_mode"))
                    and (interrupted or restore_render is None or count >= limit)):
                receipt["final_restoration"] = _skipped_restoration(
                    incumbent, settings, result["stop_reason"] if interrupted
                    else "render_budget_exhausted" if count >= limit else "restoration_callback_unavailable")
            record_restoration(incumbent)
            _progress(progress, 'Joint optimization: retained the normal fit')
            return incumbent, receipt
        normal_comparison = (best.get('normal_fit_comparison') or {}).get('status')
        equivalent_quality = (
            complete and (settings.get('adaptive_skills_mode') == 'full_pool_optimized'
                          or settings.get("final_density_restoration") is True)
            and normal_comparison == 'equivalent' and best.get('score_neutral_quality_improvement') is True
        )
        if (best.get('status') != 'verified_feasible'
                or tuple(best.get('rank') or ()) <= tuple(result.get('incumbent_rank') or ())
                or (normal_comparison != 'improved' and not equivalent_quality)
                or (best.get('selected_base_comparison') or {}).get('status') != 'improved'
                or (best.get('final_approval_floor') or {}).get('ready') is not True):
            raise ValueError('winner_not_strictly_verified_improvement')
        winner_id = (str(Path(best['docx_path']).resolve()), str(Path(best['pdf_path']).resolve()),
                     best['docx_sha256'], best['pdf_sha256'])
        winner = rendered.get(winner_id)
        if winner is None or _identity(winner) != winner_id or winner.get('fit_one_page') is not True or winner.get('page_count') != 1:
            raise ValueError('winner_not_exact_rendered_artifact')
        snap = winner.get('fitting_input_snapshot') or {}
        if not winner.get('fitting_input_fingerprint') or snap.get('fitting_input_fingerprint') != winner['fitting_input_fingerprint']:
            raise ValueError('winner_snapshot_identity_missing')
        receipt.update(status='adopted_verified_challenger', adopted=True, adopted_candidates=1,
                       reason=('native_campaign_verified_score_neutral_quality' if equivalent_quality
                               else 'native_campaign_verified_strict_improvement'),
                       incumbent_docx_sha256=base_id[2], incumbent_pdf_sha256=base_id[3], adopted_docx_sha256=winner_id[2],
                       adopted_pdf_sha256=winner_id[3])
        pre_restoration = winner
        if restore_render is not None and not interrupted and count < limit:
            winner, restoration = restore_live_joint_winner(
                source_projects=source_projects, incumbent_fit=winner, render=restore_render,
                verify=verify, bonus=bonus, settings=restoration_settings(), progress=progress,
            )
            receipt["final_restoration"] = restoration
            if restoration["adopted"]:
                receipt.update(adopted_docx_sha256=restoration["adopted_docx_sha256"],
                               adopted_pdf_sha256=restoration["adopted_pdf_sha256"])
            skill_fit = winner.get("skill_fit_receipt")
            if isinstance(skill_fit, dict):
                skill_fit["post_joint_restoration"] = {
                    key: restoration.get(key) for key in ("requested_mode", "effective_render_mode", "reason",
                                                          "render_requests", "adopted", "final_docx_sha256")
                }
        elif not settings.get("final_density_restoration"):
            receipt["final_restoration"] = _skipped_restoration(
                winner, settings, result["stop_reason"] if interrupted
                else "render_budget_exhausted" if count >= limit else "restoration_callback_unavailable")
        record_restoration(pre_restoration)
        _progress(progress, 'Joint optimization: verified challenger selected for the saved draft')
        return deepcopy(winner), receipt
    except Exception as exc:
        # Do not claim a safe fallback if a renderer actually damaged the incumbent.
        if base_id is not None and _identity(incumbent) != base_id:
            raise RuntimeError('Normal fit artifact changed during joint review') from exc
        receipt.update(reason='joint_review_failed', error_type=type(exc).__name__,
                       error=str(exc), render_requests=count)
        _progress(progress, 'Joint optimization: held; retaining the normal fit')
        return incumbent, receipt
