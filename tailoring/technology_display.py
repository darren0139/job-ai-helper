"""Display policy for technology identities already supported by résumé sources."""
from contextlib import contextmanager
from contextvars import ContextVar
from taxonomy_discovery.technology_registry import _review_registry

from tailoring.stable_tailoring_ranking import (
    _BACKEND_HINTS, _GAME_ENGINE_HINTS, _PROGRAMMING_LANGUAGE_KEYS, _normalise_skill_key,
)
from tailoring.technology_database_evidence_v312b219b import DB
from taxonomy_discovery.technology_registry import get_default_registry, normalise

VERSION = "resume-technology-display-v7-shared-technology-source"
DISPLAY_CATEGORIES = (
    "Programming",
    "Frameworks & Libraries",
    "Databases & Data",
    "Tools & Platforms",
)
OPTIONAL_DISPLAY_CATEGORIES = (
    "Technical Skills",
)
ALL_DISPLAY_CATEGORIES = (*DISPLAY_CATEGORIES, *OPTIONAL_DISPLAY_CATEGORIES)
_LEGACY_CATEGORY_MAP = {
    "programming": "Programming",
    "programming languages": "Programming",
    "web & app": "Frameworks & Libraries",
    "web & backend": "Frameworks & Libraries",
    "frameworks & libraries": "Frameworks & Libraries",
    "game & engine": "Frameworks & Libraries",
    "ai & data": "Databases & Data",
    "backend & database": "Databases & Data",
    "databases & data": "Databases & Data",
    "cloud & devops": "Tools & Platforms",
    "devops & tools": "Tools & Platforms",
    "tools": "Tools & Platforms",
    "tools & platforms": "Tools & Platforms",
    "technical skills": "Technical Skills",
}
_CLOUD_PLATFORM_IDS = frozenset({
    "amazon.web.services",
    "microsoft.azure",
    "google.cloud.platform",
})
_FRAMEWORK_LIBRARY_KEYS = frozenset({
    "react", "angular", "vue", "vue js", "svelte", "node js", "nodejs", "dotnet", ".net",
    "fastapi", "spring boot", "jetpack compose", "streamlit", "coil", "openai api",
    "litellm", "pypdf", "python docx", "python-docx", "nvidia cudf", "unity", "unity engine",
    "fmod", "imgui", "imnodes", "python unittest", "unittest",
})
_DATABASE_DATA_KEYS = frozenset({
    "sql", "sql server", "microsoft sql server", "postgresql", "postgres", "sqlite",
    "supabase", "postgrest", "mongodb", "elasticsearch", "chromadb", "rag",
    "retrieval augmented generation", "prompt engineering", "row level security",
    "apache kafka", "kafka", "apache pulsar", "pulsar", "rabbitmq", "ibm mq",
    "nats", "mqtt",
})
_TOOL_PLATFORM_KEYS = frozenset({
    "git", "github", "git github", "git/github", "github actions", "ci cd", "ci/cd",
    "continuous integration", "continuous delivery", "docker", "docker compose",
    "kubernetes", "k8s", "kubernetes deployment", "podman", "aws", "amazon web services",
    "amazon s3", "microsoft azure", "google cloud platform", "cloud computing",
    "android studio", "minio", "grafana", "prometheus", "opentelemetry", "ghcr",
    "github container registry", "jenkins", "circleci", "gitlab ci cd", "trivy",
    "keycloak", "custom game engine", "custom engine",
})
_TECHNICAL_SKILL_KEYS = frozenset({
    "rest apis", "rest api", "restful apis", "microservices", "jwt authentication",
    "json web token authentication", "game engine development", "gameplay scripting",
    "player progression", "mobile app development", "ui implementation",
    "full stack development", "frontend development", "object oriented programming", "system design",
    "software testing", "automated testing", "unit testing",
})


_prepared_registry = ContextVar("b35_display_registry", default=None)
_registry_metrics = ContextVar("b35_display_registry_metrics", default=None)
_MAX_LABELS = 4096
from tailoring.b35_capacity_settings import capacity_limit, capacity_source


@contextmanager
def registry_preparation_scope():
    """One private index per synchronous proposal search; never persisted."""
    token = _prepared_registry.set([None, None])
    try:
        yield
    finally:
        _prepared_registry.reset(token)


@contextmanager
def registry_preparation_diagnostics():
    report = {"label_limit": capacity_limit("registry_labels", _MAX_LABELS), "capacity_source": capacity_source(), "requests": 0, "hits": 0,
              "builds": 0, "review_bypasses": 0, "capacity_bypasses": 0,
              "publication_changes": 0, "max_labels": 0}
    token = _registry_metrics.set(report)
    try:
        yield report
    finally:
        _registry_metrics.reset(token)


def _build_registry_entries(registry):
    matches = {}
    for entry in registry.entries:
        for label in [entry["label"], *entry.get("aliases", [])]:
            matches.setdefault(normalise(label), {})[entry["technology_id"]] = entry
    return {label: next(iter(entries.values())) for label, entries in matches.items()
            if len(entries) == 1 and next(iter(entries.values())).get("status") == "approved"}


def _registry_entries():
    registry = get_default_registry()  # retain publication currentness checks
    state = _prepared_registry.get()
    report = _registry_metrics.get()
    if report is not None:
        report["requests"] += 1
    review = _review_registry.get() is not None
    if state is not None and not review and state[0] is registry and state[1] is not None:
        if report is not None:
            report["hits"] += 1
        return state[1]
    if report is not None:
        report["builds"] += 1
        report["review_bypasses"] += int(review)
    if state is None or review:
        return _build_registry_entries(registry)
    if state[0] is not None and state[0] is not registry and report is not None:
        report["publication_changes"] += 1
    state[:] = [registry, None]
    labels = sum(1 + len(entry.get("aliases", [])) for entry in registry.entries)
    if report is not None:
        report["max_labels"] = max(report["max_labels"], labels)
    entries = _build_registry_entries(registry)
    if labels <= capacity_limit("registry_labels", _MAX_LABELS):
        state[1] = entries
    elif report is not None:
        report["capacity_bypasses"] += 1
    return entries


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
    if key in _DATABASE_DATA_KEYS or key in DB or entry.get("entry_kind") == "database":
        return "Databases & Data"
    if key in _PROGRAMMING_LANGUAGE_KEYS or entry.get("entry_kind") == "language":
        return "Programming"
    if key in _FRAMEWORK_LIBRARY_KEYS or entry.get("entry_kind") in {"framework", "library"}:
        return "Frameworks & Libraries"
    if (
        entry.get("technology_id") in _CLOUD_PLATFORM_IDS
        or key in _TOOL_PLATFORM_KEYS
        or (capabilities & {
            "devops.ci_cd", "devops.observability", "devops.containerisation",
            "devops.kubernetes", "devops.infrastructure_as_code",
        })
        or any(
            row.get("status") == "approved" and row.get("capability_id") in {
                "devops.containerisation", "devops.kubernetes",
            } for row in entry.get("capability_relationships", [])
        )
    ):
        return "Tools & Platforms"
    if key in _TECHNICAL_SKILL_KEYS or entry.get("entry_kind") == "concept":
        return "Technical Skills"
    if key in _BACKEND_HINTS:
        return "Databases & Data"
    if key in _GAME_ENGINE_HINTS:
        return "Frameworks & Libraries" if any(t in key for t in ("unity", "unreal", "fmod")) else "Technical Skills"
    if entry.get("entry_kind") in {"tool", "platform", "product"}:
        return "Tools & Platforms"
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


def _compound_parts(label: str) -> list[str]:
    if "/" not in label or display_key(label) == "ci cd":
        return []
    return [part.strip() for part in label.split("/") if part.strip()]


def skill_lines(lines, *, authenticated_tool_keys=None, entries=None):
    entries = _registry_entries() if entries is None else entries
    authenticated_tool_keys = authenticated_tool_keys or set()
    groups = [(str(row.get("category") or "").strip(),
               [str(item).strip() for item in row.get("items") or [] if str(item).strip()])
              for row in lines if isinstance(row, dict)]
    categories = {category: [] for category in ALL_DISPLAY_CATEGORIES}
    identities = {_identity(item, entries) for _, items in groups for item in items}
    has_kubernetes = _identity("Kubernetes", entries) in identities
    selected = set()
    compound_selected = set()
    for original_category, items in groups:
        for label in items:
            key = _identity(label, entries)
            if key in selected or key in compound_selected or (has_kubernetes and display_key(label) == "kubernetes deployment"):
                continue
            parts = _compound_parts(label)
            if parts:
                remaining_parts = [part for part in parts if _identity(part, entries) not in selected]
                if not remaining_parts:
                    continue
                if len(remaining_parts) < len(parts):
                    label = "/".join(remaining_parts)
                    key = _identity(label, entries)
                    parts = _compound_parts(label)
            selected.add(key)
            for part in parts:
                compound_selected.add(_identity(part, entries))
            category = intrinsic_category(label, entries=entries)
            if category is None:
                legacy = _LEGACY_CATEGORY_MAP.get(original_category.strip().casefold(), "Technical Skills")
                # An unclassified label must not be promoted into Tools &
                # Platforms by a legacy category label. Keep it under the
                # optional technical category until its technology identity
                # is authenticated by the registry or explicit technology provenance.
                category = ("Tools & Platforms" if key in authenticated_tool_keys else "Technical Skills") \
                    if legacy == "Tools & Platforms" else legacy
            categories[category].append(_display_label(label))
    return [{"category": category, "items": categories[category]} for category in ALL_DISPLAY_CATEGORIES if categories[category]]


def _authenticated_tool_keys(rows, entries):
    authenticated_tools = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        from tailoring.technology_first_skill_admission import has_explicit_technology_source
        if has_explicit_technology_source(row):
            authenticated_tools.add(_identity(str(row.get("skill") or ""), entries))
    return authenticated_tools


def skill_seed_footprints(rows, seed_lines, *, source_ranking=None):
    """Use the same identities, labels and categories as visible rendering."""
    entries = _registry_entries()
    tools = _authenticated_tool_keys(rows if source_ranking is None else source_ranking, entries)
    seed = skill_lines(seed_lines, authenticated_tool_keys=tools, entries=entries)
    footprints = [skill_lines([{"category": row["category"], "items": [row["skill"]]}],
                              authenticated_tool_keys=tools, entries=entries)[0]
                  for row in rows]
    return seed, footprints


def skills_payload(payload):
    if not payload or "skill_lines" not in payload:
        return payload
    entries = _registry_entries()
    authenticated_tools = _authenticated_tool_keys(payload.get("deterministic_skill_ranking"), entries)
    return {**payload, "skill_lines": skill_lines(
        payload["skill_lines"], authenticated_tool_keys=authenticated_tools, entries=entries
    )}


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
    compound_seen: dict[str, str] = {}
    duplicates, categories, unexpected, rendered, unclassified = [], [], [], [], []
    rendered_categories = []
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
        category = category.strip()
        if category not in rendered_categories:
            rendered_categories.append(category)
        for label in [part.strip() for part in items.split(",") if part.strip()]:
            identity = _identity(label, entries)
            parts = _compound_parts(label)
            part_ids = [_identity(part, entries) for part in parts]
            if identity in seen or identity in compound_seen or any(pid in seen for pid in part_ids):
                duplicates.append(label)
            seen.add(identity)
            for pid in part_ids:
                compound_seen.setdefault(pid, label)
            rendered.append({"skill": label, "identity": identity, "category": category})
            intrinsic = intrinsic_category(label, entries=entries)
            if intrinsic is None:
                unclassified.append({"skill": label, "category": category})
            elif category != intrinsic:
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
    expected_order = [cat for cat in ALL_DISPLAY_CATEGORIES if cat in rendered_categories]
    category_order_valid = (
        all(cat in ALL_DISPLAY_CATEGORIES for cat in rendered_categories)
        and rendered_categories == expected_order
    )
    return {"version": VERSION, "document_sha256": expected_sha256,
            "duplicates": duplicates, "category_observations": categories,
            "unclassified_skills": unclassified,
            "rendered_categories": rendered_categories,
            "category_order_valid": category_order_valid,
            "skills_outside_selected_payload": unexpected,
            "selected_skills_missing_from_document": sorted(expected_skills - seen),
            "rendered_skills": rendered, "skill_selection_outcomes": outcomes,
            "project_metadata": metadata}


def enforce_display_uniqueness(fit):
    policy = (fit.get("fitting_input_snapshot") or {}).get("fitting_policy_version") or ""
    return VERSION in policy.split("+")
