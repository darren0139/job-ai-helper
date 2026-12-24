"""Display policy for technology identities already supported by résumé sources."""
from tailoring.stable_tailoring_ranking import (
    _BACKEND_HINTS, _GAME_ENGINE_HINTS, _PROGRAMMING_LANGUAGE_KEYS, _normalise_skill_key,
)
from tailoring.technology_database_evidence_v312b219b import DB
from taxonomy_discovery.technology_registry import get_default_registry, normalise

VERSION = "resume-technology-display-v3"
CLOUD_DEVOPS_CATEGORY = "Cloud & DevOps"
_CLOUD_PLATFORM_IDS = frozenset({
    "amazon.web.services",
    "microsoft.azure",
    "google.cloud.platform",
})


def _registry_entries():
    matches = {}
    for entry in get_default_registry().entries:
        for label in [entry["label"], *entry.get("aliases", [])]:
            matches.setdefault(normalise(label), {})[entry["technology_id"]] = entry
    return {label: next(iter(entries.values())) for label, entries in matches.items()
            if len(entries) == 1 and next(iter(entries.values())).get("status") == "approved"}


def display_key(label):
    key = _normalise_skill_key(label)
    if key == "github actions ci":
        return "github actions"
    for identity, aliases in DB.items():
        if key in aliases:
            return identity
    return key


def _identity(label, entries):
    entry = entries.get(normalise(label))
    if entry:
        return entry["technology_id"]
    entry = entries.get(display_key(label))
    return entry["technology_id"] if entry else display_key(label)


def skill_identity(label):
    return _identity(label, _registry_entries())


def _display_label(label):
    key = display_key(label)
    if key == "github actions":
        return "GitHub Actions"
    if key == "postgresql":
        return "PostgreSQL"
    return label


def intrinsic_category(label, *, entries=None):
    key = display_key(label)
    entry = (entries if entries is not None else _registry_entries()).get(normalise(label)) or {}
    capabilities = {
        row.get("capability_id")
        for row in entry.get("capability_relationships", [])
        if row.get("status") == "approved"
        and row.get("relationship_type") == "maps_to_capability"
    }
    if entry.get("technology_id") in _CLOUD_PLATFORM_IDS or key == "cloud computing":
        return CLOUD_DEVOPS_CATEGORY
    # Keep capability-mapped delivery, infrastructure and observability
    # technologies together without adding narrow, space-consuming headers.
    if capabilities & {
        "devops.ci_cd", "devops.observability", "devops.containerisation",
        "devops.kubernetes", "devops.infrastructure_as_code",
    }:
        return CLOUD_DEVOPS_CATEGORY
    if key in _BACKEND_HINTS or key in DB or key in {"row level security", "spring boot"}:
        return "Backend & Database"
    if key in _PROGRAMMING_LANGUAGE_KEYS or entry.get("entry_kind") == "language":
        return "Programming"
    if key in _GAME_ENGINE_HINTS:
        return "Game & Engine"
    if key in {"github actions", "ci cd", "continuous integration", "continuous delivery", "ghcr",
               "github container registry"}:
        return CLOUD_DEVOPS_CATEGORY
    if key in {"jwt authentication", "json web token authentication"}:
        return "Backend & Database"
    if key == "kubernetes deployment" or any(
            row.get("status") == "approved" and row.get("capability_id") in {
                "devops.containerisation", "devops.kubernetes",
            } for row in entry.get("capability_relationships", [])):
        return CLOUD_DEVOPS_CATEGORY
    return None


def header_technologies(labels, *, canonical_tools=()):
    entries = _registry_entries()
    canonical = {display_key(label) for label in canonical_tools}
    explicit_game_engine = "custom game engine" in canonical and "custom engine" not in canonical
    represented = {}
    for label in labels:
        if display_key(label) == "custom engine" and explicit_game_engine:
            label = "Custom Game Engine"
        shown = _display_label(label)
        # A stack token remains a stack token. Normalise exact technology
        # components without expanding the header from the evidence library.
        if "/" in shown and display_key(shown) != "ci cd":
            shown = "/".join(_display_label(part) for part in shown.split("/"))
        represented.setdefault(_identity(shown, entries), shown)
    return list(represented.values())


def skill_lines(lines):
    entries = _registry_entries()
    groups = [(str(row.get("category") or "").strip(),
               [str(item).strip() for item in row.get("items") or [] if str(item).strip()])
              for row in lines if isinstance(row, dict)]
    categories = {category: [] for category, _ in groups}
    identities = {_identity(item, entries) for _, items in groups for item in items}
    has_kubernetes = _identity("Kubernetes", entries) in identities
    selected = set()
    for original_category, items in groups:
        for label in items:
            key = _identity(label, entries)
            if key in selected or (has_kubernetes and display_key(label) == "kubernetes deployment"):
                continue
            selected.add(key)
            category = intrinsic_category(label, entries=entries) or original_category
            if category.strip().casefold() == "devops & tools":
                category = CLOUD_DEVOPS_CATEGORY
            if original_category == "Languages & Frontend" and category == "Programming":
                category = original_category
            categories.setdefault(category, []).append(_display_label(label))
    return [{"category": category, "items": items} for category, items in categories.items() if items]


def skills_payload(payload):
    if not payload or "skill_lines" not in payload:
        return payload
    return {**payload, "skill_lines": skill_lines(payload["skill_lines"])}


def audit_docx_display(path, fit, *, expected_sha256):
    """Read display metadata from the same exact bytes certified by Phase 8."""
    from hashlib import sha256
    from io import BytesIO
    from pathlib import Path

    from docx import Document
    from resume_builder.project_header_format import build_project_title, format_project_metadata, inline_project_header

    entries = _registry_entries()
    planned = (fit.get("tailored_skills_used") or {}).get("skill_lines", [])
    expected_skills = {_identity(label, entries) for row in planned for label in row.get("items", [])}
    seen = set()
    duplicates, categories, unexpected, rendered = [], [], [], []
    in_skills = False
    data = Path(path).read_bytes()
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError("Fitted DOCX changed before technology display readback")
    document = Document(BytesIO(data))
    lines = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    project_rows = (fit.get("tailored_projects_used") or {}).get("recommended_projects", [])
    metadata = []
    for row in project_rows:
        formatted = format_project_metadata(row, style=fit.get("project_metadata_style") or "pipes")
        if formatted:
            inline = fit.get("project_header_layout_used") == "inline"
            title = build_project_title(row)
            style = fit.get("project_metadata_style") or "pipes"
            expected_metadata = inline_project_header(row, style=style) if inline else formatted
            actual = next((
                line.partition("\t")[0] if inline else lines[index + 1]
                for index, line in enumerate(lines[:-1])
                if line.partition("\t")[0] == title
                or (inline and line.partition("\t")[0].startswith((title + " | ", title + " (")))
            ), None)
            metadata.append({"project": title, "expected": expected_metadata,
                             "actual": actual, "found_in_document": actual == expected_metadata})
    for paragraph in document.paragraphs:
        text = paragraph.text.strip().lstrip("• ").strip()
        if text.casefold() in {"skills", "technical skills"}:
            in_skills = True
            continue
        if not in_skills:
            continue
        if paragraph.style.name == "Resume Section" or (text and ":" not in text and
                paragraph.runs and paragraph.runs[0].bold):
            break
        category, separator, items = text.partition(":")
        if not separator:
            continue
        for label in [part.strip() for part in items.split(",") if part.strip()]:
            identity = _identity(label, entries)
            if identity in seen:
                duplicates.append(label)
            seen.add(identity)
            rendered.append({"skill": label, "identity": identity, "category": category})
            intrinsic = intrinsic_category(label, entries=entries)
            if intrinsic and category != intrinsic and not (
                    category == "Languages & Frontend" and intrinsic == "Programming"):
                categories.append({"skill": label, "category": category, "suggested": intrinsic})
            if planned and identity not in expected_skills:
                unexpected.append(label)
    if _identity("Kubernetes", entries) in seen and "kubernetes deployment" in seen:
        duplicates.append("Kubernetes deployment")
    payload = fit.get("tailored_skills_used") or {}
    fitted_decisions = {
        display_key(row["skill"]): row for row in (fit.get("skill_fit_receipt") or {}).get("skills", [])
        if row.get("skill")
    }
    selection = payload.get("adaptive_fit_selection") or {}
    selected_keys = set(selection.get("selected_skill_keys") or [])
    eligible_keys = set(selection.get("eligible_skill_keys") or [])
    aliases = {row["skill"]: row["retained_label"] for row in selection.get("exclusion_reasons", [])
               if row.get("reason") == "equivalent_alias" and row.get("retained_label")}
    candidates = {}
    for row in payload.get("unsupported_jd_skills") or []:
        source = row if isinstance(row, dict) else {"skill": row}
        if isinstance(source.get("skill"), str) and source["skill"].strip():
            candidates[source["skill"]] = {**source, "unsupported": True}
    for row in [*(payload.get("adaptive_fit_original_skill_ranking") or []),
                *(payload.get("deterministic_skill_ranking") or [])]:
        if isinstance(row, dict) and row.get("skill"):
            candidates[row["skill"]] = row

    from tailoring.adaptive_skill_selection_v2 import _key

    outcomes = []
    for label, row in candidates.items():
        identity = _identity(label, entries)
        key = _key(row.get("skill_key") or label)
        decision = fitted_decisions.get(display_key(label), {})
        fallback_alias = aliases.get(label)
        present = identity in seen
        planned_presence = identity in expected_skills
        if fallback_alias:
            reason = "equivalent_alias"
        elif present:
            reason = "retained"
        elif planned_presence:
            reason = "missing_from_rendered_document"
        elif row.get("unsupported"):
            reason = "unsupported_by_saved_evidence"
        elif any(change.get("change") == "remove_skill" and change.get("selected") is True
                 for change in decision.get("fit_decisions", [])):
            reason = "removed_during_fitting"
        elif key in selected_keys:
            reason = "omitted_after_initial_selection"
        elif key in eligible_keys:
            reason = "deferred_by_initial_allocation"
        elif eligible_keys:
            reason = "outside_selection_mode_eligible_pool"
        else:
            reason = "selection_decision_unavailable"
        entry = entries.get(normalise(label), {})
        outcomes.append({
            "skill": label, "identity": identity, "entry_kind": entry.get("entry_kind"),
            "category": intrinsic_category(label, entries=entries) or row.get("category"),
            "sources": row.get("skill_sources", []),
            "project_evidence": row.get("supporting_project_evidence", []),
            "final_retained_project_support": decision.get("final_retained_project_support"),
            "final_retained_project_evidence": decision.get("final_retained_project_evidence", []),
            "requirement_matches": row.get("requirement_match_details", []),
            "selection_associations": row.get("selection_requirement_associations", []),
            "priority": row.get("deterministic_priority_score"), "priority_components": row.get("priority_components"),
            "relevance_classification": row.get("relevance_classification"),
            "eligible_for_selection": key in eligible_keys if eligible_keys else None,
            "initially_selected": key in selected_keys if selected_keys else None,
            "restoration_shortlisted": decision.get("restoration_shortlisted"),
            "fit_decisions": decision.get("fit_decisions", []), "rendered": present,
            "alias_representative": fallback_alias, "decision": reason,
            "saved_reason": row.get("reason"),
        })
    return {"version": VERSION, "document_sha256": expected_sha256,
            "duplicates": duplicates, "category_observations": categories,
            "skills_outside_selected_payload": unexpected,
            "selected_skills_missing_from_document": sorted(expected_skills - seen),
            "rendered_skills": rendered, "skill_selection_outcomes": outcomes,
            "project_metadata": metadata}


def enforce_display_uniqueness(fit):
    policy = (fit.get("fitting_input_snapshot") or {}).get("fitting_policy_version") or ""
    return VERSION in policy.split("+")
