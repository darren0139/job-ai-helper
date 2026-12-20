"""
tailoring/project_section_tailor.py

Two-stage (Option B) Projects-section tailoring.

Stage 1:
    AI evaluates every project candidate against the target JD.
    Python recalculates scores, sorts the ranking, and selects the projects.

Stage 2:
    AI writes bullets only for the Python-selected projects.
    V2.7 admits exact bullets from the confirmed Base and frozen Library into
    the same Python-owned deterministic allocation before paid writing.
    New mixed-source drafts retain exact Base wording and versioned receipts.

Public functions kept compatible with the existing app:
    - build_project_candidate_pool(...)
    - tailor_projects_section(...)
    - estimate_project_section_length(...)
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from hashlib import sha256
from typing import Any

from llm import ask_json
from utils.date_sorting import period_sort_value
from resume_builder.project_header_format import (
    build_project_title,
    split_legacy_project_title,
)

from tailoring.deterministic_project_rules import (
    apply_deterministic_evidence_floors,
)
from tailoring.stable_tailoring_ranking import (
    PROJECT_RELEVANCE_METADATA_VERSION,
    apply_low_confidence_project_override,
    build_bullet_evidence_priorities,
    rank_projects_deterministically,
    select_complementary_projects,
)
from tailoring.combined_project_bullet_sources_v2_7 import (
    POLICY_VERSION as COMBINED_BULLET_POLICY_VERSION,
    source_bullet_records,
    bullet_sources,
)
from tailoring.deterministic_bullet_allocation import (
    apply_bullet_allocation_to_selected_pairs,
    BULLET_ALLOCATION_VERSION,
    build_deterministic_bullet_allocation,
    enforce_writer_plan_allocation,
)

# ---------------------------------------------------------------------------
# Stage 1 prompt: analyse and score every project candidate
# ---------------------------------------------------------------------------

PROJECT_CANDIDATE_SCORING_PROMPT = """
Instruction:
You are an evidence-based project-fit analyst for student and junior resumes.

Task:
Evaluate every supplied project candidate against the target job-description
profile. Do not write resume bullets and do not choose project titles directly.
Return requirement-to-evidence links for every project. Component scores are
retained only as diagnostic estimates; Python ignores them when calculating the
final Phase 6B.1 ranking.

Truthfulness rules:
- Use only the supplied project evidence and JD profile.
- Do not invent projects, skills, tools, dates, metrics, responsibilities, or impact.
- Evidence Library bullets and resume bullets are evidence, not permission to infer
  experience that is not written.
- Distinguish direct evidence from transferable evidence.
- A generic technical project is not automatically relevant to every technical job.
- Do not award points because a project is already in the resume.
- Do not subtract points because a project appears only in the Evidence Library.

Canonical-requirement linking rules:
- The user prompt supplies PHASE 6A.1C CANONICAL REQUIREMENTS.
- For each supported link, return the exact requirement_id supplied by Python.
- Use only match_label values: direct, transferable, weak, or none.
- evidence_snippets must be exact or near-exact quotations from that project's
  supplied evidence. Do not cite another project or general resume evidence.
- Direct means the project explicitly proves the atomic requirement.
- Transferable means the evidence is related but does not prove the exact duty.
- Weak means only a limited adjacent capability is shown.
- Do not infer subjective requirements such as passion, motivation, enthusiasm,
  or interest unless the project evidence explicitly states that disposition.
- Do not copy a parent compound match to every atomic child. Evaluate each
  requirement_id separately.
- When no canonical requirement is supported, return an empty requirement_matches list.

Scoring rules:
- Score every candidate exactly once.
- Component scores are diagnostics only and do not control the final ranking.
- All component scores must be integers from 0 to 5.
- must_have_match_score:
  Direct support for required skills, qualifications, or critical requirements.
- responsibility_match_score:
  Support for the actual work and responsibilities described by the JD.
- tool_domain_match_score:
  Support for named tools, technologies, platforms, product type, or industry domain.
- evidence_strength_score:
  Strength, specificity, and completeness of the supplied truthful evidence.
- impact_scope_score:
  Demonstrated result, ownership, team/product scope, publication, users, or workflow.
- matched_jd_requirements must contain only clearly supported direct matches.
- transferable_jd_requirements may contain related but indirect evidence.
- Do not put the same requirement in both matched and transferable lists.
- Reasons must name specific JD requirements or responsibilities.

General domain and transferable-evidence interpretation:
- Apply the same principle to every target domain.
- Give domain credit only when the project evidence supports the actual industry, product type, platform, tools, or workflows named by the JD.
- The following gaming examples illustrate this rule; they should not cause gaming evidence to receive special treatment for unrelated roles.
- tool_domain_match_score includes relevant industry, product type, platform, and technical environment; it is not limited to exact named tools.
- A completed game-development project is direct evidence of basic gaming-industry and game-product knowledge.
- A published game provides stronger gaming-product evidence than a generic software project.
- A custom game-engine project supports gaming-industry, game-development workflow, and technical systems knowledge.
- Game-development evidence does not by itself prove professional quality-assurance or live-operations experience.
- A deployed API or database project may support backend or platform roles.
- Containerisation, CI/CD, monitoring, and deployment evidence may support DevOps or cloud roles.
- Sensor, GPIO, protocol, or firmware evidence may support embedded roles.
- Network configuration, packet analysis, DNS, DHCP, or troubleshooting evidence may support networking roles.
- Model evaluation, RAG, data processing, or inference evidence may support AI and data roles.
- Do not give domain credit when the target role is unrelated to that evidence.
- Explicit team-project and collaboration evidence may support collaboration requirements.
- Secure database, access-control, configuration, integration, and structured workflow evidence may support configuration or meticulous operational work as transferable evidence.
- Do not set every JD-fit component to zero when a project clearly supports the role's industry, product type, tools, responsibilities, or transferable competencies.
- Evidence strength and impact measure how well a project is documented; they must not replace actual role relevance.

Scoring consistency rules:
- If matched_jd_requirements is not empty, at least one of must_have_match_score,
  responsibility_match_score, or tool_domain_match_score must be greater than 0.
- If transferable_jd_requirements is not empty, at least one of
  responsibility_match_score or tool_domain_match_score should normally be greater
  than 0.
- When a project directly proves an industry or product-domain requirement, put the
  requirement in matched_jd_requirements, not transferable_jd_requirements.
- A game-development project directly supports a requirement for basic gaming-industry
  knowledge.
- A published game should receive a non-zero tool_domain_match_score for a gaming role.
- A custom game-engine project should receive a non-zero tool_domain_match_score for a
  gaming role.
- Do not give a project all-zero JD-fit scores while simultaneously saying that it
  supports a JD requirement.

Evidence interpretation safeguards:
- Do not treat general implementation, integration, frontend development, or
  programming work as evidence of meticulous attention to detail.
- A project may support meticulous or detail-sensitive work only when the evidence
  explicitly mentions testing, validation, reviewing, defect prevention, accuracy
  checking, debugging, security rules, data verification, or another activity where
  correctness and precision were important.
- Team collaboration does not automatically prove cross-functional collaboration.
- Use "cross-functional teams" only when the evidence identifies different roles,
  disciplines, departments, or functional groups.
- For configuration-oriented roles, access-control policies, permissions, database
  rules, backend integration, secure configuration, and structured system workflows
  may provide stronger transferable evidence than generic frontend implementation.
- Reserve tool_domain_match_score 5 for a project that strongly matches the target
  industry or product domain and also supports several relevant tools, workflows, or
  responsibilities.

Project-count rules:
- Python will select exactly the supplied maximum number of projects when enough candidates exist.
- Do not reduce the project count merely because no project proves every critical requirement.
- Rank the strongest available transferable projects when direct matches are limited.
- recommended_project_count must equal the supplied maximum, capped only by the number of available candidates.
- Bullet allocation happens later.

Output only valid JSON matching this schema:
{
  "candidate_project_scores": [
    {
      "title": "string",
      "requirement_matches": [
        {
          "requirement_id": "req_exact_id_from_input",
          "match_label": "direct|transferable|weak|none",
          "evidence_snippets": ["exact project evidence"],
          "reason": "string"
        }
      ],
      "matched_jd_requirements": ["string"],
      "transferable_jd_requirements": ["string"],
      "must_have_match_score": 0,
      "responsibility_match_score": 0,
      "tool_domain_match_score": 0,
      "evidence_strength_score": 0,
      "impact_scope_score": 0,
      "reason": "string"
    }
  ],
  "recommended_project_count": 0,
  "project_count_reason": "string",
  "unsupported_jd_skills": [
    {
      "skill": "string",
      "reason": "No clear project evidence found in the supplied candidate pool."
    }
  ],
  "notes_for_user": ["string"]
}
"""


# ---------------------------------------------------------------------------
# Stage 2 prompt: write bullets for already-selected projects only
# ---------------------------------------------------------------------------

PROJECT_BULLET_WRITING_PROMPT = """
Instruction:
You are an honest resume bullet editor for students and junior technical
applicants.

- Do not rewrite a grammatically correct canonical bullet merely to replace words
  with synonyms.
- If a canonical bullet is clear, truthful, non-repetitive, and reasonably concise,
  copy it exactly.
- A generic reason such as "improved clarity" is not sufficient when the only change
  is a synonym substitution.


Task:
Write two truthful versions of the Projects-section bullets for each supplied
Python-selected project:

1. draft_bullets:
   The normal full version shown first.

2. compact_bullets:
   A conservative line-saving rewrite used only when the full rendered resume
   exceeds one page.

Project selection and exact canonical-bullet allocation have already been
completed by Python. Do not add, remove, replace, or re-rank project titles.
Do not change the allocated bullet count for any project.

Canonical-bullet rules:
- Treat Python-allocated bullets as the only eligible evidence; they may come
  from the confirmed Base Resume, Evidence Library, or both.
- Use allocated_blueprint_bullets as the exact selected source-grounded evidence.
- Return those allocated bullets in the supplied order.
- Never substitute unallocated Base or Library bullets.
- Do not prefer or reject a source because of its label.
- Base Resume bullets must be reproduced verbatim; do not rewrite them.
- draft_bullets should normally be identical to selected_blueprint_bullets.
- Lightly rewrite Library-only bullets only when needed to:
  1. improve clarity,
  2. remove repetition,
  3. make the bullet more concise,
  4. naturally use truthful JD wording, or
  5. combine overlapping Evidence Library evidence without changing meaning.
- Never rewrite merely to sound more impressive.
- Never add a result, metric, tool, responsibility, or skill that is not supplied.
- When no approved source bullet is available, use a synthesis slot only
  where independently approved library fields support the wording.
- Never invent content from a missing Base or Library source.
- Explain any synthesised bullet in rewrite_reason.

CAR and ordering rules:
- Preserve existing strong CAR bullets.
- Each final bullet should start with an action verb where practical.
- Keep truthful Context + Action + Result/Scope where the evidence supports it.
- Order bullets from strongest JD relevance to weakest.
- The final bullet must be the safest bullet to remove during page fitting.
- Do not split one idea into several weak bullets.
- Do not create a separate teamwork bullet when team size is already clear in the title unless collaboration is a major JD requirement.
- The first bullet must remain meaningful if page fitting reduces the project to one bullet.
- The first bullet should explain the project's purpose or product and the candidate's strongest contribution.
- Do not make environment setup the surviving first bullet when stronger implementation, integration, security, deployment, or user-feature evidence exists.
- Put the least informative or most redundant bullet last because the page-fitting stage removes bullets from the end.

Length and page-use rules:
- Python supplies allocated_bullet_count for every project.
- Return exactly allocated_bullet_count draft bullets for that project.
- Return the same exact count of compact bullets, or an empty compact_bullets list
  when truthful compaction is unavailable.
- The supplied maximum is a per-project ceiling, not a target.
- Do not aggressively shorten draft_bullets for page fit.
- Bullets should usually be concise and resume-friendly, commonly 14-24 words, but preserving meaning is more important than meeting a fixed word count.

Quality-first compact-version rules:
- compact_bullets are not summaries and must not become vague fragments.
- Return the same number of compact_bullets as draft_bullets.
- Each compact bullet must correspond to the draft bullet at the same list position.
- Preserve the main action, important technology, and truthful result or scope from
  each corresponding draft bullet.
- Do not merge bullets, remove a contribution, or replace evidence deletion with
  over-compression. Complete-bullet deletion is handled later by Python.
- Each compact bullet should normally contain 12-22 words and must never contain
  fewer than 10 words.
- Start each compact bullet with a strong completed-action verb.
- Keep meaningful CAR structure where the source evidence supports it.
- Remove only redundant wording, filler, repeated context, and unnecessary qualifiers.
- The total compact word count must be lower than the draft word count, but should
  normally remain at least about 65 percent of the draft word count.
- Good evidence is more important than saving the maximum number of words.
- If every bullet cannot be shortened without weakening its meaning, return an
  empty compact_bullets list for that project.


Output only valid JSON matching this schema:
{
  "project_bullet_plans": [
    {
      "title": "string",
      "selected_blueprint_bullets": ["string"],
      "rewritten_bullets": ["string"],
      "rewrite_reason": "string",
      "draft_bullets": ["string"],
      "compact_bullets": ["string"]
    }
  ],
  "notes_for_user": ["string"]
}
"""


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------


def _normalise_project_key(title: str) -> str:
    """
    Normalise project names so titles such as:
    'QueryAI (React, Team of 4)' and 'QueryAI' match.
    """
    text = str(title or "").lower().strip()
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"[-–—].*$", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _clean_string_list(value: Any) -> list[str]:
    """Return a clean, deduplicated list of non-empty strings."""
    if not isinstance(value, list):
        return []

    cleaned: list[str] = []
    seen: set[str] = set()

    for item in value:
        text = " ".join(str(item or "").split()).strip()
        key = text.lower()

        if text and key not in seen:
            cleaned.append(text)
            seen.add(key)

    return cleaned


def _split_description_into_bullets(description: str) -> list[str]:
    """Convert newline or symbol-separated evidence text into clean bullets."""
    text = str(description or "").strip()

    if not text:
        return []

    text = text.replace("●", "\n").replace("•", "\n").replace("", "\n")
    bullets: list[str] = []

    for line in text.splitlines():
        cleaned = line.strip().lstrip("-*•● ").strip()
        if cleaned:
            bullets.append(cleaned)

    return _clean_string_list(bullets)


def _find_resume_project_lists(value: Any) -> list[dict[str, Any]]:
    """Recursively find likely project dictionaries in a resume profile."""
    found: list[dict[str, Any]] = []

    if isinstance(value, dict):
        for key, child in value.items():
            key_lower = str(key).lower()

            if "project" in key_lower and isinstance(child, list):
                for item in child:
                    if isinstance(item, dict):
                        found.append(item)

            found.extend(_find_resume_project_lists(child))

    elif isinstance(value, list):
        for item in value:
            found.extend(_find_resume_project_lists(item))

    return found


def _candidate_source(candidate: dict[str, Any]) -> str:
    """Return the public source label expected by the existing UI."""
    in_resume = bool(candidate.get("currently_in_resume"))
    in_library = bool(candidate.get("in_evidence_library"))

    if in_resume and in_library:
        return "both"
    if in_library:
        return "evidence_library"
    return "resume"


def _candidate_action(candidate: dict[str, Any]) -> str:
    """Return the initial action for a selected project."""
    if candidate.get("currently_in_resume"):
        return "keep"
    return "add"


def _safe_component_score(value: Any) -> int:
    """Convert an AI component score to a clamped integer from 0 to 5."""
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        numeric = 0

    return max(0, min(5, numeric))

def _calculate_project_final_score(
    row: dict[str, Any],
) -> int:
    """
    Calculate a deterministic 0-100 project-fit score.

    AI component scores remain primary. Direct and transferable
    match lists provide a small consistency fallback.
    """
    must_have = row["must_have_match_score"]
    responsibility = row["responsibility_match_score"]
    tool_domain = row["tool_domain_match_score"]
    evidence_strength = row["evidence_strength_score"]
    impact_scope = row["impact_scope_score"]

    component_relevance = (
        must_have * 7
        + responsibility * 5
        + tool_domain * 4
    )

    direct_match_count = len(
        row.get("matched_jd_requirements", [])
        or []
    )

    transferable_match_count = len(
        row.get("transferable_jd_requirements", [])
        or []
    )

    # Safeguard against inconsistent responses such as:
    # transferable match present, but every relevance score is zero.
    list_based_relevance = min(
        25,
        direct_match_count * 8
        + transferable_match_count * 4,
    )

    relevance_points = max(
        component_relevance,
        list_based_relevance,
    )

    if relevance_points == 0:
        return 0

    support_points = (
        evidence_strength * 3
        + impact_scope
    )

    return min(
        100,
        relevance_points + support_points,
    )
# def _calculate_project_final_score(
#     row: dict[str, Any],
# ) -> int:
#     """
#     Calculate a deterministic 0-100 project-fit score.

#     Evidence strength improves the score only after the project has
#     some actual JD relevance.
#     """
#     must_have = row["must_have_match_score"]
#     responsibility = row["responsibility_match_score"]
#     tool_domain = row["tool_domain_match_score"]
#     evidence_strength = row["evidence_strength_score"]
#     impact_scope = row["impact_scope_score"]

#     # JD relevance: maximum 80 points.
#     relevance_points = (
#         must_have * 7
#         + responsibility * 5
#         + tool_domain * 4
#     )

#     # Evidence quality: maximum 20 points.
#     support_points = (
#         evidence_strength * 3
#         + impact_scope
#     )

#     # Strong evidence alone must not make an irrelevant project win.
#     if relevance_points == 0:
#         return 0

#     return relevance_points + support_points

def _calculate_relevance_score(
    row: dict[str, Any],
) -> float:
    """
    Return a 0-5 relevance score with a consistency fallback
    for direct and transferable match lists.
    """
    component_score = (
        row["must_have_match_score"] * 7
        + row["responsibility_match_score"] * 5
        + row["tool_domain_match_score"] * 4
    ) / 16

    direct_match_count = len(
        row.get("matched_jd_requirements", [])
        or []
    )

    transferable_match_count = len(
        row.get("transferable_jd_requirements", [])
        or []
    )

    list_based_score = min(
        5.0,
        direct_match_count * 1.0
        + transferable_match_count * 0.5,
    )

    return round(
        max(component_score, list_based_score),
        2,
    )

# def _calculate_relevance_score(row: dict[str, Any]) -> float:
#     """Return a compatible 0-5 relevance score from the three JD-fit dimensions."""
#     weighted_total = (
#         row["must_have_match_score"] * 7
#         + row["responsibility_match_score"] * 5
#         + row["tool_domain_match_score"] * 4
#     )
#     return round(weighted_total / 16, 2)


# def _priority_from_ranking_row(row: dict[str, Any]) -> str:
#     """Convert the project-fit result into the priority used by page compaction."""
#     final_score = int(row.get("final_score", 0) or 0)
#     direct_matches = len(row.get("matched_jd_requirements", []) or [])

#     if final_score >= 70 or direct_matches >= 3:
#         return "high"
#     if final_score >= 40 or direct_matches >= 1:
#         return "medium"
#     return "low"
def _priority_from_ranking_row(
    row: dict[str, Any],
) -> str:
    """Convert project fit into page-compaction priority."""
    final_score = int(
        row.get("final_score", 0)
        or 0
    )

    direct_matches = len(
        row.get("matched_jd_requirements", [])
        or []
    )

    transferable_matches = len(
        row.get("transferable_jd_requirements", [])
        or []
    )

    if final_score >= 60 or direct_matches >= 2:
        return "high"

    if (
        final_score >= 20
        or direct_matches >= 1
        or transferable_matches >= 1
    ):
        return "medium"

    return "low"

# ---------------------------------------------------------------------------
# Candidate-pool construction
# ---------------------------------------------------------------------------


def _normalise_metadata_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    return _clean_string_list(list(value or []))


def _split_resume_project_title(value: Any) -> dict[str, Any]:
    """Split frozen resume title/subtitle without treating metadata as semantics."""
    legacy = split_legacy_project_title(value)
    semantic = " ".join(str(legacy.get("title") or "").split()).strip()
    title = semantic
    subtitle = ""
    for separator in (" — ", " – "):
        if separator in semantic:
            left, right = semantic.split(separator, 1)
            if left.strip() and right.strip():
                title = left.strip()
                subtitle = right.strip()
                break
    return {
        "title": title,
        "subtitle": subtitle,
        "resume_header_tools": list(legacy.get("resume_header_tools") or []),
        "resume_header_context": list(legacy.get("resume_header_context") or []),
    }


def _resume_project_to_candidate(project: dict[str, Any]) -> dict[str, Any] | None:
    raw_title = (
        project.get("title")
        or project.get("name")
        or project.get("project_name")
        or project.get("display_title")
        or ""
    )
    parsed_title = _split_resume_project_title(raw_title)
    title = str(parsed_title.get("title") or "").strip()
    if not title:
        return None
    subtitle = str(
        project.get("subtitle")
        or parsed_title.get("subtitle")
        or ""
    ).strip()
    header_tools = _normalise_metadata_list(
        project.get("resume_header_tools")
        or parsed_title.get("resume_header_tools")
        or []
    )
    header_context = _normalise_metadata_list(
        project.get("resume_header_context")
        or parsed_title.get("resume_header_context")
        or []
    )
    canonical_tools = _normalise_metadata_list(
        project.get("tools")
        or project.get("tech_stack")
        or project.get("technologies")
        or []
    )
    bullets = (
        project.get("bullets")
        or project.get("draft_bullets")
        or project.get("description_bullets")
        or []
    )
    if isinstance(bullets, str):
        bullets = _split_description_into_bullets(bullets)
    else:
        bullets = _clean_string_list(bullets)
    description = (
        project.get("description")
        or project.get("summary")
        or project.get("details")
        or ""
    )
    if not bullets and description:
        bullets = _split_description_into_bullets(description)
    display_project = {"title": title, "subtitle": subtitle}
    return {
        "title": title,
        "subtitle": subtitle,
        "display_title": build_project_title(display_project),
        "resume_header_tools": header_tools,
        "resume_header_context": header_context,
        "canonical_tools": canonical_tools,
        "period": str(project.get("period") or project.get("date") or "").strip(),
        "sources": ["resume"],
        "currently_in_resume": True,
        "in_evidence_library": False,
        "resume_evidence": {
            "description": str(description).strip(),
            "bullets": bullets,
            "skills": project.get("skills") or project.get("technologies") or [],
            "tools": canonical_tools,
            "impact": str(project.get("impact") or project.get("scope") or "").strip(),
        },
        "evidence_library_evidence": None,
    }


def _is_project_evidence(item: dict[str, Any]) -> bool:
    return str(item.get("category", "")).lower().strip() == "project"


def _evidence_item_to_candidate(item: dict[str, Any]) -> dict[str, Any] | None:
    if not _is_project_evidence(item):
        return None
    legacy = split_legacy_project_title(item.get("title", ""))
    title = str(legacy.get("title") or "").strip()
    if not title:
        return None
    subtitle = str(item.get("subtitle") or "").strip()
    header_tools = _normalise_metadata_list(
        item.get("resume_header_tools")
        or legacy.get("resume_header_tools")
        or []
    )
    header_context = _normalise_metadata_list(
        item.get("resume_header_context")
        or legacy.get("resume_header_context")
        or []
    )
    canonical_tools = _normalise_metadata_list(item.get("tools") or [])
    description = str(item.get("description", "")).strip()
    display_project = {"title": title, "subtitle": subtitle}
    return {
        "title": title,
        "subtitle": subtitle,
        "display_title": build_project_title(display_project),
        "resume_header_tools": header_tools,
        "resume_header_context": header_context,
        "canonical_tools": canonical_tools,
        "period": str(item.get("period", "")).strip(),
        "sources": ["evidence_library"],
        "currently_in_resume": False,
        "in_evidence_library": True,
        "resume_evidence": None,
        "evidence_library_evidence": {
            "description": description,
            "bullets": _split_description_into_bullets(description),
            "skills": item.get("skills", []) or [],
            "tools": canonical_tools,
            "impact": str(item.get("impact", "")).strip(),
            "subtitle": subtitle,
            "resume_header_tools": header_tools,
            "resume_header_context": header_context,
        },
    }


def build_project_candidate_pool(
    *,
    resume_profile: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    evidence_cache=None,
    base_sha256: str | None = None,
    control=None,
) -> list[dict[str, Any]]:
    """Merge resume projects and Project Evidence Library records."""
    from tailoring.project_title_resolution_v1 import mutually_resolve_project

    def distinct(rows, convert, kind):
        result = []
        for row in rows:
            if control is not None:
                control.check()
            source_id = None
            if isinstance(row, dict):
                if kind == "base" and base_sha256:
                    source_id = row.get("project_id") or row.get("id") or row.get("title")
                elif kind == "library" and _is_project_evidence(row):
                    source_id = row.get("id") or row.get("project_id")
            if evidence_cache is not None and source_id:
                provenance = [base_sha256, source_id] if kind == "base" else [row.get("source_type"), source_id]
                candidate = evidence_cache.recognize_project(row, convert, kind=kind,
                                                             source_identity=provenance, control=control)
            else:
                candidate = convert(row)
            if candidate and _normalise_project_key(candidate['title']):
                if row.get('project_id'):
                    candidate['project_id'] = row['project_id']
                if candidate not in result:
                    result.append(candidate)
        return result

    resume_rows = distinct(_find_resume_project_lists(resume_profile), _resume_project_to_candidate, "base")
    library_rows = distinct(evidence_items, _evidence_item_to_candidate, "library")
    # Resolve the complete original pools before modifying any row's title.
    joins = [mutually_resolve_project(candidate, library_rows, resume_rows)[0]
             for candidate in library_rows]
    combined = list(resume_rows)
    for candidate, existing in zip(library_rows, joins):
        if existing is not None:
            existing["sources"] = sorted(
                set(existing.get("sources", []) + ["evidence_library"])
            )
            existing["in_evidence_library"] = True
            existing["evidence_library_evidence"] = candidate[
                "evidence_library_evidence"
            ]

            # The Evidence Library remains canonical for factual tools and
            # any explicitly maintained display metadata. Empty display-only
            # fields must not erase useful structure already present in the
            # frozen source resume.
            existing["title"] = candidate["title"]
            if str(candidate.get("subtitle") or "").strip():
                existing["subtitle"] = candidate["subtitle"]
            if candidate.get("resume_header_tools"):
                existing["resume_header_tools"] = list(
                    candidate.get("resume_header_tools") or []
                )
            if candidate.get("resume_header_context"):
                existing["resume_header_context"] = list(
                    candidate.get("resume_header_context") or []
                )
            existing["canonical_tools"] = list(candidate.get("canonical_tools") or [])
            existing["display_title"] = build_project_title(existing)

            if candidate.get("period"):
                existing["period"] = candidate["period"]
        else:
            combined.append(candidate)

    # The downstream ranking/writer still uses the historical key. Never let
    # that key silently overwrite distinct projects or competing subtitles.
    seen = set()
    for candidate in combined:
        key = _normalise_project_key(candidate['title'])
        if key in seen:
            raise ValueError('Ambiguous project titles share a ranking key: '
                             + candidate['title'] + '. Use distinct project names before generation.')
        seen.add(key)
        candidate.pop('project_id', None)  # Preserve existing output schema.
    return sorted(combined, key=lambda candidate: candidate.get('title', '').lower())


# ---------------------------------------------------------------------------
# Canonical-bullet preparation
# ---------------------------------------------------------------------------


def _candidate_canonical_bullets(candidate: dict[str, Any]) -> dict[str, list[str]]:
    """V2.7 writer contract: only Python-allocated source-owned bullets."""
    selected = candidate.get("_phase9f_v27_allocated_bullets")
    if selected is None:
        selected = [row["text"] for row in source_bullet_records(candidate)]
    approved = _clean_string_list(selected)
    if any(not bullet_sources(candidate, text) for text in approved):
        raise ValueError("Writer bullet not present in either approved source")
    return {
        "preferred_canonical_bullets": list(approved),
        "alternate_resume_bullets": [],
        "all_approved_source_bullets": list(approved),
    }



def _prepare_selected_candidate_for_writer(
    candidate: dict[str, Any],
    ranking_row: dict[str, Any],
) -> dict[str, Any]:
    """Create a compact, evidence-rich record for the bullet-writing call."""
    canonical = _candidate_canonical_bullets(candidate)

    return {
        "title": candidate.get("title", ""),
        "subtitle": candidate.get("subtitle", ""),
        "display_title": candidate.get("display_title", ""),
        "resume_header_tools": list(candidate.get("resume_header_tools") or []),
        "resume_header_context": list(candidate.get("resume_header_context") or []),
        "canonical_tools": list(candidate.get("canonical_tools") or []),
        "period": candidate.get("period", ""),
        "source": _candidate_source(candidate),
        "currently_in_resume": bool(candidate.get("currently_in_resume")),
        "in_evidence_library": bool(candidate.get("in_evidence_library")),
        "matched_jd_requirements": ranking_row.get("matched_jd_requirements", []),
        "transferable_jd_requirements": ranking_row.get(
            "transferable_jd_requirements", []
        ),
        "ranking_reason": ranking_row.get("reason", ""),
        **canonical,
        "evidence_library_evidence": candidate.get("evidence_library_evidence"),
    }


# ---------------------------------------------------------------------------
# Stage 1: AI analysis, Python scoring, sorting, and selection
# ---------------------------------------------------------------------------

def _find_missing_scoring_candidates(
    *,
    scoring_result: dict[str, Any],
    project_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Return candidates omitted from the AI scoring response.
    """
    returned_keys = {
        _normalise_project_key(row.get("title", ""))
        for row in scoring_result.get(
            "candidate_project_scores",
            [],
        )
        if isinstance(row, dict)
        and _normalise_project_key(row.get("title", ""))
    }

    return [
        candidate
        for candidate in project_candidates
        if _normalise_project_key(
            candidate.get("title", "")
        )
        not in returned_keys
    ]


def _build_complete_ranked_rows(
    *,
    scoring_result: dict[str, Any],
    project_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Recalculate every score in Python and return a complete deterministic ranking.

    Unknown AI rows are ignored. Missing candidate rows are added with zero scores so
    every candidate remains visible for debugging.
    """
    candidates_by_key = {
        _normalise_project_key(candidate.get("title", "")): candidate
        for candidate in project_candidates
        if _normalise_project_key(candidate.get("title", ""))
    }

    ai_rows_by_key: dict[str, dict[str, Any]] = {}

    for raw_row in scoring_result.get("candidate_project_scores", []) or []:
        if not isinstance(raw_row, dict):
            continue

        key = _normalise_project_key(raw_row.get("title", ""))
        if key and key in candidates_by_key and key not in ai_rows_by_key:
            ai_rows_by_key[key] = raw_row

    ranking_rows: list[dict[str, Any]] = []

    for key, candidate in candidates_by_key.items():
        raw_row = ai_rows_by_key.get(key, {})

        component_row = {
            "must_have_match_score": _safe_component_score(
                raw_row.get("must_have_match_score", 0)
            ),
            "responsibility_match_score": _safe_component_score(
                raw_row.get("responsibility_match_score", 0)
            ),
            "tool_domain_match_score": _safe_component_score(
                raw_row.get("tool_domain_match_score", 0)
            ),
            "evidence_strength_score": _safe_component_score(
                raw_row.get("evidence_strength_score", 0)
            ),
            "impact_scope_score": _safe_component_score(
                raw_row.get("impact_scope_score", 0)
            ),
        }

        matched = _clean_string_list(raw_row.get("matched_jd_requirements", []))
        transferable = _clean_string_list(
            raw_row.get("transferable_jd_requirements", [])
        )
        matched_lower = {item.lower() for item in matched}
        transferable = [
            item for item in transferable if item.lower() not in matched_lower
        ]

        # row = {
        #     "title": candidate.get("title", ""),
        #     "display_title": candidate.get("display_title")
        #     or candidate.get("title", ""),
        #     "source": _candidate_source(candidate),
        #     "currently_in_resume": bool(candidate.get("currently_in_resume")),
        #     "in_evidence_library": bool(candidate.get("in_evidence_library")),
        #     "matched_jd_requirements": matched,
        #     "transferable_jd_requirements": transferable,
        #     **component_row,
        #     "relevance_score": _calculate_relevance_score(component_row),
        #     "reason": str(raw_row.get("reason", "")).strip()
        #     or "The scoring response did not provide a project-specific reason.",
        # }
        # row["final_score"] = _calculate_project_final_score(row)
        row = {
            "title": candidate.get("title", ""),
            "display_title": (
                candidate.get("display_title")
                or candidate.get("title", "")
            ),
            "source": _candidate_source(candidate),
            "currently_in_resume": bool(
                candidate.get("currently_in_resume")
            ),
            "in_evidence_library": bool(
                candidate.get("in_evidence_library")
            ),
            "matched_jd_requirements": matched,
            "transferable_jd_requirements": transferable,
            "requirement_matches": (
                raw_row.get("requirement_matches", [])
                if isinstance(raw_row.get("requirement_matches", []), list)
                else []
            ),
            **component_row,
            "reason": (
                str(raw_row.get("reason", "")).strip()
                or (
                    "The scoring response did not provide "
                    "a project-specific reason."
                )
            ),
        }

        # Calculate these only after the complete row contains
        # both component scores and requirement-match lists.
        row["relevance_score"] = _calculate_relevance_score(row)
        row["final_score"] = _calculate_project_final_score(row)

        ranking_rows.append(row)

    ranking_rows.sort(
        key=lambda item: (
            item.get("final_score", 0),
            len(
                item.get(
                    "matched_jd_requirements",
                    [],
                )
                or []
            ),
            len(
                item.get(
                    "transferable_jd_requirements",
                    [],
                )
                or []
            ),
            item.get("must_have_match_score", 0),
            item.get("responsibility_match_score", 0),
            item.get("tool_domain_match_score", 0),
            item.get("evidence_strength_score", 0),
            item.get("impact_scope_score", 0),
        ),
        reverse=True,
    )

    return ranking_rows






def _resolve_selected_project_count(
    *,
    scoring_result: dict[str, Any],
    ranked_rows: list[dict[str, Any]],
    max_projects: int,
) -> int:
    """
    Always select the configured number of projects when enough
    candidates are available.

    The AI evaluates project relevance, but Python controls the
    exact number selected.
    """
    if not ranked_rows:
        return 0

    return min(
        max_projects,
        len(ranked_rows),
    )


def _select_candidates_from_ranking(
    *,
    ranked_rows: list[dict[str, Any]],
    project_candidates: list[dict[str, Any]],
    selected_count: int,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return exact candidate/ranking pairs for the Python-selected top rows."""
    candidates_by_key = {
        _normalise_project_key(candidate.get("title", "")): candidate
        for candidate in project_candidates
        if _normalise_project_key(candidate.get("title", ""))
    }

    selected: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for ranking_row in ranked_rows[:selected_count]:
        key = _normalise_project_key(ranking_row.get("title", ""))
        candidate = candidates_by_key.get(key)
        if candidate:
            selected.append((candidate, ranking_row))

    return selected


# ---------------------------------------------------------------------------
# Stage 2: bullet writing and deterministic result assembly
# ---------------------------------------------------------------------------


def _normalise_writer_plans(writer_result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index valid writer plans by normalised project title."""
    plans: dict[str, dict[str, Any]] = {}

    for plan in writer_result.get("project_bullet_plans", []) or []:
        if not isinstance(plan, dict):
            continue

        key = _normalise_project_key(plan.get("title", ""))
        if key and key not in plans:
            plans[key] = plan

    return plans


def _filter_selected_blueprints(
    requested: Any,
    approved_source_bullets: list[str],
) -> list[str]:
    """Keep only blueprint bullets that actually came from supplied evidence."""
    approved_by_key = {
        " ".join(bullet.lower().split()): bullet for bullet in approved_source_bullets
    }
    selected: list[str] = []

    for bullet in _clean_string_list(requested):
        key = " ".join(bullet.lower().split())
        approved = approved_by_key.get(key)
        if approved and approved not in selected:
            selected.append(approved)

    return selected


def _total_word_count(values: list[str]) -> int:
    """Return the total word count across a list of strings."""
    return sum(
        len(str(value).split())
        for value in values
    )


_COMPACT_ACTION_VERBS = {
    "applied",
    "automated",
    "built",
    "collaborated",
    "configured",
    "containerised",
    "containerized",
    "contributed",
    "created",
    "deployed",
    "designed",
    "developed",
    "engineered",
    "implemented",
    "integrated",
    "led",
    "managed",
    "optimised",
    "optimized",
    "scripted",
    "secured",
    "tested",
    "validated",
}


def _compact_bullets_are_quality_preserving(
    full_bullets: list[str],
    compact_bullets: list[str],
) -> bool:
    """
    Accept compact bullets only when they save words without
    dropping bullet-level evidence or becoming weak fragments.
    """
    if not full_bullets or not compact_bullets:
        return False

    # Keep a one-to-one relationship. Python handles complete-bullet
    # deletion later, after the compact rendering attempt.
    if len(compact_bullets) != len(full_bullets):
        return False

    full_word_count = _total_word_count(full_bullets)
    compact_word_count = _total_word_count(compact_bullets)

    if full_word_count <= 0:
        return False

    if compact_word_count >= full_word_count:
        return False

    # Reject excessive compression that is likely to remove CAR meaning.
    if compact_word_count / full_word_count < 0.65:
        return False

    for bullet in compact_bullets:
        cleaned = str(bullet or "").strip()
        words = cleaned.split()

        if not 10 <= len(words) <= 24:
            return False

        first_word = re.sub(
            r"[^a-z]+",
            "",
            words[0].lower(),
        )

        if first_word not in _COMPACT_ACTION_VERBS:
            return False

        if cleaned[-1:] not in {".", ";", ":"}:
            return False

    return True


def _build_project_from_writer_plan(
    *,
    candidate: dict[str, Any],
    ranking_row: dict[str, Any],
    writer_plan: dict[str, Any] | None,
    max_bullets_per_project: int,
) -> dict[str, Any]:
    """
    Build one complete recommended-project record.

    Python owns the project identity and ranking metadata. The AI contributes only
    the selected/rephrased bullet wording.
    """
    canonical = _candidate_canonical_bullets(candidate)
    approved_bullets = canonical["all_approved_source_bullets"]
    plan = writer_plan or {}

    selected_blueprints = _filter_selected_blueprints(
        plan.get("selected_blueprint_bullets", []),
        approved_bullets,
    )

    if not selected_blueprints:
        selected_blueprints = approved_bullets[:max_bullets_per_project]

    selected_blueprints = selected_blueprints[:max_bullets_per_project]

    draft_bullets = _clean_string_list(plan.get("draft_bullets", []))[
        :max_bullets_per_project
    ]
    rewritten_bullets = _clean_string_list(plan.get("rewritten_bullets", []))[
        :max_bullets_per_project
    ]
    rewrite_reason = str(plan.get("rewrite_reason", "")).strip()

    # When the AI changes canonical wording without explaining why, preserve the
    # exact approved bullets instead of silently accepting an unexplained rewrite.
    if draft_bullets and selected_blueprints:
        exact_blueprint_set = {
            " ".join(item.lower().split()) for item in selected_blueprints
        }
        contains_changed_wording = any(
            " ".join(item.lower().split()) not in exact_blueprint_set
            for item in draft_bullets
        )

        if contains_changed_wording and not rewrite_reason:
            draft_bullets = list(selected_blueprints)
            rewritten_bullets = []

    if not draft_bullets:
        draft_bullets = list(selected_blueprints)
    # Selected Base bullets are user-authored evidence, not permission for an
    # AI to invent a stronger version. All bullets stay exact in a mixed slate.
    if any("base" in bullet_sources(candidate, bullet) for bullet in selected_blueprints):
        draft_bullets = list(selected_blueprints)
        rewritten_bullets = []
        rewrite_reason = "V2.7 exact source wording preserved for mixed Base/Library selection."

    # A project may have descriptive evidence but no pre-existing bullet. In that
    # case the writer can create a truthful bullet. Keep that result only when a
    # reason is supplied; otherwise leave the project with no generated bullet and
    # surface the issue in notes later.
    if not draft_bullets and rewrite_reason:
        draft_bullets = _clean_string_list(plan.get("draft_bullets", []))[
            :max_bullets_per_project
        ]

    if draft_bullets and not selected_blueprints and not rewrite_reason:
        rewrite_reason = (
            "No canonical bullet was available; the final wording was synthesised "
            "from the supplied project evidence."
        )

    compact_bullets = _clean_string_list(
        plan.get("compact_bullets", [])
    )[:max_bullets_per_project]

    if not _compact_bullets_are_quality_preserving(
        draft_bullets,
        compact_bullets,
    ):
        compact_bullets = []
    if any("base" in bullet_sources(candidate, bullet) for bullet in selected_blueprints):
        # No unchecked model-derived compaction of user-authored Base evidence.
        compact_bullets = []

    space_action = "single_bullet" if len(draft_bullets) <= 1 else "keep_full"
    bullet_evidence_priorities = build_bullet_evidence_priorities(
        bullets=draft_bullets,
        ranking_row=ranking_row,
    )

    return {
        "title": candidate.get("title", ""),
        "subtitle": candidate.get("subtitle", ""),
        "display_title": candidate.get("display_title")
        or candidate.get("title", ""),
        "resume_header_tools": list(candidate.get("resume_header_tools") or []),
        "resume_header_context": list(candidate.get("resume_header_context") or []),
        "canonical_tools": list(candidate.get("canonical_tools") or []),
        "period": candidate.get("period", ""),
        "source": _candidate_source(candidate),
        "action": _candidate_action(candidate),
        "priority": _priority_from_ranking_row(ranking_row),
        "space_action": space_action,
        "matched_jd_requirements": ranking_row.get(
            "matched_jd_requirements", []
        ),
        "transferable_jd_requirements": ranking_row.get(
            "transferable_jd_requirements", []
        ),
        "why_relevant": ranking_row.get("reason", ""),
        "selected_blueprint_bullets": selected_blueprints,
        "bullet_source_policy_version": COMBINED_BULLET_POLICY_VERSION,
        "selected_bullet_sources": [
            bullet_sources(candidate, bullet) for bullet in selected_blueprints
        ],
        "rewritten_bullets": rewritten_bullets,
        "rewrite_reason": rewrite_reason,
        "draft_bullets": draft_bullets,
        "compact_bullets": compact_bullets,
        "project_fit_score": ranking_row.get("final_score", 0),
        "project_id": ranking_row.get("project_id", ""),
        "requirement_matches": ranking_row.get("requirement_matches", []),
        **({"qualification_first_scope_sha256": ranking_row["qualification_first_scope_sha256"]}
           if ranking_row.get("qualification_first_scope_sha256") else {}),
        "project_relevance": deepcopy(
            ranking_row.get("project_relevance", {}) or {}
        ),
        "bullet_evidence_priorities": bullet_evidence_priorities,
        "protected_bullet_indexes": [
            item["bullet_index"]
            for item in bullet_evidence_priorities
            if item.get("protect_during_fitting")
        ],
    }


def _build_projects_to_remove(
    *,
    project_candidates: list[dict[str, Any]],
    ranked_rows: list[dict[str, Any]],
    selected_keys: set[str],
) -> list[dict[str, str]]:
    """List current-resume projects that Python did not select."""
    rank_by_key = {
        _normalise_project_key(row.get("title", "")): (index, row)
        for index, row in enumerate(ranked_rows, start=1)
    }
    removed: list[dict[str, str]] = []

    for candidate in project_candidates:
        key = _normalise_project_key(candidate.get("title", ""))

        if not candidate.get("currently_in_resume") or key in selected_keys:
            continue

        rank_number, row = rank_by_key.get(key, (None, {}))
        rank_text = f"ranked #{rank_number}" if rank_number is not None else "not ranked"
        removed.append(
            {
                "title": candidate.get("display_title")
                or candidate.get("title", "Untitled Project"),
                "reason": (
                    f"Not selected by the Python top-project step ({rank_text}, "
                    f"fit score {row.get('final_score', 0)}/100). "
                    "Higher-ranked projects were more relevant to the target JD."
                ),
            }
        )

    return removed


def _sort_recommended_projects_latest_first(
    result: dict[str, Any],
) -> dict[str, Any]:
    """Sort final display by latest period without changing selected membership."""
    result["recommended_projects"] = sorted(
        result.get("recommended_projects", []),
        key=lambda project: period_sort_value(project.get("period", "")),
        reverse=True,
    )
    return result

# ---------------------------------------------------------------------------
# Warning-only bullet quality validation
# ---------------------------------------------------------------------------


def _normalise_bullet_for_validation(value: Any) -> str:
    """Normalise bullet text for duplicate checks."""
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        str(value or "").lower(),
    ).strip()


def _starts_with_strong_action(value: str) -> bool:
    """Check whether a bullet begins with a common strong action verb."""
    first_word = (
        str(value or "")
        .strip()
        .lower()
        .split(" ", 1)[0]
    )

    return first_word in {
        "built",
        "created",
        "developed",
        "designed",
        "implemented",
        "integrated",
        "deployed",
        "automated",
        "engineered",
        "configured",
        "containerised",
        "containerized",
        "scripted",
        "validated",
        "tested",
        "optimised",
        "optimized",
        "analysed",
        "analyzed",
        "managed",
    }


def _validate_project_bullets(
    project: dict[str, Any],
) -> list[dict[str, str]]:
    """
    Return quality warnings without modifying project bullets.
    """
    title = str(
        project.get("display_title")
        or project.get("title")
        or "Untitled Project"
    )

    raw_bullets = (
        project.get("draft_bullets", [])
        or []
    )

    warnings: list[dict[str, str]] = []

    if not raw_bullets:
        return [
            {
                "project": title,
                "code": "no_bullets",
                "message": (
                    "No usable full project bullets were generated."
                ),
            }
        ]

    seen: set[str] = set()
    cleaned_bullets: list[str] = []

    for index, raw_bullet in enumerate(
        raw_bullets,
        start=1,
    ):
        bullet = str(raw_bullet or "").strip()
        cleaned_bullets.append(bullet)

        if not bullet:
            warnings.append(
                {
                    "project": title,
                    "code": "empty_bullet",
                    "message": f"Bullet {index} is empty.",
                }
            )
            continue

        normalised = _normalise_bullet_for_validation(
            bullet
        )

        if normalised in seen:
            warnings.append(
                {
                    "project": title,
                    "code": "duplicate_bullet",
                    "message": (
                        f"Bullet {index} duplicates "
                        "another bullet."
                    ),
                }
            )

        seen.add(normalised)

        word_count = len(bullet.split())

        if word_count < 8:
            warnings.append(
                {
                    "project": title,
                    "code": "very_short_bullet",
                    "message": (
                        f"Bullet {index} is very short "
                        f"({word_count} words)."
                    ),
                }
            )

        elif word_count > 30:
            warnings.append(
                {
                    "project": title,
                    "code": "very_long_bullet",
                    "message": (
                        f"Bullet {index} is long "
                        f"({word_count} words) and may wrap."
                    ),
                }
            )

        if bullet[-1:] not in {".", ";", ":"}:
            warnings.append(
                {
                    "project": title,
                    "code": "missing_terminal_punctuation",
                    "message": (
                        f"Bullet {index} has no "
                        "terminal punctuation."
                    ),
                }
            )

    if len(cleaned_bullets) >= 2:
        first_bullet = cleaned_bullets[0].lower()

        later_has_strong_action = any(
            _starts_with_strong_action(bullet)
            for bullet in cleaned_bullets[1:]
        )

        weak_first_prefixes = (
            "assisted ",
            "helped ",
            "worked on ",
            "participated ",
            "set up ",
            "supported ",
        )

        if (
            first_bullet.startswith(
                weak_first_prefixes
            )
            and later_has_strong_action
        ):
            warnings.append(
                {
                    "project": title,
                    "code": "weak_first_bullet",
                    "message": (
                        "The first bullet appears weaker "
                        "than a later implementation bullet; "
                        "consider reordering the canonical evidence."
                    ),
                }
            )

    compact_bullets = _clean_string_list(
        project.get("compact_bullets", [])
    )

    non_empty_full_bullets = [
        bullet
        for bullet in cleaned_bullets
        if bullet
    ]

    if compact_bullets:
        if len(compact_bullets) != len(non_empty_full_bullets):
            warnings.append(
                {
                    "project": title,
                    "code": "compact_count_mismatch",
                    "message": (
                        "Compact bullets must preserve a one-to-one "
                        "relationship with the full bullets."
                    ),
                }
            )

        full_word_count = _total_word_count(
            non_empty_full_bullets
        )
        compact_word_count = _total_word_count(
            compact_bullets
        )

        if compact_word_count >= full_word_count:
            warnings.append(
                {
                    "project": title,
                    "code": "compact_not_shorter",
                    "message": (
                        "Compact bullets are not shorter "
                        "than the full bullets."
                    ),
                }
            )

        elif (
            full_word_count > 0
            and compact_word_count / full_word_count < 0.65
        ):
            warnings.append(
                {
                    "project": title,
                    "code": "compact_overcompressed",
                    "message": (
                        "Compact bullets may have removed too much "
                        "context, action, or result detail."
                    ),
                }
            )

        for index, compact_bullet in enumerate(
            compact_bullets,
            start=1,
        ):
            compact_word_total = len(
                compact_bullet.split()
            )

            if compact_word_total < 10:
                warnings.append(
                    {
                        "project": title,
                        "code": "compact_too_short",
                        "message": (
                            f"Compact bullet {index} is too short "
                            f"({compact_word_total} words)."
                        ),
                    }
                )

    return warnings



def _build_project_scoring_user_prompt(
    *,
    max_projects: int,
    raw_jd_text: str,
    jd_profile: dict[str, Any],
    stable_analysis: dict[str, Any],
    project_candidates: list[dict[str, Any]],
    keyword_match: dict[str, Any] | None,
    bounded_single_candidate: bool,
) -> str:
    """Build the Stage 1 project-scoring prompt for one candidate scope."""
    if bounded_single_candidate:
        candidate_instruction = (
            "- This is a bounded per-project scoring call containing exactly one "
            "candidate.\n"
            "- Return exactly one candidate_project_scores row for that supplied "
            "candidate.\n"
            "- Return unsupported_jd_skills as an empty list; a project-level "
            "negative must not be treated as a global unsupported-skill result."
        )
    else:
        candidate_instruction = (
            "- Include every candidate exactly once in candidate_project_scores."
        )

    return f"""
MAXIMUM PROJECTS:
{max_projects}

RAW TARGET JOB DESCRIPTION:
{raw_jd_text}

EXTRACTED TARGET JOB DESCRIPTION PROFILE:
{json.dumps(jd_profile, indent=2, ensure_ascii=False)}

PHASE 6A.1C CANONICAL REQUIREMENTS:
{json.dumps(stable_analysis.get("canonical_requirements", []), indent=2, ensure_ascii=False)}

COMBINED PROJECT CANDIDATE POOL:
{json.dumps(project_candidates, indent=2, ensure_ascii=False)}

CURRENT RESUME-JD KEYWORD ANALYSIS (context only):
{json.dumps(keyword_match or {}, indent=2, ensure_ascii=False)}

IMPORTANT:
- Evaluate both the raw JD and the extracted JD profile.
- The raw JD can recover relevant requirements omitted from the profile.
- The keyword analysis describes the current resume, not necessarily the
  Evidence Library.
- Award project points only when the candidate's own evidence supports
  the requirement.
{candidate_instruction}
- Use exact requirement_id values from PHASE 6A.1C CANONICAL REQUIREMENTS.
- Do not invent requirement IDs.
- Component scores are diagnostic only; Python owns final scoring and selection.
"""


def _score_project_candidates(
    *,
    project_candidates: list[dict[str, Any]],
    max_projects: int,
    raw_jd_text: str,
    jd_profile: dict[str, Any],
    stable_analysis: dict[str, Any],
    keyword_match: dict[str, Any] | None,
    bullet_allocation_mode: str,
    model: str | None,
) -> dict[str, Any]:
    """
    Run Stage 1 project scoring.

    All-canonical mode uses one bounded request per candidate so a large
    Evidence Library cannot force every project's evidence through one
    reasoning-heavy request. Python still owns cross-project ranking and
    final selection after the rows are combined.
    """
    if bullet_allocation_mode != "all_canonical_before_fitting":
        scoring_user_prompt = _build_project_scoring_user_prompt(
            max_projects=max_projects,
            raw_jd_text=raw_jd_text,
            jd_profile=jd_profile,
            stable_analysis=stable_analysis,
            project_candidates=project_candidates,
            keyword_match=keyword_match,
            bounded_single_candidate=False,
        )
        return ask_json(
            PROJECT_CANDIDATE_SCORING_PROMPT,
            scoring_user_prompt,
            temperature=0.0,
            max_tokens=4200,
            model=model,
        )

    combined_rows: list[dict[str, Any]] = []
    combined_notes: list[str] = []

    for candidate in project_candidates:
        scoring_user_prompt = _build_project_scoring_user_prompt(
            max_projects=max_projects,
            raw_jd_text=raw_jd_text,
            jd_profile=jd_profile,
            stable_analysis=stable_analysis,
            project_candidates=[candidate],
            keyword_match=keyword_match,
            bounded_single_candidate=True,
        )
        candidate_result = ask_json(
            PROJECT_CANDIDATE_SCORING_PROMPT,
            scoring_user_prompt,
            temperature=0.0,
            max_tokens=2200,
            model=model,
        )

        rows = candidate_result.get("candidate_project_scores", [])
        if isinstance(rows, list):
            combined_rows.extend(
                row for row in rows if isinstance(row, dict)
            )

        combined_notes.extend(
            _clean_string_list(candidate_result.get("notes_for_user", []))
        )

    return {
        "candidate_project_scores": combined_rows,
        "recommended_project_count": min(
            max_projects,
            len(project_candidates),
        ),
        "project_count_reason": (
            "Python owns the final project count. Stage 1 scoring used bounded "
            "per-project requests before deterministic cross-project ranking."
        ),
        "unsupported_jd_skills": [],
        "notes_for_user": _clean_string_list(combined_notes),
    }



# ---------------------------------------------------------------------------
# Public orchestration function
# ---------------------------------------------------------------------------


def tailor_projects_section(
    *,
    resume_profile: dict[str, Any],
    jd_profile: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    max_projects: int = 3,
    max_bullets_per_project: int = 2,
    bullet_allocation_mode: str = "adaptive",
    keyword_match: dict[str, Any] | None = None,
    raw_jd_text: str = "",
    stable_analysis: dict[str, Any] | None = None,
    low_confidence_project_override_ids: list[str] | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """
    Generate a tailored Projects section using the Option B two-stage pipeline.

    The public return shape remains compatible with the existing Streamlit and
    DOCX-generation code.
    """
    if not resume_profile:
        raise ValueError("Missing resume profile. Analyze a resume first.")

    if not jd_profile:
        raise ValueError("Missing job description profile. Analyze a job description first.")

    stable_analysis = stable_analysis or {}
    if not stable_analysis.get("canonical_requirements"):
        raise ValueError(
            "Phase 6B.1 requires the Phase 6A.1C stable analysis. "
            "Analyze the resume again before generating Projects."
        )

    project_candidates = build_project_candidate_pool(
        resume_profile=resume_profile,
        evidence_items=evidence_items,
    )

    if not project_candidates:
        raise ValueError(
            "No project candidates were found in the resume profile or Evidence Library."
        )

    scoring_result = _score_project_candidates(
        project_candidates=project_candidates,
        max_projects=max_projects,
        raw_jd_text=raw_jd_text,
        jd_profile=jd_profile,
        stable_analysis=stable_analysis,
        keyword_match=keyword_match,
        bullet_allocation_mode=bullet_allocation_mode,
        model=model,
    )

    # Check whether the scoring AI returned one row for every
    # project in the combined candidate pool.
    missing_candidates = _find_missing_scoring_candidates(
        scoring_result=scoring_result,
        project_candidates=project_candidates,
    )

    if (
        missing_candidates
        and bullet_allocation_mode == "all_canonical_before_fitting"
    ):
        retry_result = _score_project_candidates(
            project_candidates=missing_candidates,
            max_projects=max_projects,
            raw_jd_text=raw_jd_text,
            jd_profile=jd_profile,
            stable_analysis=stable_analysis,
            keyword_match=keyword_match,
            bullet_allocation_mode=bullet_allocation_mode,
            model=model,
        )
        scoring_result.setdefault(
            "candidate_project_scores",
            [],
        ).extend(
            retry_result.get(
                "candidate_project_scores",
                [],
            )
            or []
        )
        scoring_result.setdefault(
            "notes_for_user",
            [],
        ).extend(
            retry_result.get(
                "notes_for_user",
                [],
            )
            or []
        )

        missing_candidates = _find_missing_scoring_candidates(
            scoring_result=scoring_result,
            project_candidates=project_candidates,
        )

        if missing_candidates:
            missing_titles = [
                candidate.get("display_title")
                or candidate.get("title")
                or "Untitled Project"
                for candidate in missing_candidates
            ]
            raise RuntimeError(
                "Project scoring remained incomplete after one bounded "
                "per-project retry. "
                f"Missing projects: {missing_titles}"
            )

    # Make one bounded retry for omitted projects only.
    if missing_candidates:
        retry_user_prompt = f"""
The previous response omitted some required candidates.

SCORE ONLY THESE MISSING PROJECT CANDIDATES:
{json.dumps(missing_candidates, indent=2, ensure_ascii=False)}

RAW TARGET JOB DESCRIPTION:
{raw_jd_text}

EXTRACTED TARGET JOB DESCRIPTION PROFILE:
{json.dumps(jd_profile, indent=2, ensure_ascii=False)}

PHASE 6A.1C CANONICAL REQUIREMENTS:
{json.dumps(stable_analysis.get("canonical_requirements", []), indent=2, ensure_ascii=False)}

IMPORTANT:
- Evaluate both the raw JD and the extracted JD profile.
- Return exactly one candidate_project_scores row for every
  supplied missing candidate.
- Do not return projects that are not listed above.
- Use the same 0-5 component scoring rubric.
"""

        retry_result = ask_json(
            PROJECT_CANDIDATE_SCORING_PROMPT,
            retry_user_prompt,
            temperature=0.0,
            max_tokens=2200,
            model=model,
        )

        scoring_result.setdefault(
            "candidate_project_scores",
            [],
        ).extend(
            retry_result.get(
                "candidate_project_scores",
                [],
            )
            or []
        )

        # Validate the combined first and retry responses.
        missing_candidates = _find_missing_scoring_candidates(
            scoring_result=scoring_result,
            project_candidates=project_candidates,
        )

        if missing_candidates:
            missing_titles = [
                candidate.get("display_title")
                or candidate.get("title")
                or "Untitled Project"
                for candidate in missing_candidates
            ]

            raise RuntimeError(
                "Project scoring remained incomplete after one retry. "
                f"Missing projects: {missing_titles}"
            )

    # Build the ranking only after every project has been scored.
    ranked_rows = _build_complete_ranked_rows(
        scoring_result=scoring_result,
        project_candidates=project_candidates,
    )
    (
        ranked_rows,
        deterministic_rule_debug,
    ) = apply_deterministic_evidence_floors(
        ranked_rows=ranked_rows,
        project_candidates=project_candidates,
        jd_profile=jd_profile,
        raw_jd_text=raw_jd_text,
    )

    ranked_rows, phase6b_ranking_debug = rank_projects_deterministically(
        ranked_rows=ranked_rows,
        project_candidates=project_candidates,
        stable_analysis=stable_analysis,
    )



    selected_count = _resolve_selected_project_count(
        scoring_result=scoring_result,
        ranked_rows=ranked_rows,
        max_projects=max_projects,
    )

    competition_trace: list[dict[str, Any]] = []
    ranked_rows, complementary_selection_debug = (
        select_complementary_projects(
            ranked_rows=ranked_rows,
            selected_count=selected_count,
            competition_trace=competition_trace,
        )
    )
    (
        ranked_rows,
        low_confidence_selection,
    ) = apply_low_confidence_project_override(
        ranked_rows=ranked_rows,
        selected_count=selected_count,
        override_project_ids=(
            low_confidence_project_override_ids
            or []
        ),
    )

    selected_pairs = _select_candidates_from_ranking(
        ranked_rows=ranked_rows,
        project_candidates=project_candidates,
        selected_count=selected_count,
    )

    bullet_allocation = (
        build_deterministic_bullet_allocation(
            selected_pairs=selected_pairs,
            max_bullets_per_project=(
                max_bullets_per_project
            ),
            allocation_mode=bullet_allocation_mode,
        )
    )
    selected_pairs = (
        apply_bullet_allocation_to_selected_pairs(
            selected_pairs=selected_pairs,
            allocation=bullet_allocation,
        )
    )

    writer_bullet_ceiling = max(
        max(1, int(max_bullets_per_project)),
        max(
            (
                int(
                    plan.get(
                        "allocated_bullet_count",
                        0,
                    )
                    or 0
                )
                for plan in (
                    bullet_allocation.get("projects", [])
                    or []
                )
                if isinstance(plan, dict)
            ),
            default=1,
        ),
    )
    writer_max_tokens = (
        4800
        if bullet_allocation.get("allocation_mode")
        == "all_canonical_before_fitting"
        else 3200
    )

    selected_writer_candidates = []
    for candidate, ranking_row in selected_pairs:
        writer_candidate = (
            _prepare_selected_candidate_for_writer(
                candidate,
                ranking_row,
            )
        )
        allocation_plan = candidate.get(
            "_phase6b2_bullet_allocation",
            {},
        )
        writer_candidate.update(
            {
                "allocated_bullet_count": (
                    allocation_plan.get(
                        "allocated_bullet_count",
                        1,
                    )
                ),
                "allocated_blueprint_bullets": (
                    allocation_plan.get(
                        "allocated_blueprint_bullets",
                        [],
                    )
                ),
                "allocated_bullet_ids": (
                    allocation_plan.get(
                        "allocated_bullet_ids",
                        [],
                    )
                ),
                "bullet_allocation_version": (
                    bullet_allocation.get("allocation_version", BULLET_ALLOCATION_VERSION)
                ),
                "bullet_allocation_mode": (
                    bullet_allocation.get("allocation_mode")
                ),
            }
        )
        selected_writer_candidates.append(
            writer_candidate
        )

    writing_user_prompt = f"""
MAXIMUM BULLETS PER PROJECT:
{writer_bullet_ceiling}

PHASE 6B.2 DETERMINISTIC BULLET ALLOCATION:
{json.dumps(bullet_allocation, indent=2, ensure_ascii=False)}

PYTHON-SELECTED PROJECT CANDIDATES:
{json.dumps(selected_writer_candidates, indent=2, ensure_ascii=False)}

TARGET JOB DESCRIPTION PROFILE:
{json.dumps(jd_profile, indent=2, ensure_ascii=False)}

IMPORTANT:
- Return one project_bullet_plans row for each supplied selected candidate.
- Do not return any project not present in PYTHON-SELECTED PROJECT CANDIDATES.
- Use each project's allocated_blueprint_bullets in the supplied order.
- Return exactly allocated_bullet_count draft bullets for each project.
- Preserve canonical bullets unless a specific allowed rewrite reason applies.
"""

    writer_result = ask_json(
        PROJECT_BULLET_WRITING_PROMPT,
        writing_user_prompt,
        temperature=0.0,
        max_tokens=writer_max_tokens,
        model=model,
    )

    writer_plans = _normalise_writer_plans(writer_result)
    recommended_projects: list[dict[str, Any]] = []

    for candidate, ranking_row in selected_pairs:
        key = _normalise_project_key(
            candidate.get("title", "")
        )
        allocation_plan = candidate.get(
            "_phase6b2_bullet_allocation",
            {},
        )
        enforced_writer_plan = (
            enforce_writer_plan_allocation(
                writer_plan=writer_plans.get(
                    key
                ),
                allocation_plan=(
                    allocation_plan
                ),
            )
        )
        project = _build_project_from_writer_plan(
            candidate=candidate,
            ranking_row=ranking_row,
            writer_plan=enforced_writer_plan,
            max_bullets_per_project=(
                writer_bullet_ceiling
            ),
        )
        project[
            "bullet_allocation_version"
        ] = bullet_allocation.get("allocation_version", BULLET_ALLOCATION_VERSION)
        project[
            "allocated_bullet_count"
        ] = allocation_plan.get(
            "allocated_bullet_count",
            len(
                project.get(
                    "draft_bullets",
                    [],
                )
            ),
        )
        project[
            "allocated_bullet_ids"
        ] = allocation_plan.get(
            "allocated_bullet_ids",
            [],
        )
        project["bullet_decision_receipts"] = deepcopy(
            allocation_plan.get("bullet_decision_receipts", [])
        )
        if allocation_plan.get("same_work_groups_b249a"):
            project["same_work_groups_b249a"] = deepcopy(allocation_plan["same_work_groups_b249a"])
        recommended_projects.append(project)

    selected_keys = {
        _normalise_project_key(project.get("title", ""))
        for project in recommended_projects
    }

    for index, row in enumerate(ranked_rows):
        if index < selected_count:
            row["recommendation"] = "include"
        elif row.get("final_score", 0) > 0:
            row["recommendation"] = "deprioritize"
        else:
            row["recommendation"] = "exclude"

    notes = _clean_string_list(scoring_result.get("notes_for_user", []))
    notes.extend(_clean_string_list(writer_result.get("notes_for_user", [])))
    notes.append(
        f"Python selected {selected_count} project(s) using deterministic evidence "
        "families, canonical requirement IDs, complementary coverage, and stable "
        "near-tie rules."
    )
    if low_confidence_selection.get("active"):
        notes.append(
            str(low_confidence_selection.get("reason") or "")
        )
    if (
        bullet_allocation.get("allocation_mode")
        == "all_canonical_before_fitting"
    ):
        notes.append(
            "Phase 6B.2 allocated all available truthful canonical project "
            "bullets before fitting. The configured Bullet limit per project "
            "was intentionally not applied in this mode."
        )
    else:
        notes.append(
            "Phase 6B.2 allocated "
            f"{bullet_allocation.get('total_allocated_bullets', 0)} "
            "canonical project bullet(s) deterministically, with "
            f"{max_bullets_per_project} as the per-project ceiling."
        )

    missing_writer_titles = [
        candidate.get("display_title") or candidate.get("title", "")
        for candidate, _ in selected_pairs
        if _normalise_project_key(candidate.get("title", "")) not in writer_plans
    ]

    if missing_writer_titles:
        notes.append(
            "The bullet-writing response omitted these selected projects, so their "
            f"canonical bullets were used as a fallback: {missing_writer_titles}."
        )

    no_bullet_titles = [
        project.get("display_title") or project.get("title", "")
        for project in recommended_projects
        if not project.get("draft_bullets")
    ]

    if no_bullet_titles:
        notes.append(
            "No usable canonical or generated bullet was available for: "
            f"{no_bullet_titles}. Add stronger Evidence Library bullets."
        )

    bullet_validation_warnings: list[dict[str, str]] = []
    for project in recommended_projects:
        bullet_validation_warnings.extend(
            _validate_project_bullets(project)
        )


    result = {
        "project_relevance_metadata_version": (
            PROJECT_RELEVANCE_METADATA_VERSION
        ),
        "recommended_projects": recommended_projects,
        "bullet_selection_policy_version": COMBINED_BULLET_POLICY_VERSION,
        "bullet_validation_warnings": bullet_validation_warnings,
        "candidate_project_ranking": ranked_rows,
        "low_confidence_selection": low_confidence_selection,
        "deterministic_rule_debug": {
            "structural_cleanup": deterministic_rule_debug,
            "phase6b_ranking": phase6b_ranking_debug,
            "complementary_selection": complementary_selection_debug,
            "project_selection_competition": {
                "schema": "phase9f-project-selection-competition-v1",
                "jd_sha256": sha256(raw_jd_text.encode("utf-8")).hexdigest(),
                "candidate_profile_fingerprint": (phase6b_ranking_debug.get("candidate_profile") or {}).get("fingerprint"),
                "scoring_version": stable_analysis.get("scoring_version"),
                "ranking_version": phase6b_ranking_debug.get("ranking_version"),
                "steps": competition_trace,
            },
            "bullet_allocation": bullet_allocation,
        },
        "projects_to_remove_or_deprioritize": _build_projects_to_remove(
            project_candidates=project_candidates,
            ranked_rows=ranked_rows,
            selected_keys=selected_keys,
        ),
        "unsupported_jd_skills": scoring_result.get(
            "unsupported_jd_skills", []
        )
        or [],
        "one_page_fit": {},
        "notes_for_user": _clean_string_list(notes),
        "selection_debug": {
            "selection_owner": "python_deterministic_evidence_mapping",
            "ranking_version": phase6b_ranking_debug.get("ranking_version"),
            "near_tie_margin": phase6b_ranking_debug.get("near_tie_margin"),
            "evidence_mapping_version": phase6b_ranking_debug.get(
                "evidence_mapping_version"
            ),
            "candidate_profile_fingerprint": (
                phase6b_ranking_debug.get("candidate_profile", {})
                .get("fingerprint")
            ),
            "ai_requested_project_count": scoring_result.get(
                "recommended_project_count"
            ),
            "selected_project_count": selected_count,
            "low_confidence_selection": {
                "policy_version": low_confidence_selection.get(
                    "policy_version"
                ),
                "active": bool(
                    low_confidence_selection.get("active")
                ),
                "fallback_slot_count": int(
                    low_confidence_selection.get(
                        "fallback_slot_count",
                        0,
                    )
                    or 0
                ),
                "default_low_confidence_project_ids": list(
                    low_confidence_selection.get(
                        "default_low_confidence_project_ids",
                        [],
                    )
                    or []
                ),
                "selection_source": low_confidence_selection.get(
                    "selection_source"
                ),
            },
            "selected_titles_by_rank": [
                ranking_row.get("display_title") or ranking_row.get("title", "")
                for _, ranking_row in selected_pairs
            ],
            "project_count_reason": (
                "Python selected the configured project count after deterministic "
                "canonical-requirement ranking. The AI count explanation is "
                "retained only in ai_project_count_reason."
            ),
            "ai_project_count_reason": scoring_result.get(
                "project_count_reason",
                "",
            ),
        },
    }

    fit = estimate_project_section_length(
        result,
        max_projects=max_projects,
        max_total_bullets=max(
            max_projects * max_bullets_per_project,
            int(
                bullet_allocation.get(
                    "total_allocated_bullets",
                    0,
                )
                or 0
            ),
        ),
    )
    result["one_page_fit"] = {
        "risk": fit["risk"],
        "reason": fit["reason"],
        "recommended_project_count": fit["project_count"],
        "recommended_bullet_count": fit["bullet_count"],
    }

    return _sort_recommended_projects_latest_first(result)



# ---------------------------------------------------------------------------
# Existing UI warning helper
# ---------------------------------------------------------------------------


def estimate_project_section_length(
    tailored_result: dict[str, Any],
    *,
    max_projects: int = 3,
    max_total_bullets: int = 6,
    max_words_per_bullet: int = 28,
) -> dict[str, Any]:
    """Estimate page risk; the generated PDF remains the final authority."""
    projects = tailored_result.get("recommended_projects", [])
    project_count = len(projects)
    bullet_count = 0
    long_bullets = 0

    for project in projects:
        bullets = project.get("draft_bullets", []) or []
        bullet_count += len(bullets)

        for bullet in bullets:
            if len(str(bullet).split()) > max_words_per_bullet:
                long_bullets += 1

    risk = "low"
    reasons: list[str] = []

    if project_count > max_projects:
        risk = "high"
        reasons.append(
            f"{project_count} projects exceeds the configured limit of {max_projects}."
        )

    if bullet_count > max_total_bullets:
        risk = "high"
        reasons.append(
            f"{bullet_count} bullets exceeds the configured limit of "
            f"{max_total_bullets}."
        )

    if long_bullets > 0 and risk != "high":
        risk = "medium"
        reasons.append(
            f"{long_bullets} bullet(s) may wrap across additional resume lines."
        )

    if bullet_count >= 7 and risk == "low":
        risk = "medium"
        reasons.append(
            f"{bullet_count} project bullets may be difficult to fit "
            "alongside the existing experience and education sections."
        )

    if not reasons:
        reasons.append("Project and bullet counts look one-page friendly.")

    return {
        "risk": risk,
        "project_count": project_count,
        "bullet_count": bullet_count,
        "long_bullets": long_bullets,
        "reason": " ".join(reasons),
    }
