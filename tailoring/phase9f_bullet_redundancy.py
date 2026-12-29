"""Conservative, explanatory near-duplicate recognition for project bullets.

Sharing a tool or a JD keyword is not proof of the same accomplishment. Exact
identity or a shared specific *performed activity* is required for a strong
warning. This module does not remove bullets or alter native scoring.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations
import re

VERSION = "project-achievement-relationships-v9"


def _has(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, re.IGNORECASE))


@lru_cache(maxsize=8192)
def _norm(text: str) -> str:
    text = re.sub(r'\b(?:a\s*\*|a[- ]star)(?=\s|[-,.;)]|$)', 'astar', text, flags=re.I)
    return ' '.join(token.strip('.') for token in re.findall(r'(?:[^\W_]|[+#.])+', text.casefold()))


_ENGINE_PATHFINDING = re.compile(
    r'(?P<action>(?:designed and |built and |developed and )?(?:integrated|implemented)) '
    r'(?:an? |the )?(?:(?P<grid>grid based) astar|astar(?: (?P<astar_grid>grid based))?) '
    r'pathfinding(?: system| algorithm)? (?:into|in|for) (?:a |the )?(?:custom |bespoke )?'
    r'c\+\+ (?:game )?engine (?:for|to (?:support|enable)) (?:efficient )?(?:dynamic )?'
    r'(?:enemy(?: ai| agent)? navigation|navigation for enemy (?:ai|agents))(?: during gameplay)?'
)
_OBSTACLE_NAVIGATION = re.compile(
    r'(?:implemented|enabled|built) (?:ai agent|enemy(?: ai| agent)?) navigation around obstacles '
    r'(?:enabling|letting|allowing) (?:enemies|agents)(?: to)? (?:calculate|find|compute) (?:valid )?'
    r'(?:routes|paths) and reach (?:gameplay )?(?:targets|goals) without (?:predefined|scripted) (?:paths|routes)'
)


# Normalize integration verbs only when the setup, component and endpoint
# agree. Other actions and modifiers stay in the wording being compared.
_SETUP_INTEGRATION = re.compile(
    r"(?P<setup>(?:set up|configured|established|initialized) .+?) and "
    r"(?:connected|integrated|linked|wired) (?P<component>.+?) (?:to|with) (?P<endpoint>.+)"
)


def _setup_integration(text):
    match = _SETUP_INTEGRATION.fullmatch(text)
    if match and not _has(r"\b(?:and|or|without|instead|via|using|through)\b", match["component"]):
        return match['setup'], match['component'], match['endpoint']
    return None


_DELIVERY_VERB = re.compile(r"(?:built|created|developed|implemented) (?P<work>.+)")
_REGRESSION_ARTIFACT = re.compile(
    r"\b(?:regression|audit)(?: and (?:regression|audit))? (?:tooling|harness|runner|checks|suite)\b"
)

# Accept only compact, list-shaped descriptions of implemented game features.
# The feature items themselves, rather than a shared project or technology
# keyword, establish equivalence. This keeps unrelated contributions in the
# same game distinct while allowing alternate lead-in wording.
_GAMEPLAY_FEATURE_CLAIM = re.compile(
    r"(?P<action>scripted|implemented|built|developed|created) "
    r"(?:(?:(?P<technology>[\w+#.-]+) )?gameplay features including )?"
    r"(?P<features>.+?) (?:for|in|within) (?:a |the )?"
    r"(?:(?:published|mobile) )*game(?: (?:published|released|distributed) on "
    r"(?P<publication>[\w.-]+(?: [\w.-]+){0,3}))?"
)


def _gameplay_feature_claim(text: str) -> tuple[str, frozenset[str]] | None:
    candidate = " ".join(str(text or "").casefold().strip().rstrip(" .!?").split())
    if _has(r"\b(?:not|never|without|planned|proposed|would|instead|rather|or)\b|[;:]", candidate):
        return None
    match = _GAMEPLAY_FEATURE_CLAIM.fullmatch(candidate)
    if not match:
        return None
    features = []
    for item in re.split(r",|\band\b", match["features"]):
        normalized = _norm(re.sub(r"^(?:and|or)\s+", "", item).strip())
        if normalized:
            features.append(normalized)
    if not features:
        return None
    return match["action"], frozenset(features)


def _gameplay_context(text: str) -> tuple[str, str]:
    candidate = " ".join(str(text or "").casefold().strip().rstrip(" .!?").split())
    match = _GAMEPLAY_FEATURE_CLAIM.fullmatch(candidate)
    return ((match["technology"] or "", match["publication"] or "") if match else ("", ""))


def _regression_artifact(text):
    match = _DELIVERY_VERB.fullmatch(text)
    if match and _REGRESSION_ARTIFACT.search(match['work']):
        return match['work']
    return None


def _pathfinding_details(match):
    action, separator, _ = match['action'].partition(' and ')
    return frozenset(filter(None, (action if separator else '',
                                  'grid' if match['grid'] or match['astar_grid'] else '')))


# Specific performed actions and their objects. Match the complete wording so a
# new action, technology or outcome outside these forms requires its own review.
_ACHIEVEMENTS = (
    ("engine_proximity_audio", re.compile(
        r"integrated fmod(?: audio systems)? into gameplay (?:features|systems) "
        r"supporting audio proximity logic in (?:a|the) custom engine"
    ), 0),
    ("engine_proximity_audio", re.compile(
        r"integrated fmod(?: audio systems)? into gameplay (?:features|systems) "
        r"supporting proximity based audio logic in an? (?:eight|8) person engine project"
    ), 1),
    ("centralised_engine_asset_loading", re.compile(
        r"(?:built|implemented|developed|created) a c\+\+ asset manager "
        r"(?:for a custom (?:game|simulator) engine(?: to)? centrali[sz](?:e|ing) asset loading"
        r"(?: and improving pipeline consistency)?"
        r"|that centrali[sz]ed engine asset loading improving consistency across "
        r"the custom engine content pipeline"
        r"|to centrali[sz]e asset loading in a custom (?:game|simulator) engine)"
    ), 0),
    ("coil_image_attachments", re.compile(
        r"(?:implemented|added) image attachment support using coil"
        r"(?: and contributed to user facing mobile app workflows| in a mobile (?:app|application))?"
    ), 0),
    ("coil_image_attachments", re.compile(
        r"integrated (?:team members code into a working build|the mobile (?:app|application) build)"
        r" and implemented image attachment support using coil"
    ), 1),
    ("player_progression_controls", re.compile(
        r"(?:implemented|built|developed) (?:user facing ui features (?:including|such as) |ui )"
        r"sliders and level locking screens (?:for a puzzle game )?to support (?:player )?progression"
    ), 0),
)


@lru_cache(maxsize=8192)
def _achievement(text: str) -> tuple[str, int]:
    pathfinding = _ENGINE_PATHFINDING.fullmatch(text)
    if pathfinding:
        return 'astar_enemy_navigation', len(_pathfinding_details(pathfinding))
    for activity, pattern, detail in _ACHIEVEMENTS:
        if pattern.fullmatch(text):
            return activity, detail
    return "", 0


def achievement_detail(text: str) -> int:
    if _gameplay_feature_claim(text):
        technology, publication = _gameplay_context(text)
        return 2 * bool(technology) + bool(publication)
    return _achievement(_norm(text))[1]


def _navigation_clauses(text):
    clauses = [_norm(clause) for clause in text.split(';')]
    if (len(clauses) == 2 and _ENGINE_PATHFINDING.fullmatch(clauses[0])
            and _OBSTACLE_NAVIGATION.fullmatch(clauses[1])):
        return clauses
    return ()


# Closed REST delivery grammar. No inferred technology, method, outcome or
# additional action: both claims must name exactly the same bounded object.
_REST_DELIVERY = re.compile(
    r"(?:built|created|developed|implemented) (?:rest apis?|rest api endpoints?|rest endpoints) "
    r"for (?P<object>request management|user management|account management|order management)"
)


def _rest_delivery(text: str) -> str:
    # Match raw wording rather than punctuation-stripped tokens, so qualifiers
    # and compound clauses cannot accidentally become an exact claim.
    match = _REST_DELIVERY.fullmatch(" ".join(text.casefold().strip().removesuffix(".").split()))
    return match["object"] if match else ""


def _confirmed_relationship(left: str, right: str) -> str:
    a, b = _norm(left), _norm(right)
    if not a or not b:
        return ''
    if a == b or ((integration := _setup_integration(a)) and integration == _setup_integration(b)):
        return 'equivalent'
    if (rest := _rest_delivery(left)) and rest == _rest_delivery(right):
        return 'equivalent'
    left_gameplay = _gameplay_feature_claim(left)
    right_gameplay = _gameplay_feature_claim(right)
    if left_gameplay and right_gameplay and left_gameplay[0] == right_gameplay[0]:
        if any(a and b and a != b for a, b in zip(_gameplay_context(left), _gameplay_context(right))):
            return ''
        left_features, right_features = left_gameplay[1], right_gameplay[1]
        if left_features == right_features:
            return 'equivalent'
        if right_features < left_features:
            return 'left_subsumes'
        if left_features < right_features:
            return 'right_subsumes'
    if (artifact := _regression_artifact(a)) and artifact == _regression_artifact(b):
        return 'equivalent'
    left_clauses, right_clauses = _navigation_clauses(left), _navigation_clauses(right)
    if left_clauses and not right_clauses and any(preserves_achievement(clause, b) for clause in left_clauses):
        return 'left_subsumes'
    if right_clauses and not left_clauses and any(preserves_achievement(clause, a) for clause in right_clauses):
        return 'right_subsumes'
    first, second = _ENGINE_PATHFINDING.fullmatch(a), _ENGINE_PATHFINDING.fullmatch(b)
    if first and second:
        left_details, right_details = _pathfinding_details(first), _pathfinding_details(second)
        if left_details == right_details:
            return 'equivalent'
        if right_details < left_details:
            return 'left_subsumes'
        if left_details < right_details:
            return 'right_subsumes'
        return ''
    activity, detail = _achievement(a)
    other, other_detail = _achievement(b)
    if not activity or activity != other:
        if not any(';' in text or ', and implemented ' in text.casefold() for text in (left, right)):
            return ''
        from tailoring.canonical_achievement_b235 import canonical_covers

        if canonical_covers(left, right):
            return 'left_subsumes'
        if canonical_covers(right, left):
            return 'right_subsumes'
        return ''
    if detail == other_detail:
        return 'equivalent'
    return 'left_subsumes' if detail > other_detail else 'right_subsumes'


def achievement_relationship(left: str, right: str) -> str:
    """Compare same-project claims, including which wording can stand alone."""
    return _confirmed_relationship(left, right) or ('partial_overlap' if partial_overlap(left, right) else 'distinct')


def preserves_achievement(kept: str, removed: str) -> bool:
    return _confirmed_relationship(kept, removed) in {'equivalent', 'left_subsumes'}


def same_achievement(left: str, right: str) -> bool:
    return bool(_confirmed_relationship(left, right))


def repeated_achievements(bullets: list[str]) -> list[tuple[str, str]]:
    return [(left, right) for left, right in combinations(bullets, 2)
            if same_achievement(left, right)]


def partial_overlap(left: str, right: str) -> str:
    """Specific shared work with potentially distinct facts; NOT equivalence."""
    if same_achievement(left, right):
        return ""
    a, b = _norm(left), _norm(right)
    left_gameplay = _gameplay_feature_claim(left)
    right_gameplay = _gameplay_feature_claim(right)
    if (left_gameplay and right_gameplay
            and left_gameplay[0] == right_gameplay[0]
            and left_gameplay[1] & right_gameplay[1]):
        return "gameplay_feature_scripting"
    first, second = _ENGINE_PATHFINDING.fullmatch(a), _ENGINE_PATHFINDING.fullmatch(b)
    if (first and _OBSTACLE_NAVIGATION.fullmatch(b)) or (second and _OBSTACLE_NAVIGATION.fullmatch(a)):
        return 'enemy_navigation'
    if first and second:
        return 'astar_enemy_navigation'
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
    if _has(r'\b(?:sliders|level.locking screens|UI features|UI implementation|user interfaces|frontend features)\b', text):
        x.add('interface_features')
    if _has(r'\b(?:released on Google Play|published on Google Play|mobile game released)\b', text):
        x.add('release')
    if _has(r'\b(?:stakeholder requirements|requirements gathering|stakeholder interviews)\b', text):
        x.add('requirements_gathering')
    return frozenset(x)


def claim_facets(text: str) -> frozenset[str]:
    """Return conservative, observable work facets for group overlap review.

    These facets are explanatory cues, not equivalence or deletion authority.
    They extend the existing same-project relationship vocabulary so a broad
    summary can be compared with several specific bullets together.
    """
    value = str(text or "")
    found = set(activity_facets(value))
    patterns = {
        "gameplay_features": r"\b(?:gameplay|power[- ]?ups?|environmental hazards?|high[- ]score tracking)\b",
        "asset_loading": r"\b(?:asset manager|asset loading|load(?:ing)? assets)\b",
        "audio_systems": r"\b(?:fmod|audio systems?|proximity[- ]based audio|audio proximity)\b",
        "engine_systems": r"\b(?:engine[- ]level systems?|game engine systems?|engine systems?|game systems?|asset manager|custom game engine)\b",
        "team_scope": r"\b(?:small team|team of (?:\d+|two|three|four|five|six|seven|eight|nine|ten)|(?:a|an) (?:\d+|two|three|four|five|six|seven|eight|nine|ten)[- ]person)\b",
        "team_collaboration": r"\b(?:team collaboration|teamwork|collaborat(?:e|ed|ing|ion))\b",
        "code_integration": r"\b(?:integrat(?:e|ed|ing) (?:team members['’] )?code|code integration)\b",
    }
    for facet, pattern in patterns.items():
        if _has(pattern, value):
            found.add(facet)
    return frozenset(found)


def group_coverage_relationship(summary: str, specifics: list[str], *, context: list[str] | None = None) -> dict:
    """Describe when several claims collectively cover a broad summary.

    A result only identifies a review candidate. Existing evidence and native
    fitting safeguards decide whether any generated alternative is safe.
    """
    if not isinstance(summary, str) or not summary.strip():
        return {"relationship": "unavailable", "summary_facets": [], "covered_facets": [],
                "uncovered_facets": [], "supporting_bullet_indexes": []}
    clean_specifics = [text for text in (specifics or []) if isinstance(text, str) and text.strip()]
    summary_facets = set(claim_facets(summary))
    bullet_facets = [set(claim_facets(text)) for text in clean_specifics]
    context_facets = set().union(*(claim_facets(text) for text in (context or []) if isinstance(text, str)))
    supported_bullets = [i for i, facets in enumerate(bullet_facets) if facets & summary_facets]
    covered = context_facets | set().union(*bullet_facets) if bullet_facets else context_facets
    overlap = summary_facets & covered
    uncovered = summary_facets - covered
    if len(summary_facets) >= 2 and len(supported_bullets) >= 2 and not uncovered:
        relationship = "group_covered_summary"
    elif overlap:
        relationship = "partial_conceptual_overlap"
    else:
        relationship = "distinct_or_unclassified"
    return {
        "relationship": relationship,
        "summary_facets": sorted(summary_facets),
        "covered_facets": sorted(overlap),
        "uncovered_facets": sorted(uncovered),
        "supporting_bullet_indexes": supported_bullets,
        "context_covered_facets": sorted(summary_facets & context_facets),
        "deletion_authority": False,
    }




def restoration_coverage(candidate: str, survivors: list[str]) -> str:
    """Same-project, post-exchange survivors only. Broad facets are review cues.

    Collective proof uses bounded gameplay and CI/testing summary grammars;
    every feature and explicit context must survive. Unknown prose is not proof.
    """
    if any(_norm(candidate) == _norm(text) for text in survivors):
        return 'exact'
    claim = _gameplay_feature_claim(candidate)
    if claim:
        action, features = claim
        context = _gameplay_context(candidate)
        covered = set()
        for text in survivors:
            other = _gameplay_feature_claim(text)
            if not other or other[0] != action:
                continue
            other_context = _gameplay_context(text)
            if any(required and required != actual for required, actual in zip(context, other_context)):
                continue
            covered.update(other[1])
            if features <= other[1]:
                return 'subsumed'
        if features <= covered:
            return 'collectively_covered'
        return ''
    # Closed summary grammar: no unaccounted platform, metric, method or outcome.
    if re.fullmatch(r"(?:built|implemented|developed|created) github actions (?:ci )?regression testing and validation(?: for (?:the )?project)?", _norm(candidate)):
        testing = any(re.fullmatch(r"(?:created|built|implemented|developed) (?:an? )?(?:automated )?regression testing suite(?: for (?:the )?project)?", _norm(text)) for text in survivors)
        validation = any(re.fullmatch(r"(?:integrated|implemented|configured|set up) github actions ci to validate (?:the )?project changes", _norm(text)) for text in survivors)
        if testing and validation:
            return 'collectively_covered'
    if any(preserves_achievement(text, candidate) for text in survivors):
        return 'subsumed'
    return ''


def compare_project_bullets(
    base: str, library: str, *, same_project: bool = True, confirmed_relationship: str | None = None,
) -> dict:
    """Explain *possible* redundancy without manufacturing a selection cause."""
    if not same_project:
        return {'status':'different_projects','shared_activities':[], 'reason':'Different projects; no common accomplishment inferred.'}
    if not base.strip() or not library.strip():
        return {'status':'unavailable','shared_activities':[], 'reason':'Both wordings are required for a comparison.'}
    if confirmed_relationship is None:
        confirmed_relationship = _confirmed_relationship(base, library)
    if _norm(base) == _norm(library) and confirmed_relationship:
        return {'status':'same_wording','shared_activities':sorted(activity_facets(base)),
                'reason':'The wordings are identical after normalization; one source wording should be displayed, not two independent accomplishments.'}
    if confirmed_relationship:
        activity, _ = _achievement(_norm(base))
        if not activity and _gameplay_feature_claim(base):
            activity = 'gameplay_feature_scripting'
        return {
            'status': 'equivalent_achievement', 'shared_activities': [activity],
            'relationship': confirmed_relationship,
            'reason': 'Both wordings describe the same specific action and project feature.',
        }
    overlap = partial_overlap(base, library)
    if overlap in {'enemy_navigation', 'astar_enemy_navigation'}:
        return {'status': 'related_activity', 'relationship': 'partial_overlap',
                'shared_activities': [overlap], 'reason': 'The wordings retain different navigation details.'}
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
