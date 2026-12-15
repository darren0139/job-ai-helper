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


def run_live_joint(*, source_projects, incumbent_fit, render, verify, bonus,
                   settings, effort, progress=None, campaign=None):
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
    try:
        base_id = _identity(incumbent)
        def render_trial(projects, skills, header):
            nonlocal count
            if count >= limit:
                raise ValueError('live_joint_request_limit')
            count += 1
            _progress(progress, f'Joint optimization: rendering candidate {count} of at most {limit}')
            fit = deepcopy(render(projects, skills, header))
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
        search_settings = deepcopy(settings)
        if complete:
            search_settings["joint_search_progress"] = lambda message: _progress(progress, message)
        result = campaign(source_projects=deepcopy(source_projects),
                          incumbent_fit=deepcopy(incumbent), render=render_trial,
                          verify=verify, bonus=bonus, settings=search_settings, limit=limit)
        receipt['campaign'] = result
        receipt['render_requests'] = count
        receipt['adopted_candidates'] = 0
        if _identity(incumbent) != base_id:
            raise RuntimeError('incumbent_artifact_changed')
        best = result.get('best_feasible') or {}
        if result.get('status') != 'review_available' or not best:
            receipt['reason'] = result.get('stop_reason') or 'no_verified_challenger'
            _progress(progress, 'Joint optimization: retained the normal fit')
            return incumbent, receipt
        normal_comparison = (best.get('normal_fit_comparison') or {}).get('status')
        equivalent_quality = (
            complete and settings.get('adaptive_skills_mode') == 'full_pool_optimized'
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
                       incumbent_docx_sha256=base_id[2], adopted_docx_sha256=winner_id[2],
                       adopted_pdf_sha256=winner_id[3])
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
