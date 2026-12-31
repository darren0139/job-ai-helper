"""Read-only recovery of stale project ranking inputs."""
from copy import deepcopy
from hashlib import sha256

def recover_projects(generation, execution, baseline, raw_jd, policy, jd_hash):
    from tailoring.stable_tailoring_ranking import (
        build_candidate_evidence_profile, rank_projects_deterministically,
        EVIDENCE_MAPPING_VERSION, PROJECT_RANKING_VERSION, QUALIFICATION_PROJECT_RANKING_VERSION)
    projects = generation.get('projects') or {}
    selection = projects.get('selection_debug') or {}
    receipt = (projects.get('deterministic_rule_debug') or {}).get('project_selection_competition') or {}
    if not receipt or receipt.get('scoring_version') == policy:
        return projects, ''
    def require(condition, message):
        if not condition:
            raise ValueError(message)
    try:
        provenance = (generation.get('generation_settings') or {}).get('phase9f_f_provenance') or {}
        require(jd_hash and jd_hash == sha256(raw_jd.encode('utf-8')).hexdigest()
                == receipt.get('jd_sha256'), 'Exact JD mismatch')
        require(generation.get('application_id') == execution.get('application_id')
                and generation.get('generation_id') in (
                    execution.get('generation_id'),
                    (execution.get('stage_outputs') or {}).get('normal_phase8', {}).get('generation_id')),
                'Generation binding mismatch')
        for field in ('execution_fingerprint', 'evidence_snapshot_fingerprint',
                      'exact_jd_identity_fingerprint', 'phase9e_decision_fingerprint'):
            require(provenance.get(field) and provenance[field] == execution.get(field),
                    'Provenance mismatch: ' + field)
        require(receipt.get('schema') == 'phase9f-project-selection-competition-v1'
                and receipt.get('ranking_version') == selection.get('ranking_version')
                and selection.get('ranking_version') in (PROJECT_RANKING_VERSION, QUALIFICATION_PROJECT_RANKING_VERSION)
                and selection.get('evidence_mapping_version') == EVIDENCE_MAPPING_VERSION,
                'Incompatible historical ranking contract')
        stable = baseline.get('stable_analysis') or {}
        require(policy and stable.get('scoring_version') == policy
                and baseline.get('raw_jd_text') == raw_jd, 'Current canonical analysis unavailable')
        candidates = generation.get('candidate_pool')
        ranks = projects.get('candidate_project_ranking')
        require(isinstance(candidates, list) and isinstance(ranks, list)
                and candidates and len(candidates) == len(ranks), 'Incomplete saved candidate pool')
        profile = build_candidate_evidence_profile(deepcopy(candidates))
        pin = selection.get('candidate_profile_fingerprint')
        require(pin and pin == profile.get('fingerprint') == receipt.get('candidate_profile_fingerprint'),
                'Candidate profile fingerprint mismatch')
        def key(row):
            return str(row.get('title') or row.get('display_title') or '').strip().casefold()
        keys = [key(row) for row in candidates]
        require(all(keys) and len(set(keys)) == len(keys)
                and sorted(keys) == sorted(key(row) for row in ranks), 'Candidate identity mismatch')
        require(all(row.get('candidate_profile_fingerprint') == pin
                    and row.get('ranking_version') == selection.get('ranking_version') for row in ranks),
                'Historical ranking row identity mismatch')
        ranked, debug = rank_projects_deterministically(
            ranked_rows=deepcopy(ranks), project_candidates=deepcopy(candidates),
            stable_analysis=deepcopy(stable))
        require(len(ranked) == len(ranks) and sorted(key(row) for row in ranked) == sorted(keys)
                and debug.get('candidate_profile', {}).get('fingerprint') == pin,
                'Reconstructed ranking identity mismatch')
        result = deepcopy(projects)
        result['candidate_project_ranking'] = ranked
        result['selection_debug'].update(ranking_version=debug['ranking_version'],
            evidence_mapping_version=debug['evidence_mapping_version'])
        # This is an ephemeral inspection receipt, not a new selection competition.
        result['deterministic_rule_debug']['project_selection_competition'] = {
            'schema': 'phase9f-project-selection-competition-v1',
            'jd_sha256': jd_hash, 'scoring_version': policy,
            'ranking_version': debug['ranking_version'], 'candidate_profile_fingerprint': pin,
            'steps': [], 'inspection_only': True}
        return result, 'JD-link points reconstructed under current policy from saved candidate evidence; historical selection unchanged.'
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return projects, 'JD-link recovery unavailable: ' + str(exc)
