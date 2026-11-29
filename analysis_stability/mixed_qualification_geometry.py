"""Opt-in B2.21 development geometry for a proven mixed semicolon atom."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256

from analysis_stability import qualification_first_v2 as v2
from analysis_stability import qualification_first_v3 as v3
from analysis_stability.qualification_first_v1 import _geometry, _hash

POLICY = 'b221-mixed-source-geometry-v1-development'


def mixed_clause_geometry(rows, raw_jd):
    """Propose two conserved lanes, withholding evidence until independent rematching."""
    scope = v3.build_scope(rows, raw_jd)
    groups = Counter(row.get('atomic_group_id') or row['requirement_id'] for row in rows)
    proven, blocked = [], []
    lines = raw_jd.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    for row in rows:
        rid = row['requirement_id']
        if scope['decisions'][rid]['reason'] != 'mixed_parent_needs_bound_facets':
            continue
        binding = v3._source(row, raw_jd, lines, offsets)
        group = row.get('atomic_group_id') or rid
        if not binding or groups[group] != 1 or row.get('group_weight_fraction') != 1:
            blocked.append({'requirement_id': rid, 'reason': 'mixed_parent_or_allocation_unbound'})
            continue
        span, occurrence, ground = binding
        wording = v2.surface(row['text'])
        sentence = v3._sentence(raw_jd, span, ground, wording)
        if not sentence or sentence.normalized != wording or wording.count(';') != 1:
            blocked.append({'requirement_id': rid, 'reason': 'exact_two_clause_sentence_required'})
            continue
        left, right = (part.strip() for part in wording.split(';'))
        heading = v3._heading(ground, lines, ground['line_index'])
        candidate_section = ground.get('section') == 'requirements' and heading is not None
        minimum = candidate_section and bool(v2.MINIMUM_SECTION.fullmatch(ground['section_heading'].strip()))
        scopes = [v3._modality(part, duties=False, qualification=candidate_section, minimum=minimum)[0]
                  for part in (left, right)]
        if not ({*scopes} & {'required', 'core'} and 'preferred' in scopes):
            blocked.append({'requirement_id': rid, 'reason': 'mandatory_or_core_and_optional_modes_must_be_explicit'})
            continue
        # Use the actual semicolon as the unique ownership boundary.
        divider = raw_jd.find(';', sentence.start, sentence.end)
        spans = (v3._locate(raw_jd, left, sentence.start, divider),
                 v3._locate(raw_jd, right, divider+1, sentence.end)) if divider >= 0 else (None, None)
        if any(part is None for part in spans):
            blocked.append({'requirement_id': rid, 'reason': 'clause_raw_spans_unavailable'})
            continue
        facets = []
        for part, lane in zip(spans, scopes):
            piece = {**part.receipt(), 'importance': lane, 'group_weight_fraction': .5,
                     'parent_occurrence_id': occurrence}
            piece['facet_id'] = 'facet_' + _hash([POLICY, rid, piece])[:20]
            facets.append(piece)
        proven.append({'parent_requirement_id': rid, 'atomic_group_id': group, 'parent_weight_fraction': 1.0,
                       'facets': facets, 'evidence_status': 'each_facet_requires_native_rematching'})
    receipt = {'policy': POLICY, 'raw_jd_sha256': sha256(raw_jd.encode()).hexdigest(),
               'original_geometry_sha256': _geometry(rows), 'proposed_splits': proven, 'blocked': blocked}
    return {**receipt, 'fingerprint': _hash(receipt)}


def validate_geometry(rows, raw_jd, receipt):
    """Rebuild the exact source proof and fail closed on changed or inflated allocation."""
    if mixed_clause_geometry(rows, raw_jd) != receipt:
        raise ValueError('Geometry differs from the exact source-backed development proposal')
    return deepcopy(receipt['proposed_splits'])
