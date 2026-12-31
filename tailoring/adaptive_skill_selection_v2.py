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
from tailoring.full_pool_guard_b231a1 import seed_supported_rows

POLICY_VERSION = "adaptive-skill-fit-selection-v2.5-canonical-seed-budget"
RENDERED_SELECTION_POLICY_VERSION = "b228-adaptive-skill-pool-v3-canonical-seed-budget"
MODES = ("legacy", "balanced", "preserve_supported", "jd_focused", "manual", "full_pool_optimized")
MAX_SUPPORTED = 100  # existing manual-selection safety bound
MAX_PRESERVE_SUPPORTED = 256  # legacy compatibility constant; Preserve no longer caps the pool
JD_FOCUSED_MINIMUM = 8  # align with the existing normal fitter minimum
JD_FOCUSED_MAXIMUM = 20
BALANCED_INITIAL_LIMIT = 24
PRESERVE_INITIAL_LIMIT = 18


def _key(value: Any) -> str:
    # Preserve meaningful language symbols: C, C++, C#, and F# are distinct.
    # Other punctuation/spacing remains normalized as in Adaptive Skills V2.
    return "".join(
        c.casefold() for c in str(value or "")
        if c.isalnum() or c in "+#"
    )


def full_pool_skill_identity(label: str) -> str:
    """Extend the saved ranking's aliases for the opt-in fitting policy."""
    from tailoring.technology_display import display_key, skill_identity

    return skill_identity("Kubernetes" if display_key(label) == "kubernetes deployment" else label)


def _ranking(skills: dict[str, Any], *, allow_duplicates: bool = False) -> list[dict[str, Any]]:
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
        if key in seen and not allow_duplicates:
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


def _selected_rows(
    ranking: list[dict[str, Any]], mode: str, keys: list[str], *, adaptive: bool,
) -> list[dict[str, Any]]:
    primary = [r for r in ranking if r.get("required_match") or r.get("preferred_match") or r.get("selected_project_support")]
    rest = [r for r in ranking if r not in primary]
    ordered = primary + rest  # mirror canonical deterministic Skills selection priority
    if adaptive:
        ordered = sorted(ranking, key=lambda row: (
            -int(row.get("selection_relevance_band") or 0),
            -int(row.get("deterministic_priority_score") or 0),
            _key(row["skill"]),
        ))
    if mode == "balanced":
        if adaptive:
            # Composite priority keeps substantial project and résumé evidence
            # competitive with related implementation/supporting skills.
            return sorted(ordered, key=lambda row: (
                -int(row.get("deterministic_priority_score") or 0),
                -int(bool(row.get("resume_support"))),
            ))[:BALANCED_INITIAL_LIMIT]
        return ordered[:min(30, MAX_SUPPORTED)]
    if mode in {"preserve_supported", "full_pool_optimized"}:
        return ordered  # Screen the entire already-admitted saved ranking.
    if mode == "jd_focused":
        if adaptive:
            relevant = [row for row in ordered if row.get("selection_relevance_band", 0) >= 2]
            if len(relevant) >= JD_FOCUSED_MINIMUM:
                return relevant[:JD_FOCUSED_MAXIMUM]
            return ordered[:JD_FOCUSED_MINIMUM]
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
    fit_max_projects: int | None = None,
    stable_analysis: dict[str, Any] | None = None,
    allow_skills_compaction: bool = True,
) -> dict[str, Any] | None:
    """Copy-and-reselect saved deterministic candidates; no inference or scorer work.

    The original ranked pool is retained in the result for later fitting revisions.
    """
    mode, keys = normalise_adaptive_fit_settings(mode, selected_keys)
    if not skills:
        return deepcopy(skills)
    if mode == "legacy":
        # Legacy mode keeps its selected subset subject to shared visible
        # admission. It does not add candidates or alter ranking.
        from tailoring.technology_first_skill_admission import (
            VERSION as visible_admission_version,
            assess_visible_skill_admission,
        )
        from tailoring.technology_display import skills_payload
        out = skills_payload(deepcopy(skills))
        ranking = [row for row in out.get("deterministic_skill_ranking", []) if isinstance(row, dict)]
        known = {_key(row.get("skill_key") or row.get("skill")) for row in ranking}
        ranking.extend(
            {"skill": item, "category": line.get("category", ""),
             "provenance_status": "unavailable"}
            for line in out.get("skill_lines", []) or [] if isinstance(line, dict)
            for item in line.get("items", []) or [] if _key(item) not in known
        )
        evaluation_rows = ranking
        current_keys = {_key(item) for line in out.get("skill_lines", []) or []
                        if isinstance(line, dict) for item in line.get("items", []) or []}
        outcomes = {
            _key(row.get("skill_key") or row.get("skill")): assess_visible_skill_admission(
                row, stable_analysis=stable_analysis, candidate_rows=evaluation_rows,
                currently_visible_skill_keys=current_keys,
            ) for row in evaluation_rows
        }
        allowed = {key for key, receipt in outcomes.items() if receipt["eligible"]}
        unavailable_keys = current_keys - known
        out["skill_lines"] = [
            {**line, "items": [item for item in line.get("items", []) or []
                                if _key(item) in allowed or _key(item) in unavailable_keys]}
            for line in out.get("skill_lines", []) or [] if isinstance(line, dict)
            if any(_key(item) in allowed or _key(item) in unavailable_keys
                   for item in line.get("items", []) or [])
        ]
        out["visible_skill_admission_policy_version"] = visible_admission_version
        out["visible_skill_admission_receipt"] = {
            "policy_version": visible_admission_version,
            "eligible_skill_keys": sorted(allowed),
            "initially_selected_skill_keys": sorted(current_keys & (allowed | unavailable_keys)),
            "deferred_eligible_skill_keys": sorted(allowed - current_keys),
            "internal_only_skill_keys": sorted(set(outcomes) - allowed),
            "unavailable_provenance_skill_keys": sorted(unavailable_keys | {
                key for key, row in ((_key(r.get("skill_key") or r.get("skill")), r) for r in evaluation_rows)
                if not (row.get("skill_sources") or row.get("source_provenance") or row.get("supporting_project_evidence"))
            }),
            "unsupported_skill_keys": sorted({key for key, receipt in outcomes.items()
                                                if receipt.get("reason") == "capability_is_internal_without_incremental_jd_coverage"}),
            "explicitly_user_selected_skill_keys": [],
            "actual_rendered_inclusion": "pending_exact_document_readback",
        }
        # Legacy keeps its already visible, authenticated selection.  It must
        # still replace any stale pre-policy restoration pool: downstream
        # horizontal/vertical fitting reads adaptive_fit_selection, not the
        # diagnostic visible_skill_admission_receipt above.
        selected_keys = current_keys & (allowed | unavailable_keys)
        outcomes_by_key = {
            _key(row.get("skill_key") or row.get("skill")): outcomes.get(
                _key(row.get("skill_key") or row.get("skill")),
                {"eligible": False, "reason": "unavailable"},
            )
            for row in evaluation_rows
        }
        out["adaptive_fit_selection"] = {
            **(out.get("adaptive_fit_selection") or {}),
            "policy_version": POLICY_VERSION,
            "mode": "legacy",
            "selected_skill_keys": sorted(selected_keys),
            "eligible_skill_keys": sorted(allowed),
            "restoration_eligible_skill_keys": sorted(allowed),
            "initially_deferred_skill_keys": sorted(allowed - selected_keys),
            "deferred_admission_skill_keys": sorted(allowed - selected_keys),
            "internal_only_skill_keys": sorted(set(outcomes) - allowed),
            "unavailable_provenance_skill_keys": sorted(unavailable_keys),
            "explicitly_user_selected_skill_keys": [],
            "visible_skill_admission_policy_version": visible_admission_version,
            "rendered_selection_policy_version": RENDERED_SELECTION_POLICY_VERSION,
            "initial_rendered_skill_count": len(selected_keys),
            "actual_rendered_inclusion": "pending_exact_document_readback",
            "candidate_outcomes": [
                {
                    "skill_key": key,
                    "eligible": bool((outcomes_by_key.get(key) or {}).get("eligible"))
                        or key in unavailable_keys,
                    "reason": (outcomes_by_key.get(key) or {}).get("reason", "unavailable"),
                    "selection_state": (
                        "initially_selected" if key in selected_keys
                        else "deferred_admission" if key in allowed
                        else "unavailable" if key in unavailable_keys
                        else "internal_only"
                    ),
                }
                for key in sorted(set(outcomes) | unavailable_keys)
            ],
        }
        return out
    frozen_ranking = skills.get("adaptive_fit_original_skill_ranking", skills.get("deterministic_skill_ranking"))
    source = {**skills, "deterministic_skill_ranking": frozen_ranking}
    full_pool = mode == "full_pool_optimized"
    ranked = _ranking(source, allow_duplicates=full_pool)
    if not ranked:
        raise ValueError("No saved deterministic ranking; generate Skills before Adaptive fit")
    if fit_projects is not None and skills.get("selected_project_identity_debug"):
        if fit_max_projects is not None:
            fit_projects = {**fit_projects, "recommended_projects":
                            (fit_projects.get("recommended_projects") or [])[:fit_max_projects]}
        ranked = reconcile_skill_project_support(source, fit_projects)
    if stable_analysis and stable_analysis.get("canonical_requirements"):
        ranked = recognize_skill_relevance(ranked, stable_analysis)
    from tailoring.technology_first_skill_admission import (
        VERSION as visible_admission_version,
        assess_visible_skill_admission,
    )
    evaluation_rows = ranked
    currently_visible_keys = {
        _key(item) for line in skills.get("skill_lines", []) or [] if isinstance(line, dict)
        for item in line.get("items", []) or []
    }
    admission_by_key = {}
    for row in evaluation_rows:
        candidate_key = _key(row.get("skill_key") or row.get("skill"))
        admission_by_key[candidate_key] = assess_visible_skill_admission(
            row, stable_analysis=stable_analysis, candidate_rows=evaluation_rows,
            currently_visible_skill_keys=currently_visible_keys,
        )
    eligible_ranked = [row for row in ranked if admission_by_key[
        _key(row.get("skill_key") or row.get("skill"))
    ]["eligible"]]
    if mode == "manual":
        selected_key_set = {_key(key) for key in keys}
        eligible_ranked = [
            {**row, "visible_skill_admission": (
                admission_by_key[_key(row.get("skill_key") or row.get("skill"))]
                if admission_by_key[_key(row.get("skill_key") or row.get("skill"))]["eligible"]
                else {**admission_by_key[_key(row.get("skill_key") or row.get("skill"))],
                      "eligible": True, "reason": "explicit_manual_user_selection"}
            )}
            for row in ranked if _key(row.get("skill_key") or row.get("skill")) in selected_key_set
            and bool(row.get("skill_sources") or row.get("source_provenance") or row.get("supporting_project_evidence"))
        ]
    else:
        eligible_ranked = [
            {**row, "visible_skill_admission": admission_by_key[
                _key(row.get("skill_key") or row.get("skill"))
            ]} for row in eligible_ranked
        ]
    adaptive = full_pool or (mode != "manual" and any(row.get("skill_relevance_policy_version") for row in ranked))
    eligible = _selected_rows(eligible_ranked, mode, keys, adaptive=adaptive)
    ranked_count = len(ranked)
    exclusions = []
    if full_pool:
        unique = {}
        for row in eligible:
            identity = full_pool_skill_identity(row["skill"])
            if identity in unique:
                exclusions.append({"skill": row["skill"], "reason": "equivalent_alias",
                                   "retained_label": unique[identity]["skill"]})
            else:
                unique[identity] = row
        eligible = list(unique.values())
    chosen = eligible
    if adaptive and mode in {"preserve_supported", "full_pool_optimized"} and allow_skills_compaction:
        chosen = seed_supported_rows(
            eligible, skills.get("adaptive_fit_full_pool_seed_lines", skills.get("skill_lines") or []),
            source_ranking=ranked,
        )
    if not chosen and mode == "manual":
        raise ValueError("Adaptive Skills mode selected no supported skills")
    out = deepcopy(skills)
    out["adaptive_fit_original_skill_ranking"] = deepcopy(frozen_ranking)
    if adaptive and mode in {"preserve_supported", "full_pool_optimized"} and allow_skills_compaction:
        out["adaptive_fit_full_pool_seed_lines"] = deepcopy(skills.get("adaptive_fit_full_pool_seed_lines", skills.get("skill_lines") or []))
    out["deterministic_skill_ranking"] = deepcopy(ranked)
    selected_keys_set = {_key(r.get("skill_key") or r["skill"]) for r in chosen}
    from tailoring.technology_display import ALL_DISPLAY_CATEGORIES, skills_payload

    by_category: dict[str, list[str]] = defaultdict(list)
    for row in chosen:
        by_category[str(row["category"])].append(str(row["skill"]))
    category_order = dict.fromkeys([*ALL_DISPLAY_CATEGORIES, *sorted(by_category)])
    out["skill_lines"] = [
        {"category": category, "items": by_category[category]}
        for category in category_order if by_category.get(category)
    ]
    out["skill_priorities"] = [
        {key: value for key, value in row.items() if key != "visible_skill_admission"}
        for row in chosen
    ]
    out["adaptive_fit_selection"] = {
        "policy_version": POLICY_VERSION,
        "mode": mode,
        "selected_count": len(chosen),
        "supported_pool_count": ranked_count,
        "selected_skill_keys": [
            _key(r.get("skill_key") or r["skill"]) for r in chosen
        ],
        "not_selected_skill_keys": [
            _key(r.get("skill_key") or r["skill"]) for r in ranked
            if _key(r.get("skill_key") or r["skill"]) not in selected_keys_set
        ],
        "source": "saved_deterministic_skill_ranking",
        "scorer_modified": False,
        "visible_skill_admission_policy_version": visible_admission_version,
        "deferred_admission_skill_keys": [
            _key(row.get("skill_key") or row.get("skill")) for row in eligible_ranked
            if _key(row.get("skill_key") or row.get("skill")) not in selected_keys_set
        ],
        "internal_only_skill_keys": [
            _key(row.get("skill_key") or row.get("skill")) for row in ranked
            if not admission_by_key[_key(row.get("skill_key") or row.get("skill"))]["eligible"]
            and not (mode == "manual" and _key(row.get("skill_key") or row.get("skill")) in selected_keys_set)
        ],
        "actual_rendered_inclusion": "pending_exact_document_readback",
        "candidate_outcomes": [
            {"skill_key": _key(row.get("skill_key") or row.get("skill")),
             "eligible": (admission_by_key[_key(row.get("skill_key") or row.get("skill"))]["eligible"]
                         or (mode == "manual" and _key(row.get("skill_key") or row.get("skill")) in selected_keys_set)),
             "reason": ("explicit_manual_user_selection"
                        if mode == "manual" and _key(row.get("skill_key") or row.get("skill")) in selected_keys_set
                        else admission_by_key[_key(row.get("skill_key") or row.get("skill"))]["reason"]),
             "selection_state": (
                 "initially_selected" if _key(row.get("skill_key") or row.get("skill")) in selected_keys_set
                 else "deferred_admission" if admission_by_key[_key(row.get("skill_key") or row.get("skill"))]["eligible"]
                 else "internal_only"
             )}
            for row in ranked
        ],
    }
    if adaptive:
        receipt = out["adaptive_fit_selection"]
        receipt["rendered_selection_policy_version"] = RENDERED_SELECTION_POLICY_VERSION
        receipt["initial_rendered_skill_count"] = len(chosen)
        receipt["eligible_skill_keys"] = [_key(row.get("skill_key") or row["skill"]) for row in eligible]
        receipt["restoration_eligible_skill_keys"] = receipt["eligible_skill_keys"] if allow_skills_compaction else []
        receipt["initially_deferred_skill_keys"] = [
            skill_key for skill_key in receipt["eligible_skill_keys"] if skill_key not in selected_keys_set
        ]
        receipt["protected_skill_keys"] = []
    if full_pool:
        out["adaptive_fit_selection"].update(
            policy_version=POLICY_VERSION + "+full-pool-optimized-v1",
            available_skill_count=ranked_count,
            screened_skill_count=ranked_count,
            eligible_skill_count=len(eligible),
            exclusion_reasons=exclusions,
        )
    if mode == "jd_focused":
        out["adaptive_fit_selection"].update({
            "jd_focused_minimum_target": min(JD_FOCUSED_MINIMUM, len(ranked)),
            "jd_focused_matched_count": sum(
                r.get("selection_relevance_band", 0) >= 2 if adaptive
                else bool(r.get("required_match") or r.get("preferred_match")) for r in chosen
            ),
            "jd_focused_backfill_skill_keys": [
                _key(r.get("skill_key") or r["skill"]) for r in chosen
                if (r.get("selection_relevance_band", 0) < 2 if adaptive
                    else not (r.get("required_match") or r.get("preferred_match")))
            ],
        })
    from tailoring.technology_display import skills_payload

    return skills_payload(out)
