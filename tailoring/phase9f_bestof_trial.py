"""Shared exact-document Best-of trial for UI and worker."""


def _check_starting(checked, mode, docx, generation, *, audit, fit, baseline_report,
                    raw_jd_text, execution, application_id, generation_id):
    from tailoring.phase9f_automatic_bestof_v30 import verify_fitted_a_against_baselines
    from tailoring.phase9f_certified_selection_v36 import selected_base_floor_gate
    bonus_mode = mode in ('v35-relevance','v37-same-work')
    starting = verify_fitted_a_against_baselines(
        audit=audit,fit=fit,generation=generation,baseline_report=baseline_report,
        raw_jd_text=raw_jd_text,source_docx=docx,require_hard_strength=bonus_mode)
    if bonus_mode and checked.get('status') == 'verified':
        from database.tailoring_verification_manager import get_latest_tailoring_verification
        from sqlite3 import Error as DatabaseError
        from tailoring.phase8_auto_verification import phase8_verification_is_current
        from tailoring.phase9f_native_bonus_v312b220 import checked_phase8_base_floor

        artifact = (execution or {}).get('source_artifact') or {}
        if artifact.get('artifact_type') == 'docx':
            try:
                receipt = get_latest_tailoring_verification(application_id, generation_id)
            except DatabaseError:
                receipt = None
            if phase8_verification_is_current(receipt, generation):
                starting.update(checked_phase8_base_floor(receipt, checked, raw_jd=raw_jd_text,
                    final_path=docx, selected_base_sha256=artifact.get('sha256')))
    checked['a_vs_starting'] = starting
    if bonus_mode:
        checked=selected_base_floor_gate(checked,checked.get('a_vs_starting'))
    return checked



def execute_bestof_trial(*, mode, docx, generation, optimizer, audit, fit, projects,
                         baseline_report, raw_jd_text, repo_root, execution, application_id,
                         live_identity, tie=False, force=False, check_boundary=None):
    from tailoring.phase9f_automatic_bestof_v30 import evaluate_auto
    from tailoring.phase9f_joint_resume_optimizer_v2_6 import materialize_verified_candidate
    from tailoring.phase9f_optimizer_cache_v312b214b3 import run_cached_trial

    def fresh():
        bonus_mode = mode in ("v35-relevance", "v37-same-work")
        checked = evaluate_auto(
            audit=audit, projects=projects, fit=fit, generation=generation,
            baseline_report=baseline_report, raw_jd_text=raw_jd_text, source_docx=docx,
            repo_root=repo_root, application_id=application_id, optimizer=optimizer,
            generator=materialize_verified_candidate, native_bonus_policy=bonus_mode,
            rank_native_bonus=bonus_mode,
            **({"check_boundary": check_boundary} if check_boundary is not None else {}),
        )
        if check_boundary is not None:
            check_boundary()
        return _check_starting(
            checked, mode, docx, generation, audit=audit, fit=fit,
            baseline_report=baseline_report, raw_jd_text=raw_jd_text, execution=execution,
            application_id=application_id, generation_id=generation["generation_id"],
        )

    return run_cached_trial(
        execute=fresh, application_id=application_id, generation=generation,
        audit=audit, projects=projects, fit=fit, baseline_report=baseline_report,
        raw_jd_text=raw_jd_text, source_docx=docx, repo_root=repo_root, mode=mode,
        tie=tie, force=force, identity=live_identity,
    )
