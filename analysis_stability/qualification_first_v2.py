"""Source-bound B2.21 V2 modality decisions over existing native atoms."""
from __future__ import annotations

import re

from analysis_stability import qualification_first_v1 as v1
from analysis_stability.stable_evidence_scoring import requirement_is_score_eligible

POLICY = 'b221-qualification-first-v2'
MINIMUM_SECTION = re.compile(r'^(?:minimum|required|mandatory)\s+(?:qualifications|requirements)\s*:?$', re.I)
YEARS = re.compile(r'\b\d+\s*\+?\s*years?\b', re.I)
TIER = re.compile(r'\b(?:junior|senior|lead|principal|staff|associate|level|grade)\b', re.I)
NEGATED_REQUIREMENT = re.compile(r'\b(?:(?:but )?not (?:strictly )?required|not mandatory)\b', re.I)
CANDIDATE_SKILL = re.compile(
    r'^(?:strong|solid|proven|demonstrated|hands-on|excellent|good)\b.{0,105}\b'
    r'(?:skills|proficiency|experience|knowledge|capability)\b', re.I)
EXTRA_DUTY = re.compile(r'^(?:communicate|report|advise|present|mentor|coach|draft|administer)\b', re.I)
CLAUSE_SPLIT = re.compile(
    r'\s*;\s*|\s+and\s+(?=(?:you\s+)?(?:will|must|may)\b|optionally\b|responsible\b)', re.I)


def surface(value):
    # Angle marks are presentational for certain bulleted continuations. Do
    # not remove numeric operators or strip technical punctuation from atoms.
    return v1._surface(re.sub(r'(?<!\d)>\s*(?=[a-zA-Z])', '', str(value or '')))


def source(row, lines):
    origins = [part for part in row.get('source_provenance', ()) if part.get('contributes_scoring_allocation')]
    if len(origins) != 1:
        return None
    part = origins[0]
    ground = part.get('grounding') or {}
    position = ground.get('line_index')
    parent = surface(part.get('raw_parent_text') or part.get('parent_text'))
    occurrence = part.get('parent_occurrence_id')
    if not parent or not occurrence or type(position) is not int or not 1 <= position <= len(lines):
        return None
    first = surface(lines[position - 1])
    if parent not in first:
        if not first.endswith(':') or not parent.startswith(first):
            return None
        for end in range(position + 1, min(len(lines), position + 2) + 1):
            fragment = surface(' '.join(lines[position - 1:end]))
            if parent in fragment:
                break
        else:
            return None
    return parent, occurrence, ground


def _explicit_mandatory(text):
    return bool(v1.MANDATORY.search(NEGATED_REQUIREMENT.sub('', text)))


def _modality(text, *, duties, minimum):
    if v1.CONTEXT.search(text):
        return 'non_assessable', 'context_or_future_training'
    if len(YEARS.findall(text)) > 1 and TIER.search(text):
        return 'ambiguous', 'unresolved_role_tier'
    mandatory = _explicit_mandatory(text)
    optional = bool(v1.PREFERRED.search(text) or NEGATED_REQUIREMENT.search(text))
    if mandatory and optional:
        return 'ambiguous', 'mixed_optional_and_mandatory'
    if v1.ELIGIBILITY.search(text):
        return ('ambiguous', 'optional_eligibility') if optional else ('eligibility', 'explicit_applicant_condition')
    if v1.FUTURE.search(text):
        return 'supporting', 'prospective_role_duty'
    if mandatory:
        return 'required', 'explicit_mandatory_qualification'
    if optional:
        return 'preferred', 'explicit_preference'
    if re.search(r'\b(?:experience|proficiency) (?:with |in )?or (?:a )?(?:strong )?interest\b|'
                 r'\bfamiliarity\b.{0,120}\bor prior (?:work|experience)\b', text):
        return 'ambiguous', 'mixed_alternative_modalities'
    if duties and (v1.DUTY.search(text) or EXTRA_DUTY.search(text)):
        return 'supporting', 'prospective_role_duty'
    if (v1.QUALIFICATION.search(text) or v1.FAMILIARITY.search(text) or CANDIDATE_SKILL.search(text)
            or re.match(r'^hands-on\b.{0,120}\bexperience\b', text)):
        if minimum:
            return 'required', 'explicit_minimum_qualification_section'
        if v1.FAMILIARITY.search(text):
            return 'supporting', 'familiarity_or_learning_aptitude'
        return 'core', 'candidate_qualification'
    return 'ambiguous', 'modality_unresolved'


def classification(row, bound, group):
    original = row['importance']
    if not requirement_is_score_eligible(row):
        return 'non_assessable', 'native_non_scoring', False
    if not bound or original not in v1.MATCH_LANES:
        return 'ambiguous', 'source_or_native_lane_unbound', original in v1.HARD_LANES
    parent, occurrence, ground = bound
    text = surface(row['text'])
    sentence = surface(ground.get('sentence_text'))
    exact = ground.get('section_detection') == 'exact'
    duties = exact and ground.get('section') == 'responsibilities'
    minimum = exact and bool(MINIMUM_SECTION.fullmatch(str(ground.get('section_heading') or '').strip()))
    # Prefer the native sentence if its exact surface is anchored in the raw
    # allocation parent. Other text on that line does not confer modality.
    if sentence and sentence in parent:
        parent = sentence
    parts = CLAUSE_SPLIT.split(parent)
    choices = [_modality(part, duties=duties, minimum=minimum) for part in parts]
    group_atoms = {surface(item['text']) for item, binding in group if binding and binding[1] == occurrence}
    if len(parts) > 1 and len(set(lane for lane, _ in choices)) > 1:
        if text not in parts or len(set(parts)) != len(parts) or group_atoms != set(parts):
            return 'ambiguous', 'mixed_parent_needs_bound_facets', True
        lane, reason = choices[parts.index(text)]
    elif text == parent:
        lane, reason = choices[0]
    elif len(group) > 1 and len(group_atoms) == len(group):
        own = _modality(text, duties=duties, minimum=minimum)
        # A verbatim complete minimum can be preserved even if the parser
        # separated its trailing “with ...” qualification into a sibling.
        if own[0] == 'required' and text in parent and own[1] == 'explicit_mandatory_qualification':
            lane, reason = own
        elif choices[0][0] == own[0] or (choices[0][0] == 'supporting' and text in parent):
            lane, reason = choices[0][0], 'bound_existing_same_lane_facet'
        else:
            return 'ambiguous', 'parent_facet_requires_review', original in v1.HARD_LANES or minimum
    else:
        return 'ambiguous', 'incomplete_source_sentence', original in v1.HARD_LANES or minimum
    if lane == 'ambiguous':
        return lane, reason, (original in v1.HARD_LANES or minimum or reason in
                              {'unresolved_role_tier', 'mixed_optional_and_mandatory'})
    if original == 'preferred' and lane in ('core', 'supporting') and ground.get('section') == 'preferred':
        return 'preferred', 'grounded_preferred_section', False
    if lane == 'required' and original == 'deal_breaker':
        lane = original
    if lane == 'supporting' and reason in ('prospective_role_duty', 'bound_existing_same_lane_facet'):
        sections = {item.get('grounding', {}).get('section') for item in row['source_provenance']
                    if str(item.get('source', '')).startswith('raw_jd.')}
        if 'responsibilities' in sections and sections & {'requirements', 'preferred'} and not v1.FUTURE.search(text):
            return 'ambiguous', 'conflicting_source_sections', original in v1.HARD_LANES
    return lane, reason, False
