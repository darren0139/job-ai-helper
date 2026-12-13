"""Qualification-first adapter for independently verified actual-document evidence."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256

from analysis_stability.qualification_first_v1 import (
    POLICY, build_scope, jd_sha256, project_rows, score_candidate,
)
from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from tailoring.phase8_auto_verification import phase8_verification_is_current
from tailoring.phase9f_native_bonus_v312b220 import (
    _bonus_lanes_from_bound_rows, native_selection, phase8_native_bonus, shortlist_priorities,
)


def build_candidate_analysis(stable, raw_jd, *, scope=None, facts=None, policy=None):
    """Return a detached lane projection and a separate candidate headline."""
    if stable.get('scoring_version') != SCORING_VERSION:
        raise ValueError('Qualification candidate needs the current native evidence scorer')
    source_rows = stable['canonical_requirements']
    if scope is not None and policy is not None and scope.get('policy') != policy:
        raise ValueError('Qualification policy does not match the supplied scope')
    candidate_scope = build_scope(source_rows, raw_jd, policy=policy or POLICY) if scope is None else scope
    rows = project_rows(source_rows, raw_jd, candidate_scope)
    return {
        'policy': candidate_scope['policy'],
        'scope': candidate_scope,
        'measurements': score_candidate(rows, candidate_scope, facts=facts),
        'downstream_analysis': {
            **deepcopy(stable),
            'canonical_requirements': rows,
            'qualification_first_scope_sha256': candidate_scope['scope_sha256'],
            'qualification_first_policy': candidate_scope['policy'],
        },
    }


def bind_canary_analysis(stable, raw_jd, binding):
    from analysis_stability.qualification_first_v2 import POLICY as V2

    if (not isinstance(binding, dict) or binding.get('policy') != V2
            or not isinstance(binding.get('namespace'), str)
            or len(binding['namespace']) != 64
            or any(char not in '0123456789abcdef' for char in binding['namespace'])):
        raise ValueError('An exact V2 canary policy and namespace are required')
    analysis = build_candidate_analysis(stable, raw_jd, policy=V2)
    scope = analysis['scope']
    if (scope['scope_sha256'] != binding.get('scope_sha256')
            or scope['jd_sha256'] != binding.get('jd_sha256')
            or analysis['measurements']['qualification_match'] is None):
        raise ValueError('The live native input differs from the frozen qualification canary')
    return analysis


def _compare_bound_candidates(before, after, *, raw_jd):
    """Compare documents already bound by the adapter's actual-document caller."""
    left, right = (x['downstream_analysis'] for x in (before, after))
    if before['scope'] != after['scope'] or before['scope']['jd_sha256'] != jd_sha256(raw_jd):
        raise ValueError('Qualification candidates have different or unavailable evidence scopes')
    a, b = (x['measurements']['qualification_match'] for x in (before, after))
    lanes, rows = _bonus_lanes_from_bound_rows(left['canonical_requirements'],
                                               right['canonical_requirements'], raw_jd)
    bonus = {'status': 'verified', 'lanes': lanes, 'requirements': rows}
    if a is None or b is None:
        return {'decision': {'decision': 'unavailable', 'reason': 'qualification_headline_unavailable'},
                'bonus_lanes': lanes, 'headline_delta': None}
    return {'decision': native_selection(left, right, bonus, b - a),
            'bonus_lanes': lanes, 'headline_delta': round(b - a, 4),
            'shortlist_priorities': shortlist_priorities(
                {'raw_jd_text': raw_jd, 'stable_analysis': left}, raw_jd)}


def project_verified_phase8(receipt, generation, *, raw_jd, frozen_base_bytes, final_path, facts=None, policy=None):
    """Read the same exact Phase 8 evidence into a separate, non-approving receipt."""
    if not isinstance(frozen_base_bytes, bytes) or not frozen_base_bytes:
        raise ValueError('Actual frozen Selected Base bytes are required')
    if not all(receipt.get(field) for field in ('application_id', 'generation_id', 'verification_id',
                                                'verification_fingerprint', 'verified_generation_snapshot_fingerprint')):
        raise ValueError('Persisted Phase 8 identity is required')
    if (receipt['application_id'] != generation.get('application_id')
            or receipt['generation_id'] != generation.get('generation_id')
            or not phase8_verification_is_current(receipt, generation)):
        raise ValueError('Current exact fitted generation verification is required')
    base_sha = sha256(frozen_base_bytes).hexdigest()
    native = phase8_native_bonus(receipt, raw_jd=raw_jd, final_path=final_path,
                                 selected_base_sha256=base_sha)
    if native['status'] != 'verified':
        raise ValueError(native['reason'])
    a = build_candidate_analysis(receipt['selected_base_analysis']['stable_analysis'], raw_jd, facts=facts, policy=policy)
    b = build_candidate_analysis(receipt['after_stable_analysis'], raw_jd, scope=a['scope'], facts=facts)
    comparison = _compare_bound_candidates(a, b, raw_jd=raw_jd)
    return {
        'policy': a['policy'],
        'status': 'candidate_only',
        'application_id': receipt['application_id'],
        'generation_id': receipt['generation_id'],
        'verification_id': receipt['verification_id'],
        'verification_fingerprint': receipt['verification_fingerprint'],
        'jd_sha256': native['jd_sha256'],
        'base_docx_sha256': base_sha, 'fitted_docx_sha256': native['after_docx_sha256'],
        'scope': a['scope'],
        'base': a['measurements'], 'fitted': b['measurements'],
        'comparison': comparison,
    }
