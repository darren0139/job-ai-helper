"""Shared policy for selecting visible Skills from authenticated evidence.

Supported capability mappings remain in the deterministic ranking and scoring
pool. This module only decides whether an item may be displayed as a résumé
Skill by default.
"""
from __future__ import annotations

from typing import Any
from functools import lru_cache

VERSION = "technology-first-visible-skills-v3-visible-coverage"
PRIMARY_TECHNOLOGY_CATEGORIES = frozenset({
    "Programming",
    "Frameworks & Libraries",
    "Databases & Data",
    "Tools & Platforms",
})


def _requirement_details(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        detail for detail in row.get("requirement_match_details", []) or []
        if isinstance(detail, dict)
        and str(detail.get("match_label") or "").casefold() in {"direct", "transferable"}
        and str(detail.get("requirement_id") or "").strip()
    ]


def _matched_requirement_ids(row: dict[str, Any]) -> set[str]:
    ids = {str(detail["requirement_id"]) for detail in _requirement_details(row)}
    meaningful = {
        "exact_named_jd_technology", "accepted_alternative_technology",
        "relevant_implementation_technology", "strong_transferable_technical_skill",
        "capability_related_supporting_skill",
    }
    ids.update(
        str(item.get("requirement_id")) for item in row.get("selection_requirement_associations", []) or []
        if isinstance(item, dict) and item.get("requirement_id")
        and str(item.get("classification") or "") in meaningful
    )
    return ids


def _eligible_requirement_ids(stable_analysis: dict[str, Any] | None) -> set[str]:
    analysis = stable_analysis if isinstance(stable_analysis, dict) else {}
    return {
        str(row.get("requirement_id") or row.get("id") or "").strip()
        for row in analysis.get("canonical_requirements", []) or []
        if isinstance(row, dict)
        and str(row.get("requirement_id") or row.get("id") or "").strip()
        and not any(row.get(flag) is False for flag in
                    ("score_eligible", "evidence_eligible", "tailoring_eligible"))
    }


def _already_communicated_requirement_ids(
    stable_analysis: dict[str, Any] | None,
    rows: list[dict[str, Any]],
    *,
    current_key: str,
    currently_visible_skill_keys: set[str] | None = None,
) -> set[str]:
    """Return requirements already conveyed by non-Skills evidence or tech."""
    communicated: set[str] = set()
    analysis = stable_analysis if isinstance(stable_analysis, dict) else {}
    for requirement in analysis.get("canonical_requirements", []) or []:
        if not isinstance(requirement, dict):
            continue
        label = str(requirement.get("match_label") or "").casefold()
        if label not in {"direct", "transferable"}:
            continue
        evidence = requirement.get("evidence") or []
        if any(
            isinstance(item, dict)
            and str(item.get("section") or "").casefold() != "skills"
            and str(item.get("source") or "").strip()
            for item in evidence
        ):
            req_id = str(requirement.get("requirement_id") or requirement.get("id") or "").strip()
            if req_id:
                communicated.add(req_id)

    visible_keys = currently_visible_skill_keys or set()
    for other in rows:
        if not isinstance(other, dict) or _key(other) == current_key:
            continue
        if _key(other) not in visible_keys:
            continue
        communicated.update(_matched_requirement_ids(other))
    return communicated


def _key(row: dict[str, Any]) -> str:
    text = str(row.get("skill_key") or row.get("skill") or "")
    return _cached_key(text) if len(text) <= 256 else _normalise_key_text(text)


@lru_cache(maxsize=8192)
def _cached_key(text: str) -> str:
    return _normalise_key_text(text)


def _normalise_key_text(text: str) -> str:
    return "".join(
        char.casefold() for char in text
        if char.isalnum() or char in "+#"
    )


def has_explicit_technology_source(row: dict[str, Any]) -> bool:
    """Recognize the same explicit technology fields at admission and display."""
    sources = row.get("skill_sources", row.get("sources", [])) or []
    provenance = row.get("source_provenance") or row.get("supporting_project_evidence") or []
    technology_source_fields = {
        "database", "databases", "framework", "frameworks", "language", "languages",
        "libraries", "library", "platform", "platforms", "tool", "tools",
        "technologies", "technology",
    }
    return any(
        str(source).strip().casefold().rsplit(".", 1)[-1] in technology_source_fields
        for source in sources
    ) or any(
        isinstance(item, dict)
        and str(item.get("source_field") or "").casefold() in technology_source_fields
        for item in provenance
    )

def assess_visible_skill_admission(
    row: dict[str, Any],
    *,
    stable_analysis: dict[str, Any] | None = None,
    candidate_rows: list[dict[str, Any]] | None = None,
    currently_visible_skill_keys: set[str] | None = None,
) -> dict[str, Any]:
    """Classify visible eligibility without altering ranking or JD scoring."""
    skill = str(row.get("skill") or "").strip()
    sources = sorted({
        str(value).strip() for value in row.get("skill_sources", row.get("sources", [])) or []
        if str(value).strip()
    })
    provenance = row.get("source_provenance") or row.get("supporting_project_evidence") or []
    authenticated = bool(sources or provenance or row.get("authenticated_source"))
    explicit_technology_field = has_explicit_technology_source(row)
    from tailoring.technology_display import intrinsic_category

    registered_category = intrinsic_category(skill)
    concrete = bool(
        skill and authenticated and (
            registered_category in PRIMARY_TECHNOLOGY_CATEGORIES
            or explicit_technology_field
        )
    )
    valid_requirement_ids = _eligible_requirement_ids(stable_analysis)
    if concrete:
        return {
            "policy_version": VERSION,
            "eligible": True,
            "reason": "authenticated_concrete_technology",
            "source_fields": sources,
            "matched_requirement_ids": sorted(_matched_requirement_ids(row) & valid_requirement_ids),
        }

    details = _requirement_details(row)
    own_ids = _matched_requirement_ids(row)
    communicated = _already_communicated_requirement_ids(
        stable_analysis,
        candidate_rows or [],
        current_key=_key(row),
        currently_visible_skill_keys=currently_visible_skill_keys,
    )
    eligible_ids = valid_requirement_ids
    own_ids.intersection_update(eligible_ids)
    communicated.intersection_update(eligible_ids)
    additional = sorted(own_ids - communicated) if authenticated else []
    if additional:
        return {
            "policy_version": VERSION,
            "eligible": True,
            "reason": "authenticated_incremental_jd_capability",
            "source_fields": sources,
            "matched_requirement_ids": additional,
        }
    return {
        "policy_version": VERSION,
        "eligible": False,
        "reason": "capability_is_internal_without_incremental_jd_coverage"
        if authenticated else "authenticated_source_provenance_missing",
        "source_fields": sources,
        "matched_requirement_ids": sorted(own_ids),
    }
