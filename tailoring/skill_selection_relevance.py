"""Classify admitted skill candidates using the frozen JD and existing recognition policies."""
from __future__ import annotations

from copy import deepcopy

from analysis_stability import b229_recognition
import re

from tailoring import application_development_evidence_v312b219c as application
from tailoring import technology_database_evidence_v312b219b as technology
from taxonomy_discovery.technology_registry import get_default_registry

VERSION = "b228-skill-selection-relevance-v2"
_CORE = {"required", "core", "deal_breaker"}
_WEB_CAPABILITIES = {"fullstack.integration", "frontend.ui_development", "backend.api_development"}
_BUILD_CAPABILITIES = {"devops.ci_cd", "devops.containerisation", "devops.kubernetes"}
_BUILD_LABELS = {"ci/cd", "build automation", "continuous integration", "continuous delivery"}
_TEST_LABELS = {"automated testing", "software testing", "test automation"}
_WEB_LABELS = {"rest api", "rest apis", "api development", "frontend development", "backend development"}

_LEVELS = {
    "exact_named_jd_technology": 6,
    "accepted_alternative_technology": 5,
    "relevant_implementation_technology": 4,
    "capability_related_supporting_skill": 3,
    "strong_transferable_technical_skill": 2,
    "selected_project_supporting_skill": 1,
    "unrelated_supported_skill": 0,
    "unsupported_or_unverified": 0,
}


def _registry_index():
    aliases = {}
    for entry in get_default_registry().by_id().values():
        if entry.get("status") == "approved":
            for alias in [entry["label"], *entry.get("aliases", [])]:
                aliases.setdefault(technology.norm(alias), {})[entry["technology_id"]] = entry
    return {alias: next(iter(rows.values())) for alias, rows in aliases.items() if len(rows) == 1}


def _classify(skill, entry, intrinsic, approved_capability, row, spec):
    text = technology.norm(spec["text"])
    capability = spec.get("capability_id") or ""
    label = technology.norm(skill)
    scoped = b229_recognition.evidence_requirement(spec)
    if scoped:
        hit = b229_recognition.evaluate(scoped, skill, experience=False)
        if hit and hit[0] in {"direct", "transferable"}:
            return ("accepted_alternative_technology" if hit[0] == "direct"
                    else "strong_transferable_technical_skill", scoped.version)
        return None
    if spec["technology"]:
        domain, accepted = spec["technology"]
        family = technology.DB if domain == "database" else technology.ALL
        key = technology.exact_name(label, family)
        if key in accepted:
            return ("relevant_implementation_technology" if domain == "database"
                    else "accepted_alternative_technology", technology.VERSION)
        # A named alternative group is closed. Other implementation skills
        # can relate to a separate application-development requirement.
        return None
    aliases = [label, *[technology.norm(alias) for alias in (entry or {}).get("aliases", [])]]
    if entry and any(technology.has(text, alias) for alias in aliases):
        return "exact_named_jd_technology", "approved_technology_registry"
    if intrinsic and technology.has(text, label):
        # Some supported technologies have an established display category
        # without a registry relationship. A literal JD name is a selection
        # signal only and cannot confer an inferred capability or score.
        return "exact_named_jd_technology", "literal_jd_name_with_intrinsic_category"
    if capability == "quality.qa_testing" and (label in _TEST_LABELS or approved_capability == capability):
        return "capability_related_supporting_skill", "quality.qa_testing"
    if capability == "operations.configuration" and re.search(r"\b(?:build automation|integration|deploy\w*)\b", text):
        if approved_capability in _BUILD_CAPABILITIES or label in _BUILD_LABELS:
            return "capability_related_supporting_skill", "configuration_build_tools"
    if capability in _WEB_CAPABILITIES or spec["application"]:
        if approved_capability in _WEB_CAPABILITIES or label in _WEB_LABELS:
            return "relevant_implementation_technology", "application_development_capability"
        # Identity-only technologies need an owned project association and
        # explicit web context to participate in the web-development lane.
        if entry and entry.get("entry_kind") in {"language", "framework"}:
            for reference in row.get("supporting_project_evidence") or []:
                project = reference.get("fit_selected_project") or {}
                context = technology.norm(project.get("title"))
                if re.search(r"\b(?:web|frontend|backend|full[- ]stack|service|rag)\b", context):
                    return "relevant_implementation_technology", "owned_application_project_technology"
    return None


def recognize_skill_relevance(ranked, stable_analysis):
    """Produce selection explanations only. The scoring input stays immutable."""
    from tailoring.technology_display import intrinsic_category

    specs = []
    for requirement in stable_analysis.get("canonical_requirements") or []:
        if (requirement.get("score_eligible") is False or requirement.get("evidence_eligible") is False
                or requirement.get("explicit_only_requirement") or requirement.get("credential_policy")):
            continue
        text = requirement.get("text") or ""
        if not text or not requirement.get("requirement_id"):
            continue
        specs.append({**requirement, "technology": technology.requirement(text),
                      "application": application.requirement(requirement)})
    scoped_ids = {spec["requirement_id"] for spec in specs if b229_recognition.evidence_requirement(spec)}
    registry = _registry_index()
    result = deepcopy(ranked)
    for row in result:
        skill = row["skill"]
        entry = registry.get(technology.norm(skill))
        intrinsic = intrinsic_category(skill) if not entry else None
        capability = next((link.get("capability_id") for link in (entry or {}).get("capability_relationships", [])
                           if link.get("status") == "approved"), None)
        associations = []
        for spec in specs:
            match = _classify(skill, entry, intrinsic, capability, row, spec)
            if match:
                kind, rule = match
                associations.append({"requirement_id": spec["requirement_id"], "text": spec["text"],
                                     "importance": spec.get("importance"), "classification": kind, "rule": rule})
        frozen_matches = [detail for detail in row.get("requirement_match_details") or []
                          if detail.get("requirement_id") not in scoped_ids
                          and detail.get("match_label") in {"direct", "transferable"} and (
                              detail.get("capability_id")
                              or detail.get("strategy") == "frozen_baseline_exact_selected_skill_v1")]
        classification = max((item["classification"] for item in associations), key=_LEVELS.get, default=None)
        if classification is None:
            classification = ("strong_transferable_technical_skill" if frozen_matches
                              else "selected_project_supporting_skill" if row.get("fit_selected_project_support")
                              else "unrelated_supported_skill")
        old_relevance = int(row.get("jd_relevance") or 1)
        old_priority = int(row.get("deterministic_priority_score") or 0)
        strongest = max((_LEVELS[item["classification"]] if item["importance"] in _CORE
                         else _LEVELS[item["classification"]] - 1 if item["importance"] == "preferred"
                         else 1 for item in associations), default=0)
        relevance = max(old_relevance, min(5, strongest + 1) if strongest else 0)
        if classification == "unrelated_supported_skill":
            relevance = min(relevance, 2)
        components = {**(row.get("priority_components") or {}),
                      "relevance": relevance * 12, "classification": strongest * 4}
        row.update(
            skill_relevance_policy_version=VERSION, relevance_classification=classification,
            selection_relevance_band=_LEVELS[classification], selection_requirement_associations=associations,
            technology_id=(entry or {}).get("technology_id"),
            previous_skill_relevance={"jd_relevance": old_relevance, "priority": old_priority},
            jd_relevance=relevance, priority_components=components,
            deterministic_priority_score=old_priority + (relevance - old_relevance) * 12 + strongest * 4,
        )
    return sorted(result, key=lambda row: -row["deterministic_priority_score"])
