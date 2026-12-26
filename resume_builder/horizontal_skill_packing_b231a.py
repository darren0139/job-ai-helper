"""Bounded horizontal Skills packing using measured PDF category tails.

Only proposes additions already admitted by the existing restoration policy.
No native scoring, rendering, provider calls or persistence here.
"""
from math import ceil, floor, isfinite
from resume_builder.pdf_layout_geometry import estimate_skill_addition_width

VERSION = 'b231a-horizontal-packing-v4-diverse-native-probes'
BEAM_LIMIT = 200
MAX_PACKS = 2


def restoration_lane(candidate):
    change = candidate.get('change_applied') or {}
    return change.get('category') or change.get('section') or 'projects'


def select_restoration_probes(candidates, packs, limit, tried_vertical_lanes):
    """Reserve independent horizontal and vertical probes within the native cap.

    Equally useful vertical candidates from different categories must be able
    to compete before a whole batch is spent on variations of one wrapped line.
    The caller has already ranked individual candidates by marginal coverage.
    """
    selected = list(packs[:1])
    singles = [c for c in candidates if c['estimated_additional_skill_lines'] == 0]
    if singles:
        selected.append(singles[0])
    ordinary = [c for c in candidates if c['estimated_additional_skill_lines'] != 0]
    lanes = set(tried_vertical_lanes)
    def next_ordinary():
        best_coverage = len(ordinary[0].get('quality_requirement_ids') or ())
        candidate = next((c for c in ordinary
                          if len(c.get('quality_requirement_ids') or ()) == best_coverage
                          and restoration_lane(c) not in lanes), ordinary[0])
        ordinary.remove(candidate)
        lanes.add(restoration_lane(candidate))
        return candidate
    if ordinary and len(selected) < limit:
        selected.append(next_ordinary())
    selected.extend(packs[1:])
    selected.extend(singles[1:])
    while ordinary and len(selected) < limit:
        selected.append(next_ordinary())
    selected.extend(c for c in candidates if c not in selected)
    return selected[:limit]


def _category_lines(layout):
    pages = (layout or {}).get('pages') or []
    if len(pages) != 1:
        return {}
    return pages[0].get('skill_categories') or {}


def _capacity(line):
    try:
        width = float(line['width_pt'])
        chars = int(line['characters'])
        slack = float(line['right_slack_pt'])
        if not all(isfinite(v) for v in (width, slack)) or width <= 0 or chars <= 0:
            return 0
        # Existing mean-character approximation; leave a small safety margin.
        return max(0, floor((slack - 2.0) * chars / width))
    except (KeyError, ValueError, TypeError, OverflowError):
        return 0


def horizontal_layout_preserved(before, after):
    """Fail closed for proposed zero-line packs if native geometry is missing.

    Every original category must still exist, with no additional category or
    wrapped line. Native one-page and density checks are performed by caller.
    """
    old, new = _category_lines(before), _category_lines(after)
    if not old or set(old) != set(new):
        return False
    try:
        return all(type(old[k]['line_count']) is int and type(new[k]['line_count']) is int
                   and 0 < new[k]['line_count'] <= old[k]['line_count'] for k in old)
    except (KeyError, TypeError):
        return False


def supported_horizontal_keys(rows, admitted, shortlist, key_fn):
    """Extra horizontal-only candidates from revalidated retained projects.

    Ordinary relevance admission is unchanged. Band-one project evidence may
    occupy spare space, but unrelated/unsupported candidates cannot enter.
    """
    admitted, shortlist = set(admitted), set(shortlist)
    return {key_fn(row.get('skill_key') or row['skill']) for row in rows
            if key_fn(row.get('skill_key') or row['skill']) in admitted - shortlist
            and row.get('selection_relevance_band') == 1
            and row.get('fit_selected_project_support') is True
            and int(row.get('evidence_strength') or 0) >= 4}


def propose_horizontal_packs(candidates, layout, restore, rejected=()):
    """Screen every prepared candidate; retain at most 200 beam states per step.

    Beam expansions are cheap local evaluations, not 200 native renders. The
    original category, wording and exact restore callback remain authoritative.
    """
    categories = _category_lines(layout)
    lines = {k: v.get('last_line') or {} for k, v in categories.items()}
    # Use integer hundredths of a point for deterministic beam arithmetic.
    caps = {k: floor(max(0.0, float(v['right_slack_pt']) - 2.0) * 100)
            if estimate_skill_addition_width(v, '') is not None else 0
            for k, v in lines.items()}
    names = tuple(sorted(caps))
    rejected = set(rejected)
    options, seen = [], set()
    diag = {'version': VERSION, 'prepared_candidates_screened': len(candidates),
            'beam_limit': BEAM_LIMIT, 'local_expansions': 0,
            'eligible_zero_line_additions': 0, 'pack_proposals': 0,
            'category_capacity_estimate_chars': {k: _capacity(v) for k, v in lines.items()},
            'category_capacity_pt': {k: v / 100 for k, v in caps.items()}}
    for c in sorted(candidates, key=lambda c: (-int(c['quality_gain']), str(c['change_key']))):
        change = c.get('change_applied') or {}
        label, category = change.get('restored_skill'), change.get('category')
        key = str(c['change_key'])
        if (not isinstance(label, str) or not label.strip() or category not in caps
                or c.get('estimated_additional_skill_lines') != 0 or c['quality_gain'] <= 0
                or key in seen or key in rejected):
            continue
        width = estimate_skill_addition_width(lines[category], label)
        if width is None:
            continue
        cost = ceil(width * 100)
        if cost > caps[category]:
            continue
        seen.add(key)
        options.append((c, names.index(category), cost))
    diag['eligible_zero_line_additions'] = len(options)
    if len(options) < 2:
        return [], diag
    # State includes unique additional requirement identities. Summed priority
    # alone can prefer several declarations for the very same JD requirement.
    empty = (0, (0,) * len(names), (), frozenset())
    beam = [empty]
    def order(s):
        return (-len(s[3]), -s[0], sum(s[1]), s[2])
    for pos, (c, cat, cost) in enumerate(options):
        extra = []
        for gain, used, chosen, requirements in beam:
            diag['local_expansions'] += 1
            if used[cat] + cost > caps[names[cat]]:
                continue
            next_used = list(used)
            next_used[cat] += cost
            extra.append((gain + int(c['quality_gain']), tuple(next_used), chosen + (pos,),
                          requirements | frozenset(c.get('quality_requirement_ids') or ())))
        # Keep the empty state so late candidates can seed their own packs.
        beam = sorted([*beam, *extra], key=order)[:BEAM_LIMIT - 1]
        if empty not in beam:
            beam.append(empty)
    packs = []
    for gain, _, indices, requirements in sorted(beam, key=order):
        if len(indices) < 2:
            continue
        selected = [options[i][0] for i in indices]
        pack_key = 'pack:' + ':'.join(sorted(c['change_key'] for c in selected))
        if pack_key in rejected:
            continue
        # Restore into copies through the existing guarded callback.
        skills = selected[0]['skills']
        for c in selected[1:]:
            skills, ok = restore(skills, c['change_index'])
            if not ok:
                break
        else:
            packs.append({**selected[0], 'skills': skills,
                'change_indices': [c['change_index'] for c in selected],
                'change_key': pack_key, 'attempt_type': 'restore_skill_pack',
                'estimated_additional_skill_lines': 0,
                'change_applied': {'section': 'skills', 'change_type': 'restore_skill_pack',
                    'restored_skills': [c['change_applied']['restored_skill'] for c in selected],
                    'horizontal_packing_policy': VERSION},
                'quality_gain': gain, 'restoration_quality_gain': gain,
                'quality_requirement_ids': sorted(requirements),
                'b231a_horizontal_pack': True})
            if len(packs) == MAX_PACKS:
                break
    diag['pack_proposals'] = len(packs)
    return packs, diag
