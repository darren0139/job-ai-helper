"""Agent-callable façade over the production whole-résumé quality policy.

The inspector delegates content comparison to B2.43 and document authority to
the existing final uniqueness, Phase 8, and native evidence mechanisms. It has
no independent scoring rules, provider calls, or persistence behavior.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any


VERSION = "b254e-resume-quality-inspector-v2"


def compare_whole_resume(projects_before, skills_before, projects_after, skills_after,
                         analysis, *, resume_profile=None, before_fit=None, after_fit=None):
    """Expose the exact comparison used by production candidate selection."""
    from tailoring.unified_content_quality_b243 import compare

    return compare(projects_before, skills_before, projects_after, skills_after, analysis,
                   resume_profile=resume_profile, before_fit=before_fit, after_fit=after_fit)


def read_exact_document_content(docx_bytes: bytes, project_payload: dict[str, Any], *,
                                require_all_projects: bool = True):
    """Read project bullets and Skills from the rendered DOCX bytes.

    Existing metadata (dates and header context) is retained from the
    authenticated profile while displayed bullet and Skills text comes only
    from the exact document being compared.
    """
    from copy import deepcopy
    from docx import Document
    from tailoring.phase9f_final_evidence_comparison_v2_4 import (
        _is_project_bullet, _read_exact_docx_bullets,
    )

    rows = [deepcopy(row) for row in (project_payload or {}).get("recommended_projects") or []
            if isinstance(row, dict)]
    titles = [str(row.get("display_title") or row.get("title") or "") for row in rows]
    if not titles or not all(titles):
        return None, "project_identities_unavailable"
    exact, error = _read_exact_docx_bullets(
        BytesIO(docx_bytes), titles, present_only=not require_all_projects,
        strict_layout=True, require_all_titles=require_all_projects,
    )
    if error:
        return None, "exact_project_readback_failed:" + error
    rows = [row for row, title in zip(rows, titles) if title in exact]
    if not rows:
        return None, "no_project_heading_in_final_docx"
    for row in rows:
        title = str(row.get("display_title") or row.get("title") or "")
        row["draft_bullets"] = exact[title]

    document = Document(BytesIO(docx_bytes))
    by_title = {" ".join(str(row.get("display_title") or row.get("title") or "").casefold().split()): row
                for row in rows}
    in_projects = False
    current_project = None
    for paragraph in document.paragraphs:
        text = " ".join(str(paragraph.text or "").split())
        if not text:
            continue
        folded = text.casefold().rstrip(":")
        if folded == "projects":
            in_projects = True
            current_project = None
            continue
        if in_projects and folded in {"skills", "technical skills", "education", "experience",
                                      "work experience", "employment", "certifications"}:
            break
        if not in_projects:
            continue
        header = text.split("\t", 1)[0].strip()
        matched = next((row for normalized, row in by_title.items()
                        if header.casefold() == normalized or header.casefold().startswith(normalized + " ")), None)
        if matched is not None:
            current_project = matched
            continue
        if _is_project_bullet(paragraph) or current_project is None:
            continue
        context = [part.strip() for part in text.split("|") if part.strip()]
        if context:
            current_project["resume_header_context"] = context
            tools = []
            for part in context:
                if part.casefold().startswith(("team of ", "published on ", "released on ")):
                    continue
                tools.extend(item.strip() for item in part.split(",") if item.strip())
            current_project["resume_header_tools"] = tools
            current_project = None

    skills = []
    in_skills = False
    found_skills = False
    stop = {"projects", "education", "experience", "work experience", "employment",
            "certifications", "additional information"}
    for paragraph in document.paragraphs:
        text = " ".join(str(paragraph.text or "").split())
        if not text:
            continue
        folded = text.casefold().rstrip(":")
        if folded in {"skills", "technical skills"}:
            if found_skills:
                return None, "multiple_skills_sections"
            in_skills = found_skills = True
            continue
        if in_skills and folded in stop:
            break
        if not in_skills:
            continue
        if ":" not in text:
            return None, "unrecognized_skills_line"
        category, values = text.split(":", 1)
        items = [" ".join(value.split()) for value in values.split(",") if value.strip()]
        if not category.strip() or not items:
            return None, "empty_skills_category_or_items"
        skills.append({"category": category.strip(), "items": items})
    if not found_skills:
        return None, "skills_section_missing"
    return {"projects": {"recommended_projects": rows},
            "skills": {"skill_lines": skills}}, ""


def inspect_final_resume(fit: dict[str, Any], *, verification=None, generation=None,
                         baseline=None, base_sha256=None, base_docx=None) -> dict[str, Any]:
    """Inspect the saved final DOCX, content payload, Phase 8 and quality receipt.

    A PASS means mechanism checks are current and bound to this file. It is not
    an editorial or overall résumé-quality approval.
    """
    from tailoring.final_uniqueness_b249d import audit_fit
    from tailoring.unified_content_quality_b243 import audit, layout_utilization
    from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus

    result = {"version": VERSION, "status": "blocked", "acceptance_eligible": False,
              "overall_resume_quality_approval": False}
    if not isinstance(fit, dict):
        result["reason"] = "fit_payload_unavailable"
        return result
    path = Path(str(fit.get("docx_path") or ""))
    if not path.is_file():
        result["reason"] = "final_docx_missing"
        return result
    digest = sha256(path.read_bytes()).hexdigest()
    analysis = (verification or {}).get("after_stable_analysis") or {}
    projects = fit.get("tailored_projects_used") or {}
    skills = fit.get("tailored_skills_used") or {}
    profile = (baseline or {}).get("resume_profile") if isinstance(baseline, dict) else None
    exact_content = None
    exact_content_error = "base_docx_or_project_content_unavailable"
    try:
        exact_content, exact_content_error = read_exact_document_content(
            path.read_bytes(), projects, require_all_projects=False,
        )
    except (OSError, TypeError, ValueError) as exc:
        exact_content_error = f"{type(exc).__name__}:{exc}"
    content_projects = exact_content["projects"] if exact_content else projects
    content_skills = exact_content["skills"] if exact_content else skills
    content = audit(content_projects, content_skills, analysis, resume_profile=profile)
    uniqueness = audit_fit(fit)
    layout = layout_utilization(fit)
    verification_digest = ((verification or {}).get("document_analysis") or {}).get("final_document_sha256")
    saved_digest = (fit.get("docx_sha256")
                    or (fit.get("portfolio_quality_b1_final_audit") or {}).get("docx_sha256")
                    or verification_digest)
    identity_matches = saved_digest == digest and (not verification_digest or verification_digest == digest)
    readback = None
    if identity_matches:
        from tailoring.project_narrative_b239b import authenticated_quality
        readback = authenticated_quality(fit, digest, marginal_analysis=analysis)
    result.update({
        "final_docx_sha256": digest,
        "saved_docx_identity_matches": identity_matches,
        "exact_project_and_skill_readback": readback is not None,
        "content_quality": content,
        "uniqueness": uniqueness,
        "native_layout": layout,
    })
    try:
        from tailoring.portfolio_quality_v311 import explain_candidate_portfolio
        result["project_selection_score_breakdown"] = explain_candidate_portfolio(
            projects, resume_profile=profile, skills=skills, analysis=analysis, native_fit=fit,
        )
    except (ValueError, TypeError, KeyError) as exc:
        result["project_selection_score_breakdown"] = {
            "status": "unavailable",
            "reason": f"{type(exc).__name__}:{exc}",
            "native_job_match_changed": False,
            "native_core_or_evidence_score_changed": False,
        }
    try:
        from tailoring.phase9f_base_final_aggregate import saved_rank_calculations

        ranks = projects.get("candidate_project_ranking") or []
        saved_rank_inputs = {
            str(row.get("display_title") or row.get("title")): (row, {})
            for row in ranks if isinstance(row, dict)
            and str(row.get("display_title") or row.get("title") or "").strip()
        }
        result["saved_requirement_calculations"] = {
            "status": "saved_record_not_currentness_checked" if saved_rank_inputs else "unavailable",
            "generation_id": fit.get("generation_id"),
            "final_docx_sha256": digest,
            "verification_id": (verification or {}).get("verification_id"),
            "projects": saved_rank_calculations(
                saved_rank_inputs,
                policy_status="saved_record_not_currentness_checked",
                validation_reason="Saved project-ranking rows are shown as historical calculation evidence; this projection does not establish current score-policy or native Phase 8 freshness.",
            ) if saved_rank_inputs else {},
            "reason": "Saved ranking calculations do not represent native Job Match.",
        }
    except (ValueError, TypeError, KeyError) as exc:
        result["saved_requirement_calculations"] = {
            "status": "unavailable",
            "reason": f"{type(exc).__name__}:{exc}",
            "projects": {},
            "native_score_claim": False,
        }
    if verification is not None and generation is not None:
        from tailoring.phase8_auto_verification import phase8_verification_is_current
        result["phase8_current"] = phase8_verification_is_current(verification, generation)
        if base_sha256:
            bonus = phase8_native_bonus(verification,
                raw_jd=str((baseline or {}).get("raw_jd_text") or ""),
                final_path=path, selected_base_sha256=base_sha256)
            result["native_binding"] = bonus
    else:
        result["phase8_current"] = False

    confirmed = (uniqueness or {}).get("confirmed") or []
    duplicate_count = len(confirmed) if isinstance(confirmed, list) else -1
    partial_overlaps = (uniqueness or {}).get("partial_overlaps") or []
    claim_findings = ((uniqueness or {}).get("claim_observations_b250a") or {}).get("findings") or []
    group_covered_summaries = [row for row in claim_findings if row.get("kind") == "group_covered_summary"]
    one_page = fit.get("fit_one_page") is True and fit.get("page_count") == 1
    quality_receipt = (verification or {}).get("b254e_content_quality") or {}
    content_safe = (quality_receipt.get("status") in {"improved", "equivalent"}
                    and quality_receipt.get("regression") is False
                    and quality_receipt.get("candidate_docx_sha256") == digest
                    and quality_receipt.get("exact_project_and_skill_readback") is True)
    result["safeguards"] = {
        "native_one_page": one_page,
        "docx_identity": identity_matches,
        "exact_content_readback": readback is not None,
        "exact_rendered_content_available": exact_content is not None,
        "exact_rendered_content_reason": exact_content_error,
        "confirmed_duplicate_count": duplicate_count,
        "partial_overlap_count": len(partial_overlaps) if isinstance(partial_overlaps, list) else None,
        "group_covered_summary_count": len(group_covered_summaries),
        "content_quality_nonregressing": content_safe,
        "phase8_current": result["phase8_current"],
    }
    result["acceptance_eligible"] = bool(
        one_page and identity_matches and readback is not None and exact_content is not None and duplicate_count == 0
        and (uniqueness or {}).get("status") == "checked"
        and content_safe and result["phase8_current"]
    )
    result["status"] = "mechanisms_verified" if result["acceptance_eligible"] else "blocked"
    result["reason"] = ("mechanism_checks_bound_to_final_docx" if result["acceptance_eligible"]
                        else "one_or_more_final_document_safeguards_unverified")
    return result
