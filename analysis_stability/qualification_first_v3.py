"""Offline B2.21 V3. Rebind exact source spans without changing the native atoms."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

from analysis_stability import qualification_first_v1 as v1
from analysis_stability import qualification_first_v2 as v2

POLICY = 'b221-qualification-first-v3-development-v1'
_REPAIRABLE = frozenset({
    'source_or_native_lane_unbound', 'incomplete_source_sentence', 'modality_unresolved',
    'bound_existing_same_lane_facet', 'parent_facet_requires_review',
})
_COMPETENCY = re.compile(
    r'^(?:(?:good|strong|solid|sound) foundation in|understand concepts (?:in|of)|'
    r'comfortable (?:in|with|working|using|writing)|able to|the ability to|skilled in|'
    r'(?:advanced|intermediate) proficiency (?:in|with))\s+\S', re.I)
_FACET = re.compile(
    r'^(?P<prefix>(?:understand concepts (?:in|of)|(?:good|strong|solid|sound) foundation in|'
    r'knowledge of|(?:advanced |intermediate )?proficiency (?:in|with)) )(?P<detail>.+)$')
_ADVERB = re.compile(r'^(?:occasionally|regularly|periodically|actively|routinely|proactively)\s+')
_MORE_DUTIES = re.compile(r'^(?:aid|automate|generate)\b')
_HIRING_DUTY = re.compile(r'\b(?:is|are) hiring\b[^.;]{1,180}\bwho will\b')
_STACK_CONTEXT = re.compile(r'^we (?:use|work with|primarily use)\b')
_AMBIGUOUS_TAIL = re.compile(r'\b(?:or|either|unless|except|depending on|alternatively)\b')
_SENTENCES = re.compile(r'(?<=[.!?])\s*(?=[A-Z])')
_BULLET = re.compile(r'^\s*[-–—•·*►▪�]\s*')


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    normalized: str
    inserted_spaces: tuple[tuple[int, int], ...]

    def receipt(self):
        return {'raw_start': self.start, 'raw_end': self.end, 'normalized': self.normalized,
                'inserted_spaces': [{'normalized_offset': normalized, 'raw_offset': raw}
                                    for normalized, raw in self.inserted_spaces]}


def _compact(text):
    pairs = [(char, i) for i, original in enumerate(text) if not original.isspace()
             and original not in '\u200b\u200d\ufeff' for char in original.casefold()]
    return ''.join(char for char, _ in pairs), tuple(i for _, i in pairs)


def _space_offsets(value):
    offsets = {}
    offset = 0
    for i, char in enumerate(value):
        if char.isspace():
            if offset:
                offsets.setdefault(offset, i)
        elif char not in '\u200b\u200d\ufeff':
            offset += len(char.casefold())
    offsets.pop(offset, None)
    return offsets


def _locate(raw, normalized, start, end):
    """Locate a unique span with the same characters and any added token breaks."""
    haystack, locations = _compact(raw[start:end])
    needle, norm_locations = _compact(normalized)
    if not needle:
        return None
    matches = []
    for found in re.finditer(r'(?=' + re.escape(needle) + ')', haystack):
        first, last = found.start(), found.start() + len(needle) - 1
        lo, hi = start + locations[first], start + locations[last] + 1
        if ((lo > start and raw[lo-1].isalnum() and raw[lo].isalnum())
                or (hi < end and raw[hi-1].isalnum() and raw[hi].isalnum())):
            continue
        if first and locations[first] == locations[first-1]:
            continue
        if last + 1 < len(locations) and locations[last+1] == locations[last]:
            continue
        original = raw[lo:hi]
        raw_breaks, normalized_breaks = _space_offsets(original), _space_offsets(normalized)
        if not raw_breaks.keys() <= normalized_breaks.keys():
            continue
        added = tuple((normalized_breaks[i], start + locations[first+i])
                      for i in sorted(normalized_breaks.keys() - raw_breaks.keys())
                      if 0 < i < len(norm_locations))
        matches.append(Span(lo, hi, normalized, added))
    return matches[0] if len(matches) == 1 else None


def _heading(ground, lines, position):
    heading = ground.get('section_heading')
    if not heading:
        return None
    expected = v2.surface(heading)
    for index in range(position-2, max(position-34, -1), -1):
        if v2.surface(lines[index]) == expected:
            return index + 1
    return None


def _duty_verb(text):
    verb = _ADVERB.sub('', text)
    return bool(v1.DUTY.search(verb) or v2.EXTRA_DUTY.search(verb) or _MORE_DUTIES.search(verb))


def _modality(text, *, duties, qualification, minimum):
    lane, reason = v2._modality(text, duties=duties, minimum=minimum)
    if lane != 'ambiguous' or reason != 'modality_unresolved':
        return lane, reason
    if duties and _duty_verb(text):
        return 'supporting', 'grounded_prospective_duty'
    if qualification and _STACK_CONTEXT.search(text):
        return 'non_assessable', 'employer_stack_context'
    if qualification and _COMPETENCY.search(text) and not _AMBIGUOUS_TAIL.search(text):
        return ('required', 'explicit_minimum_qualification_section') if minimum else (
            'core', 'grounded_candidate_competency')
    return lane, reason


def _source(row, raw, lines, starts):
    origins = [p for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')]
    if len(origins) != 1:
        return None
    origin = origins[0]
    ground = origin.get('grounding') or {}
    position = ground.get('line_index')
    occurrence = origin.get('parent_occurrence_id')
    if not occurrence or type(position) is not int or not 1 <= position <= len(lines):
        return None
    expected = v2.surface(origin.get('raw_parent_text') or origin.get('parent_text'))
    if not expected:
        return None
    lo, hi = starts[position-1], starts[position]
    parent = _locate(raw, expected, lo, hi)
    if parent is None:
        # The native intake can join a label to one immediately following
        # paragraph. Require the complete allocation parent in that raw window.
        if position == len(lines) or not lines[position].strip():
            return None
        parent = _locate(raw, expected, lo, starts[position+1])
        if parent is None or parent.end <= hi:
            return None
    return parent, occurrence, ground


def _sentence(raw, parent, ground, wording):
    text = v2.surface(ground.get('sentence_text'))
    span = _locate(raw, text, parent.start, parent.end) if text else None
    if span:
        return span
    if not text or not wording:
        return None
    # Recover a single exact raw role-introduction sentence when the parser
    # concatenated the preceding employer label into its sentence context.
    candidates = []
    offset = parent.start
    raw_parent = raw[parent.start:parent.end]
    for part in _SENTENCES.split(raw_parent):
        start = raw.find(part, offset, parent.end)
        offset = start + len(part)
        exact = v2.surface(part)
        if not _HIRING_DUTY.search(exact) or not text.endswith(exact):
            continue
        candidate = _locate(raw, exact, start, offset)
        if candidate and _locate(raw, wording, candidate.start, candidate.end):
            candidates.append(candidate)
    return candidates[0] if len(candidates) == 1 else None


def _facets(wording, sentence, occurrence, group):
    parent = _FACET.fullmatch(sentence)
    atom = _FACET.fullmatch(wording)
    if not parent or not atom or parent['prefix'] != atom['prefix']:
        return False
    parts = re.split(r',\s*(?:and )?| and ', parent['detail'])
    if len(parts) < 2 or len(set(parts)) != len(parts) or _AMBIGUOUS_TAIL.search(parent['detail']):
        return False
    expected = {parent['prefix'] + part for part in parts}
    actual = {v2.surface(row['text']) for row, source in group if source and source[1] == occurrence}
    return actual == expected and len(actual) == len(group)


def _rebinding(row, source, group, raw, lines):
    if source is None or row['importance'] not in v1.MATCH_LANES:
        return None
    parent, occurrence, ground = source
    wording = v2.surface(row['text'])
    sentence = _sentence(raw, parent, ground, wording)
    if sentence is None:
        return None
    raw_heading = _heading(ground, lines, ground['line_index'])
    section = ground.get('section')
    detection = ground.get('section_detection')
    exact = detection == 'exact' and raw_heading is not None
    item_lines = lines[raw_heading:ground['line_index']-1] if raw_heading is not None else []
    child_duty = (detection == 'inferred_child_list' and raw_heading is not None
                  and all(not line.strip() or _BULLET.match(line) or _duty_verb(v2.surface(line))
                          for line in item_lines))
    duties = section == 'responsibilities' and (exact or child_duty)
    qualification = exact and section in ('requirements', 'preferred')
    minimum = qualification and bool(v2.MINIMUM_SECTION.fullmatch(ground['section_heading'].strip()))
    text = sentence.normalized
    choices = [_modality(part, duties=duties, qualification=qualification, minimum=minimum)
               for part in v2.CLAUSE_SPLIT.split(text)]
    if len(choices) > 1 and len({lane for lane, _ in choices}) > 1:
        return None
    lane, reason = choices[0]
    surface = _locate(raw, wording, sentence.start, sentence.end)
    if not (surface and wording == text):
        explicit_duty = (v1.FUTURE.search(text) or _HIRING_DUTY.search(text))
        if (surface and explicit_duty and not (v2._explicit_mandatory(text) or v1.PREFERRED.search(text)
                                                or _AMBIGUOUS_TAIL.search(text))):
            lane, reason = 'supporting', 'source_bound_role_introduction'
        elif _facets(wording, text, occurrence, group) and lane in ('core', 'required', 'preferred'):
            reason = 'bound_homogeneous_competency_facet'
        else:
            return None
    if lane in ('ambiguous', 'eligibility'):
        return None
    sections = {part.get('grounding', {}).get('section') for part in row.get('source_provenance', ())
                if str(part.get('source', '')).startswith('raw_jd.')}
    if lane == 'supporting' and 'responsibilities' in sections and sections & {'requirements', 'preferred'}:
        return None
    if lane == 'core' and section == 'preferred' and exact:
        lane, reason = 'preferred', 'grounded_preferred_section'
    if row['importance'] == 'deal_breaker' and lane != 'required':
        return None
    lane = 'deal_breaker' if row['importance'] == 'deal_breaker' else lane
    return ({'lane': lane, 'applied': lane, 'reason': reason, 'blocking': False},
            {'parent_occurrence_id': occurrence, 'parent': parent.receipt(), 'sentence': sentence.receipt(),
             'atom': surface.receipt() if surface else None, 'section_heading_line': raw_heading})


def build_scope(rows, raw_jd):
    """Use V2 for unaffected decisions and record every new raw span separately."""
    base = v1.build_scope(rows, raw_jd, policy=v2.POLICY)
    lines = raw_jd.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    groups = defaultdict(list)
    for row in rows:
        groups[row.get('atomic_group_id') or row['requirement_id']].append(
            (row, _source(row, raw_jd, lines, starts)))
    decisions = deepcopy(base['decisions'])
    provenance = {}
    for group in groups.values():
        for row, source in group:
            rid = row['requirement_id']
            decision = decisions[rid]
            if decision['lane'] != 'ambiguous' or decision['reason'] not in _REPAIRABLE:
                continue
            repaired = _rebinding(row, source, group, raw_jd, lines)
            if repaired:
                decisions[rid], provenance[rid] = repaired
            elif decision['reason'] == 'bound_existing_same_lane_facet':
                decision['reason'] = 'parent_facet_modality_unresolved'
    result = {**base, 'policy': POLICY, 'decisions': decisions, 'source_span_provenance': provenance}
    result.pop('scope_sha256')
    return {**result, 'scope_sha256': v1._hash(result)}


def project_rows(rows, raw_jd, scope):
    if build_scope(rows, raw_jd) != scope:
        raise ValueError('V3 scope differs from exact JD or native allocation rows')
    projected = deepcopy(rows)
    for row in projected:
        lane = scope['decisions'][row['requirement_id']]['applied']
        row['importance'] = lane
        if lane not in v1.MATCH_LANES:
            row.update(score_eligible=False, evidence_eligible=False, tailoring_eligible=False)
    return projected
