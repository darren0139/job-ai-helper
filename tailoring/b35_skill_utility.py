"""Selection-only utility for authenticated, relevance-classified Skills.

Callers supply current candidate analysis and visible rows, not cached receipts.
No native scoring, ordering, admission or selection state is mutated.
"""
from tailoring.technology_first_skill_admission import (
    assess_visible_skill_admission, _key, _matched_requirement_ids,
    _eligible_requirement_ids, _already_communicated_requirement_ids,
)
from tailoring.skill_selection_relevance import VERSION as RELEVANCE_VERSION, _LEVELS

VERSION = "b35-skill-utility-v1"


def assess_skill_utility(row, *, stable_analysis, candidate_rows, visible_skill_keys):
    """Return independent utility signals; do not turn them into native credit.

    Rows must be freshly relevance-classified for the supplied context. A
    missing/stale relevance version is explicitly reported, not treated as
    evidence of irrelevance. Visible keys use the admission policy identity.
    """
    key = _key(row)
    visible = set(visible_skill_keys)
    others = [other for other in candidate_rows
              if _key(other) != key and _key(other) in visible]
    technology_id = row.get("technology_id")
    duplicate = bool(technology_id and any(
        other.get("technology_id") == technology_id for other in others))
    admission = assess_visible_skill_admission(
        row, stable_analysis=stable_analysis, candidate_rows=candidate_rows,
        currently_visible_skill_keys=visible)
    eligible_ids = _eligible_requirement_ids(stable_analysis)
    # Explicit-only and credential requirements are outside selection utility.
    requirements = {str(req.get("requirement_id") or req.get("id")): req
                    for req in stable_analysis.get("canonical_requirements", [])
                    if not req.get("explicit_only_requirement") and not req.get("credential_policy")}
    eligible_ids &= requirements.keys()
    matched = _matched_requirement_ids(row) & eligible_ids
    covered = _already_communicated_requirement_ids(
        stable_analysis, candidate_rows, current_key=key,
        currently_visible_skill_keys=visible) & eligible_ids
    incremental = matched - covered
    classification = row.get("relevance_classification")
    current = (row.get("skill_relevance_policy_version") == RELEVANCE_VERSION
               and classification in _LEVELS)
    usable = bool(admission["eligible"] and current and not duplicate)
    core = {rid for rid in incremental if requirements[rid].get("importance")
            in {"required", "core", "deal_breaker"}}
    return {
        "policy_version": VERSION,
        "skill_key": key,
        "admission": admission,
        "relevance_current": current,
        "relevance_band": _LEVELS[classification] if current else None,
        "duplicate_technology": duplicate,
        "usable": usable,
        "matched_requirement_ids": sorted(matched),
        "incremental_requirement_ids": sorted(incremental) if usable else [],
        "incremental_core_requirement_ids": sorted(core) if usable else [],
        "selected_project_support": bool(row.get("fit_selected_project_support")),
        "sparse_jd": not eligible_ids,
    }


def selection_priority(utility):
    """Lexicographic selection preference, not native score or acceptance."""
    if not utility["usable"]:
        return (0, 0, 0, 0)
    return (len(utility["incremental_core_requirement_ids"]),
            len(utility["incremental_requirement_ids"]),
            utility["relevance_band"], int(utility["selected_project_support"]))
