"""Conservative, explanatory near-duplicate recognition for project bullets.

Sharing a tool or a JD keyword is not proof of the same accomplishment. Exact
identity or a shared specific *performed activity* is required for a strong
warning. This module does not remove bullets or alter native scoring.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations
import re


def _has(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, re.IGNORECASE))


def _norm(text: str) -> str:
    return ' '.join(token.strip('.') for token in re.findall(r'(?:[^\W_]|[+#.])+', text.casefold()))


# Specific performed actions and their objects. Match the complete wording so a
# new action, technology or outcome outside these forms requires its own review.
_ACHIEVEMENTS = (
    ("migration_fmod_proximity", re.compile('integrated\\ fmod\\ audio\\ systems\\ into\\ gameplay\\ features\\ supporting\\ audio\\ proximity\\ logic\\ in\\ the\\ custom\\ engine'), 0),
    ("migration_fmod_proximity", re.compile('integrated\\ fmod\\ into\\ gameplay\\ systems\\ supporting\\ proximity\\ based\\ audio\\ logic\\ in\\ an\\ eight\\ person\\ engine\\ project'), 1),
    ("forces_enemy_astar_navigation", re.compile(r"designed and integrated an a grid based pathfinding system into a custom c\+\+ game engine for dynamic enemy navigation during gameplay"), 1),
    ("forces_enemy_astar_navigation", re.compile(r"integrated a pathfinding into a custom c\+\+ engine to support efficient dynamic navigation for enemy ai"), 0),
    ("centralised_engine_asset_loading", re.compile(
        r"(?:built|implemented|developed) a c\+\+ asset manager "
        r"(?:for a custom game engine centralis(?:ing|zing) asset loading and improving pipeline consistency"
        r"|that centralis(?:ed|ized) engine asset loading improving consistency across the custom engine content pipeline)"
    ), 0),
    ("coil_image_attachments", re.compile(
        r"(?:implemented|added) image attachment support using coil"
        r"(?: and contributed to user facing mobile app workflows)?"
    ), 0),
    ("coil_image_attachments", re.compile(
        r"integrated team members code into a working build and implemented image attachment support using coil"
    ), 1),
    ("player_progression_controls", re.compile(
        r"(?:implemented|built|developed) user facing ui features (?:including|such as) "
        r"sliders and level locking screens to support player progression"
    ), 0),
)


@lru_cache(maxsize=8192)
def _achievement(text: str) -> tuple[str, int]:
    for activity, pattern, detail in _ACHIEVEMENTS:
        if pattern.fullmatch(text):
            return activity, detail
    return "", 0


def achievement_detail(text: str) -> int:
    return _achievement(_norm(text))[1]


def same_achievement(left: str, right: str) -> bool:
    a, b = _norm(left), _norm(right)
    if not a or not b:
        return False
    if a == b:
        return True
    activity, _ = _achievement(a)
    return bool(activity and activity == _achievement(b)[0])


def repeated_achievements(bullets: list[str]) -> list[tuple[str, str]]:
    return [(left, right) for left, right in combinations(bullets, 2)
            if same_achievement(left, right)]


def partial_overlap(left: str, right: str) -> str:
    """Specific shared work with potentially distinct facts; NOT equivalence."""
    if same_achievement(left, right):
        return ""
    a, b = _norm(left), _norm(right)
    team = r"integrated team members code into a working (?:build|android application)"
    if re.match(team, a) and re.match(team, b):
        return "team_code_integration"
    from tailoring.candidate_quality_b241b_b239g import deployment_wording
    if deployment_wording(left, right):
        return "containerized_deployment"
    shared = activity_facets(left) & activity_facets(right)
    if {"ci_pipeline", "testing_validation"} <= shared:
        return "ci_testing_validation"
    return ""


def activity_facets(text: str) -> frozenset[str]:
    x = set()
    if _has(r'\b(?:github actions(?:\s+CI)?|CI pipeline|continuous integration)\b', text):
        x.add('ci_pipeline')
    if _has(r'\b(?:unit tests?|integration tests?|system tests?|regression|test suite|testing|automated tests?|audit tooling|validat(?:e|ed|ion))\b', text):
        x.add('testing_validation')
    if _has(r'\b(?:row.level security|\bRLS\b|access control|security policies)\b', text):
        x.add('security_controls')
    if _has(r'\b(?:database queries|PostgREST data access|backend data access|database access)\b', text):
        x.add('database_access')
    if _has(r'\b(?:sliders|level.locking screens|UI features|user interfaces|frontend features)\b', text):
        x.add('interface_features')
    if _has(r'\b(?:released on Google Play|published on Google Play|mobile game released)\b', text):
        x.add('release')
    if _has(r'\b(?:stakeholder requirements|requirements gathering|stakeholder interviews)\b', text):
        x.add('requirements_gathering')
    return frozenset(x)


def compare_project_bullets(base: str, library: str, *, same_project: bool = True) -> dict:
    """Explain *possible* redundancy without manufacturing a selection cause."""
    if not same_project:
        return {'status':'different_projects','shared_activities':[], 'reason':'Different projects; no common accomplishment inferred.'}
    if not base.strip() or not library.strip():
        return {'status':'unavailable','shared_activities':[], 'reason':'Both wordings are required for a comparison.'}
    if _norm(base) == _norm(library) and same_achievement(base, library):
        return {'status':'same_wording','shared_activities':sorted(activity_facets(base)),
                'reason':'The wordings are identical after normalization; one source wording should be displayed, not two independent accomplishments.'}
    if same_achievement(base, library):
        activity, _ = _achievement(_norm(base))
        return {
            'status': 'equivalent_achievement', 'shared_activities': [activity],
            'reason': 'Both wordings describe the same specific action and project feature.',
        }
    a, b = activity_facets(base), activity_facets(library)
    shared = sorted(a & b)
    # A named CI system PLUS a testing/validation activity is substantially
    # more specific than a shared generic word such as React, Python or UI.
    if {'ci_pipeline','testing_validation'} <= set(shared):
        level, reason = ('likely_same_work',
            'Both describe a GitHub Actions/CI testing and validation contribution in this project. Their unique details still need comparison before choosing wording.')
    elif {'database_access','security_controls'} <= set(shared):
        level, reason = ('likely_same_work',
            'Both describe database access and security controls in this project; review whether they are alternatives.')
    elif shared:
        level, reason = ('related_activity',
            'The bullets share an activity category, but distinct accomplishments have not been ruled out.')
    else:
        level, reason = ('distinct_or_unproven',
            'No sufficiently specific shared activity is established; common JD keywords alone are not redundancy proof.')
    return {'status':level,'shared_activities':shared,
            'base_only_activities':sorted(a-b), 'library_only_activities':sorted(b-a),
            'reason':reason}
