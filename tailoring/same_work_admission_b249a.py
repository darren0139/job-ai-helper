"""Conservative authenticated alternative grouping; not a general semantic merger."""
from tailoring.phase9f_bullet_redundancy import same_achievement

A = 'Designed and integrated an A* grid-based pathfinding system into a custom C++ game engine for dynamic enemy navigation during gameplay.'
B = 'Integrated A* pathfinding into a custom C++ engine to support efficient, dynamic navigation for enemy AI.'

def group_records(state):
    records = state['records']
    if state['title'].strip().casefold() != 'forces of elements':
        return
    pair = [r for r in records if r['bullet_text'] in (A, B)]
    if len(pair) != 2 or {r['bullet_text'] for r in pair} != {A, B}:
        return
    if not same_achievement(A, B) or not all(r.get('source_owners') for r in pair):
        return
    # Do not transfer requirement IDs or suppress a distinct witness.
    fields = ('supported_requirement_ids', 'all_supported_requirement_ids',
              'weak_supported_requirement_ids', 'direct_requirement_ids',
              'required_core_requirement_ids')
    if any(k not in r for r in pair for k in fields):
        return
    if any(set(pair[0][k]) != set(pair[1][k]) for k in fields):
        return
    # Prefer the more specific authenticated grid-based design wording.
    winner = next(r for r in pair if r['bullet_text'] == A)
    loser = next(r for r in pair if r['bullet_text'] == B)
    if any(winner.get(k, 0) < loser.get(k, 0) for k in
           ('unique_required_core_count', 'evidence_value', 'weak_evidence_value', 'ownership_score', 'named_technical_term_count')):
        return
    state['same_work_groups_b249a'] = [{'policy': 'b249a-exact-pathfinding-v1',
        'representative_id': winner['bullet_id'], 'alternative_id': loser['bullet_id'],
        'representative_text': A, 'alternative_text': B,
        'alternative_sources': list(loser['source_owners']),
        'representative_sources': list(winner['source_owners']),
        'equal_requirement_ids': {k: list(winner[k]) for k in fields}}]
    state['records'] = [r for r in records if r is not loser]


# Reviewed equivalence rules: project identity and exact authenticated wording.
# Other classifier findings are not sufficient grounds for automatic suppression.
REVIEWED = {
    'cybersphere': (
        'Implemented user-facing UI features including sliders and level-locking screens to support player progression.',
        'Implemented user-facing UI features such as sliders and level-locking screens to support player progression.',
    ),
    'the great migration': (
        'Built a C++ asset manager for a custom game engine, centralising asset loading and improving pipeline consistency.',
        'Built a C++ asset manager that centralised engine asset loading, improving consistency across the custom-engine content pipeline.',
    ),
}
_targeted_group_records = group_records

def group_records(state):
    _targeted_group_records(state)
    pair = REVIEWED.get(state['title'].strip().casefold())
    if not pair:
        return
    records = state['records']
    candidates = [r for r in records if r['bullet_text'] in pair]
    if len(candidates) != 2 or {r['bullet_text'] for r in candidates} != set(pair):
        return
    if not same_achievement(*pair) or not all(r.get('source_owners') for r in candidates):
        return
    fields = ('supported_requirement_ids', 'all_supported_requirement_ids',
              'weak_supported_requirement_ids', 'direct_requirement_ids',
              'required_core_requirement_ids')
    metrics = ('unique_required_core_count', 'evidence_value', 'weak_evidence_value',
               'ownership_score', 'named_technical_term_count')
    if any(k not in r for r in candidates for k in fields + metrics):
        return
    if any(set(candidates[0][k]) != set(candidates[1][k]) for k in fields):
        return
    # No inferred requirement transfer, no trade-off between evidence metrics.
    # A tie prefers the shorter exact source, then stable ID.
    eligible = [r for r in candidates if all(r[k] >= other[k] for other in candidates for k in metrics)]
    if not eligible:
        return
    winner = min(eligible, key=lambda r: (len(r['bullet_text'].split()), r['bullet_id']))
    loser = next(r for r in candidates if r is not winner)
    state.setdefault('same_work_groups_b249a', []).append({
        'policy': 'b249a2-reviewed-equivalence-v1',
        'representative_id': winner['bullet_id'], 'alternative_id': loser['bullet_id'],
        'representative_text': winner['bullet_text'], 'alternative_text': loser['bullet_text'],
        'alternative_sources': list(loser['source_owners']),
        'representative_sources': list(winner['source_owners']),
        'equal_requirement_ids': {k: list(winner[k]) for k in fields}})
    state['records'] = [r for r in records if r is not loser]

FMOD = ('Integrated FMOD audio systems into gameplay features, supporting audio proximity logic in the custom engine.', 'Integrated FMOD into gameplay systems, supporting proximity-based audio logic in an eight-person engine project.')
_previous_group_records = group_records
def group_records(state):
    _previous_group_records(state)
    if state['title'].strip().casefold() != 'the great migration':
        return
    pair = FMOD
    records = state['records']
    candidates = [r for r in records if r['bullet_text'] in pair]
    if len(candidates) != 2 or {r['bullet_text'] for r in candidates} != set(pair):
        return
    if not same_achievement(*pair) or not all(r.get('source_owners') for r in candidates):
        return
    fields = ('supported_requirement_ids', 'all_supported_requirement_ids',
              'weak_supported_requirement_ids', 'direct_requirement_ids',
              'required_core_requirement_ids')
    metrics = ('unique_required_core_count', 'evidence_value', 'weak_evidence_value',
               'ownership_score', 'named_technical_term_count')
    if any(k not in r for r in candidates for k in fields + metrics):
        return
    if any(set(candidates[0][k]) != set(candidates[1][k]) for k in fields):
        return
    # No inferred requirement transfer, no trade-off between evidence metrics.
    # A tie prefers the shorter exact source, then stable ID.
    eligible = [r for r in candidates if all(r[k] >= other[k] for other in candidates for k in metrics)]
    if not eligible:
        return
    winner = min(eligible, key=lambda r: (len(r['bullet_text'].split()), r['bullet_id']))
    loser = next(r for r in candidates if r is not winner)
    state.setdefault('same_work_groups_b249a', []).append({
        'policy': 'b249a2-reviewed-equivalence-v1',
        'representative_id': winner['bullet_id'], 'alternative_id': loser['bullet_id'],
        'representative_text': winner['bullet_text'], 'alternative_text': loser['bullet_text'],
        'alternative_sources': list(loser['source_owners']),
        'representative_sources': list(winner['source_owners']),
        'equal_requirement_ids': {k: list(winner[k]) for k in fields}})
    state['records'] = [r for r in records if r is not loser]
