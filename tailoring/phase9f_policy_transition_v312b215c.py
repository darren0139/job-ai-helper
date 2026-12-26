"""Explicit, non-persisting Phase 8 recheck across the B2.15 scope upgrade.

Never changes Phase 9E currentness, the F ledger, saved verification rows,
approval, generation metadata, or optimizer caches. Historical scope is used
only to authenticate the original execution, not to score the new documents.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from copy import deepcopy
from pathlib import Path
from typing import Any

from tailoring.phase9f_scoring_policy_registry_v312b2190 import (
    policy_path, changes_jd_scope, changes_jd_extraction_scope,
    B215, B229A1, LEGACY,
)

VERSION = 'v312b215c-historical-phase8-preview-v1'
CURRENT_SCORER = 'stable-evidence-v1.16-phase6d20-v312b215-jd-eligibility-v312a17-fullstack-single-row'
OLD_SCORERS = {'stable-evidence-v1.16-phase6d20', 'stable-evidence-v1.16-phase6d20-v312a17-fullstack-single-row'}
SCOPE_FIELDS = {'canonical_requirement_ids', 'canonical_requirement_fingerprint'}
JD_FIELDS = ('library_jd_id', 'canonical_jd_id', 'source_version_id', 'raw_jd_sha256', 'source_application_link')


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()


def _file_hash(path: Path) -> str:
    _require(path.is_file(), 'The exact fitted DOCX is missing.')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_rows(snapshot: dict) -> dict:
    rows = snapshot.get('canonical_requirements')
    _require(isinstance(rows, list) and bool(rows), 'Canonical JD rows are missing.')
    by_id = {}
    compact = []
    for row in rows:
        _require(isinstance(row, dict), 'Malformed canonical JD row.')
        rid = str(row.get('requirement_id') or '')
        _require(bool(rid) and rid not in by_id, 'Missing or duplicate canonical JD identity.')
        by_id[rid] = row
        compact.append({'requirement_id': rid, 'text': ' '.join(str(row.get('text') or '').split()),
                        'importance': str(row.get('importance') or ''),
                        'atomic_group_id': str(row.get('atomic_group_id') or ''),
                        'group_weight_fraction': row.get('group_weight_fraction')})
    _require(sorted(by_id) == snapshot.get('canonical_requirement_ids'), 'Canonical JD identities do not reproduce.')
    _require(_fingerprint(compact) == snapshot.get('canonical_requirement_fingerprint'), 'Canonical JD fingerprint does not reproduce.')
    return by_id


def _p3c2a_surviving_requirement_matches(previous, current, path):
    """Allow only the exact, source-supported credential-policy migration.

    All other row fields (including eligibility, provenance, wording and
    weights) remain byte-for-value identical. No generic metadata bypass.
    """
    if previous == current:
        return True
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import B229D, P3C2A, P3C2_CONTEXT_STACK
    # Exact registered recognition successors do not alter credential geometry.
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import P3C2D, P3C2D1, P3C2D2, P3C2D3, P3C2D4
    if path and tuple(path[-2:]) == (P3C2D3, P3C2D4):
        path = path[:-1]
    if path and tuple(path[-2:]) == (P3C2D2, P3C2D3):
        path = path[:-1]
    if path and tuple(path[-2:]) == (P3C2D1, P3C2D2):
        path = path[:-1]
    if path and tuple(path[-2:]) == (P3C2D, P3C2D1):
        path = path[:-2]
    elif path and path[-1] == P3C2D:
        path = path[:-1]
    if not path or (tuple(path[-2:]) != (B229D, P3C2A)
                    and tuple(path[-3:]) != (B229D, P3C2A, P3C2_CONTEXT_STACK)):
        return False
    if set(previous) != set(current):
        return False
    if previous.get("credential_policy") != "" or current.get("credential_policy") != "explicit_education":
        return False
    if {k: v for k, v in previous.items() if k != "credential_policy"} != {
        k: v for k, v in current.items() if k != "credential_policy"
    }:
        return False
    from analysis_stability.qualification_duration_p3c2a import qualification_spec
    focus = current.get("atomic_focus") or current.get("text") or ""
    return qualification_spec(focus) is not None


def classify_transition(*, decision: dict, current_jd: dict, active_scorer: str) -> dict:
    """Authenticate the exact JD and the registered route between scoring policies."""
    stable = (decision.get('effective_starting_comparison') or decision.get('comparison') or {}).get('stable_analysis_snapshot') or {}
    old_scorer = stable.get('scoring_version')
    path = policy_path(old_scorer, active_scorer)
    _require(decision.get('scope_activation_status') == 'active' and decision.get('current_scope_status') == 'stale', 'An active historical binding is required.')
    historical = decision.get('current_jd_snapshot') or {}
    stored = (decision.get('semantic_identity') or {}).get('current_jd') or {}
    for key in JD_FIELDS:
        _require(bool(stored.get(key)) and historical.get(key) == stored[key] == current_jd.get(key), 'Exact JD binding changed: '+key)
    raw = historical.get('raw_text')
    _require(isinstance(raw, str) and bool(raw.strip()) and raw == current_jd.get('raw_text'), 'Exact JD text changed.')
    _require(hashlib.sha256(raw.encode('utf-8')).hexdigest() == stored.get('raw_jd_sha256'), 'Exact JD text hash does not reproduce.')
    _require(isinstance(historical.get('jd_profile'), dict) and historical['jd_profile'] == current_jd.get('jd_profile'), 'Linked JD profile changed.')
    for key in SCOPE_FIELDS:
        _require(historical.get(key) == stored.get(key), 'Historical JD scope is not bound: '+key)
    old = _canonical_rows(historical)
    new = _canonical_rows(current_jd)
    from analysis_stability.jd_section_inference import JD_STRUCTURE_INFERENCE_VERSION
    historical_extraction_version = stable.get("jd_structure_inference_version")
    current_extraction_version = current_jd.get(
        "jd_structure_inference_version", JD_STRUCTURE_INFERENCE_VERSION,
    )
    extraction_scope_changed = changes_jd_extraction_scope(
        historical_extraction_version, current_extraction_version,
    )
    _require(
        path is not None or (extraction_scope_changed and old_scorer == active_scorer),
        'The scoring or JD extraction transition is not registered.',
    )
    scope_changed = changes_jd_scope(path) or extraction_scope_changed
    prior_ids = set(new)
    if scope_changed:
        from analysis_stability.stable_evidence_scoring import canonicalise_requirements
        from tailoring.phase9f_starting_source_ranking import canonical_requirement_scope_fingerprint

        if extraction_scope_changed:
            # The frozen scoring snapshot independently records the historical
            # canonical rows. pre_b229_jd_scope() controls eligibility behavior
            # and is not a v1.0.3 section-inference implementation.
            previous = stable.get('canonical_requirements') or []
        else:
            from analysis_stability.stable_evidence_scoring import pre_b229_jd_scope
            with pre_b229_jd_scope():
                previous = canonicalise_requirements(historical['jd_profile'], raw)['requirements']
        fresh = canonicalise_requirements(current_jd['jd_profile'], raw)['requirements']
        previous = list(previous)
        prior_ids = {row['requirement_id'] for row in previous}
        if extraction_scope_changed:
            _require(prior_ids == set(old), 'The frozen historical canonical scope does not reproduce.')
        elif stable.get('scoring_version') in LEGACY:
            _require(prior_ids <= set(old), 'The pre-transition eligibility scope added requirements.')
        else:
            _require(prior_ids == set(old), 'The prior JD parser did not reproduce the frozen scope.')
        geometry = ('text', 'importance', 'atomic_group_id', 'group_weight_fraction')
        _require(all(all(old[row['requirement_id']].get(key) == row.get(key) for key in geometry) for row in previous),
                 'The prior JD parser did not reproduce frozen requirement geometry.')
        _require(canonical_requirement_scope_fingerprint(fresh) == current_jd['canonical_requirement_fingerprint'],
                 'The current JD parser did not reproduce the proposed scope.')
    elif active_scorer == B215:
        _require(set(new) < set(old), 'Only a strict removal-only JD eligibility transition is supported.')
    elif stable.get('scoring_version') in LEGACY:
        _require(set(new) <= set(old), 'Only removal-only or unchanged JD scope is supported.')
    else:
        _require(set(new) == set(old), 'A scoring-only upgrade requires identical canonical scope.')
    if not scope_changed:
        # P3c.2a changes credential classification, not JD scope.
        # Preserve strict equality for every other field and policy transition.
        if any(old[rid] != row for rid, row in new.items()):
            _require(all(_p3c2a_surviving_requirement_matches(old[rid], row, path)
                         for rid, row in new.items()),
                     'A surviving canonical requirement changed; scope review is required.')
            _require(historical['canonical_requirement_fingerprint'] ==
                     current_jd['canonical_requirement_fingerprint'],
                     'A credential policy migration requires identical canonical scope.')
    _require(not stable.get('matching_policy_identity') and not stable.get('effective_requirement_scope'), 'Reviewed or custom requirement scopes need separate migration.')
    stable_rows = stable.get('canonical_requirements') or []
    _require(len(stable_rows) == len(old) and sorted(r.get('requirement_id') for r in stable_rows) == sorted(old), 'Historical scoring scope does not match the bound JD.')
    return {'version': VERSION, 'old_scorer': stable['scoring_version'], 'new_scorer': active_scorer,
            'raw_jd_sha256': stored['raw_jd_sha256'], 'previous_count': len(old), 'current_count': len(new),
            'old_scope_fingerprint': historical['canonical_requirement_fingerprint'],
            'new_scope_fingerprint': current_jd['canonical_requirement_fingerprint'],
            'removed_requirements': [{'requirement_id': rid, 'text': old[rid].get('text'), 'importance': old[rid].get('importance')} for rid in sorted(set(old)-set(new))],
            'surviving_requirement_ids': sorted(new), 'historical_requirement_ids': sorted(old),
            **({'pre_b229_requirement_ids': sorted(prior_ids), 'added_requirement_ids': sorted(set(new) - set(old))}
               if scope_changed else {}),
            **({'jd_extraction_transition': {
                'from': historical_extraction_version,
                'to': current_extraction_version,
            }} if extraction_scope_changed else {})}


def authenticate_execution(execution: dict, scope: dict) -> None:
    """The old immutable scope is only an ownership/integrity check."""
    identity = execution.get('semantic_identity') or {}
    _require(bool(identity) and _fingerprint(identity) == execution.get('execution_fingerprint'), 'Frozen execution identity is inconsistent.')
    for key in ('application_id', 'confirmation_fingerprint', 'phase9e_decision_fingerprint', 'starting_snapshot_fingerprint'):
        _require(execution.get(key) == scope.get(key), 'Frozen execution differs: '+key)
    for key in ('source', 'exact_jd', 'frozen_content'):
        _require(identity.get(key) == scope.get(key), 'Frozen execution semantic identity differs: '+key)
    evidence = execution.get('evidence_snapshot') or {}
    expected_evidence = identity.get('evidence_snapshot') or {}
    _require(isinstance(evidence.get('rows'), list) and evidence.get('policy_version') == expected_evidence.get('policy_version'), 'Frozen evidence scope is missing.')
    fp = _fingerprint({'policy_version': evidence['policy_version'], 'rows': evidence['rows']})
    _require(fp == evidence.get('snapshot_fingerprint') == execution.get('evidence_snapshot_fingerprint') == expected_evidence.get('snapshot_fingerprint'), 'Frozen evidence content changed.')
    section = execution.get('section_scope') or {}
    expected_section = identity.get('section_scope') or {}
    _require(section.get('scope_fingerprint') == execution.get('section_scope_fingerprint') == expected_section.get('scope_fingerprint') and bool(section.get('scope_fingerprint')), 'Frozen section scope changed.')
    _require(_fingerprint({k: v for k, v in section.items() if k not in {'opportunity', 'selected_evidence', 'scope_fingerprint'}}) == section['scope_fingerprint'], 'Frozen section scope fingerprint does not reproduce.')
    _require(_fingerprint(section.get('selected_evidence') or []) == section.get('selected_evidence_fingerprint') == expected_section.get('selected_evidence_fingerprint'), 'Frozen selected evidence changed.')
    artifact = execution.get('source_artifact') or {}
    expected_artifact = identity.get('source_artifact') or {}
    _require(artifact.get('artifact_type') == 'docx' and isinstance(artifact.get('sha256'), str) and len(artifact['sha256']) == 64 and all(artifact.get(k) == expected_artifact.get(k) for k in ('policy_version', 'artifact_type', 'sha256', 'byte_size')), 'Frozen selected source DOCX identity is missing or inconsistent.')


def authenticate_final(*, generation: dict, prior: dict, snapshot_fingerprint: str, final_sha: str) -> None:
    _require(generation.get('status') in {'draft', 'approved'}, 'Only a fitted draft or approved generation is eligible.')
    _require(prior.get('comparison_valid') is True, 'A prior comparable actual-document receipt is required.')
    for key in ('application_id', 'generation_id'):
        _require(generation.get(key) == prior.get(key), 'Prior document receipt belongs to a different '+key)
    _require(bool(snapshot_fingerprint) and prior.get('verified_generation_snapshot_fingerprint') == snapshot_fingerprint, 'The fitted generation snapshot changed after the prior verification.')
    _require(len(final_sha) == 64 and (prior.get('document_analysis') or {}).get('final_document_sha256') == final_sha, 'The fitted DOCX differs from the prior verification.')
    _require((generation.get('fit_result') or {}).get('fit_one_page') is True and (generation.get('fit_result') or {}).get('page_count') == 1, 'A saved one-page fit is required.')


def build_preview(*, transition: dict, baseline_report: dict, generation: dict, source_artifact: dict, prior: dict, _return_material: bool = False) -> dict:
    """Run the existing actual-DOCX Phase 8 engine, without publishing a gate."""
    from tailoring.phase8_verification import build_phase8_verification, build_phase8_generation_snapshot_fingerprint
    from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
    _require(not (baseline_report.get('meta') or {}).get('document_analysis'), 'This release supports selected-base handoffs only, not an uploaded Initial document.')
    _require(not ((baseline_report.get('meta') or {}).get('jd_user_inputs') or {}).get('preferred_requirement_overrides'), 'Application-local preferred scope needs separate migration.')
    raw = baseline_report.get('raw_jd_text')
    _require(isinstance(raw, str) and hashlib.sha256(raw.encode('utf-8')).hexdigest() == transition.get('raw_jd_sha256'), 'Frozen baseline JD differs from the transition.')
    fitted_docx_path = Path(str((generation.get('fit_result') or {}).get('docx_path') or ''))
    final_sha = _file_hash(fitted_docx_path)
    snapshot = build_phase8_generation_snapshot_fingerprint(generation)
    authenticate_final(generation=generation, prior=prior, snapshot_fingerprint=snapshot, final_sha=final_sha)
    _require((prior.get('starting_document_contract') or {}).get('selected_base_docx_sha256') == source_artifact.get('sha256'), 'The prior Selected Base DOCX authority differs.')
    for key in ('before_stable_analysis', 'after_stable_analysis'):
        previous = prior.get(key) or {}
        prior_version = previous.get('scoring_version')
        scoring_policy_path = policy_path(transition['old_scorer'], transition['new_scorer']) or ()
        if transition.get('jd_extraction_transition') and prior_version == transition['old_scorer']:
            allowed_ids = transition['historical_requirement_ids']
        else:
            allowed_ids = transition['historical_requirement_ids'] if prior_version in LEGACY else transition['surviving_requirement_ids']
        if transition.get('pre_b229_requirement_ids') and prior_version in scoring_policy_path and B229A1 in scoring_policy_path:
            if scoring_policy_path.index(prior_version) < scoring_policy_path.index(B229A1) and prior_version not in LEGACY:
                allowed_ids = transition['pre_b229_requirement_ids']
        _require((prior_version in scoring_policy_path[:-1] or (transition['old_scorer'] in LEGACY and prior_version in LEGACY)) and sorted(r.get('requirement_id') for r in previous.get('canonical_requirements') or []) == allowed_ids, 'Prior native receipt does not belong to the historical scoring scope: '+key)
    _require(prior['before_stable_analysis'].get('scoring_version') == prior['after_stable_analysis'].get('scoring_version'), 'Prior native receipt mixes scoring versions.')
    stable = baseline_report.get('stable_analysis') or {}
    _require(stable.get('scoring_version') == transition['old_scorer'] and sorted(r.get('requirement_id') for r in stable.get('canonical_requirements') or []) == transition['historical_requirement_ids'], 'Frozen baseline scoring scope does not reproduce.')
    sealed, contract = build_frozen_selected_base_document_report(baseline_report=deepcopy(baseline_report), jd_text=raw, source_artifact=source_artifact)
    refresh = contract.get('scoring_scope_refresh') or {}
    _require(refresh.get('removed_ids') == [r['requirement_id'] for r in transition['removed_requirements']] and refresh.get('added_ids') == transition.get('added_requirement_ids', []) and refresh.get('current_count') == transition['current_count'], 'Actual selected-base scoring scope did not reproduce the transition.')
    result = build_phase8_verification(baseline_report=sealed, generation_state=deepcopy(generation), raw_jd_text=raw)
    _require(result.get('comparison_valid') is True, 'Fresh native Phase 8 comparison is not comparable.')
    for key in ('before_stable_analysis', 'after_stable_analysis'):
        analysis = result.get(key) or {}
        _require(analysis.get('scoring_version') == transition['new_scorer'] and sorted(r.get('requirement_id') for r in analysis.get('canonical_requirements') or []) == transition['surviving_requirement_ids'], 'Native A/B scope or scorer differs: '+key)
    _require((result.get('document_analysis') or {}).get('final_document_sha256') == final_sha == _file_hash(fitted_docx_path), 'Fitted DOCX changed during verification.')
    _require(result.get('verified_generation_snapshot_fingerprint') == snapshot, 'Native fitted snapshot identity differs.')
    # Deliberately never publish a normal verification receipt or a ready gate.
    preview = {'version': VERSION, 'status': 'native_preview_completed', 'transition': deepcopy(transition),
            'application_id': generation['application_id'], 'generation_id': generation['generation_id'],
            'prior_verification_id': prior.get('verification_id'), 'final_docx_sha256': final_sha,
            'selected_base_docx_sha256': contract['selected_base_docx_sha256'],
            'native_comparison': deepcopy(result['comparison']), 'native_verdict': result.get('verdict'),
            'native_claim_review_count': (result.get('claim_lineage') or {}).get('claim_review_required_count'),
            'native_readiness_checks': deepcopy(result.get('approval_readiness_reasons') or {}),
            'native_before_analysis': deepcopy(result['before_stable_analysis']),
            'native_after_analysis': deepcopy(result['after_stable_analysis']),
            'native_job_match_ab': deepcopy(result['job_match_ab']),
            'starting_document_contract': contract, 'approval_ready': False, 'blueprint_ready': False,
            'scope_reconfirmed': False, 'saved_as_phase8': False}
    if not _return_material:
        return preview
    from tailoring.phase9f_policy_adoption_v312b215c2 import BASE_FIELDS
    # Keep the normal native receipt's genuine readiness; the public preview
    # above intentionally remains non-persisting and never approval-ready.
    result['starting_document_contract'] = deepcopy(contract)
    result['verification_mode'] = 'selected_base_docx_vs_final_docx'
    result['initial_document_status'] = 'not_available_for_handoff'
    if (generation.get("fit_result") or {}).get("b228_base_preservation"):
        from tailoring.b228_base_preservation import bind_normal_approval_policy

        bind_normal_approval_policy(
            result, generation, raw_jd=raw, base_sha256=source_artifact["sha256"],
            base_docx=source_artifact.get("artifact_bytes"),
        )
    projection = {key: deepcopy(sealed[key]) for key in BASE_FIELDS}
    projection['document_analysis'] = deepcopy(sealed['meta']['document_analysis'])
    return {'preview': preview, 'native_result': result, 'current_base': projection}


def run_transition_preview(application_id: int, generation_id: str, *, _return_material: bool = False) -> dict:
    """Authenticate through the production readers, then recheck without writes to app records."""
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from database import phase9f_tailoring_execution_manager as manager
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from tailoring.phase9f_application_confirmation import PHASE9E_PHASE9F_D_EXACT_BINDING_VERSION
    confirmation, decision, exact_jd, _, report = manager._load_execution_inputs(int(application_id))
    _require(decision.get('phase9e_version') == PHASE9E_PHASE9F_D_EXACT_BINDING_VERSION, 'An exact Phase 9F-D handoff is required.')
    transition = classify_transition(decision=decision, current_jd=exact_jd, active_scorer=SCORING_VERSION)
    # Reproduce the old execution scope using the original historical input.
    # Do NOT change the current linked JD or tell any generation/approval path
    # that its binding is current.
    scope = manager.validate_minor_full_execution_scope(application_id=int(application_id), confirmation=confirmation,
        decision=decision, exact_jd=decision['current_jd_snapshot'])
    execution = manager.get_phase9f_tailoring_execution(int(application_id), generation_id=str(generation_id))
    generation = manager.get_tailoring_generation(int(application_id), str(generation_id))
    _require(manager.is_phase9f_normal_lifecycle_execution(execution) and isinstance(generation, dict)
             and manager._normal_generation_matches_context(execution=execution, generation=generation)
             and manager._normal_generation_is_approvable(generation), 'The selected generation is not a completed fit of this frozen execution.')
    authenticate_execution(execution, scope)
    source = manager._resolve_prepared_source_artifact(decision=decision, confirmation=confirmation, expected_identity=execution['source_artifact'])
    baseline = manager.build_effective_tailoring_report(report, decision)
    prior = get_latest_tailoring_verification(int(application_id), str(generation_id))
    _require(isinstance(prior, dict), 'No prior Phase 8 actual-document receipt is available for this fit.')
    material = build_preview(transition=transition, baseline_report=baseline, generation=generation, source_artifact=source, prior=prior, _return_material=_return_material)
    if transition['new_scorer'] != B215:
        from tailoring.phase9f_policy_adoption_v312b215c2 import read_transition_predecessor
        parent = read_transition_predecessor(application_id=int(application_id), decision=decision, transition=transition, execution=execution, source=source)
        public = material['preview'] if _return_material else material
        public['previous_acceptance_fingerprint'] = parent['acceptance_fingerprint'] if parent else None
    if _return_material:
        from tailoring.phase9f_policy_adoption_v312b215c2 import _historical_scope
        _historical_scope(decision=decision, exact_jd=exact_jd, confirmation=confirmation, execution=execution)
        material.update(decision=decision, confirmation=confirmation, execution=execution, generation=generation, source=source)
    return material


def describe_requirement_changes(historical: dict, current: dict) -> list[dict]:
    """Report changed geometry without guessing a lineage for unrelated requirement text."""
    old, new = _canonical_rows(historical), _canonical_rows(current)
    remaining_old, remaining_new = set(old) - set(new), set(new) - set(old)
    pairs = [(rid, rid) for rid in sorted(set(old) & set(new))]
    old_by_text, new_by_text = {}, {}
    for rows, remaining, by_text in ((old, remaining_old, old_by_text), (new, remaining_new, new_by_text)):
        for rid in sorted(remaining):
            text = " ".join(rows[rid]["text"].split()).casefold()
            by_text.setdefault(text, []).append(rid)
    for text in sorted(old_by_text.keys() & new_by_text.keys()):
        if len(old_by_text[text]) == len(new_by_text[text]) == 1:
            old_id, new_id = old_by_text[text][0], new_by_text[text][0]
            pairs.append((old_id, new_id))
            remaining_old.remove(old_id)
            remaining_new.remove(new_id)
    pairs.extend((rid, "") for rid in sorted(remaining_old))
    pairs.extend(("", rid) for rid in sorted(remaining_new))
    changes = []
    fields = ("text", "importance", "atomic_group_id", "group_weight_fraction")
    for old_id, new_id in pairs:
        before, after = old.get(old_id, {}), new.get(new_id, {})
        if old_id == new_id and all(before.get(key) == after.get(key) for key in fields):
            continue
        changes.append({
            "Change": "Modified" if old_id and new_id else "Removed" if old_id else "Added",
            "Requirement": after.get("text") or before.get("text"),
            "Previous wording": before["text"] if old_id and new_id and before["text"] != after["text"] else None,
            "Previous ID": old_id, "Current ID": new_id,
            "Previous importance": before.get("importance"), "Current importance": after.get("importance"),
            "Previous parent": before.get("atomic_group_id"), "Current parent": after.get("atomic_group_id"),
            "Previous weight share": before.get("group_weight_fraction"),
            "Current weight share": after.get("group_weight_fraction"),
        })
    return changes


def _render_base_reconfirmation(st, application_id, decision, transition):
    from database.db_manager import get_application_by_id
    from database.phase9f_application_confirmation_manager import reconfirm_existing_tailoring_base
    from database.phase9f_tailoring_execution_manager import prepare_or_reuse_phase9f_tailoring_execution

    key = f"b229e_{application_id}_{decision['decision_fingerprint']}_{transition['new_scope_fingerprint']}_{transition['new_scorer']}"
    intensity = (decision.get("phase9f_d_execution") or {}).get("confirmed_intensity")
    if intensity == "reuse":
        intensity = st.radio("Tailoring intensity for this Base", ["minor", "full"], format_func=str.title, key=key+"_intensity")
    st.caption("Reconfirm this Base to continue tailoring in the same session. Earlier drafts and verifications remain in history.")
    reviewed = st.checkbox("I confirm the existing Tailoring Base under the current scoring scope.", key=key+"_ack")
    if not st.button("Reconfirm existing Tailoring Base", type="primary", disabled=not reviewed, key=key+"_reconfirm"):
        return
    try:
        with st.spinner("Authenticating the same Base and refreshing the binding..."):
            reconfirm_existing_tailoring_base(
                application_id, decision_fingerprint=decision["decision_fingerprint"],
                transition=transition, explicitly_confirmed=reviewed, confirmed_intensity=intensity,
            )
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        st.error("Reconfirmation withheld: " + str(exc))
        return
    try:
        prepare_or_reuse_phase9f_tailoring_execution(application_id=application_id)
        message = "Tailoring Base reconfirmed. Continue with the current Phase 9F tailoring controls."
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        message = "Tailoring Base reconfirmed. Start Phase 9F preparation from Step 5."
        st.session_state[f"phase9e_action_error_{application_id}"] = "Phase 9F preparation: " + str(exc)
    application = get_application_by_id(application_id)
    st.session_state["latest_report"] = application["report"]
    st.session_state["resume_filename"] = application["resume_filename"]
    st.session_state[f"phase9e_flash_{application_id}"] = message
    st.rerun()


def render_transition_preview(st, *, application_id: int, decision: dict) -> None:
    """No automatic scoring and no state promotion on opening a stale application."""
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from database.jd_library_manager import get_exact_job_description_for_application
    from database.tailoring_generation_control import list_tailoring_generations
    from tailoring.phase9f_application_confirmation import PHASE9E_PHASE9F_D_EXACT_BINDING_VERSION
    if decision.get('phase9e_version') != PHASE9E_PHASE9F_D_EXACT_BINDING_VERSION or decision.get('scope_activation_status') != 'active' or decision.get('current_scope_status') != 'stale':
        return
    from database.tailoring_verification_manager import get_latest_tailoring_verification

    st.subheader("Recover the Tailoring Base binding")
    source = (decision.get("starting_snapshot") or {}).get("source_identity") or {}
    st.caption(f"Tailoring Base · {source.get('source_display_name') or source.get('source_type')} · {source.get('source_id') or 'Unavailable'}")
    st.warning("Binding status: historical. Generation and approval require the current scope.")
    historical = decision.get("current_jd_snapshot") or {}
    try:
        current = get_exact_job_description_for_application(application_id) or {}
        if not current:
            raise ValueError("The exact linked JD is unavailable.")
        same_text = historical.get("raw_text") == current.get("raw_text")
        st.caption("Raw JD unchanged" if same_text else "Raw JD changed")
        changes = describe_requirement_changes(historical, current)
        st.caption(f"Canonical requirements: {len(historical['canonical_requirements'])} → {len(current['canonical_requirements'])}")
        if changes:
            st.caption("The current canonical scope differs from the scope saved with this binding.")
            st.dataframe(changes, hide_index=True, width="stretch")
        elif same_text:
            st.caption("Canonical scope unchanged. The scoring policy changed.")
        if not same_text:
            raise ValueError("This recovery keeps the original exact JD. Review the linked JD before changing the Tailoring Base.")
        transition = classify_transition(decision=decision, current_jd=current, active_scorer=SCORING_VERSION)
    except (ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        st.info("Same-Base reconfirmation unavailable: " + str(exc))
        return

    _render_base_reconfirmation(st, application_id, decision, transition)
    try:
        fitted = [g for g in list_tailoring_generations(application_id)
                  if (g.get("fit_result") or {}).get("fit_one_page") is True]
        versions = {}
        different_binding = missing_docx = missing_receipt = 0
        for generation in fitted:
            fit = generation["fit_result"]
            gid = str(generation["generation_id"])
            if (generation.get("status") not in {"draft", "approved"}
                    or generation.get("phase9e_decision_fingerprint") != decision["decision_fingerprint"]):
                different_binding += 1
                continue
            if not Path(fit.get("docx_path") or "").is_file():
                missing_docx += 1
                continue
            prior = get_latest_tailoring_verification(application_id, gid, read_only=True)
            if prior and prior.get("comparison_valid") is True and (prior.get("document_analysis") or {}).get("final_document_sha256"):
                versions[gid] = generation
            else:
                missing_receipt += 1
    except (ValueError, RuntimeError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        st.warning("Fitted history unavailable: " + str(exc))
        return
    st.caption(f"Saved one-page fits: {len(fitted)}. Available for policy recheck: {len(versions)}.")
    if different_binding:
        st.caption(f"Fits from another binding or archived versions: {different_binding}.")
    if missing_docx:
        st.caption(f"Fitted DOCX unavailable: {missing_docx}.")
    if missing_receipt:
        st.caption(f"Compatible prior verification unavailable: {missing_receipt}.")
    if not versions:
        st.info("Policy recheck needs a fitted DOCX and its prior verification from this binding. You can reconfirm the Base above.")
        return
    st.subheader("Recheck a saved fitted résumé")
    gid = st.selectbox('Existing fitted version to recheck', list(versions),
        format_func=lambda value: f"{versions[value]['status'].title()} · {value[:8]}", key=f'b215c_preview_generation_{application_id}')
    from tailoring.phase9f_policy_adoption_v312b215c2 import accept_policy_transition, preview_identity
    preview_key = f'b215c2_preview_{application_id}_{gid}_{transition["new_scorer"]}_{transition["new_scope_fingerprint"]}_{decision["decision_fingerprint"]}'
    if st.button('Recheck existing fitted résumé under current scoring policy', key=f'b215c_preview_run_{application_id}'):
        try:
            st.session_state[preview_key] = run_transition_preview(application_id, gid)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
            st.session_state.pop(preview_key, None)
            st.error('Recheck withheld: '+str(exc))
            return
    result = st.session_state.get(preview_key)
    if not isinstance(result, dict) or result.get('transition') != transition:
        return
    cmp = result['native_comparison']
    cols = st.columns(3)
    cols[0].metric('Selected Base Job Match', cmp['before_score'])
    cols[1].metric('Fitted Job Match', cmp['after_score'], delta=cmp['score_delta'])
    cols[2].metric('Required/Core delta', cmp['required_core_coverage_delta'])
    st.caption('Native verdict: '+str(result['native_verdict'])+' · Preview only until explicitly accepted.')
    if cmp.get('important_regressions'):
        st.warning('Required/Core regression still detected. Acceptance of the policy does not approve this draft.')
        st.dataframe(cmp['important_regressions'], hide_index=True)
    st.download_button('Download policy transition recheck JSON', data=json.dumps(result, ensure_ascii=False, indent=2, default=str).encode('utf-8'),
        file_name=f'phase8_policy_transition_preview_{application_id}_{gid[:8]}.json', mime='application/json', on_click='ignore', key=f'b215c_preview_download_{application_id}')
    if (decision.get('phase9f_d_execution') or {}).get('confirmed_intensity') != 'full':
        st.caption('Durable policy acceptance is currently supported for Full tailoring only; Minor and Reuse remain subject to their normal scope confirmation.')
        return
    reviewed = preview_identity(result)
    ack = st.checkbox('I accept the updated scoring requirements while retaining my exact Tailoring Base and fitted résumé.', key=f'b215c2_ack_{application_id}_{reviewed}')
    if st.button('Accept updated scoring policy and retain existing résumé', disabled=not ack, key=f'b215c2_accept_{application_id}_{reviewed}'):
        try:
            with st.spinner('Revalidating exact documents and saving the policy transition...'):
                accepted = accept_policy_transition(application_id, gid, reviewed_fingerprint=reviewed, explicitly_confirmed=ack)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
            st.error('Policy acceptance withheld: '+str(exc))
            return
        from tailoring.phase9f_workspace_restore_v312b216c2 import queue_accepted_restore
        queue_accepted_restore(st.session_state, application_id, accepted)
        st.session_state.pop(preview_key,None)
        st.session_state[f'phase9e_flash_{application_id}'] = ('Updated scoring scope accepted. The existing fitted résumé and original source are retained. '
            + ('Current native Phase 8 verification is saved; approval remains explicit.' if accepted['approval_floor_ready_at_acceptance'] else 'Current native verification is saved, but the approval floor is not met.'))
        st.rerun()
