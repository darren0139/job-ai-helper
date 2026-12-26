"""Directed, conservative coverage relationships for consolidated project wording.

Not transitive equivalence: the two original technical achievements can still
be useful together. Never suppress a source across different projects. The
native campaign, not these relationships, owns evidence and approval.
"""
from functools import lru_cache
import re
from tailoring.phase9f_bullet_redundancy import _norm, _regression_artifact

VERSION = 'b235-canonical-achievement-v2'
_TEAM = re.compile(r"Integrated team members['’] code into a working (?P<target>build|Android application)(?P<outcome>, supporting collaboration across a \d+-person project), and implemented (?P<action>[^.;:]+)\.", re.I)
_CI = re.compile(r"(?P<first>(?:Built|Added|Implemented|Developed) [^.;:]+? and GitHub Actions CI across (?P<os>Windows/Ubuntu|Ubuntu/Windows|Ubuntu and Windows|Windows and Ubuntu) to validate [^.;:]+); (?P<action>(?:added|built|implemented|developed) [^.;:]+?), with CI running (?P<checks>[^.;:]+)\.", re.I)


_PERFORMED_CLAUSE = re.compile(
    r"(?:added|automated|built|configured|created|designed|developed|enabled|"
    r"implemented|integrated|set up) .+"
)


def _performed_clause_key(text):
    normalized = _norm(text)
    if not _PERFORMED_CLAUSE.fullmatch(normalized):
        return None
    work = _regression_artifact(normalized)
    return ("regression_artifact", work) if work else ("literal_action", normalized)


def _includes_standalone_clause(canonical, alternative):
    # A complete independent action can stand on its own. Matching a
    # substring, a technology, or a clause with a new outcome is insufficient.
    if ";" not in canonical or ";" in alternative:
        return False
    key = _performed_clause_key(alternative)
    return key is not None and any(
        key == _performed_clause_key(clause) for clause in canonical.split(";")
    )


@lru_cache(maxsize=8192)
def canonical_covers(canonical, alternative):
    """Only complete recognized clauses, not shared tokens or arbitrary similar text."""
    a = _norm(alternative)
    if a == _norm(canonical):
        return False
    if _includes_standalone_clause(canonical, alternative):
        return True
    m = _TEAM.fullmatch(canonical)
    if m:
        prefix = "Integrated team members' code into a working "
        originals = [prefix + target + tail for target in ('build', m['target'])
                     for tail in (' and implemented ' + m['action'], m['outcome'])]
        if a in {_norm(t) for t in originals}:
            return True
        # Generic re-description of the same Coil implementation. Do not
        # match specific new features, outcomes, tools or numerical claims.
        if _norm(m['action']) == 'image attachment support using coil':
            return a in {'implemented image attachment support using coil',
                         'implemented image attachment support using coil and contributed to user facing mobile app workflows'}
    m = _CI.fullmatch(canonical)
    if m:
        if a == _norm(m['first']):
            return True
        # A verified opening-verb variant keeps the same canonical activity.
        if m['first'].startswith('Developed '):
            original = 'Built ' + canonical[len('Developed '):]
            from tailoring.project_narrative_b236 import ci_style_variant
            if ci_style_variant(original) == canonical and a in {_norm(original), _norm('Built ' + m['first'][len('Developed '):])}:
                return True
        return a in {_norm(m['action'] + ' and GitHub Actions CI across ' + os + ', running ' + m['checks'])
                     for os in ('Windows/Ubuntu', 'Ubuntu/Windows', 'Ubuntu and Windows', 'Windows and Ubuntu')}
    return False


def covered_pairs(texts):
    return [(a, b) for a in texts for b in texts if a != b and canonical_covers(a,b)]


def conflict_set(projects):
    from tailoring.project_title_resolution_v1 import full_title, title_key
    return {(title_key(full_title(row)), _norm(a), _norm(b))
            for row in projects.get('recommended_projects', [])
            for a,b in covered_pairs(row.get('draft_bullets', []))}


def introduced_conflicts(before, after):
    return conflict_set(after) - conflict_set(before)
