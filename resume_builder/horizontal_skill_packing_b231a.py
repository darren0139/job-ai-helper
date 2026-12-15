"""Bounded horizontal Skills packing using measured PDF category tails.

Only proposes additions already admitted by the existing restoration policy.
No native scoring, rendering, provider calls or persistence here.
"""
from math import floor, isfinite

VERSION = 'b231a-horizontal-packing-v1'
BEAM_LIMIT = 200
MAX_PACKS = 2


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
    caps = {k: _capacity(v.get('last_line') or {}) for k, v in categories.items()}
    names = tuple(sorted(caps))
    rejected = set(rejected)
    options, seen = [], set()
    diag = {'version': VERSION, 'prepared_candidates_screened': len(candidates),
            'beam_limit': BEAM_LIMIT, 'local_expansions': 0,
            'eligible_zero_line_additions': 0, 'pack_proposals': 0,
            'category_capacity_estimate_chars': caps}
    for c in sorted(candidates, key=lambda c: (-int(c['quality_gain']), str(c['change_key']))):
        change = c.get('change_applied') or {}
        label, category = change.get('restored_skill'), change.get('category')
        key = str(c['change_key'])
        if (not isinstance(label, str) or not label.strip() or category not in caps
                or c.get('estimated_additional_skill_lines') != 0 or c['quality_gain'] <= 0
                or key in seen or key in rejected):
            continue
        cost = len(label) + 2
        if cost > caps[category]:
            continue
        seen.add(key)
        options.append((c, names.index(category), cost))
    diag['eligible_zero_line_additions'] = len(options)
    if len(options) < 2:
        return [], diag
    # State = (gain, used capacity per category, tuple of candidate positions).
    empty = (0, (0,) * len(names), ())
    beam = [empty]
    def order(s):
        return (-s[0], -len(s[2]), sum(s[1]), s[2])
    for pos, (c, cat, cost) in enumerate(options):
        extra = []
        for gain, used, chosen in beam:
            diag['local_expansions'] += 1
            if used[cat] + cost > caps[names[cat]]:
                continue
            next_used = list(used)
            next_used[cat] += cost
            extra.append((gain + int(c['quality_gain']), tuple(next_used), chosen + (pos,)))
        # Keep the empty state so late candidates can seed their own packs.
        beam = sorted([*beam, *extra], key=order)[:BEAM_LIMIT - 1]
        if empty not in beam:
            beam.append(empty)
    packs = []
    for gain, _, indices in sorted(beam, key=order):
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
                'b231a_horizontal_pack': True})
            if len(packs) == MAX_PACKS:
                break
    diag['pack_proposals'] = len(packs)
    return packs, diag
