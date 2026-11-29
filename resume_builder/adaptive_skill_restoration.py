"""Candidate preparation and decision receipts for adaptive fitting."""
from __future__ import annotations

from resume_builder.skills_section_compactor import skill_priority_score
from tailoring.adaptive_skill_selection_v2 import _key
from tailoring.skill_project_support import reconcile_skill_project_support

VERSION = "b228-iterative-adaptive-restoration-v1.1-layout"
ROUND_WIDTH = 3


def worthwhile_skill(row):
    band = int(row.get("selection_relevance_band") or 0)
    return band >= 2 or (band == 1 and int(row.get("evidence_strength") or 0) >= 4)


def deferred_skill_changes(skills):
    selection = skills.get("adaptive_fit_selection") or {}
    eligible = set(selection.get("restoration_eligible_skill_keys") or [])
    deferred = set(selection.get("initially_deferred_skill_keys") or []) & eligible
    return [{
        "section": "skills",
        "change_type": "remove_skill",
        "category": row["category"],
        "removed_skill": row["skill"],
        "removed_skill_index": 1000,
        "skill_priority_score": skill_priority_score(row["skill"], {"skill_priorities": [row]}),
        "initially_deferred": True,
    } for row in skills.get("deterministic_skill_ranking") or []
        if _key(row.get("skill_key") or row["skill"]) in deferred and worthwhile_skill(row)]


def skill_fit_receipt(skills, retained_projects, attempts, *, lock_skills, stop_reason, budget, used):
    initial = skills.get("adaptive_fit_selection") or {}
    rows = skills.get("deterministic_skill_ranking") or []
    if not rows:
        return {}
    retained = {_key(value) for line in skills.get("skill_lines") or [] for value in line.get("items") or []}
    initially_rendered = set(initial.get("selected_skill_keys") or [])
    eligible = set(initial.get("restoration_eligible_skill_keys") or [])
    final_support = {}
    if skills.get("selected_project_identity_debug"):
        recomputed = reconcile_skill_project_support(skills, retained_projects or {})
        final_support = {_key(row.get("skill_key") or row["skill"]): row for row in recomputed}
    changes = {}
    for attempt in attempts:
        change = attempt.get("change_applied") or {}
        label = change.get("removed_skill") or change.get("restored_skill")
        if label:
            changes.setdefault(_key(label), []).append({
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
            "protected": lock_skills and _key(row.get("skill_key") or row["skill"]) in retained,
            "retained": _key(row.get("skill_key") or row["skill"]) in retained,
            "final_retained_project_support": final_support.get(_key(row.get("skill_key") or row["skill"]), {}).get(
                "fit_selected_project_support", False),
            "final_retained_project_evidence": [
                {"project": ref["fit_selected_project"], "method": ref["fit_selected_match_method"],
                 "evidence_id": ref.get("evidence_id"), "title": ref.get("title")}
                for ref in final_support.get(_key(row.get("skill_key") or row["skill"]), {}).get("supporting_project_evidence", [])
                if ref.get("fit_selected_project")
            ],
            "fit_decisions": changes.get(_key(row.get("skill_key") or row["skill"]), []),
        } for row in rows],
    }
