"""Opt-in B2.21 qualification policy over exact, already matched native JD rows."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from math import isfinite
import re

from analysis_stability.stable_evidence_scoring import (
    IMPORTANCE_WEIGHTS, MATCH_VALUES, SCORING_VERSION, requirement_is_score_eligible,
)

POLICY = 'b221-qualification-first-v1'
HARD_LANES = frozenset({'required', 'core', 'deal_breaker'})
BONUS_LANES = ('preferred', 'supporting')
MATCH_LANES = HARD_LANES | set(BONUS_LANES)
MANDATORY = re.compile(
    r'^(?:(?:the )?(?:candidate|applicant)s?\s+)?(?:must (?:have|hold|possess|demonstrate|be able to)\b|'
    r'needs? to (?:have|hold|demonstrate)\b|required to (?:have|hold|possess)\b|minimum\b|at least\b)'
    r'|^(?:experience\s*:\s*)?\d+\s*(?:\+|[-–]\s*\d+)?\s*years?\b'
    r'|\b(?:experience|proficiency|knowledge|certification|degree|fluency)\b'
    r'[^;]{0,140}\b(?:(?:is|are)\s+(?:mandatory|required)|required(?:\s*(?:[.,]|$)|\s+for\b))', re.I)
PREFERRED = re.compile(
    r'\b(?:added advantage|an advantage|nice to have|a plus|desirable|preferred|would be useful|'
    r'helpful but not required|not (?:strictly )?required)\b', re.I)
FAMILIARITY = re.compile(
    r'^(?:basic\s+(?:knowledge|understanding)|familiar(?:ity| with)\b|exposure\b|'
    r'(?:ability|willingness) to learn\b|strong interest in\b)', re.I)
QUALIFICATION = re.compile(
    r'^(?:a |an )?(?:(?:prior|previous|proven|demonstrated|hands-on|relevant|strong|solid|sound|'
    r'working|good|practical|equivalent|professional|deep)\s+)*'
    r'(?:experience|proficien(?:cy|t)|knowledge|understanding|degree|diploma|certification|'
    r'(?:bachelor|master)(?:[’\']s)?(?: degree)?|ability|skills?|track record|fluent)\b', re.I)
ELIGIBILITY = re.compile(
    r'^(?:(?:the )?(?:candidate|applicant)s?\s+)?(?:must (?:be |have )?)?'
    r'(?:(?:currently |legally )?(?:authori[sz]ed|eligible) to work|(?:the )?right to work)'
    r'|\b(?:citizens?|citizenship|permanent residents?|singaporeans) only\b'
    r'|\b(?:must be|open to) (?:[\w-]+ ){0,3}(?:citizens?|permanent residents?)\b'
    r'|\b(?:recent|fresh) grad(?:uate)?s?\b.{0,100}\b(?:up to|no more than|less than|within)\b'
    r'|\bgraduat(?:ion|ed)\b.{0,60}\b(?:within|between)\b'
    r'|\b(?:must be |required to be )available\s+(?:to start|for|from|on)\b', re.I)
DATE_BOUND = re.compile(r'\b(?:grad(?:uate|uation|uated|s)?|years?|start date|available to start)\b', re.I)
FUTURE = re.compile(
    r'^(?:(?:you|the (?:candidate|successful applicant))\s+(?:will|(?:are|is) expected to)\b|'
    r'(?:you are )?responsible for\b)', re.I)
DUTY = re.compile(
    r'^(?:act|analyse|analyze|assist|backport|build|choose|collaborate|continually|contribute|coordinate|'
    r'create|debug|define|deliver|deploy|design|develop|document|drive|ensure|establish|execute|'
    r'explore|facilitate|follow|guide|help|identify|implement|improve|integrate|investigate|lead|'
    r'maintain|manage|monitor|operate|optimi[sz]e|oversee|own|partner|participate|perform|plan|'
    r'prepare|provide|recommend|reconcile|review|run|strengthen|support|take ownership|test|'
    r'translate|troubleshoot|update|use|using|work(?:ing)?|write)\b', re.I)
CONTEXT = re.compile(
    r'^(?:salary\b|monthly base salary\b|medical insurance\b|phone allowance\b|office is located\b|'
    r'(?:please )?find out more\s*:|we regret to inform\b|(?:if you feel|interested applicants).{0,150}\bapply\b|'
    r'(?:you will |throughout .{0,70} you will )(?:gain|receive|be trained)\b|'
    r'qualifications\s*(?:&|and)\s*experience\s*$)', re.I)
MIXED_SEPARATOR = re.compile(
    r'\s*;\s*|\s+and\s+(?=(?:you\s+)?will\b|(?:you\s+)?must\b|responsible\b)', re.I)
_FORMAT = re.compile(r'^[\s\-–—•·*►▪\u200b]+|[\u200b\ufeff]')


def _hash(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def jd_sha256(raw_jd):
    return sha256(raw_jd.encode()).hexdigest()


def _surface(text):
    return ' '.join(_FORMAT.sub('', str(text or '')).split()).strip(' .').casefold()


def _source(row, lines):
    origins = [part for part in row.get('source_provenance', ()) if part.get('contributes_scoring_allocation')]
    if len(origins) != 1:
        return None
    origin = origins[0]
    ground = origin.get('grounding') or {}
    parent = _surface(origin.get('raw_parent_text') or origin.get('parent_text'))
    line = ground.get('line_index')
    if (parent and type(line) is int and 1 <= line <= len(lines) and parent in _surface(lines[line - 1])
            and origin.get('parent_occurrence_id')):
        return parent, origin['parent_occurrence_id'], ground
    return None


def _clause_lane(text, current, *, duties=False):
    if CONTEXT.search(text):
        return 'non_assessable', 'context_or_future_training'
    if ELIGIBILITY.search(text):
        return 'eligibility', 'explicit_applicant_condition'
    optional, mandatory = bool(PREFERRED.search(text)), bool(MANDATORY.search(text))
    if optional and mandatory:
        return 'ambiguous', 'mixed_optional_and_mandatory'
    if mandatory:
        return ('deal_breaker' if current == 'deal_breaker' else 'required'), 'explicit_mandatory_qualification'
    if optional:
        return 'preferred', 'explicit_preference'
    if re.search(r'\b(?:experience|proficiency) (?:with |in )?or (?:a )?(?:strong )?interest\b|'
                 r'\bfamiliarity\b.{0,120}\bor prior (?:work|experience)\b', text):
        return 'ambiguous', 'mixed_alternative_modalities'
    if re.search(r'\b\d+\+?\s+years? for (?:the )?\w+ role\b', text):
        return 'ambiguous', 'role_specific_experience_thresholds'
    if current == 'preferred':
        return current, 'grounded_preferred_section'
    if FAMILIARITY.search(text):
        return 'supporting', 'familiarity_or_learning_aptitude'
    if QUALIFICATION.search(text):
        return current if current in {'required', 'deal_breaker'} else 'core', 'candidate_qualification'
    if FUTURE.search(text) or (duties and DUTY.search(text)):
        return 'supporting', 'prospective_role_duty'
    return 'ambiguous', 'modality_unresolved'


def _classification(row, source, group):
    current = row['importance']
    if not requirement_is_score_eligible(row):
        return 'non_assessable', 'native_non_scoring', False
    if current not in MATCH_LANES:
        return 'ambiguous', 'unknown_native_lane', True
    if not source:
        return 'ambiguous', 'source_unbound', current in ('required', 'deal_breaker')
    parent, occurrence, ground = source
    text = _surface(row['text'])
    duties = ground.get('section') == 'responsibilities' and ground.get('section_detection') == 'exact'
    sections = {part.get('grounding', {}).get('section') for part in row['source_provenance']
                if str(part.get('source') or '').startswith('raw_jd.')}
    clauses = MIXED_SEPARATOR.split(parent)
    choices = [_clause_lane(clause, current, duties=duties) for clause in clauses]
    mandatory = any(lane in ('required', 'deal_breaker') or MANDATORY.search(clause)
                    for clause, (lane, _) in zip(clauses, choices, strict=True))
    group_texts = {_surface(r['text']) for r, origin in group if origin and origin[1] == occurrence}
    if len(clauses) > 1 and len(set(lane for lane, _ in choices)) > 1:
        if len(set(clauses)) != len(clauses) or group_texts != set(clauses) or text not in clauses:
            return 'ambiguous', 'mixed_parent_needs_bound_facets', mandatory
        lane, reason = choices[clauses.index(text)]
    elif text == parent:
        lane, reason = choices[0]
    elif (text and text in parent and group_texts and len(group_texts) == len(group)
          and all(piece in parent for piece in group_texts)
          and len({kind for kind, _ in choices}) == 1 and choices[0][0] == 'supporting'):
        lane, reason = 'supporting', 'same_lane_role_parent'
    else:
        return 'ambiguous', 'partial_or_unresolved_parent', mandatory
    if lane == 'supporting' and 'responsibilities' in sections and sections & {'requirements', 'preferred'} and not FUTURE.search(text):
        return 'ambiguous', 'conflicting_source_sections', mandatory
    if (current in ('required', 'deal_breaker') and lane in ('supporting', 'core')
            and reason not in ('prospective_role_duty', 'same_lane_role_parent')):
        return current, 'existing_mandatory_protection', False
    if current == 'deal_breaker' and lane != 'deal_breaker':
        return current, 'existing_mandatory_protection', False
    return lane, reason, mandatory and lane == 'ambiguous'


def _geometry(rows):
    fields = ('requirement_id', 'text', 'importance', 'atomic_group_id', 'group_weight_fraction',
              'scoring_parent_occurrence_id', 'source_provenance', 'score_eligible', 'evidence_eligible',
              'tailoring_eligible')
    geometry = {r['requirement_id']: [r.get(field) for field in fields] for r in rows}
    if len(geometry) != len(rows) or any(not key for key in geometry):
        raise ValueError('Duplicate or missing canonical requirement identity')
    return _hash(geometry)


def build_scope(rows, raw_jd, *, policy=POLICY):
    bind_source, classify_row = _source, _classification
    if policy != POLICY:
        from analysis_stability import qualification_first_v2 as v2
        if policy != v2.POLICY:
            raise ValueError('Unsupported qualification-first policy')
        bind_source, classify_row = v2.source, v2.classification
    if not raw_jd.strip() or (policy == POLICY and not rows):
        raise ValueError('Exact JD and native canonical requirements are required')
    lines = raw_jd.splitlines()
    groups = defaultdict(list)
    occupied = set()
    for row in rows:
        source = bind_source(row, lines)
        groups[row.get('atomic_group_id') or row['requirement_id']].append((row, source))
        if source:
            occupied.add(source[2]['line_index'])
    decisions, criteria = {}, {}
    for group in groups.values():
        fractions = [row.get('group_weight_fraction') for row, _ in group]
        valid = all(type(f) in (int, float) and isfinite(f) and 0 < f <= 1 for f in fractions)
        valid = valid and abs(sum(fractions) - 1) <= .00001
        for row, source in group:
            rid, original = row['requirement_id'], row['importance']
            lane, reason, blocked = classify_row(row, source, group)
            if not valid:
                lane, reason, blocked = 'ambiguous', 'invalid_atomic_weight', True
            if lane == 'ambiguous' and policy != POLICY and original in HARD_LANES:
                applied, blocked = 'unresolved', True
            else:
                applied = original if lane == 'ambiguous' else lane
            decisions[rid] = {'lane': lane, 'applied': applied, 'reason': reason, 'blocking': blocked}
            if lane == 'eligibility':
                criteria[rid] = {'text': row['text'], 'line': source[2]['line_index'],
                                 'date_bound': bool(DATE_BOUND.search(row['text']))}
    # The native semantic intake can exclude eligibility conditions before
    # canonicalization. Recover only explicit criteria from their exact JD line.
    for number, line in enumerate(lines, 1):
        surface = _surface(line)
        if number not in occupied and ELIGIBILITY.search(surface) and not PREFERRED.search(surface):
            if len(MIXED_SEPARATOR.split(surface)) == 1:
                ident = 'elig_' + _hash([jd_sha256(raw_jd), number, line])[:20]
                criteria[ident] = {'text': line.strip(), 'line': number,
                                   'date_bound': bool(DATE_BOUND.search(surface))}
    payload = {'policy': policy, 'native_scorer': SCORING_VERSION, 'jd_sha256': jd_sha256(raw_jd),
               'original_geometry_sha256': _geometry(rows), 'decisions': decisions, 'eligibility_criteria': criteria}
    return {**payload, 'scope_sha256': _hash(payload)}


def project_rows(rows, raw_jd, scope):
    if build_scope(rows, raw_jd, policy=scope.get('policy')) != scope:
        raise ValueError('Qualification scope does not match the exact JD and native rows')
    projected = deepcopy(rows)
    for row in projected:
        lane = scope['decisions'][row['requirement_id']]['applied']
        if lane in MATCH_LANES:
            row['importance'] = lane
        else:
            row.update(importance=lane, score_eligible=False, evidence_eligible=False, tailoring_eligible=False)
    return projected


def _documented_fact(criterion, datum, jd_hash):
    if (not isinstance(datum, dict) or datum.get('jd_sha256') != jd_hash
            or datum.get('source') not in {'applicant_declaration', 'verified_document'}
            or not str(datum.get('reference') or '').strip() or type(datum.get('meets')) is not bool):
        return None
    if criterion['date_bound']:
        try:
            date.fromisoformat(datum.get('reference_date', ''))
        except (TypeError, ValueError):
            return None
    return datum['meets']


def eligibility_result(scope, facts=None):
    decisions = {rid: _documented_fact(criterion, (facts or {}).get(rid), scope['jd_sha256'])
                 for rid, criterion in scope['eligibility_criteria'].items()}
    status = ('not_applicable' if not decisions else 'does_not_meet' if False in decisions.values()
              else 'insufficient_information' if None in decisions.values() else 'meets')
    return {'status': status, 'criteria': {rid: 'meets' if value is True else 'does_not_meet' if value is False
                                            else 'insufficient_information' for rid, value in decisions.items()}}


def score_candidate(rows, scope, *, facts=None):
    """Aggregate frozen atoms without renormalizing a parent across lanes."""
    values = {lane: [0.0, 0.0] for lane in ('qualifications', *BONUS_LANES)}
    strengths, mandatory_deficits = [], []
    for row in rows:
        lane = row['importance']
        if lane not in MATCH_LANES or not requirement_is_score_eligible(row):
            continue
        label = row.get('match_label')
        fraction = row.get('group_weight_fraction')
        strength = row.get('evidence_strength')
        if (label not in MATCH_VALUES or type(row.get('match_value')) not in (int, float)
                or row['match_value'] != MATCH_VALUES[label]
                or type(strength) is not int or not 0 <= strength <= 5
                or (label == 'none') != (strength == 0)):
            raise ValueError('Invalid native requirement match or strength')
        if type(fraction) not in (int, float) or not 0 < fraction <= 1:
            raise ValueError('Invalid native requirement allocation')
        weight = IMPORTANCE_WEIGHTS[lane] * fraction
        name = 'qualifications' if lane in HARD_LANES else lane
        values[name][0] += weight * MATCH_VALUES[label]
        values[name][1] += weight
        if label != 'none':
            strengths.append(strength)
        if lane in ('required', 'deal_breaker') and label != 'direct':
            mandatory_deficits.append(row['requirement_id'])
    lanes = {lane: {'earned': round(earned, 6), 'available': round(available, 6),
                    'coverage': round(100 * earned / available, 4) if available else None}
             for lane, (earned, available) in values.items()}
    blockers = [rid for rid, item in scope['decisions'].items() if item['blocking']]
    return {
        'qualification_match': lanes['qualifications']['coverage'] if not blockers else None,
        'lanes': lanes, 'evidence_strength': round(20 * sum(strengths) / len(strengths)) if strengths else 0,
        'mandatory_deficits': mandatory_deficits, 'qualification_blockers': blockers,
        'eligibility': eligibility_result(scope, facts),
    }
