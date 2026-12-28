"""Joint-search adapter to the shared visible Skills policy (B3.5c-2).

Ranking remains an authenticated full pool, including internal-only capabilities.
Only automatic additions are gated here; the incumbent is not rewritten.
"""
from __future__ import annotations

from tailoring.technology_first_skill_admission import _key, assess_visible_skill_admission
from tailoring.technology_display import display_key
from tailoring.capability_taxonomy import requirement_classification_scope


def _labels(skills):
    return [str(label) for line in skills.get("skill_lines", []) for label in line.get("items", [])]


def _display(label):
    return display_key(label)


def added_labels(incumbent, candidate):
    before = {_display(label) for label in _labels(incumbent)}
    return [label for label in _labels(candidate) if _display(label) not in before]


def visible_ranking_keys(skills, ranking):
    """Bind displayed aliases to the exact keys used by the shared policy."""
    visible = {_display(label) for label in _labels(skills)}
    return {_key(row) for row in ranking if _display(row.get("skill", "")) in visible}


def assess_additions(incumbent, candidate, ranking, analysis):
    """Assess the whole resulting visible slate, not the requested move labels."""
    added = added_labels(incumbent, candidate)
    if not added:
        return []
    by_display = {_display(row.get("skill", "")): row for row in ranking}
    visible = visible_ranking_keys(candidate, ranking)
    return [
        {"skill": label, **assess_visible_skill_admission(
            by_display.get(_display(label), {"skill": label}),
            stable_analysis=analysis, candidate_rows=ranking,
            currently_visible_skill_keys=visible,
        )}
        for label in added
    ]


@requirement_classification_scope()
def rank_authenticated_skills(pool, projects, analysis, settings):
    """Rebuild from the authorized Base/Library, never from candidate receipts."""
    from tailoring.stable_tailoring_ranking import build_deterministic_skills_result

    result = build_deterministic_skills_result(
        raw_result={}, resume_profile=pool["base_profile"], evidence_items=pool["library"],
        stable_analysis=analysis, selected_projects_result=projects,
    )
    ranked = result["deterministic_skill_ranking"]
    if (settings.get("adaptive_skills_mode") == "full_pool_optimized"
            or settings.get("final_density_restoration") is True):
        from tailoring.skill_project_support import reconcile_skill_project_support
        from tailoring.skill_selection_relevance import recognize_skill_relevance

        ranked = recognize_skill_relevance(reconcile_skill_project_support(result, projects), analysis)
    return ranked


def assess_verified_additions(pool, incumbent, candidate, analysis, settings):
    """Recheck all additions since the original incumbent against exact Phase 8.

    Revalidation includes skills introduced at an earlier accepted frontier.
    Existing/manual skills are not silently removed by an automatic proposal.
    """
    before = incumbent["tailored_skills_used"]
    after = candidate["tailored_skills_used"]
    if not added_labels(before, after):
        return []
    ranked = rank_authenticated_skills(pool, candidate["tailored_projects_used"], analysis, settings)
    return assess_additions(before, after, ranked, analysis)
