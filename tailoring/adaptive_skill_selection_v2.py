"""Deterministic fit-time skill selection from an already saved, evidence-backed ranking.

Never creates skills, modifies evidence, invokes a provider or awards Job Match credit.
A new selection is a derived fit input, not an edit of the frozen initial résumé.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from typing import Any

from tailoring.skill_project_support import reconcile_skill_project_support
from tailoring.skill_selection_relevance import recognize_skill_relevance

POLICY_VERSION = "adaptive-skill-fit-selection-v2.2"
MODES = ("legacy", "balanced", "preserve_supported", "jd_focused", "manual")
MAX_SUPPORTED = 100  # existing manual-selection safety bound
MAX_PRESERVE_SUPPORTED = 256  # finite fit-input bound, not a final résumé target
JD_FOCUSED_MINIMUM = 8  # align with the existing normal fitter minimum
JD_FOCUSED_MAXIMUM = 20


def _key(value: Any) -> str:
    # Preserve meaningful language symbols: C, C++, C#, and F# are distinct.
    # Other punctuation/spacing remains normalized as in Adaptive Skills V2.
    return "".join(
        c.casefold() for c in str(value or "")
        if c.isalnum() or c in "+#"
    )


def _ranking(skills: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(skills, dict):
        return []
    ranked = skills.get("deterministic_skill_ranking")
    if not isinstance(ranked, list):
        return []
    result, seen = [], set()
    for row in ranked:
        if not isinstance(row, dict):
            raise ValueError("Malformed saved deterministic skill ranking")
        skill = str(row.get("skill") or "").strip()
        key = _key(row.get("skill_key") or skill)
        if not key or not skill or not isinstance(row.get("category"), str):
            raise ValueError("Incomplete saved deterministic skill candidate")
        if key in seen:
            raise ValueError("Duplicate skill identity in saved deterministic ranking")
        seen.add(key)
        result.append(row)
    return result


def supported_skill_options(skills: dict[str, Any]) -> list[dict[str, str]]:
    """Return ONLY candidate skills previously admitted by deterministic provenance."""
    return [
        {"key": _key(row.get("skill_key") or row["skill"]),
         "label": str(row["skill"]),
         "category": str(row["category"])}
        for row in _ranking(skills)
    ]


def normalise_adaptive_fit_settings(
    mode: Any, selected_keys: Any = None,
) -> tuple[str, list[str]]:
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        raise ValueError("Unsupported adaptive Skills selection mode")
    if selected_keys is None:
        selected_keys = []
    if not isinstance(selected_keys, (list, tuple)):
        raise ValueError("Manual Skills selection must be a list")
    result, seen = [], set()
    for value in selected_keys:
        if not isinstance(value, str):
            raise ValueError("Skill identity must be a string")
        key = _key(value)
        if not key or key in seen:
            raise ValueError("Empty or duplicate manual Skill identity")
        seen.add(key)
        result.append(key)
    if len(result) > MAX_SUPPORTED:
        raise ValueError("Too many manually selected skills")
    if mode == "manual" and not result:
        raise ValueError("Select at least one supported Skill in Manual mode")
    if mode != "manual" and result:
        raise ValueError("Manual Skill identities are only allowed in Manual mode")
    return mode, result


def _selected_rows(ranking: list[dict[str, Any]], mode: str, keys: list[str]) -> list[dict[str, Any]]:
    primary = [r for r in ranking if r.get("required_match") or r.get("preferred_match") or r.get("selected_project_support")]
    rest = [r for r in ranking if r not in primary]
    ordered = primary + rest  # mirror canonical deterministic Skills selection priority
    if mode == "balanced":
        return ordered[:min(30, MAX_SUPPORTED)]
    if mode == "preserve_supported":
        if len(ordered) > MAX_PRESERVE_SUPPORTED:
            raise ValueError(
                f"Supported skill pool exceeds the {MAX_PRESERVE_SUPPORTED}-item safety bound; "
                "use Balanced or Manual to select a smaller fit input."
            )
        return ordered
    if mode == "jd_focused":
        matched = [r for r in ranking if r.get("required_match") or r.get("preferred_match")]
        # A partial match set must not bypass the same minimum used for an empty set.
        # Preserve all existing matching priorities, then backfill from the saved
        # supported pool (selected-project support before other ranked evidence).
        # Backfill is selection only: never promote a match label or award credit.
        if len(matched) < JD_FOCUSED_MINIMUM:
            matched_keys = {_key(r.get("skill_key") or r["skill"]) for r in matched}
            backfill = [r for r in ordered
                        if _key(r.get("skill_key") or r["skill"]) not in matched_keys]
            matched = matched + backfill[:JD_FOCUSED_MINIMUM - len(matched)]
        return matched[:JD_FOCUSED_MAXIMUM]
    if mode == "manual":
        offered = {_key(r.get("skill_key") or r["skill"]): r for r in ranking}
        unexpected = sorted(set(keys) - offered.keys())
        if unexpected:
            raise ValueError("Manual selection includes skills not in the saved supported pool")
        chosen = set(keys)
        return [r for r in ranking if _key(r.get("skill_key") or r["skill"]) in chosen]
    return []


def apply_adaptive_skill_selection(
    skills: dict[str, Any] | None,
    *,
    mode: str = "legacy",
    selected_keys: list[str] | None = None,
    fit_projects: dict[str, Any] | None = None,
    stable_analysis: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Copy-and-reselect saved deterministic candidates; no inference or scorer work.

    The original ranked pool is retained in the result for later fitting revisions.
    """
    mode, keys = normalise_adaptive_fit_settings(mode, selected_keys)
    if mode == "legacy" or not skills:
        return deepcopy(skills)
    frozen_ranking = skills.get("adaptive_fit_original_skill_ranking", skills.get("deterministic_skill_ranking"))
    source = {**skills, "deterministic_skill_ranking": frozen_ranking}
    ranked = _ranking(source)
    if not ranked:
        raise ValueError("No saved deterministic ranking; generate Skills before Adaptive fit")
    if fit_projects is not None and skills.get("selected_project_identity_debug"):
        ranked = reconcile_skill_project_support(source, fit_projects)
    if stable_analysis and stable_analysis.get("canonical_requirements"):
        ranked = recognize_skill_relevance(ranked, stable_analysis)
    chosen = _selected_rows(ranked, mode, keys)
    if not chosen:
        raise ValueError("Adaptive Skills mode selected no supported skills")
    out = deepcopy(skills)
    out["adaptive_fit_original_skill_ranking"] = deepcopy(frozen_ranking)
    out["deterministic_skill_ranking"] = ranked
    selected_keys_set = {_key(r.get("skill_key") or r["skill"]) for r in chosen}
    original_categories = [
        str(x.get("category")) for x in out.get("skill_lines", [])
        if isinstance(x, dict) and x.get("category")
    ]
    by_category: dict[str, list[str]] = defaultdict(list)
    for row in chosen:
        by_category[str(row["category"])].append(str(row["skill"]))
    category_order = dict.fromkeys([*original_categories, *sorted(by_category)])
    out["skill_lines"] = [
        {"category": category, "items": by_category[category]}
        for category in category_order if by_category.get(category)
    ]
    out["skill_priorities"] = deepcopy(chosen)
    out["adaptive_fit_selection"] = {
        "policy_version": POLICY_VERSION,
        "mode": mode,
        "selected_count": len(chosen),
        "supported_pool_count": len(ranked),
        "selected_skill_keys": [
            _key(r.get("skill_key") or r["skill"]) for r in chosen
        ],
        "not_selected_skill_keys": [
            _key(r.get("skill_key") or r["skill"]) for r in ranked
            if _key(r.get("skill_key") or r["skill"]) not in selected_keys_set
        ],
        "source": "saved_deterministic_skill_ranking",
        "scorer_modified": False,
    }
    if mode == "jd_focused":
        out["adaptive_fit_selection"].update({
            "jd_focused_minimum_target": min(JD_FOCUSED_MINIMUM, len(ranked)),
            "jd_focused_matched_count": sum(bool(r.get("required_match") or r.get("preferred_match")) for r in chosen),
            "jd_focused_backfill_skill_keys": [
                _key(r.get("skill_key") or r["skill"]) for r in chosen
                if not (r.get("required_match") or r.get("preferred_match"))
            ],
        })
    return out
