"""Display projection for B2.27a-1 using complete actual project readbacks."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from math import fsum, isfinite

from tailoring.phase9f_independent_bullet_scores_v312b214b import (
    HARD, MAX_INSPECTION_POOL, MAX_INSPECTION_PROJECTS, VERSION as LINK_VERSION,
    validated_catalog, validated_rank_weights,
)
from tailoring.phase9f_joint_resume_optimizer_v2_6 import _support
from tailoring.project_title_resolution_v1 import clean, full_title, mutually_resolve_project, title_key

SIDES = ('base', 'final')
# V4 predates the competition receipt, but uses the same saved coverage_points
# and requirement-match contract as the independent wording scorer.
LEGACY_RANKING_VERSION = 'phase6b1-project-ranking-v4'


def _pair_projects(base, final):
    for side in (base, final):
        titles = [title_key(full_title(row)) for row in side]
        ids = [clean(row['project_id']) for row in side if row.get('project_id')]
        if ('' in titles or len(titles) != len(set(titles)) or len(ids) != len(set(ids))):
            raise ValueError('A document has duplicate or ambiguous project identities.')
    pairs, matched = [], set()
    for original in base:
        fitted, method = mutually_resolve_project(original, base, final)
        if fitted is None and method != 'no_title_match':
            raise ValueError('Selected Base and Final Tailored project identities conflict (' + method + ').')
        if fitted is not None:
            matched.add(id(fitted))
        pairs.append((original, fitted))
    pairs.extend((None, fitted) for fitted in final if id(fitted) not in matched)
    return pairs


def _score_inputs(projects, identities, baseline, raw_jd, scoring_version, saved_jd_hash):
    from tailoring.stable_tailoring_ranking import (
        EVIDENCE_MAPPING_VERSION, PROJECT_RANKING_VERSION, QUALIFICATION_PROJECT_RANKING_VERSION,
    )

    catalog = validated_catalog(baseline, raw_jd)
    debug = projects.get('deterministic_rule_debug') or {}
    receipt = debug.get('project_selection_competition') or {}
    selection = projects.get('selection_debug') or {}
    ranking_version = selection.get('ranking_version')
    profile = selection.get('candidate_profile_fingerprint')
    jd_hash = sha256(raw_jd.encode('utf-8')).hexdigest()
    if saved_jd_hash != jd_hash:
        raise ValueError('The generation has no matching exact-JD receipt.')
    if (not scoring_version or baseline['stable_analysis'].get('scoring_version') != scoring_version
            or ranking_version not in (LEGACY_RANKING_VERSION, PROJECT_RANKING_VERSION, QUALIFICATION_PROJECT_RANKING_VERSION)
            or selection.get('evidence_mapping_version') != EVIDENCE_MAPPING_VERSION
            or not profile):
        raise ValueError('The saved ranking or canonical JD uses a different scoring policy.')
    if receipt:
        if (receipt.get('schema') != 'phase9f-project-selection-competition-v1'
                or receipt.get('jd_sha256') != jd_hash or receipt.get('scoring_version') != scoring_version
                or receipt.get('ranking_version') != ranking_version
                or receipt.get('candidate_profile_fingerprint') != profile):
            raise ValueError('The saved competition receipt differs from the exact JD or scoring policy.')
    elif ranking_version != LEGACY_RANKING_VERSION:
        raise ValueError('The saved ranking is missing its competition receipt.')
    ranks = projects.get('candidate_project_ranking')
    if not isinstance(ranks, list) or not all(isinstance(row, dict) for row in ranks):
        raise ValueError('Saved project ranking is missing or malformed.')
    weights, inputs = {}, {}
    for identity in identities:
        name = identity['project']
        rank, method = mutually_resolve_project(identity, identities, ranks)
        if rank is None:
            raise ValueError(name + ' has no unambiguous saved ranking (' + method + ').')
        if (rank.get('ranking_version') != ranking_version
                or rank.get('candidate_profile_fingerprint') != profile):
            raise ValueError(name + ' has an incompatible saved ranking policy.')
        try:
            local = validated_rank_weights(rank, catalog)
        except (TypeError, ValueError) as exc:
            raise ValueError(name + ' has an invalid ranking. ' + str(exc)) from exc
        inputs[name] = rank, local
        for rid, weight in local.items():
            weights[rid] = max(weights.get(rid, 0.0), weight)
    return catalog, weights, inputs


def saved_rank_calculations(inputs, *, policy_status, validation_reason=''):
    """Project the saved requirement decisions and reconcile their stored points.

    The row values come from the saved project ranking. The formula replay uses
    the same ranking policy constants as production and is marked separately
    from the persisted ``coverage_points`` value.
    """
    from tailoring.stable_tailoring_ranking import (
        _IMPORTANCE_POINTS, _MATCH_VALUES, PROJECT_RANKING_VERSION,
        QUALIFICATION_PROJECT_RANKING_VERSION,
    )

    rows = {}
    evidence_owners = {}
    for project, (rank, _weights) in inputs.items():
        for match in rank.get('requirement_matches') or []:
            if not isinstance(match, dict):
                continue
            rid = clean(match.get('requirement_id'))
            if not rid:
                continue
            for evidence_id in match.get('evidence_ids') or []:
                if isinstance(evidence_id, str) and evidence_id:
                    evidence_owners.setdefault((project, evidence_id), []).append(rid)

    for project, (rank, _weights) in inputs.items():
        by_id = {}
        formula_compatible = rank.get('ranking_version') in {
            LEGACY_RANKING_VERSION, PROJECT_RANKING_VERSION, QUALIFICATION_PROJECT_RANKING_VERSION,
        }
        qualification_first = rank.get('qualification_first', True) is not False
        for match in rank.get('requirement_matches') or []:
            if not isinstance(match, dict):
                continue
            rid = clean(match.get('requirement_id'))
            if not rid:
                continue
            importance = clean(match.get('importance')).casefold()
            label = clean(match.get('match_label')).casefold()
            base = _IMPORTANCE_POINTS.get(importance) if formula_compatible else None
            if formula_compatible and base is None and not qualification_first:
                base = _IMPORTANCE_POINTS['required']
            fraction = match.get('group_weight_fraction')
            saved_points = match.get('coverage_points')
            try:
                fraction = float(fraction)
                if not isfinite(fraction):
                    fraction = None
            except (TypeError, ValueError):
                fraction = None
            try:
                saved_points = float(saved_points)
                if not isfinite(saved_points):
                    saved_points = None
            except (TypeError, ValueError):
                saved_points = None
            multiplier = _MATCH_VALUES.get(label) if formula_compatible else None
            replay = (round(base * fraction * multiplier, 4)
                      if base is not None and fraction is not None and multiplier is not None else None)
            evidence_ids = [value for value in match.get('evidence_ids') or [] if isinstance(value, str) and value]
            overlaps = sorted({other for evidence_id in evidence_ids
                               for other in evidence_owners.get((project, evidence_id), []) if other != rid})
            by_id[rid] = {
                'project': project,
                'requirement_id': rid,
                'requirement_text': clean(match.get('requirement_text') or match.get('text')),
                'importance': clean(match.get('importance')),
                'match_label': clean(match.get('match_label')),
                'group_weight_fraction': fraction,
                'saved_coverage_points': saved_points,
                'policy_base_points': base,
                'policy_match_multiplier': multiplier,
                'policy_replay_points': replay,
                'policy_replay_reconciles_saved': (
                    None if replay is None or saved_points is None
                    else abs(replay - saved_points) <= 0.0001
                ),
                'evidence_ids': evidence_ids,
                'evidence_snippets': list(match.get('evidence_snippets') or []),
                'source': clean(match.get('source')),
                'mapping_similarity': match.get('mapping_similarity'),
                'evidence_mapping_version': clean(match.get('evidence_mapping_version')),
                'ranking_version': clean(rank.get('ranking_version')),
                'overlapping_requirement_ids_on_same_evidence': overlaps,
                'selection_reason': clean(rank.get('reason')),
                'calculation_status': policy_status,
                'policy_validation_reason': validation_reason,
            }
        rows[project] = by_id
    return rows


def _points(ids, weights):
    return fsum(weights[rid] for rid in sorted(ids))


def coverage_summary(rows, weights):
    """Fold the same link sets over a project or over the checked projects."""
    if not rows:
        return None
    sets = {}
    for side in SIDES:
        scopes = [row[side]['ids'] for row in rows]
        sets[side] = None if any(ids is None for ids in scopes) else frozenset().union(*scopes)
    before, after = sets['base'], sets['final']
    summary = {
        'base_points': None if before is None else _points(before, weights),
        'final_points': None if after is None else _points(after, weights),
        'delta': None, 'gained': None, 'lost': None,
    }
    if before is not None and after is not None:
        gained, lost = after - before, before - after
        summary.update(delta=_points(gained, weights) - _points(lost, weights),
                       gained=tuple(sorted(gained)), lost=tuple(sorted(lost)))
    return summary


def _wording_links(texts, rank, local, evaluator):
    if len(texts) > MAX_INSPECTION_POOL or any(not text or len(text) > 1200 for text in texts):
        raise ValueError('The actual bullet wording exceeds the saved-link inspection limits.')
    if not local:
        return dict.fromkeys(texts, frozenset())

    def exact_evaluation(*, bullets, ranking_row):
        result = evaluator(bullets=bullets, ranking_row=ranking_row)
        if isinstance(result, list) and any(
            not isinstance(row, dict) or row.get('bullet_text') != text
            for row, text in zip(result, bullets)
        ):
            return None
        return result

    links, reason = _support([{'text': text} for text in texts], deepcopy(rank), exact_evaluation)
    if links is None:
        raise ValueError(reason)
    if any(ids - local.keys() for ids in links):
        raise ValueError('JD link evaluator returned non-scoring requirements.')
    return {text: frozenset(ids) for text, ids in zip(texts, links)}


def _side(document, other, side, links, weights, reason, *, missing, other_missing):
    if missing:
        return {'present': None, 'bullets': [], 'ids': None, 'points': None, 'reason': reason}
    texts = document['bullets'] if document else []
    before = Counter(texts)
    opposite = Counter(other['bullets'] if other else [])
    bullets = []
    for text in texts:
        shared = opposite[text]
        status = 'Removed' if side == 'base' else 'Added'
        if shared >= before[text]:
            status = 'Retained'
        elif shared:
            status = f'Repeated wording ({shared} retained of {before[text]})'
        if other_missing:
            status = 'Comparison unavailable'
        ids = links.get(text)
        bullets.append({
            'text': text, 'status': status, 'ids': ids,
            'points': None if ids is None else _points(ids, weights),
            'lineage': (document.get('lineage') or {}).get(text, ()) if before[text] == 1 else (),
        })
    ids = None if any(b['ids'] is None for b in bullets) else frozenset().union(*(b['ids'] for b in bullets))
    return {'present': document is not None, 'bullets': bullets, 'ids': ids,
            'points': None if ids is None else _points(ids, weights), 'reason': reason if ids is None else ''}


def build_comparison(base, final, projects, baseline, raw_jd, scoring_version, *,
                     saved_jd_hash=None, base_error='', final_error='', evaluator=None):
    """Project inputs represent complete, verified readbacks in document order."""
    if evaluator is None:
        from tailoring.stable_tailoring_ranking import build_bullet_evidence_priorities
        evaluator = build_bullet_evidence_priorities

    pairs = _pair_projects(base or [], final or [])
    identities = [
        {'project': (current or original)['project'],
         'project_id': (current or {}).get('project_id') or (original or {}).get('project_id')}
        for original, current in pairs
    ]
    if len({title_key(row['project']) for row in identities}) != len(identities):
        raise ValueError('The documents have conflicting project display identities.')
    reason = ''
    try:
        if base is None or final is None:
            raise ValueError('Complete project readbacks from both documents are required for saved-link points.')
        if len(pairs) > MAX_INSPECTION_PROJECTS:
            raise ValueError('Too many actual projects for saved-link inspection.')
        catalog, weights, inputs = _score_inputs(projects, identities, baseline, raw_jd, scoring_version, saved_jd_hash)
    except (AttributeError, TypeError, ValueError) as exc:
        catalog, weights, inputs = {}, {}, {}
        reason = str(exc)
    rows = []
    diagnostic_inputs = dict(inputs)
    if not diagnostic_inputs:
        ranks = projects.get('candidate_project_ranking') or []
        if isinstance(ranks, list):
            for identity in identities:
                rank, _method = mutually_resolve_project(identity, identities, ranks)
                if rank is not None:
                    diagnostic_inputs[identity['project']] = (rank, {})
    rank_calculations = saved_rank_calculations(
        diagnostic_inputs,
        policy_status='validated_current' if inputs else 'historical_or_unverified',
        validation_reason=reason,
    )
    for (original, current), identity in zip(pairs, identities):
        name = identity['project']
        row = {
            **identity, 'status': 'Retained' if original and current else 'Added' if current else 'Removed',
            'saved_rank_calculations': rank_calculations.get(name, {}),
        }
        rank_input = diagnostic_inputs.get(name)
        row['saved_selection_reason'] = clean(rank_input[0].get('reason')) if rank_input else ''
        removal_records = projects.get('projects_to_remove_or_deprioritize') or []
        removal, _removal_method = mutually_resolve_project(identity, identities, removal_records)
        row['saved_project_decision_reason'] = clean(removal.get('reason')) if removal else ''
        if base is None or final is None:
            row['status'] = 'Comparison unavailable'
        links, issue = {}, reason
        if name in inputs:
            texts = list(dict.fromkeys(text for document in (original, current) if document
                                       for text in document['bullets']))
            try:
                links = _wording_links(texts, *inputs[name], evaluator)
            except ValueError as exc:
                issue = str(exc)
        row['base'] = _side(original, current, 'base', links, weights, base_error or issue,
                            missing=base is None, other_missing=final is None)
        row['final'] = _side(current, original, 'final', links, weights, final_error or issue,
                             missing=final is None, other_missing=base is None)
        rows.append(row)
    return {'projects': rows, 'catalog': deepcopy(catalog), 'weights': weights,
            'metric_version': LINK_VERSION, 'ranking_calculation_source': 'saved_rank_rows_and_shared_policy'}

