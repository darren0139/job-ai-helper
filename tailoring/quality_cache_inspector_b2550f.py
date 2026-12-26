"""Agent-callable cache provenance and policy freshness checks for B2.55.0f."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from typing import Any


def _digest(value: Any) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def generation_policy_identity() -> dict[str, str]:
    """Policies that alter the reusable Generate Projects + Skills result."""
    from tailoring.stable_tailoring_ranking import (
        EVIDENCE_MAPPING_VERSION,
        LOW_CONFIDENCE_SELECTION_VERSION,
        PROJECT_IDENTITY_VERSION,
        PROJECT_RANKING_VERSION,
        PROJECT_RELEVANCE_METADATA_VERSION,
        QUALIFICATION_PROJECT_RANKING_VERSION,
        QUALIFICATION_SKILL_RANKING_VERSION,
        SKILL_RANKING_VERSION,
    )
    from tailoring.same_work_admission_b249a import VERSION as achievement_admission
    from tailoring.technology_display import VERSION as technology_display
    from tailoring.technology_first_skill_admission import VERSION as visible_skill_admission

    return {
        "project_ranking": PROJECT_RANKING_VERSION,
        "qualification_project_ranking": QUALIFICATION_PROJECT_RANKING_VERSION,
        "skill_ranking": SKILL_RANKING_VERSION,
        "qualification_skill_ranking": QUALIFICATION_SKILL_RANKING_VERSION,
        "evidence_mapping": EVIDENCE_MAPPING_VERSION,
        "project_relevance_metadata": PROJECT_RELEVANCE_METADATA_VERSION,
        "low_confidence_selection": LOW_CONFIDENCE_SELECTION_VERSION,
        "project_identity": PROJECT_IDENTITY_VERSION,
        "technology_display": technology_display,
        "visible_skill_admission": visible_skill_admission,
        "achievement_admission": achievement_admission,
    }


def fit_policy_identity() -> dict[str, str]:
    """Policies that alter the fitted result or a joint candidate decision."""
    from tailoring.adaptive_project_selection_v3 import POLICY_VERSION as adaptive_project_selection
    from resume_builder.adaptive_skill_restoration import VERSION as adaptive_restoration
    from resume_builder.fitting_provenance import PHASE6C_SEARCH_ALGORITHM_VERSION
    from resume_builder.project_header_format import VERSION as project_header_format
    from resume_builder.native_render_cache_b230 import LOOKUP_VERSION, VERSION as native_render
    from resume_builder.skills_section_compactor import VERSION as skills_compactor
    from tailoring.b228_base_preservation import VERSION as base_preservation
    from tailoring.b228_live_joint import VERSION as live_joint
    from tailoring.b228h_candidate_search import VERSION as complete_search
    from tailoring.final_uniqueness_b249d import VERSION as final_uniqueness
    from tailoring.full_pool_guard_b231a1 import VERSION as full_pool
    from tailoring.joint_gap_campaign_b228d5 import VERSION as joint_gap
    from tailoring.phase9f_bullet_redundancy import VERSION as achievement_relationships
    from tailoring.phase9f_lead_intro_v310 import VERSION as lead_intro
    from tailoring.phase9f_prefit_dedupe_v39 import VERSION as prefit_dedupe
    from tailoring.portfolio_quality_v311 import VERSION as portfolio_quality_selection
    from tailoring.project_narrative_b239b import VERSION as project_narrative
    from tailoring.resume_quality_inspector_b254e import VERSION as resume_quality_inspector
    from tailoring.unified_content_quality_b243 import VERSION as content_quality
    from tailoring.optimizer_search_checkpoint import VERSION as search_checkpoint
    from tailoring.technology_display import VERSION as technology_display
    from tailoring.technology_first_skill_admission import VERSION as visible_skill_admission

    return {
        "achievement_relationships": achievement_relationships,
        "prefit_dedupe": prefit_dedupe,
        "final_uniqueness": final_uniqueness,
        "lead_intro": lead_intro,
        "technology_display": technology_display,
        "visible_skill_admission": visible_skill_admission,
        "adaptive_skill_restoration": adaptive_restoration,
        "adaptive_project_selection": adaptive_project_selection,
        "portfolio_quality_selection": portfolio_quality_selection,
        "full_pool_guard": full_pool,
        "base_preservation": base_preservation,
        "content_quality": content_quality,
        "project_narrative": project_narrative,
        "live_joint": live_joint,
        "joint_gap_campaign": joint_gap,
        "complete_candidate_search": complete_search,
        "search_checkpoint": search_checkpoint,
        "fitting_search_algorithm": PHASE6C_SEARCH_ALGORITHM_VERSION,
        "skills_compactor": skills_compactor,
        "project_header_format": project_header_format,
        "resume_quality_inspector": resume_quality_inspector,
        "native_render_cache": native_render,
        "native_render_lookup": LOOKUP_VERSION,
    }


def cache_policy_identity() -> dict[str, str]:
    """Current cache namespace policies; these are not scoring authorities."""
    from tailoring.evidence_intelligence_cache import (
        project_recognition_policy,
        relationship_policy,
        requirement_screening_policy,
    )
    from tailoring.optimizer_candidate_keyword_cache import candidate_keyword_policy

    return {
        "project_recognition": project_recognition_policy(),
        "achievement_relationship": relationship_policy(),
        "requirement_screening": requirement_screening_policy(),
        "candidate_keyword": candidate_keyword_policy(),
    }


def current_policy_identity() -> dict[str, dict[str, str]]:
    """Return the exact policy manifests used in cache and receipt diagnostics."""
    return {
        "generation": generation_policy_identity(),
        "fit": fit_policy_identity(),
        "evidence_cache": cache_policy_identity(),
    }


def policy_identity_fingerprint(identity: dict[str, Any] | None = None) -> str:
    return _digest(current_policy_identity() if identity is None else identity)


def _record_policy(records: list[dict[str, Any]], name: str, saved: Any, current: Any,
                   *, source: str) -> None:
    if saved in (None, ""):
        status = "unknown"
    else:
        status = "compatible" if str(saved) == str(current) else "stale"
    records.append({"name": name, "saved": saved, "current": current,
                    "status": status, "source": source})


def inspect_saved_quality_cache(state: dict[str, Any]) -> dict[str, Any]:
    """Inspect a generation payload or debug bundle without opening any cache DB.

    The report intentionally contains policy IDs, hashes, and bounded counters,
    not résumé text, evidence text, or filesystem paths.
    """
    payload = state if isinstance(state, dict) else {}
    fit = payload.get("fit_result") or payload.get("one_page_fitting_result") or {}
    if not isinstance(fit, dict):
        fit = {}
    policies = current_policy_identity()
    comparisons: list[dict[str, Any]] = []

    dedupe = fit.get("v39_auto_dedupe") or {}
    _record_policy(comparisons, "fit.prefit_dedupe", dedupe.get("version"),
                   policies["fit"]["prefit_dedupe"], source="fit_result.v39_auto_dedupe")
    uniqueness = fit.get("achievement_uniqueness") or {}
    actual_uniqueness = uniqueness.get("actual") if isinstance(uniqueness, dict) else {}
    _record_policy(comparisons, "fit.final_uniqueness", (actual_uniqueness or {}).get("version"),
                   policies["fit"]["final_uniqueness"], source="fit_result.achievement_uniqueness.actual")
    _record_policy(comparisons, "fit.adaptive_skill_restoration",
                   fit.get("adaptive_restoration_policy_version"),
                   policies["fit"]["adaptive_skill_restoration"], source="fit_result")

    joint = fit.get("b228_live_joint") or {}
    campaign = joint.get("campaign") if isinstance(joint, dict) else {}
    campaign = campaign if isinstance(campaign, dict) else {}
    search_version = policies["fit"]["complete_candidate_search"] if campaign.get("screening_mode") == "complete" else policies["fit"]["joint_gap_campaign"]
    _record_policy(comparisons, "fit.joint_search", campaign.get("version"), search_version,
                   source="fit_result.b228_live_joint.campaign")

    evidence = joint.get("evidence_intelligence_cache") if isinstance(joint, dict) else {}
    evidence = evidence if isinstance(evidence, dict) else {}
    evidence_receipts = {
        "project_recognition": evidence,
        "achievement_relationship": evidence.get("relationships"),
        "requirement_screening": evidence.get("requirement_screening"),
        "candidate_keyword": evidence.get("candidate_keyword"),
    }
    for layer in ("project_recognition", "achievement_relationship", "requirement_screening", "candidate_keyword"):
        receipt = evidence_receipts.get(layer)
        if isinstance(receipt, dict):
            _record_policy(comparisons, "evidence_cache." + layer, receipt.get("policy"),
                           policies["evidence_cache"][layer], source="fit_result.b228_live_joint.evidence_intelligence_cache")

    render = fit.get("b230_native_render_cache") or {}
    if isinstance(render, dict):
        _record_policy(comparisons, "native_render.cache_version", render.get("cache_version"),
                       policies["fit"]["native_render_cache"], source="fit_result.b230_native_render_cache")
        _record_policy(comparisons, "native_render.lookup_version", render.get("lookup_version"),
                       policies["fit"]["native_render_lookup"], source="fit_result.b230_native_render_cache")

    checkpoint = campaign.get("checkpoint_storage") if isinstance(campaign, dict) else {}
    checkpoint = checkpoint if isinstance(checkpoint, dict) else {}
    warm_rows = fit.get("b239b1_warm_start_diagnostics") or []
    warm_reasons = Counter(
        str(reason) for row in warm_rows if isinstance(row, dict)
        for reason in row.get("reasons", [])
    )
    evidence_stats = {
        layer: {key: value for key, value in receipt.items()
                if key in {"hits", "misses", "incompatible", "invalid", "bypassed", "computations", "stores"}}
        for layer, receipt in evidence_receipts.items() if isinstance(receipt, dict)
    }
    stale = [row for row in comparisons if row["status"] == "stale"]
    unknown = [row for row in comparisons if row["status"] == "unknown"]
    generation_settings = payload.get("generation_settings") or {}
    lifecycle = generation_settings.get("phase9f_f_normal_lifecycle") if isinstance(generation_settings, dict) else {}
    generation_input = lifecycle.get("generation_input_fingerprint") if isinstance(lifecycle, dict) else None
    generation_manifest = lifecycle.get("quality_policy_identity") if isinstance(lifecycle, dict) else None
    fit_manifest = (lifecycle.get("fit") or {}).get("quality_policy_identity") if isinstance(lifecycle, dict) else None
    for label, saved_manifest, active_manifest in (
        ("generation", generation_manifest, policies["generation"]),
        ("fit", fit_manifest, policies["fit"]),
    ):
        if isinstance(saved_manifest, dict):
            for key, current in active_manifest.items():
                _record_policy(comparisons, f"{label}.policy.{key}", saved_manifest.get(key),
                               current, source=f"generation_settings.phase9f_f_normal_lifecycle.{label}")
    generation_compatibility = (
        "not_applicable" if not generation_input else
        "unknown_without_saved_policy_manifest" if not isinstance(generation_manifest, dict) else
        "compatible" if generation_manifest == policies["generation"] else "stale"
    )
    fit_compatibility = (
        "not_applicable" if not isinstance(fit_manifest, dict) else
        "compatible" if fit_manifest == policies["fit"] else "stale"
    )
    return {
        "inspector_version": "b2550f-quality-cache-inspector-v1",
        "current_policy_identity": policies,
        "current_policy_identity_sha256": policy_identity_fingerprint(policies),
        "generation_cache": {
            "input_fingerprint_present": bool(generation_input),
            "saved_policy_manifest_present": isinstance(generation_manifest, dict),
            "saved_policy_identity_sha256": _digest(generation_manifest) if isinstance(generation_manifest, dict) else "",
            "compatibility": generation_compatibility,
        },
        "fit_cache": {
            "input_fingerprint_present": bool((lifecycle.get("fit") or {}).get("input_fingerprint")) if isinstance(lifecycle, dict) else False,
            "saved_policy_manifest_present": isinstance(fit_manifest, dict),
            "saved_policy_identity_sha256": _digest(fit_manifest) if isinstance(fit_manifest, dict) else "",
            "compatibility": fit_compatibility,
        },
        "policy_comparisons": comparisons,
        "reuse_provenance": {
            "candidate_same_campaign_signature_hits": int(campaign.get("candidate_cache_hits") or 0),
            "search_checkpoint_restored": bool(campaign.get("checkpoint_restored")),
            "search_checkpoint_loaded_rows": int(checkpoint.get("loaded_rows") or 0),
            "persisted_candidate_decisions_reused": int(campaign.get("persisted_candidates_reused") or 0),
            "evidence_cache_layers": evidence_stats,
            "native_render_hits": int(render.get("hits") or 0),
            "native_render_misses": int(render.get("misses") or 0),
            "historical_warm_start_skip_reasons": dict(sorted(warm_reasons.items())),
        },
        "stale_decision_findings": [
            {"policy": row["name"], "saved": row["saved"], "current": row["current"],
             "source": row["source"], "reason": "saved policy identity differs from active policy"}
            for row in stale
        ],
        "unknown_compatibility_findings": [
            {"policy": row["name"], "source": row["source"],
             "reason": "saved receipt has no policy identity"}
            for row in unknown
        ],
    }
