"""
Deterministic Skills-section compaction for whole-resume fitting.

This module never invents or rewrites skill names. It removes one supported,
lowest-value skill at a time, while preserving at least one item per category
and a configurable minimum number of total skills. The DOCX fitter renders the
result after each change and may later restore a removed skill when space allows.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from tailoring.technology_display import display_key

VERSION = "skills-section-compactor-v2-b254e-marginal-capability"


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _normalise_key(value: Any) -> str:
    return "".join(
        character.lower()
        for character in display_key(value)
        if character.isalnum() or character in "+#"
    )


def _safe_score(value: Any, minimum: int = 0, maximum: int = 5) -> int:
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        numeric = minimum
    return max(minimum, min(maximum, numeric))


def _priority_map(skills_result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    priorities: dict[str, dict[str, Any]] = {}

    for raw_row in skills_result.get("skill_priorities", []) or []:
        if not isinstance(raw_row, dict):
            continue

        skill = _clean_text(raw_row.get("skill"))
        key = _normalise_key(skill)
        if not key or key in priorities:
            continue

        priorities[key] = {
            "skill": skill,
            "jd_relevance": _safe_score(raw_row.get("jd_relevance")),
            "evidence_strength": _safe_score(raw_row.get("evidence_strength")),
            "required_match": bool(raw_row.get("required_match")),
            "preferred_match": bool(raw_row.get("preferred_match")),
            "selection_relevance_band": raw_row.get("selection_relevance_band"),
            "reason": _clean_text(raw_row.get("reason")),
        }

    return priorities


def skill_priority_score(
    skill: str,
    skills_result: dict[str, Any],
) -> int:
    """
    Return a deterministic value score for retaining a skill.

    Larger values mean the skill is more valuable and should be removed later.
    """
    priority = _priority_map(skills_result).get(
        _normalise_key(skill),
        {},
    )

    return _retention_score(priority)


def _retention_score(priority):
    jd_relevance = _safe_score(priority.get("jd_relevance", 1))
    evidence_strength = _safe_score(priority.get("evidence_strength", 2))
    required_match = bool(priority.get("required_match"))
    preferred_match = bool(priority.get("preferred_match"))

    return (
        jd_relevance * 100
        + evidence_strength * 20
        + (400 if required_match else 0)
        + (120 if preferred_match else 0)
    )


def count_skill_items(skills_result: dict[str, Any] | None) -> int:
    if not isinstance(skills_result, dict):
        return 0

    return sum(
        len(
            [
                item
                for item in row.get("items", []) or []
                if _clean_text(item)
            ]
        )
        for row in skills_result.get("skill_lines", []) or []
        if isinstance(row, dict)
    )


def compact_skills_one_step(
    tailored_skills: dict[str, Any],
    *,
    minimum_items_per_category: int = 1,
    minimum_total_items: int = 8,
    observed_single_line_categories: frozenset[str] = frozenset(),
    quality_projects: dict[str, Any] | None = None,
    quality_resume_profile: dict[str, Any] | None = None,
    quality_analysis: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool, dict[str, Any]]:
    """Remove one lowest-value skill without rewriting any skill name."""
    compacted = deepcopy(tailored_skills)
    skill_lines = compacted.get("skill_lines", []) or []
    total_items = count_skill_items(compacted)

    if total_items <= minimum_total_items:
        return (
            compacted,
            False,
            {
                "section": "skills",
                "change_type": "none",
                "reason": "The Skills section is already at its minimum total item count.",
            },
        )

    candidates: list[dict[str, Any]] = []
    priorities = _priority_map(compacted)
    ranking = {
        _normalise_key(row.get("skill")): row
        for row in compacted.get("deterministic_skill_ranking") or []
        if isinstance(row, dict) and _normalise_key(row.get("skill"))
    }
    adaptive = (compacted.get("adaptive_fit_selection") or {}).get("rendered_selection_policy_version")

    for category_index, row in enumerate(skill_lines):
        if not isinstance(row, dict):
            continue

        category = _clean_text(row.get("category")) or "Skills"
        items = [
            _clean_text(item)
            for item in row.get("items", []) or []
            if _clean_text(item)
        ]

        # Shortening a measured single line cannot free a physical line.
        # A permitted whole-category removal still has a layout effect.
        if len(items) > 1 and category in observed_single_line_categories:
            continue
        for item_index, skill in enumerate(items):
            priority = priorities.get(_normalise_key(skill), {})
            # An unrelated singleton can consume an entire line. Preserve
            # category breadth for relevant or user-selected content.
            if len(items) <= minimum_items_per_category and not (
                adaptive and priority.get("selection_relevance_band") == 0
                and not (priority.get("required_match") or priority.get("preferred_match"))
            ):
                continue
            value_score = _retention_score(priority)
            marginal_finding = None
            if isinstance(quality_projects, dict):
                from tailoring.unified_content_quality_b243 import marginally_redundant_capability
                marginal_finding = marginally_redundant_capability(
                    skill,
                    quality_projects,
                    quality_analysis if isinstance(quality_analysis, dict) else {},
                    ranking.get(_normalise_key(skill), priority),
                    resume_profile=quality_resume_profile,
                )
                if marginal_finding:
                    # Selection hint only; required/preferred and concrete
                    # technologies are protected by the shared evaluator.
                    value_score = max(0, value_score - 180)
            candidates.append(
                {
                    "category_index": category_index,
                    "category": category,
                    "item_index": item_index,
                    "skill": skill,
                    "skill_priority_score": value_score,
                    "marginal_capability_overlap": marginal_finding,
                    "selection_relevance_band": int(priority.get("selection_relevance_band") or 0),
                    "category_item_count": len(items),
                }
            )

    if not candidates:
        return (
            compacted,
            False,
            {
                "section": "skills",
                "change_type": "none",
                "reason": "No removable Skills item remains without emptying a category.",
            },
        )

    target = min(
        candidates,
        key=lambda row: (
            int(row["skill_priority_score"]),
            row["selection_relevance_band"] if adaptive else 0,
            -int(row["category_item_count"]),
            -len(str(row["skill"]).split()),
            str(row["category"]).lower(),
            str(row["skill"]).lower(),
        ),
    )

    target_row = skill_lines[int(target["category_index"])]
    target_items = [
        _clean_text(item)
        for item in target_row.get("items", []) or []
        if _clean_text(item)
    ]

    removed_skill = target_items.pop(int(target["item_index"]))
    target_row["items"] = target_items

    change = {
        "section": "skills",
        "change_type": "remove_skill",
        "category": target["category"],
        "category_index": target["category_index"],
        "removed_skill": removed_skill,
        "removed_skill_index": target["item_index"],
        "skill_priority_score": target["skill_priority_score"],
        "marginal_capability_overlap": deepcopy(target.get("marginal_capability_overlap")),
        "selection_relevance_band": target["selection_relevance_band"],
        "category_item_count_before": target["category_item_count"],
    }

    compacted.setdefault("skills_fitting_changes", []).append(deepcopy(change))
    compacted.setdefault("notes", []).append(
        f"Removed lower-priority skill '{removed_skill}' from {target['category']} during one-page fitting."
    )

    return compacted, True, change


def count_skill_reduction_candidates(
    tailored_skills: dict[str, Any] | None,
    *,
    minimum_items_per_category: int = 1,
    minimum_total_items: int = 8,
) -> int:
    """Simulate deterministic removals to calculate a bounded retry limit."""
    if not isinstance(tailored_skills, dict):
        return 0

    working = deepcopy(tailored_skills)
    count = 0

    while True:
        working, changed, _ = compact_skills_one_step(
            working,
            minimum_items_per_category=minimum_items_per_category,
            minimum_total_items=minimum_total_items,
        )
        if not changed:
            return count
        count += 1


def restore_skill_change(
    tailored_skills: dict[str, Any],
    change: dict[str, Any],
) -> tuple[dict[str, Any], bool, dict[str, Any]]:
    """Restore one previously removed skill to its original category and position."""
    restored = deepcopy(tailored_skills)

    if str(change.get("change_type", "")) != "remove_skill":
        return restored, False, {
            "section": "skills",
            "change_type": "restore_unavailable",
            "reason": "Unsupported Skills fitting change.",
        }

    category = _clean_text(change.get("category"))
    removed_skill = _clean_text(change.get("removed_skill"))

    if not category or not removed_skill:
        return restored, False, {
            "section": "skills",
            "change_type": "restore_unavailable",
            "reason": "The removed Skills item is unavailable.",
        }

    rows = restored.get("skill_lines", []) or []
    if _normalise_key(removed_skill) in {
        _normalise_key(item) for row in rows if isinstance(row, dict)
        for item in row.get("items") or []
    }:
        return restored, False, {
            "section": "skills",
            "change_type": "restore_unavailable",
            "reason": "The skill is already present.",
        }

    target_row = next(
        (
            row
            for row in rows
            if isinstance(row, dict)
            and _clean_text(row.get("category")) == category
        ),
        None,
    )

    if target_row is None:
        if not change.get("initially_deferred"):
            return restored, False, {
                "section": "skills",
                "change_type": "restore_unavailable",
                "reason": "The original Skills category is unavailable.",
            }
        target_row = {"category": category, "items": []}
        rows = restored.setdefault("skill_lines", [])
        rows.append(target_row)

    items = [
        _clean_text(item)
        for item in target_row.get("items", []) or []
        if _clean_text(item)
    ]

    insert_index = int(change.get("removed_skill_index", len(items)) or 0)
    insert_index = max(0, min(insert_index, len(items)))
    items.insert(insert_index, removed_skill)
    target_row["items"] = items

    restore_info = {
        "section": "skills",
        "change_type": "restore_removed_skill",
        "restored_change_type": "remove_skill",
        "category": category,
        "restored_skill": removed_skill,
        "initially_deferred": bool(change.get("initially_deferred")),
    }

    restored.setdefault("notes", []).append(
        f"Restored skill '{removed_skill}' after confirming the resume still fits on one page."
    )

    return restored, True, restore_info


def skill_restoration_quality_gain(change: dict[str, Any]) -> int:
    """Return the value recovered by restoring a removed skill."""
    return int(change.get("skill_priority_score", 0) or 0) * 10 + len(
        _clean_text(change.get("removed_skill")).split()
    )
