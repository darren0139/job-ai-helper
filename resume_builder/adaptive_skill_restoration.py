"""Candidate preparation and decision receipts for adaptive fitting."""
from __future__ import annotations

from resume_builder.skills_section_compactor import skill_priority_score
from tailoring.adaptive_skill_selection_v2 import _key
from tailoring.skill_project_support import reconcile_skill_project_support

VERSION = "b228-adaptive-restoration-v2.5-display-and-diverse-native-horizontal+b231a-horizontal-packing-v4+b231a1-full-pool+b254e-marginal-quality"
ROUND_WIDTH = 3
INITIAL_PROBES = 6
MAX_PROBES = 12
MAX_RESTORATION_SECONDS = 45


def normalized_skill_addition(before, restored):
    """Return the exact display addition the renderer will receive.

    Saved rankings can retain older category names and display aliases.
    Normalization must not silently remove an incumbent skill or make a
    restoration appear to add a skill which is already displayed.
    """
    from tailoring.technology_display import skills_payload

    normalized = skills_payload(restored)
    previous = {(row["category"], item) for row in before.get("skill_lines") or []
                for item in row.get("items") or []}
    current = {(row["category"], item) for row in normalized.get("skill_lines") or []
               for item in row.get("items") or []}
    additions = current - previous
    if previous - current or len(additions) != 1:
        return normalized, None
    return normalized, next(iter(additions))


def pack_restoration_candidates(candidates, layout, restore):
    """Pack up to three useful additions using the measured tail of each line."""
    from resume_builder.pdf_layout_geometry import estimate_skill_line_cost

    packed = []
    labels_by_category = {}
    for candidate in candidates:
        change = candidate["change_applied"]
        label = change.get("restored_skill")
        if not label or candidate["estimated_additional_skill_lines"] != 0:
            continue
        category = change["category"]
        labels = [*labels_by_category.get(category, []), label]
        if estimate_skill_line_cost(layout, category, ", ".join(labels)) == 0:
            labels_by_category[category] = labels
            packed.append(candidate)
            if len(packed) >= 3:
                break
    if len(packed) < 2:
        return None
    skills = packed[0]["skills"]
    for candidate in packed[1:]:
        skills, ok = restore(skills, candidate["change_index"])
        if not ok:
            return None
    gain = sum(candidate["quality_gain"] for candidate in packed)
    return {
        **packed[0], "skills": skills,
        "change_indices": [candidate["change_index"] for candidate in packed],
        "change_key": "pack:" + ":".join(sorted(candidate["change_key"] for candidate in packed)),
        "attempt_type": "restore_skill_pack",
        "change_applied": {"section": "skills", "change_type": "restore_skill_pack",
                           "restored_skills": [candidate["change_applied"]["restored_skill"] for candidate in packed]},
        "quality_gain": gain, "restoration_quality_gain": gain,
    }


def worthwhile_skill(row):
    """Positive JD association or strong classified transferable evidence."""
    return int(row.get("selection_relevance_band") or 0) >= 2


def restoration_skill_keys(skills):
    """Bounded shortlist; preserve the admitted pool without padding Skills.

    A project-only skill may backfill a sparse Balanced/Preserve pool, but
    never displace a classified JD/transferable candidate. Eligibility is
    independent of actual native one-page feasibility.
    """
    from tailoring.adaptive_skill_selection_v2 import JD_FOCUSED_MINIMUM

    selection = skills.get("adaptive_fit_selection") or {}
    eligible = set(selection.get("restoration_eligible_skill_keys") or [])
    mode = selection.get("mode")
    if mode in {"manual", "legacy"}:
        return set()
    rows = [row for row in skills.get("deterministic_skill_ranking") or []
            if _key(row.get("skill_key") or row["skill"]) in eligible]
    relevant = {_key(row.get("skill_key") or row["skill"])
                for row in rows if worthwhile_skill(row)}
    # The existing minimum-eight selection policy is a shortlist floor,
    # not a target for the final document. Do not inflate a rich JD pool.
    if mode in {"balanced", "preserve_supported"}:
        shortfall = max(0, min(JD_FOCUSED_MINIMUM, len(eligible)) - len(relevant))
        fallback = sorted((row for row in rows
                           if int(row.get("selection_relevance_band") or 0) == 1
                           and row.get("fit_selected_project_support") is True
                           and int(row.get("evidence_strength") or 0) >= 4),
                          key=lambda row: (-int(row.get("deterministic_priority_score") or 0),
                                           _key(row.get("skill_key") or row["skill"])))
        relevant.update(_key(row.get("skill_key") or row["skill"])
                        for row in fallback[:shortfall])
    return relevant


def deferred_skill_changes(skills, *, horizontal_extra_keys=()):
    selection = skills.get("adaptive_fit_selection") or {}
    eligible = set(selection.get("restoration_eligible_skill_keys") or [])
    deferred = set(selection.get("initially_deferred_skill_keys") or []) & eligible
    worthwhile = restoration_skill_keys(skills) | (set(horizontal_extra_keys) & eligible)
    return [{
        "section": "skills",
        "change_type": "remove_skill",
        "category": row["category"],
        "removed_skill": row["skill"],
        "removed_skill_index": 1000,
        "skill_priority_score": skill_priority_score(row["skill"], {"skill_priorities": [row]}),
        "initially_deferred": True,
    } for row in skills.get("deterministic_skill_ranking") or []
        if _key(row.get("skill_key") or row["skill"]) in deferred and _key(row.get("skill_key") or row["skill"]) in worthwhile]


def skill_fit_receipt(skills, retained_projects, attempts, *, lock_skills, stop_reason, budget, used):
    initial = skills.get("adaptive_fit_selection") or {}
    rows = skills.get("deterministic_skill_ranking") or []
    if not rows:
        return {}
    from tailoring.technology_display import display_key

    retained = {display_key(value) for line in skills.get("skill_lines") or [] for value in line.get("items") or []}
    initially_rendered = set(initial.get("selected_skill_keys") or [])
    eligible = set(initial.get("restoration_eligible_skill_keys") or [])
    worthwhile = restoration_skill_keys(skills)
    final_support = {}
    if skills.get("selected_project_identity_debug"):
        recomputed = reconcile_skill_project_support(skills, retained_projects or {})
        final_support = {_key(row.get("skill_key") or row["skill"]): row for row in recomputed}
    changes = {}
    for attempt in attempts:
        change = attempt.get("change_applied") or {}
        label = change.get("removed_skill") or change.get("restored_skill")
        for label in change.get("restored_skills") or ([label] if label else []):
            changes.setdefault(display_key(label), []).append({
                "attempt": attempt["attempt"], "stage": attempt.get("attempt_type"),
                "change": change.get("change_type"), "page_count": attempt.get("page_count"),
                "selected": attempt.get("probe_selected"), "accepted": attempt.get("restoration_accepted"),
                "reason": attempt.get("rejection_reason") or change.get("reason"),
                "space_consumed_ratio": attempt.get("space_consumed_ratio"),
                "estimated_additional_skill_lines": attempt.get("estimated_additional_skill_lines"),
                "actual_layout_cost": attempt.get("actual_layout_cost"),
            })
    return {
        "policy_version": VERSION, "stop_reason": stop_reason,
        "restoration_budget": budget, "restoration_probes": used,
        "skills": [{
            **row,
            "initially_rendered": _key(row.get("skill_key") or row["skill"]) in initially_rendered,
            "restoration_eligible": _key(row.get("skill_key") or row["skill"]) in eligible and not lock_skills,
            "restoration_shortlisted": _key(row.get("skill_key") or row["skill"]) in worthwhile and not lock_skills,
            "protected": lock_skills and display_key(row["skill"]) in retained,
            "retained": display_key(row["skill"]) in retained,
            "final_retained_project_support": final_support.get(_key(row.get("skill_key") or row["skill"]), {}).get(
                "fit_selected_project_support", False),
            "final_retained_project_evidence": [
                {"project": ref["fit_selected_project"], "method": ref["fit_selected_match_method"],
                 "evidence_id": ref.get("evidence_id"), "title": ref.get("title")}
                for ref in final_support.get(_key(row.get("skill_key") or row["skill"]), {}).get("supporting_project_evidence", [])
                if ref.get("fit_selected_project")
            ],
            "fit_decisions": changes.get(display_key(row["skill"]), []),
        } for row in rows],
    }
