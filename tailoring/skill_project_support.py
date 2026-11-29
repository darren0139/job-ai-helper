"""Reconcile owned, saved skill evidence with the current Projects slate."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from tailoring.project_identity import build_selected_project_identity_index, resolve_evidence_project_to_selected
from tailoring.project_title_resolution_v1 import full_title, title_key

VERSION = "b228-skill-project-support-v1"


def _project_fields(row):
    return {"project_id": row.get("project_id") or "", "title": full_title(row)}


def reconcile_skill_project_support(skills, projects):
    """Keep the admitted skill pool and recompute project support on a copy.

    Historical generations supply their own archived evidence index and title
    associations. A title with multiple archived records stays unassociated.
    """
    debug = skills.get("selected_project_identity_debug") or {}
    evidence = debug.get("evidence_projects") or []
    generated = projects.get("adaptive_fit_original_projects") or [
        {**row, "title": row.get("writer_title") or row.get("title")}
        for row in debug.get("selected_projects") or []
    ]
    selected = projects.get("recommended_projects") or []
    by_title = defaultdict(list)
    for record in evidence:
        by_title[title_key(record.get("title"))].append(record)

    generated_index = build_selected_project_identity_index(selected_projects=generated, evidence_items=evidence)
    selected_index = build_selected_project_identity_index(selected_projects=selected, evidence_items=evidence)
    ranked = deepcopy(skills.get("deterministic_skill_ranking") or [])
    for row in ranked:
        references = row.get("supporting_project_evidence") or [
            {**by_title[title_key(title)][0], "source": "saved_evidence_title"}
            for title in row.get("evidence_titles") or []
            if len(by_title[title_key(title)]) == 1
        ]
        resolved = []
        for reference in references:
            # New records can distinguish identical labels through archived IDs.
            records = by_title[title_key(reference.get("title"))]
            if reference.get("evidence_id") is not None:
                records = [item for item in records if item.get("evidence_id") == reference["evidence_id"]]
            if len(records) != 1:
                continue
            generated_row, generated_method = resolve_evidence_project_to_selected(records[0], generated_index)
            selected_row, selected_method = resolve_evidence_project_to_selected(records[0], selected_index)
            resolved.append({
                **reference,
                "generated_project": _project_fields(generated_row) if generated_row else None,
                "generated_match_method": generated_method,
                "fit_selected_project": _project_fields(selected_row) if selected_row else None,
                "fit_selected_match_method": selected_method,
            })
        fit_support = any(ref["fit_selected_project"] for ref in resolved)
        previously_selected = bool(row.get("selected_project_support"))
        base_strength = min(5, 1 + min(2, len(row["skill_sources"])) + int(bool(row.get("resume_support")))) \
            if row.get("skill_sources") else max(1, int(row.get("evidence_strength") or 1) - int(previously_selected))
        strength = min(5, base_strength + int(fit_support))
        relevance = row.get("jd_relevance") or 0
        if not row.get("requirement_match_details"):
            relevance = 3 if fit_support else 2 if row.get("resume_support") else 1
        components = {"relevance": relevance * 12, "strength": strength * 6,
                      "project": 8 if fit_support else 0, "resume": 3 if row.get("resume_support") else 0}
        row.update(
            generated_project_support=any(ref["generated_project"] for ref in resolved),
            fit_selected_project_support=fit_support,
            selected_project_support=fit_support,
            selected_project_support_methods=sorted({ref["fit_selected_match_method"]
                                                      for ref in resolved if ref["fit_selected_project"]}),
            supporting_project_evidence=resolved,
            skill_project_support_version=VERSION,
            jd_relevance=relevance,
            evidence_strength=strength,
            deterministic_priority_score=sum(components.values()),
            priority_components=components,
        )
        if not row.get("requirement_match_details"):
            row["reason"] = (
                "Supported by a project selected for this fit." if fit_support
                else "Supported by the saved résumé or Evidence Library."
            )
    return sorted(ranked, key=lambda row: -row["deterministic_priority_score"])
