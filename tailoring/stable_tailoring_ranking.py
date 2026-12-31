"""
tailoring/stable_tailoring_ranking.py

Phase 6B.1 deterministic evidence-mapping and ranking helpers.

The language model may identify semantic links between a project and canonical
JD requirements, but Python owns all numeric scoring, ranking, near-tie
resolution, complementary project-set selection, skill priority calculation,
and stable ordering.

The helpers are intentionally domain-generic. They consume the canonical
requirements produced by Phase 6A.1C rather than maintaining role-specific
alias tables.
"""

from __future__ import annotations

from tailoring.b35_evidence_profile_reuse import prepare_skill_relevance, reuse_skill_relevance

import hashlib
import json
import math
import re
from collections import defaultdict
from copy import deepcopy
from typing import Any, Iterable

from analysis_stability import b229_recognition
from analysis_stability.stable_evidence_scoring import (
    requirement_is_tailoring_eligible,
)

from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE as PROJECT_TECHNOLOGY_ENABLED
from tailoring import application_development_evidence_v312b219c as development
from tailoring.project_technology_evidence_v312b219b2 import (
    VERSION as PROJECT_TECHNOLOGY_VERSION,
    evaluate_project_technology,
    evaluate_technology_bullet,
    technology_spec,
)

from tailoring.project_identity import (
    PROJECT_IDENTITY_VERSION,
    build_selected_project_identity_index,
    match_evidence_project_to_selected,
)

from tailoring.phase6d_ranking_adapter import (
    match_requirement_to_candidate,
    taxonomy_evidence_anchors,
)


PROJECT_DEVELOPMENT_ENABLED = PROJECT_TECHNOLOGY_ENABLED
PROJECT_RANKING_VERSION = "phase6b1-project-ranking-v6" if PROJECT_DEVELOPMENT_ENABLED else "phase6b1-project-ranking-v4"
SKILL_RANKING_VERSION = "phase6b1-skill-ranking-v8-technology-first-visible-admission"
QUALIFICATION_PROJECT_RANKING_VERSION = "phase6b1-project-ranking-qualification-v2"
QUALIFICATION_SKILL_RANKING_VERSION = "phase6b1-skill-ranking-qualification-v4-technology-first-visible-admission"
_HARD_LANES = frozenset({"core", "deal_breaker", "required"})
EVIDENCE_MAPPING_VERSION = "phase6d-capability-taxonomy-evidence-mapping-v1"
PROJECT_RELEVANCE_METADATA_VERSION = (
    "phase6b1-capability-aware-project-relevance-v1"
)
LOW_CONFIDENCE_SELECTION_VERSION = (
    "phase6b1-low-confidence-project-selection-v1"
)
NEAR_TIE_MARGIN = 5

_MATCH_VALUES = {
    "none": 0.0,
    "weak": 0.25,
    "transferable": 0.55,
    "direct": 1.0,
}

_MATCH_ORDER = {
    "none": 0,
    "weak": 1,
    "transferable": 2,
    "direct": 3,
}

_IMPORTANCE_POINTS = {
    "core": 36.0,
    "deal_breaker": 36.0,
    "required": 30.0,
    "preferred": 12.0,
    "supporting": 4.0,
}

_SUBJECTIVE_CUES = {
    "passion",
    "passionate",
    "enthusiasm",
    "enthusiastic",
    "interest",
    "interested",
    "motivated",
    "motivation",
    "eager",
    "committed",
    "commitment",
    "willing",
    "enjoy",
    "enjoys",
}

_STOPWORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "be",
    "being",
    "both",
    "by",
    "for",
    "from",
    "good",
    "having",
    "in",
    "including",
    "into",
    "minimum",
    "of",
    "on",
    "or",
    "other",
    "preferably",
    "recent",
    "related",
    "the",
    "their",
    "to",
    "with",
    "within",
    "work",
    "works",
}

# These terms constrain one-word Skills matching only. The Phase 6D taxonomy
# remains the owner for recognised capabilities; this list keeps a generic
# skill such as ``data`` from receiving the same priority as Kotlin merely
# because the JD contains ``data structures and algorithms``. It is not used
# to erase a literal multi-token JD requirement from project evidence scoring.
_GENERIC_SKILL_RANKING_TOKENS = {
    "app",
    "applicate",
    "base",
    "code",
    "develop",
    "experience",
    "foundation",
    "general",
    "high",
    "implement",
    "integrate",
    "large",
    "project",
    "solution",
    "software",
    "strong",
    "system",
    "technical",
    "understand",
}

# A single explicit language or platform name can establish direct skill
# relevance even when the JD expresses it inside a broader sentence.  This is
# an evidence-selection rule, not an alias expansion: the exact token must
# appear in both the requirement and the one evidence record/skill being used.
_EXPLICIT_TECHNICAL_TOKENS = {
    "android",
    "c",
    "c++",
    "c#",
    "cuda",
    "java",
    "javascript",
    "kotlin",
    "python",
    "rust",
    "sql",
    "typescript",
}

# Some real JDs omit a space immediately after a punctuation-bearing language
# token (for example ``C++programming``).  Split only a closed set of exact
# technical tokens at a letter boundary.  This preserves an explicit token
# already present in the source text; it is neither an alias expansion nor a
# generic substring match.
_PUNCTUATION_ADJACENT_TECHNICAL_TOKEN = re.compile(
    r"(?<![a-z0-9+#])(c\+\+|c#|f#)(?=[a-z])",
    flags=re.IGNORECASE,
)

# Match the shared stable scorer's direct-evidence boundary for a concrete
# evidence row while requiring more than one overlapping token. A single
# generic word is consequently insufficient for direct project relevance.
_SINGLE_RECORD_DIRECT_COVERAGE = 0.55

_SOFT_SKILL_LINE_TERMS = {
    "attention to detail",
    "communication",
    "cross functional collaboration",
    "cross-functional collaboration",
    "leadership",
    "problem solving",
    "team collaboration",
    "team coordination",
    "teamwork",
    "written communication",
    "verbal communication",
}

_CATEGORY_ORDER = {
    "programming": 0,
    "frameworks & libraries": 1,
    "databases & data": 2,
    "tools & platforms": 3,
    "technical skills": 4,
}

_PROGRAMMING_LANGUAGE_KEYS = {
    "c",
    "c++",
    "c#",
    "css",
    "go",
    "html",
    "java",
    "javascript",
    "kotlin",
    "python",
    "rust",
    "sql",
    "typescript",
}

_GAME_ENGINE_HINTS = {
    "c#",
    "custom game engine",
    "fmod",
    "game engine development",
    "game systems",
    "gameplay scripting",
    "player progression",
    "unity",
    "unity editor",
    "unity engine",
    "unreal",
    "unreal engine",
}

_AI_DATA_HINTS = {
    "ai application development",
    "chroma",
    "chromadb",
    "data analysis",
    "data cleaning",
    "document parsing",
    "llm",
    "litellm",
    "machine learning",
    "openai api",
    "prompt engineering",
    "rag",
    "resume analysis",
}

_BACKEND_HINTS = {
    "access control",
    "api",
    "authentication workflows",
    "backend integration",
    "cloud computing",
    "database design",
    "minio",
    "postgresql",
    "postgrest",
    "restful api",
    "restful apis",
    "row-level security",
    "row level security",
    "rls",
    "sqlite",
    "supabase",
}

_WEB_APP_HINTS = {
    "android development",
    "android frontend development",
    "android studio",
    "coil",
    "frontend development",
    "jetpack compose",
    "mobile app development",
    "react",
    "spring boot",
    "streamlit",
    "streamlit development",
    "ui implementation",
}

_TOOL_HINTS = {
    "docker",
    "git",
    "github",
    "visual studio",
    "visual studio code",
}


# Phase 6B.1 evidence concepts. These are generic capability families rather
# than role-specific aliases. They are used to validate or replace an LLM's
# proposed project-to-requirement links with evidence-grounded Python rules.
_EVIDENCE_CONCEPT_ANCHORS = taxonomy_evidence_anchors()


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _normalise_key(value: Any) -> str:
    text = _clean_text(value).lower()
    text = text.replace("row-level", "row level")
    text = text.replace("cross-functional", "cross functional")
    text = _PUNCTUATION_ADJACENT_TECHNICAL_TOKEN.sub(r"\1 ", text)
    text = re.sub(r"[^a-z0-9+#.]+", " ", text)
    return " ".join(text.split())


def _normalise_skill_key(value: Any) -> str:
    key = _normalise_key(value)
    aliases = {
        "unity editor": "unity",
        "unity engine": "unity",
        "c++ programming": "c++",
        "c# programming": "c#",
        "python programming": "python",
        "github": "github",
        "row level security rls": "row level security",
    }
    return aliases.get(key, key)


def _stem_token(token: str) -> str:
    token = token.lower().strip()
    if token in {"game", "games", "gaming"}:
        return "game"
    if token in {"industry", "industries"}:
        return "industry"
    if len(token) <= 3:
        return token

    replacements = (
        ("isation", "ise"),
        ("ization", "ize"),
        ("ational", "ate"),
        ("fulness", "ful"),
        ("iveness", "ive"),
        ("ments", "ment"),
        ("ation", "ate"),
        ("ities", "ity"),
        ("ingly", ""),
        ("edly", ""),
        ("ing", ""),
        ("ied", "y"),
        ("ies", "y"),
        ("ed", ""),
        ("es", ""),
        ("s", ""),
    )

    for suffix, replacement in replacements:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)] + replacement

    return token


def _tokens(value: Any, *, remove_stopwords: bool = True) -> set[str]:
    normalised = _normalise_key(value)
    found: set[str] = set()

    for raw_token in normalised.split():
        raw_token = raw_token.strip(".")
        token = _stem_token(raw_token)
        if not token:
            continue
        if remove_stopwords and token in _STOPWORDS:
            continue
        found.add(token)

    return found


def _stable_id(prefix: str, *parts: Any) -> str:
    payload = "\n".join(_normalise_key(part) for part in parts)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _candidate_project_key(candidate: dict[str, Any]) -> str:
    return _normalise_key(candidate.get("title") or candidate.get("display_title"))


def _candidate_text_parts(candidate: dict[str, Any]) -> list[tuple[str, str, str]]:
    parts: list[tuple[str, str, str]] = []
    title = _clean_text(candidate.get("display_title") or candidate.get("title"))
    if title:
        parts.append(("title", "combined", title))

    for source_key, source_name in (
        ("resume_evidence", "resume"),
        ("evidence_library_evidence", "evidence_library"),
    ):
        evidence = candidate.get(source_key) or {}
        if not isinstance(evidence, dict):
            continue

        for field in ("description", "impact"):
            text = _clean_text(evidence.get(field))
            if text:
                parts.append((field, source_name, text))

        for field in ("bullets", "skills", "tools"):
            raw_values = evidence.get(field, []) or []
            if not isinstance(raw_values, list):
                continue
            for value in raw_values:
                text = _clean_text(value)
                if text:
                    parts.append((field[:-1] if field.endswith("s") else field, source_name, text))

    return parts


def build_candidate_evidence_profile(
    project_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a deterministic, versionable project/evidence profile."""
    projects: list[dict[str, Any]] = []

    for candidate in sorted(
        project_candidates,
        key=lambda item: _candidate_project_key(item),
    ):
        title = _clean_text(candidate.get("display_title") or candidate.get("title"))
        project_id = _stable_id("project", title)
        records: list[dict[str, Any]] = []

        for index, (kind, source, text) in enumerate(_candidate_text_parts(candidate), start=1):
            records.append(
                {
                    "evidence_id": _stable_id(
                        "evidence",
                        project_id,
                        source,
                        kind,
                        index,
                        text,
                    ),
                    "source": source,
                    "kind": kind,
                    "text": text,
                }
            )

        projects.append(
            {
                "project_id": project_id,
                "title": title,
                "project_key": _candidate_project_key(candidate),
                "currently_in_resume": bool(candidate.get("currently_in_resume")),
                "in_evidence_library": bool(candidate.get("in_evidence_library")),
                "period": _clean_text(candidate.get("period")),
                "evidence_records": records,
            }
        )

    fingerprint_payload = json.dumps(projects, sort_keys=True, ensure_ascii=False)
    fingerprint = hashlib.sha256(fingerprint_payload.encode("utf-8")).hexdigest()

    return {
        "profile_version": "phase6b-candidate-profile-v1",
        "fingerprint": fingerprint,
        "projects": projects,
    }


def _requirement_index(stable_analysis: dict[str, Any]) -> dict[str, dict[str, Any]]:
    requirements = stable_analysis.get("canonical_requirements", []) or []
    return {
        _clean_text(item.get("requirement_id")): item
        for item in requirements
        if isinstance(item, dict)
        and _clean_text(item.get("requirement_id"))
        and requirement_is_tailoring_eligible(item)
        and (not stable_analysis.get("qualification_first_scope_sha256")
             or _normalise_key(item.get("importance")) in _IMPORTANCE_POINTS)
    }


def _requirement_match_text(requirement: dict[str, Any]) -> str:
    values: list[str] = [
        _clean_text(requirement.get("text")),
        _clean_text(requirement.get("atomic_focus")),
        _clean_text(requirement.get("parent_text")),
    ]
    values.extend(
        _clean_text(value)
        for value in requirement.get("variants", []) or []
    )
    return " ".join(value for value in values if value)


def _phrase_requirement_score(phrase: str, requirement: dict[str, Any]) -> float:
    phrase_key = _normalise_key(phrase)
    requirement_text = _clean_text(requirement.get("text"))
    requirement_key = _normalise_key(requirement_text)

    if not phrase_key or not requirement_key:
        return 0.0

    if phrase_key == requirement_key:
        return 1.0

    if requirement_key in phrase_key or phrase_key in requirement_key:
        shorter = min(len(_tokens(phrase_key)), len(_tokens(requirement_key)))
        longer = max(len(_tokens(phrase_key)), len(_tokens(requirement_key)))
        if shorter and shorter / max(1, longer) >= 0.45:
            return 0.94

    phrase_tokens = _tokens(phrase_key)
    requirement_tokens = _tokens(_requirement_match_text(requirement))
    focus_tokens = _tokens(requirement.get("atomic_focus") or requirement_text)

    if not phrase_tokens or not requirement_tokens:
        return 0.0

    overlap = phrase_tokens & requirement_tokens
    coverage = len(overlap) / max(1, len(focus_tokens or requirement_tokens))
    precision = len(overlap) / max(1, len(phrase_tokens))
    jaccard = len(overlap) / max(1, len(phrase_tokens | requirement_tokens))

    focus_overlap = len(phrase_tokens & focus_tokens)
    focus_needed = 1 if len(focus_tokens) <= 1 else math.ceil(len(focus_tokens) * 0.6)

    if focus_tokens and focus_overlap < focus_needed:
        # Generic teamwork may provide weak evidence towards a more specific
        # cross-functional requirement, but it must never be upgraded beyond weak.
        requirement_normalised = _normalise_key(requirement_text)
        collaboration_terms = {"collaborate", "collaboration", "team", "coordinate"}
        if (
            "cross functional" in requirement_normalised
            and phrase_tokens & {_stem_token(term) for term in collaboration_terms}
        ):
            return 0.46
        return 0.0

    return round(coverage * 0.55 + precision * 0.25 + jaccard * 0.20, 6)


def _best_requirement_for_phrase(
    phrase: str,
    requirements: dict[str, dict[str, Any]],
) -> tuple[str | None, float]:
    best_id: str | None = None
    best_score = 0.0

    for requirement_id, requirement in requirements.items():
        score = _phrase_requirement_score(phrase, requirement)
        if score > best_score or (
            score == best_score and best_id is not None and requirement_id < best_id
        ):
            best_id = requirement_id
            best_score = score

    if best_score < 0.44:
        return None, best_score

    return best_id, best_score


def _evidence_corpus(candidate: dict[str, Any]) -> str:
    return "\n".join(text for _, _, text in _candidate_text_parts(candidate))


def _contains_explicit_subjective_evidence(
    requirement: dict[str, Any],
    candidate: dict[str, Any],
) -> bool:
    requirement_tokens_all = _tokens(
        requirement.get("text"),
        remove_stopwords=False,
    )
    explicit_only = bool(requirement.get("explicit_only_requirement")) or bool(
        requirement_tokens_all
        & {_stem_token(token) for token in _SUBJECTIVE_CUES}
    )

    if not explicit_only:
        return True

    evidence_tokens = _tokens(_evidence_corpus(candidate), remove_stopwords=False)
    if not evidence_tokens & {_stem_token(token) for token in _SUBJECTIVE_CUES}:
        return False

    requirement_tokens = _tokens(requirement.get("text")) - {
        _stem_token(token) for token in _SUBJECTIVE_CUES
    }
    if not requirement_tokens:
        return True

    return bool(evidence_tokens & requirement_tokens)


def _normalise_match_label(value: Any) -> str:
    label = _normalise_key(value).replace(" ", "_")
    if label in _MATCH_VALUES:
        return label
    if label in {"equivalent", "exact"}:
        return "direct"
    if label in {"partial", "related"}:
        return "transferable"
    return "none"


def _merge_match(
    destination: dict[str, dict[str, Any]],
    candidate_match: dict[str, Any],
) -> None:
    requirement_id = _clean_text(candidate_match.get("requirement_id"))
    if not requirement_id:
        return

    current = destination.get(requirement_id)
    new_label = _normalise_match_label(candidate_match.get("match_label"))

    if current is None or _MATCH_ORDER[new_label] > _MATCH_ORDER[current["match_label"]]:
        destination[requirement_id] = candidate_match
        return

    if current and _MATCH_ORDER[new_label] == _MATCH_ORDER[current["match_label"]]:
        existing_ids = set(current.get("evidence_ids", []) or [])
        current["evidence_ids"] = sorted(
            existing_ids | set(candidate_match.get("evidence_ids", []) or [])
        )
        current["evidence_snippets"] = sorted(
            set(current.get("evidence_snippets", []) or [])
            | set(candidate_match.get("evidence_snippets", []) or [])
        )


def _evidence_records_by_project(profile: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        item["project_key"]: item
        for item in profile.get("projects", []) or []
        if isinstance(item, dict) and item.get("project_key")
    }


def _snippet_evidence_ids(
    snippets: Iterable[Any],
    project_profile: dict[str, Any],
) -> tuple[list[str], list[str]]:
    records = project_profile.get("evidence_records", []) or []
    matched_ids: set[str] = set()
    clean_snippets: list[str] = []

    for raw_snippet in snippets:
        snippet = _clean_text(raw_snippet)
        if not snippet:
            continue
        clean_snippets.append(snippet)
        snippet_key = _normalise_key(snippet)
        snippet_tokens = _tokens(snippet)

        for record in records:
            text = _clean_text(record.get("text"))
            text_key = _normalise_key(text)
            if not text_key:
                continue
            if snippet_key in text_key or text_key in snippet_key:
                matched_ids.add(_clean_text(record.get("evidence_id")))
                continue
            record_tokens = _tokens(text)
            if snippet_tokens and len(snippet_tokens & record_tokens) / max(1, len(snippet_tokens)) >= 0.7:
                matched_ids.add(_clean_text(record.get("evidence_id")))

    return sorted(value for value in matched_ids if value), clean_snippets


def _fallback_evidence_supports_requirement(
    requirement: dict[str, Any],
    candidate: dict[str, Any],
) -> tuple[bool, bool]:
    """Return ``(supported, generic_collaboration_only)``.

    Phase 6D owns recognised capability semantics. The generic lexical overlap
    fallback is retained only for requirements that the taxonomy does not yet
    recognise, preserving backward compatibility for uncommon role wording.
    """
    decision = match_requirement_to_candidate(
        requirement=requirement,
        candidate_evidence_text=_evidence_corpus(candidate),
    )
    label = decision.get("label")

    if label is not None:
        generic_collaboration_only = bool(
            decision.get("capability_id")
            == "collaboration.cross_functional"
            and label == "weak"
        )
        return label != "none", generic_collaboration_only

    requirement_focus = _tokens(
        requirement.get("atomic_focus") or requirement.get("text")
    )
    evidence_tokens = _tokens(_evidence_corpus(candidate))

    if not evidence_tokens:
        return False, False

    overlap = evidence_tokens & requirement_focus
    coverage = len(overlap) / max(1, len(requirement_focus))
    return coverage >= 0.5, False


def _concept_text_key(value: Any) -> str:
    text = _clean_text(value).lower()
    text = text.replace("row-level", "row level")
    text = text.replace("cross-functional", "cross functional")
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return " ".join(text.split())


def _text_contains_any(text: str, phrases: Iterable[str]) -> bool:
    text_key = _concept_text_key(text)
    if not text_key:
        return False
    text_tokens = {_stem_token(token) for token in text_key.split()}

    for phrase in phrases:
        phrase_key = _concept_text_key(phrase)
        if not phrase_key:
            continue
        raw_tokens = phrase_key.split()
        if len(raw_tokens) == 1:
            if _stem_token(raw_tokens[0]) in text_tokens:
                return True
        elif f" {phrase_key} " in f" {text_key} ":
            return True
    return False


def _record_matches_concept(record: dict[str, Any], concept: str) -> bool:
    return _text_contains_any(
        _clean_text(record.get("text")),
        _EVIDENCE_CONCEPT_ANCHORS.get(concept, set()),
    )


def _records_for_concepts(
    project_profile: dict[str, Any],
    *concepts: str,
) -> list[dict[str, Any]]:
    records = project_profile.get("evidence_records", []) or []
    matched: list[dict[str, Any]] = []
    for record in records:
        if any(_record_matches_concept(record, concept) for concept in concepts):
            matched.append(record)
    return matched


def _deterministic_family_match(
    *,
    requirement: dict[str, Any],
    candidate: dict[str, Any],
    project_profile: dict[str, Any],
) -> tuple[str | None, list[str], list[str], dict[str, Any]]:
    """Return the Phase 6D taxonomy-owned evidence decision.

    A ``None`` label means the taxonomy does not recognise the requirement. In
    that case the caller must use the constrained single-record fallback below.
    A ``none`` label means the capability is recognised but this project's
    evidence does not support it, so any LLM proposal for the requirement must
    be discarded.
    """
    if PROJECT_TECHNOLOGY_ENABLED:
        from tailoring.technical_evidence_linking_p3c2c1 import project_witness
        technical = project_witness(requirement, project_profile.get("evidence_records", []))
        if technical is not None:
            label, reason, record = technical
            return label, [record["evidence_id"]] if record else [], [record["text"]] if record else [], {
                "recognised": True, "family": None, "capability_id": None,
                "rule": reason, "source": "python_p3c2c1_technical_witness",
            }
    scoped = b229_recognition.evidence_requirement(requirement)
    if scoped:
        hits = []
        for record in project_profile.get("evidence_records", []):
            if record["source"] not in {"resume", "evidence_library"} or record["kind"] not in {"bullet", "impact", "skill", "tool"}:
                continue
            hit = b229_recognition.evaluate(scoped, record["text"], experience=record["kind"] in {"bullet", "impact"})
            if hit:
                hits.append((hit, record))
        best = min(hits, key=lambda item: (-b229_recognition.LABEL_ORDER[item[0][0]], item[1]["evidence_id"]),
                   default=None)
        label, reason = best[0] if best else ("none", "no_scoped_project_witness")
        record = best[1] if best else None
        return label, [record["evidence_id"]] if record else [], [record["text"]] if record else [], {
            "recognised": True, "family": scoped.kind, "capability_id": None, "rule": reason,
            "source": "python_b229_single_project_witness",
            "b229_context": {key: requirement.get(key) for key in ("text", "atomic_focus", "parent_text", "is_atomic")},
        }

    if PROJECT_DEVELOPMENT_ENABLED:
        spec = development.requirement(requirement)
        if spec is not None:
            grounded = next((record for record in project_profile.get("evidence_records", [])
                             if record["kind"] in {"bullet", "impact"}
                             and record["source"] in {"resume", "evidence_library"}
                             and development.evaluate(spec, record["text"])), None)
            return ("direct" if grounded else "none",
                    [grounded["evidence_id"]] if grounded else [],
                    [grounded["text"]] if grounded else [],
                    {
                        "recognised": True,
                        "family": None,
                        "capability_id": None,
                        "rule": "owned_application_development" if grounded else "application_development_not_established",
                        "source": "python_b219c_project_application_development",
                        "application_development_version": development.VERSION,
                    })

    if PROJECT_TECHNOLOGY_ENABLED:
        spec = technology_spec(requirement)
        if spec is not None:
            hit = evaluate_project_technology(spec, project_profile.get("evidence_records", []))
            label, technology, reason = hit[0] if hit else ("none", None, "no_eligible_project_technology_evidence")
            ids, snippets = ([hit[1]["evidence_id"]], [hit[1]["text"]]) if hit else ([], [])
            return label, ids, snippets, {
                "recognised": True,
                "family": None,
                "capability_id": None,
                "rule": reason,
                "source": "python_b219b_project_technology_evidence",
                "technology_evidence_version": PROJECT_TECHNOLOGY_VERSION,
                "technology_domain": spec[0],
                "matched_technology": technology,
            }

    decision = match_requirement_to_candidate(
        requirement=requirement,
        candidate_evidence_text=_evidence_corpus(candidate),
    )

    label = decision.get("label")
    capability_id = decision.get("capability_id")
    requirement_text = _normalise_key(requirement.get("text"))

    if label is None:
        return None, [], [], {
            "family": None,
            "capability_id": None,
            "taxonomy_version": decision.get("taxonomy_version"),
            "rule": "unrecognised_capability",
            "requirement_text": requirement_text,
        }

    concepts = tuple(decision.get("concepts", []) or [])
    records = (
        _records_for_concepts(project_profile, *concepts)
        if concepts
        else []
    )

    if label != "none" and not records:
        # Use concrete project evidence rather than an LLM-generated phrase.
        records = [
            record
            for record in project_profile.get("evidence_records", []) or []
            if record.get("kind")
            in {"bullet", "impact", "skill", "tool", "title"}
        ][:3]

    evidence_ids = sorted(
        _clean_text(record.get("evidence_id"))
        for record in records
        if _clean_text(record.get("evidence_id"))
    )
    snippets = sorted(
        {
            _clean_text(record.get("text"))
            for record in records
            if _clean_text(record.get("text"))
        }
    )

    return label, evidence_ids, snippets, {
        # Keep ``family`` for backward-compatible debug consumers while making
        # the stable capability ID explicit.
        "family": capability_id,
        "capability_id": capability_id,
        "taxonomy_version": decision.get("taxonomy_version"),
        "rule": decision.get("reason"),
        "recognised": True,
        "requirement_text": requirement_text,
        "does_not_prove": list(
            decision.get("does_not_prove", []) or []
        ),
    }


def _specific_requirement_tokens(requirement: dict[str, Any]) -> set[str]:
    """Return explicit requirement tokens for an unrecognised fallback.

    This deliberately works from the requirement's explicit text only and
    follows the stable scorer by ignoring the experience preamble. It does not
    infer synonyms or combine evidence rows. Terms such as ``data`` remain
    when they are part of a multi-token requirement; the one-record coverage
    threshold below prevents them from independently creating strong support.
    """
    return _tokens(
        requirement.get("atomic_focus") or requirement.get("text")
    ) - {"experience"}


def _unrecognised_single_record_match(
    *,
    requirement: dict[str, Any],
    project_profile: dict[str, Any],
) -> tuple[str, list[str], list[str], dict[str, Any]]:
    """Select the strongest explicit match from one project evidence record.

    Phase 6D owns recognised-capability decisions.  For an unrecognised JD
    requirement, this fallback is intentionally conservative: one concrete
    project record must establish the relationship.  Aggregating fragments
    from separate rows would manufacture support and would let generic words
    inflate a project rank.
    """
    requirement_tokens = _specific_requirement_tokens(requirement)
    requirement_id = _clean_text(requirement.get("requirement_id"))
    if not requirement_tokens:
        return "none", [], [], {
            "family": None,
            "capability_id": None,
            "rule": "unrecognised_no_specific_requirement_tokens",
            "recognised": False,
            "requirement_id": requirement_id,
            "specific_requirement_tokens": [],
        }

    kind_priority = {
        "bullet": 5,
        "impact": 4,
        "description": 3,
        "skill": 2,
        "tool": 1,
    }
    candidates: list[tuple[str, float, int, int, str, dict[str, Any], set[str]]] = []

    for record in project_profile.get("evidence_records", []) or []:
        if not isinstance(record, dict):
            continue
        kind = _clean_text(record.get("kind"))
        if kind not in kind_priority:
            continue

        evidence_tokens = _tokens(record.get("text"))
        overlap = requirement_tokens & evidence_tokens
        if not overlap:
            continue

        coverage = len(overlap) / len(requirement_tokens)
        if (
            coverage >= _SINGLE_RECORD_DIRECT_COVERAGE
            and len(overlap) >= 2
        ) or coverage == 1.0:
            label = "direct"
        elif overlap & _EXPLICIT_TECHNICAL_TOKENS:
            # A single explicit language/platform token is meaningful, but it
            # does not establish unsupported companion claims in the same JD
            # sentence, so it is transferable rather than direct.
            label = "transferable"
        elif len(overlap) >= 2 and coverage >= 0.6:
            label = "transferable"
        elif coverage >= 0.5:
            label = "weak"
        else:
            continue

        evidence_id = _clean_text(record.get("evidence_id"))
        candidates.append(
            (
                label,
                coverage,
                len(overlap),
                kind_priority[kind],
                evidence_id,
                record,
                overlap,
            )
        )

    if not candidates:
        return "none", [], [], {
            "family": None,
            "capability_id": None,
            "rule": "unrecognised_no_single_record_support",
            "recognised": False,
            "requirement_id": requirement_id,
            "specific_requirement_tokens": sorted(requirement_tokens),
        }

    # Sort every component explicitly so selection never depends on input or
    # hash-map order.  The final evidence ID is a stable lexical tie-breaker.
    candidates.sort(
        key=lambda item: (
            -_MATCH_ORDER[item[0]],
            -item[1],
            -item[2],
            -item[3],
            item[4],
        )
    )
    label, coverage, _, _, _, record, overlap = candidates[0]
    evidence_id = _clean_text(record.get("evidence_id"))
    snippet = _clean_text(record.get("text"))
    return label, ([evidence_id] if evidence_id else []), ([snippet] if snippet else []), {
        "family": None,
        "capability_id": None,
        "rule": "unrecognised_single_record_specific_evidence",
        "recognised": False,
        "requirement_id": requirement_id,
        "specific_requirement_tokens": sorted(requirement_tokens),
        "matched_specific_tokens": sorted(overlap),
        "single_record_coverage": round(coverage, 4),
        "evidence_kind": _clean_text(record.get("kind")),
    }


def _apply_deterministic_requirement_overrides(
    *,
    matches: dict[str, dict[str, Any]],
    candidate: dict[str, Any],
    project_profile: dict[str, Any],
    requirements: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    debug: list[dict[str, Any]] = []

    for requirement_id, requirement in requirements.items():
        label, evidence_ids, snippets, rule_debug = _deterministic_family_match(
            requirement=requirement,
            candidate=candidate,
            project_profile=project_profile,
        )
        if label is None:
            previous = matches.pop(requirement_id, None)
            (
                fallback_label,
                fallback_evidence_ids,
                fallback_snippets,
                fallback_debug,
            ) = _unrecognised_single_record_match(
                requirement=requirement,
                project_profile=project_profile,
            )
            debug.append(
                {
                    "action": "deterministic_unrecognised_requirement_selection",
                    "requirement_id": requirement_id,
                    "previous_label": (
                        previous.get("match_label")
                        if isinstance(previous, dict)
                        else "none"
                    ),
                    "final_label": fallback_label,
                    **fallback_debug,
                }
            )
            if fallback_label != "none":
                matches[requirement_id] = {
                    "requirement_id": requirement_id,
                    "match_label": fallback_label,
                    "evidence_ids": fallback_evidence_ids,
                    "evidence_snippets": fallback_snippets,
                    "source": "python_unrecognised_single_record_evidence",
                    "mapping_similarity": fallback_debug.get(
                        "single_record_coverage", 0.0
                    ),
                    "evidence_mapping_version": EVIDENCE_MAPPING_VERSION,
                    "capability_id": None,
                    "capability_taxonomy_version": fallback_debug.get(
                        "taxonomy_version"
                    ),
                    "capability_does_not_prove": [],
                }
            continue

        previous = matches.pop(requirement_id, None)
        debug.append(
            {
                "action": "deterministic_requirement_override",
                "requirement_id": requirement_id,
                "previous_label": (
                    previous.get("match_label") if isinstance(previous, dict) else "none"
                ),
                "final_label": label,
                **rule_debug,
            }
        )

        if label == "none":
            continue

        matches[requirement_id] = {
            "requirement_id": requirement_id,
            "match_label": label,
            "evidence_ids": evidence_ids,
            "evidence_snippets": snippets,
            "source": rule_debug.get("source") or "python_phase6d_capability_taxonomy",
            "mapping_similarity": 1.0,
            "evidence_mapping_version": EVIDENCE_MAPPING_VERSION,
            **({"application_development_version": rule_debug["application_development_version"]}
               if rule_debug.get("application_development_version") else {}),
            **({"technology_evidence_version": rule_debug["technology_evidence_version"]}
               if rule_debug.get("technology_evidence_version") else {}),
            **({"b229_context": rule_debug["b229_context"]} if rule_debug.get("b229_context") else {}),
            "capability_id": rule_debug.get("capability_id"),
            "capability_taxonomy_version": rule_debug.get(
                "taxonomy_version"
            ),
            "capability_does_not_prove": list(
                rule_debug.get("does_not_prove", []) or []
            ),
        }

    return debug


def _bullet_supports_requirement_match(
    bullet: str,
    match: dict[str, Any],
) -> bool:
    """Return whether one bullet carries the matched requirement capability."""
    if PROJECT_TECHNOLOGY_ENABLED:
        from tailoring.technical_evidence_linking_p3c2c1 import link_value
        value = link_value(match, bullet)
        if value is not None:
            return value > 0
    if match.get("b229_context"):
        spec = b229_recognition.evidence_requirement(match["b229_context"], include_unmarked_data=True)
        hit = b229_recognition.evaluate(spec, bullet)
        return bool(hit and b229_recognition.LABEL_ORDER[hit[0]] >=
                    b229_recognition.LABEL_ORDER.get(match.get("match_label"), 1))
    if match.get("application_development_version") == development.VERSION:
        spec = development.requirement({"text": match.get("requirement_text")})
        return development.evaluate(spec, bullet) is not None
    if match.get("technology_evidence_version") == PROJECT_TECHNOLOGY_VERSION:
        spec = technology_spec({"text": match.get("requirement_text")})
        return evaluate_technology_bullet(spec, bullet) is not None

    requirement = {
        "text": match.get("requirement_text", ""),
        "atomic_focus": match.get("requirement_text", ""),
        "importance": match.get("importance", "required"),
    }
    decision = match_requirement_to_candidate(
        requirement=requirement,
        candidate_evidence_text=bullet,
    )

    # For recognised capabilities, the taxonomy owns the decision. Weak support
    # still counts as support for bullet-priority purposes, but its lower match
    # value already limits the numeric coverage it contributes.
    if decision.get("label") is not None:
        return decision.get("label") != "none"

    # Unrecognised requirements retain the prior evidence-snippet overlap
    # fallback so Phase 6D can be expanded incrementally.
    bullet_tokens = _tokens(bullet)
    bullet_key = _normalise_key(bullet)
    for snippet in match.get("evidence_snippets", []) or []:
        snippet_text = _clean_text(snippet)
        if not snippet_text:
            continue
        snippet_key = _normalise_key(snippet_text)
        snippet_tokens = _tokens(snippet_text)
        if snippet_key in bullet_key or bullet_key in snippet_key:
            return True
        if (
            len(bullet_tokens & snippet_tokens)
            / max(1, len(snippet_tokens))
            >= 0.55
        ):
            return True
    return False


def build_bullet_evidence_priorities(
    *,
    bullets: list[str],
    ranking_row: dict[str, Any],
) -> list[dict[str, Any]]:
    """Rank selected bullets by the canonical requirements they preserve.

    Phase 6B.1 only emits this metadata. The one-page fitter can consume it in
    Phase 6C to avoid deleting the sole bullet carrying unique requirement value.
    """
    clean_bullets = [_clean_text(bullet) for bullet in bullets if _clean_text(bullet)]
    matches = ranking_row.get("requirement_matches", []) or []
    protected_matches = (
        {match.get("requirement_id") for match in matches
         if match.get("importance") in {"core", "deal_breaker", "required"}}
        if ranking_row.get("qualification_first_scope_sha256") else None
    )
    rows: list[dict[str, Any]] = []

    support_by_requirement: dict[str, list[int]] = defaultdict(list)
    raw_support: list[set[str]] = []

    for index, bullet in enumerate(clean_bullets):
        supported = {
            _clean_text(match.get("requirement_id"))
            for match in matches
            if _clean_text(match.get("requirement_id"))
            and _bullet_supports_requirement_match(bullet, match)
        }
        raw_support.append(supported)
        for requirement_id in supported:
            support_by_requirement[requirement_id].append(index)

    for index, bullet in enumerate(clean_bullets):
        supported = raw_support[index]
        # Protection and allocation are deliberately separate:
        # a unique weak evidence bullet may remain protected during Phase 6C
        # fitting, but weak evidence receives no Phase 6B.2 unique-core bonus.
        protected_ids = sorted(
            requirement_id
            for requirement_id in supported
            if len(support_by_requirement.get(requirement_id, [])) == 1
            and (protected_matches is None or requirement_id in protected_matches)
        )
        evidence_value = 0.0
        required_core_unique = 0
        for match in matches:
            requirement_id = _clean_text(match.get("requirement_id"))
            if requirement_id not in supported:
                continue
            points = float(match.get("coverage_points", 0.0) or 0.0)
            if PROJECT_TECHNOLOGY_ENABLED:
                from tailoring.technical_evidence_linking_p3c2c1 import link_value
                value = link_value(match, bullet)
                if value is not None:
                    points *= value
            evidence_value += points
            if (
                requirement_id in protected_ids
                and match.get("importance")
                in {"core", "deal_breaker", "required"}
                and str(match.get("match_label", "none")).lower()
                in {"direct", "transferable"}
            ):
                required_core_unique += 1
                evidence_value += 5.0

        rows.append(
            {
                "bullet_index": index,
                "bullet_text": bullet,
                "supported_requirement_ids": sorted(supported),
                "protected_requirement_ids": protected_ids,
                "unique_required_core_count": required_core_unique,
                "evidence_value": round(evidence_value, 4),
                "protect_during_fitting": bool(protected_ids),
            }
        )

    ranked_indexes = sorted(
        range(len(rows)),
        key=lambda idx: (
            rows[idx]["evidence_value"],
            rows[idx]["unique_required_core_count"],
            -rows[idx]["bullet_index"],
        ),
        reverse=True,
    )
    for priority, index in enumerate(ranked_indexes, start=1):
        rows[index]["evidence_priority"] = priority

    return rows


def _extract_requirement_matches(
    *,
    row: dict[str, Any],
    candidate: dict[str, Any],
    project_profile: dict[str, Any],
    requirements: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    matches: dict[str, dict[str, Any]] = {}
    debug: list[dict[str, Any]] = []

    for raw_match in row.get("requirement_matches", []) or []:
        if not isinstance(raw_match, dict):
            continue

        requirement_id = _clean_text(raw_match.get("requirement_id"))
        requirement = requirements.get(requirement_id)
        if requirement is None:
            debug.append(
                {
                    "action": "discard_unknown_requirement_id",
                    "requirement_id": requirement_id,
                }
            )
            continue

        label = _normalise_match_label(raw_match.get("match_label"))
        if label == "none":
            continue

        if not _contains_explicit_subjective_evidence(requirement, candidate):
            debug.append(
                {
                    "action": "discard_subjective_without_explicit_evidence",
                    "requirement_id": requirement_id,
                }
            )
            continue

        evidence_ids, snippets = _snippet_evidence_ids(
            raw_match.get("evidence_snippets", []) or [],
            project_profile,
        )

        # A direct match must cite actual candidate evidence. Transferable and
        # weak links may fall back to the candidate corpus because their labels
        # already communicate uncertainty.
        if label == "direct" and not evidence_ids:
            label = "transferable"
            debug.append(
                {
                    "action": "downgrade_direct_without_verifiable_evidence",
                    "requirement_id": requirement_id,
                }
            )

        _merge_match(
            matches,
            {
                "requirement_id": requirement_id,
                "match_label": label,
                "evidence_ids": evidence_ids,
                "evidence_snippets": snippets,
                "source": "explicit_requirement_id",
                "mapping_similarity": 1.0,
            },
        )

    # Backward-compatible fallback for Phase 5/early Phase 6 output.
    fallback_lists = (
        ("matched_jd_requirements", "direct"),
        ("transferable_jd_requirements", "transferable"),
    )

    for field, default_label in fallback_lists:
        for raw_phrase in row.get(field, []) or []:
            phrase = _clean_text(raw_phrase)
            if not phrase:
                continue

            requirement_id, similarity = _best_requirement_for_phrase(phrase, requirements)
            if requirement_id is None:
                debug.append(
                    {
                        "action": "unmapped_requirement_phrase",
                        "field": field,
                        "phrase": phrase,
                        "similarity": round(similarity, 3),
                    }
                )
                continue

            requirement = requirements[requirement_id]
            if not _contains_explicit_subjective_evidence(requirement, candidate):
                debug.append(
                    {
                        "action": "discard_subjective_phrase_without_explicit_evidence",
                        "phrase": phrase,
                        "requirement_id": requirement_id,
                    }
                )
                continue

            supported, generic_collaboration_only = (
                _fallback_evidence_supports_requirement(
                    requirement,
                    candidate,
                )
            )
            if not supported:
                debug.append(
                    {
                        "action": "discard_unanchored_fallback_match",
                        "phrase": phrase,
                        "requirement_id": requirement_id,
                    }
                )
                continue

            label = default_label
            requirement_text = _normalise_key(requirement.get("text"))
            phrase_key = _normalise_key(phrase)

            if generic_collaboration_only or (
                "cross functional" in requirement_text
                and "cross functional" not in phrase_key
            ):
                label = "weak"

            _merge_match(
                matches,
                {
                    "requirement_id": requirement_id,
                    "match_label": label,
                    "evidence_ids": [
                        record.get("evidence_id")
                        for record in project_profile.get("evidence_records", []) or []
                        if record.get("kind") in {"bullet", "impact", "skill", "tool"}
                    ][:4],
                    "evidence_snippets": [phrase],
                    "source": field,
                    "mapping_similarity": round(similarity, 3),
                },
            )

    debug.extend(
        _apply_deterministic_requirement_overrides(
            matches=matches,
            candidate=candidate,
            project_profile=project_profile,
            requirements=requirements,
        )
    )

    ordered = sorted(
        matches.values(),
        key=lambda item: item["requirement_id"],
    )
    return ordered, debug


def _candidate_support_score(candidate: dict[str, Any]) -> tuple[int, dict[str, int]]:
    library = candidate.get("evidence_library_evidence") or {}
    resume = candidate.get("resume_evidence") or {}

    library_bullets = library.get("bullets", []) or []
    resume_bullets = resume.get("bullets", []) or []
    tools = library.get("tools", []) or []
    skills = library.get("skills", []) or []
    impact = _clean_text(library.get("impact"))

    evidence_completeness = min(8, len(library_bullets) * 2)
    evidence_completeness += min(3, len(tools) // 2)
    evidence_completeness += min(3, len(skills) // 2)
    evidence_completeness += 2 if impact else 0
    evidence_completeness += 1 if resume_bullets else 0
    evidence_completeness = min(15, evidence_completeness)

    scope_text = _normalise_key(
        " ".join(
            [
                _clean_text(candidate.get("title")),
                impact,
                *[_clean_text(value) for value in library_bullets],
            ]
        )
    )
    scope = 0
    if any(term in scope_text for term in ("published", "released", "deployed", "production")):
        scope += 3
    if re.search(r"\bteam of \d+\b|\b\d+ person\b|\b\d+-person\b", scope_text):
        scope += 2
    if any(term in scope_text for term in ("led ", "owned ", "built ", "implemented ", "developed ")):
        scope += 2
    if impact:
        scope += 1
    scope = min(8, scope)

    return evidence_completeness + scope, {
        "evidence_completeness": evidence_completeness,
        "impact_scope": scope,
    }


def _importance_points(importance, qualification_first):
    if not qualification_first and importance not in _HARD_LANES | {"preferred"}:
        return _IMPORTANCE_POINTS["required"]
    return _IMPORTANCE_POINTS.get(importance, 0.0)


def _coverage_points(
    matches: list[dict[str, Any]],
    requirements: dict[str, dict[str, Any]],
    *, qualification_first=True,
) -> tuple[float, dict[str, float]]:
    total = 0.0
    by_requirement: dict[str, float] = {}

    for match in matches:
        requirement_id = match.get("requirement_id")
        requirement = requirements.get(requirement_id)
        if requirement is None:
            continue

        importance = _normalise_key(requirement.get("importance"))
        base = _importance_points(importance, qualification_first)
        group_fraction = float(requirement.get("group_weight_fraction", 1.0) or 1.0)
        label_value = _MATCH_VALUES.get(match.get("match_label", "none"), 0.0)
        points = base * group_fraction * label_value
        by_requirement[requirement_id] = round(points, 4)
        total += points

    return total, by_requirement


def _build_requirement_relationships(
    *,
    requirements: dict[str, dict[str, Any]],
    matches: list[dict[str, Any]],
    mapping_debug: list[dict[str, Any]],
    coverage_by_requirement: dict[str, float],
) -> list[dict[str, Any]]:
    """Expose every canonical requirement without creating new evidence.

    The existing taxonomy/single-record mapping remains authoritative. This
    helper only projects its final decisions into a complete explainability
    table, including explicit ``none`` rows that never contribute to ranking.
    """
    match_by_requirement = {
        _clean_text(match.get("requirement_id")): match
        for match in matches
        if isinstance(match, dict)
        and _clean_text(match.get("requirement_id"))
    }
    final_debug_by_requirement: dict[str, dict[str, Any]] = {}
    for item in mapping_debug:
        if not isinstance(item, dict):
            continue
        if item.get("action") not in {
            "deterministic_requirement_override",
            "deterministic_unrecognised_requirement_selection",
        }:
            continue
        requirement_id = _clean_text(item.get("requirement_id"))
        if requirement_id:
            final_debug_by_requirement[requirement_id] = item

    relationships: list[dict[str, Any]] = []
    for requirement_id in sorted(requirements):
        requirement = requirements[requirement_id]
        match = match_by_requirement.get(requirement_id, {})
        rule_debug = final_debug_by_requirement.get(requirement_id, {})
        label = _normalise_match_label(
            match.get("match_label")
            or rule_debug.get("final_label")
            or "none"
        )
        recognised = bool(rule_debug.get("recognised"))
        source = _clean_text(match.get("source"))
        if not source:
            source = (
                "python_phase6d_capability_taxonomy"
                if recognised
                else "python_unrecognised_single_record_evidence"
            )

        evidence_ids = sorted(
            {
                _clean_text(value)
                for value in match.get("evidence_ids", []) or []
                if _clean_text(value)
            }
        )
        snippets = sorted(
            {
                _clean_text(value)
                for value in match.get("evidence_snippets", []) or []
                if _clean_text(value)
            }
        )
        coverage_points = float(
            coverage_by_requirement.get(requirement_id, 0.0) or 0.0
        )
        relationships.append(
            {
                "requirement_id": requirement_id,
                "requirement_text": _clean_text(requirement.get("text")),
                "importance": _normalise_key(requirement.get("importance")),
                "capability_id": _clean_text(
                    match.get("capability_id")
                    or rule_debug.get("capability_id")
                ),
                "match_label": label,
                "supporting_evidence_ids": evidence_ids,
                "supporting_evidence_snippets": snippets,
                "deterministic_source": source,
                "deterministic_rule": _clean_text(
                    rule_debug.get("rule")
                    or (
                        "authoritative_match_projection"
                        if label != "none"
                        else "no_proven_single_project_support"
                    )
                ),
                "capability_taxonomy_version": _clean_text(
                    match.get("capability_taxonomy_version")
                    or rule_debug.get("taxonomy_version")
                ),
                "group_weight_fraction": float(
                    requirement.get("group_weight_fraction", 1.0) or 1.0
                ),
                "coverage_points": round(coverage_points, 4),
                "contributes_to_ranking": bool(coverage_points > 0.0),
            }
        )

    return relationships


def _build_project_relevance_summary(
    *,
    relationships: list[dict[str, Any]],
    project_profile: dict[str, Any],
) -> dict[str, Any]:
    covered = [
        item
        for item in relationships
        if item.get("match_label") in {"direct", "transferable", "weak"}
    ]
    evidence_ids = {
        evidence_id
        for item in covered
        for evidence_id in item.get("supporting_evidence_ids", []) or []
        if evidence_id
    }
    evidence_records = [
        deepcopy(record)
        for record in project_profile.get("evidence_records", []) or []
        if _clean_text(record.get("evidence_id")) in evidence_ids
    ]
    evidence_records.sort(key=lambda item: _clean_text(item.get("evidence_id")))

    def _ids(
        *,
        labels: set[str] | None = None,
        importance: set[str] | None = None,
    ) -> list[str]:
        return sorted(
            _clean_text(item.get("requirement_id"))
            for item in relationships
            if (labels is None or item.get("match_label") in labels)
            and (importance is None or item.get("importance") in importance)
            and _clean_text(item.get("requirement_id"))
        )

    has_proven_coverage = bool(covered)
    return {
        "metadata_version": PROJECT_RELEVANCE_METADATA_VERSION,
        "relevance_basis": (
            "supported_canonical_jd_coverage"
            if has_proven_coverage
            else "deterministic_fallback_suitability_only"
        ),
        "has_proven_jd_coverage": has_proven_coverage,
        "requirement_relationships": deepcopy(relationships),
        "required_core_requirement_ids_covered": _ids(
            labels={"direct", "transferable", "weak"},
            importance={"core", "deal_breaker", "required"},
        ),
        "preferred_requirement_ids_covered": _ids(
            labels={"direct", "transferable", "weak"},
            importance={"preferred"},
        ),
        "direct_requirement_ids": _ids(labels={"direct"}),
        "transferable_requirement_ids": _ids(labels={"transferable"}),
        "weak_requirement_ids": _ids(labels={"weak"}),
        "uncovered_requirement_ids": _ids(labels={"none"}),
        "recognized_requirement_capability_ids": sorted(
            {
                _clean_text(item.get("capability_id"))
                for item in relationships
                if _clean_text(item.get("capability_id"))
            }
        ),
        "supported_capability_ids": sorted(
            {
                _clean_text(item.get("capability_id"))
                for item in covered
                if _clean_text(item.get("capability_id"))
            }
        ),
        "supporting_evidence_records": evidence_records,
        "unique_coverage_requirement_ids": [],
        "overlapping_coverage_requirement_ids": [],
        "coverage_comparison_scope": "not_yet_selected",
        "selected_by_complementary_policy": False,
    }


def describe_project_requirement_match(match: dict[str, Any]) -> str:
    """Describe the saved match at project scope without attributing it to one quotation."""
    label = _clean_text(match.get("match_label")).capitalize() or "Evidence-grounded"
    requirement = _clean_text(match.get("requirement_text"))
    capability = _clean_text(match.get("capability_id"))
    detail = f"{label} project-level match to JD requirement “{requirement}”."
    if capability:
        detail += f" Capability relationship: {capability}."
    elif match.get("source") == "python_unrecognised_single_record_evidence":
        detail += " Relationship established by one explicit project evidence record."
    return detail


def _project_ranking_explanation(
    matches: list[dict[str, Any]], *, qualification_first=True,
) -> tuple[str, dict[str, Any]]:
    """Build a user-facing reason from the final Python-owned evidence map."""
    if not matches:
        return (
            "No direct canonical JD requirement is supported by this project's "
            "concrete résumé or Evidence Library evidence.",
            {
                "source": "python_deterministic_requirement_evidence",
                "matched_requirement_ids": [],
                "capability_ids": [],
                "evidence_ids": [],
            },
        )

    ordered = sorted(
        matches,
        key=lambda match: (
            -_MATCH_ORDER.get(match.get("match_label", "none"), 0),
            -_importance_points(_normalise_key(match.get("importance")), qualification_first),
            _clean_text(match.get("requirement_id")),
        ),
    )
    primary = ordered[0]
    reason = describe_project_requirement_match(primary)

    return reason, {
        "source": "python_deterministic_requirement_evidence",
        "matched_requirement_ids": [
            _clean_text(match.get("requirement_id"))
            for match in ordered
            if _clean_text(match.get("requirement_id"))
        ],
        "capability_ids": sorted(
            {
                _clean_text(match.get("capability_id"))
                for match in ordered
                if _clean_text(match.get("capability_id"))
            }
        ),
        "evidence_ids": sorted(
            {
                _clean_text(evidence_id)
                for match in ordered
                for evidence_id in match.get("evidence_ids", []) or []
                if _clean_text(evidence_id)
            }
        ),
        "primary_requirement_id": _clean_text(primary.get("requirement_id")),
        "primary_match_label": _clean_text(primary.get("match_label")),
    }


def _ranking_tiebreak_tuple(row: dict[str, Any]) -> tuple[Any, ...]:
    matches = row.get("requirement_matches", []) or []
    direct_core = sum(
        1
        for match in matches
        if match.get("match_label") == "direct"
        and match.get("importance") in {"core", "deal_breaker", "required"}
    )
    core_coverage = sum(
        1
        for match in matches
        if match.get("importance") in {"core", "deal_breaker", "required"}
    )
    unique_evidence = len(
        {
            evidence_id
            for match in matches
            for evidence_id in match.get("evidence_ids", []) or []
            if evidence_id
        }
    )

    # Alphabetical title is inverted by callers that sort descending, so use a
    # deterministic negative-code tuple rather than relying on insertion order.
    title_key = _normalise_key(row.get("display_title") or row.get("title"))
    inverse_title = tuple(-ord(character) for character in title_key)

    return (
        direct_core,
        core_coverage,
        int(bool(row.get("currently_in_resume"))),
        unique_evidence,
        int(row.get("support_score", 0) or 0),
        inverse_title,
    )


def _sort_rows_with_near_ties(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    numeric = sorted(
        rows,
        key=lambda row: (
            int(row.get("final_score", 0) or 0),
            _normalise_key(row.get("display_title") or row.get("title")),
        ),
        reverse=True,
    )
    output: list[dict[str, Any]] = []
    index = 0

    while index < len(numeric):
        anchor_score = int(numeric[index].get("final_score", 0) or 0)
        cluster: list[dict[str, Any]] = []

        while index < len(numeric):
            score = int(numeric[index].get("final_score", 0) or 0)
            if anchor_score - score > NEAR_TIE_MARGIN:
                break
            cluster.append(numeric[index])
            index += 1

        cluster.sort(
            key=lambda row: (
                _ranking_tiebreak_tuple(row),
                int(row.get("final_score", 0) or 0),
            ),
            reverse=True,
        )
        output.extend(cluster)

    return output


def rank_projects_deterministically(
    *,
    ranked_rows: list[dict[str, Any]],
    project_candidates: list[dict[str, Any]],
    stable_analysis: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Replace AI numeric ranking with fixed requirement-linked Python scores."""
    qualification_scope = stable_analysis.get("qualification_first_scope_sha256")
    ranking_version = QUALIFICATION_PROJECT_RANKING_VERSION if qualification_scope else PROJECT_RANKING_VERSION
    requirements = _requirement_index(stable_analysis)
    if not requirements:
        raise ValueError(
            "Phase 6B.1 requires stable_analysis.canonical_requirements. "
            "Run Phase 6A.1C analysis before tailoring."
        )

    candidate_by_key = {
        _candidate_project_key(candidate): candidate
        for candidate in project_candidates
        if _candidate_project_key(candidate)
    }
    profile = build_candidate_evidence_profile(project_candidates)
    profile_by_key = _evidence_records_by_project(profile)

    output: list[dict[str, Any]] = []
    debug_rows: list[dict[str, Any]] = []

    for original_row in ranked_rows:
        row = deepcopy(original_row)
        key = _normalise_key(row.get("title") or row.get("display_title"))
        candidate = candidate_by_key.get(key)
        project_profile = profile_by_key.get(key)

        if candidate is None or project_profile is None:
            continue

        matches, mapping_debug = _extract_requirement_matches(
            row=row,
            candidate=candidate,
            project_profile=project_profile,
            requirements=requirements,
        )

        coverage, coverage_by_requirement = _coverage_points(
            matches, requirements, qualification_first=bool(qualification_scope)
        )
        support_score, support_components = _candidate_support_score(candidate)

        # Relevance dominates. Evidence quality can improve a relevant project,
        # but cannot make an unrelated project win.
        deterministic_score = 0
        if coverage > 0:
            deterministic_score = min(100, round(coverage * 2.0 + support_score))

        enriched_matches: list[dict[str, Any]] = []
        for match in matches:
            requirement = requirements.get(match["requirement_id"], {})
            enriched_matches.append(
                {
                    **match,
                    "requirement_text": _clean_text(requirement.get("text")),
                    "importance": _normalise_key(requirement.get("importance")),
                    "group_weight_fraction": float(
                        requirement.get("group_weight_fraction", 1.0) or 1.0
                    ),
                    "coverage_points": coverage_by_requirement.get(
                        match["requirement_id"], 0.0
                    ),
                }
            )

        ranking_reason, explanation_debug = _project_ranking_explanation(
            enriched_matches, qualification_first=bool(qualification_scope)
        )
        requirement_relationships = _build_requirement_relationships(
            requirements=requirements,
            matches=enriched_matches,
            mapping_debug=mapping_debug,
            coverage_by_requirement=coverage_by_requirement,
        )
        project_relevance = _build_project_relevance_summary(
            relationships=requirement_relationships,
            project_profile=project_profile,
        )

        row.update(
            {
                "project_id": project_profile["project_id"],
                "candidate_profile_fingerprint": profile["fingerprint"],
                "requirement_matches": enriched_matches,
                "deterministic_coverage_score": round(coverage, 4),
                "support_score": support_score,
                "support_components": support_components,
                "ai_diagnostic_final_score": int(row.get("final_score", 0) or 0),
                "final_score": deterministic_score,
                "relevance_score": round(min(5.0, coverage / 6.0), 2),
                "reason": ranking_reason,
                "ranking_explanation": explanation_debug,
                "ranking_version": ranking_version,
                "ranking_owner": "python_deterministic_evidence_mapping",
                "mapping_debug": mapping_debug,
                "project_relevance": project_relevance,
            }
        )

        if qualification_scope:
            row["qualification_first_scope_sha256"] = qualification_scope

        # Keep the legacy text lists for the existing bullet-writing/UI shape,
        # but derive them from canonical requirement rows.
        row["matched_jd_requirements"] = [
            match["requirement_text"]
            for match in enriched_matches
            if match["match_label"] == "direct"
        ]
        row["transferable_jd_requirements"] = [
            match["requirement_text"]
            for match in enriched_matches
            if match["match_label"] in {"transferable", "weak"}
        ]

        output.append(row)
        debug_rows.append(
            {
                "project_id": project_profile["project_id"],
                "title": project_profile["title"],
                "deterministic_score": deterministic_score,
                "coverage_score": round(coverage, 4),
                "support_score": support_score,
                "requirement_matches": enriched_matches,
                "project_relevance": deepcopy(project_relevance),
                "ranking_explanation": explanation_debug,
                "mapping_debug": mapping_debug,
            }
        )

    # Stable near-tie ordering. Rows within five points use evidence-linked
    # tie-breakers rather than the AI's small numeric fluctuations.
    if qualification_scope:
        output.sort(key=lambda row: (_qualification_points(row, set()), _ranking_tiebreak_tuple(row)),
                    reverse=True)
    else:
        output = _sort_rows_with_near_ties(output)

    return output, {
        "ranking_version": ranking_version,
        "near_tie_margin": NEAR_TIE_MARGIN,
        "evidence_mapping_version": EVIDENCE_MAPPING_VERSION,
        "candidate_profile": profile,
        "projects": debug_rows,
    }


def _qualification_points(row, covered):
    by_requirement = {}
    for match in row.get("requirement_matches", ()):
        rid, lane = match.get("requirement_id"), match.get("importance")
        if not rid or rid in covered or lane not in _IMPORTANCE_POINTS:
            continue
        prior_lane, prior_points = by_requirement.get(rid, (lane, 0.0))
        if prior_lane != lane:
            raise ValueError("A qualification requirement has conflicting project coverage lanes")
        by_requirement[rid] = (lane, max(prior_points, float(match.get("coverage_points") or 0)))
    return tuple(sum(points for lane, points in by_requirement.values() if lane in lanes)
                 for lanes in (_HARD_LANES, {"preferred"}, {"supporting"}))


def select_complementary_projects(
    *,
    ranked_rows: list[dict[str, Any]],
    selected_count: int,
    competition_trace: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Greedily select a stable project set with unique-coverage bonuses."""
    scopes = {row.get("qualification_first_scope_sha256") for row in ranked_rows}
    qualification_scope = any(scopes)
    if qualification_scope and len(scopes) != 1:
        raise ValueError("Cannot select projects from different qualification scopes")
    remaining = [deepcopy(row) for row in ranked_rows]
    selected: list[dict[str, Any]] = []
    covered_requirements: set[str] = set()
    selection_debug: list[dict[str, Any]] = []

    while remaining and len(selected) < selected_count:
        candidates: list[tuple[dict[str, Any], float, float, float]] = []

        for row in remaining:
            matches = row.get("requirement_matches", []) or []
            unique_points = sum(
                float(match.get("coverage_points", 0.0) or 0.0)
                for match in matches
                if match.get("requirement_id") not in covered_requirements
            )
            overlap_points = sum(
                float(match.get("coverage_points", 0.0) or 0.0)
                for match in matches
                if match.get("requirement_id") in covered_requirements
            )
            unique_bonus = min(12.0, unique_points * 0.35)
            overlap_penalty = min(6.0, overlap_points * 0.12)
            selection_score = float(row.get("final_score", 0) or 0) + unique_bonus - overlap_penalty
            candidates.append((row, selection_score, unique_bonus, overlap_penalty))

        best_numeric = max(item[1] for item in candidates)
        near_tied = [
            item
            for item in candidates
            if best_numeric - item[1] <= NEAR_TIE_MARGIN
        ]
        near_tied.sort(
            key=lambda item: (
                sum(
                    1
                    for match in item[0].get("requirement_matches", []) or []
                    if match.get("match_label") == "direct"
                    and match.get("importance") in {"core", "deal_breaker", "required"}
                ),
                sum(
                    1
                    for match in item[0].get("requirement_matches", []) or []
                    if match.get("requirement_id") not in covered_requirements
                    and match.get("importance") in {"core", "deal_breaker", "required"}
                ),
                _ranking_tiebreak_tuple(item[0]),
                item[1],
            ),
            reverse=True,
        )

        if qualification_scope:
            near_tied = sorted(candidates, key=lambda item: (
                _qualification_points(item[0], covered_requirements),
                _qualification_points(item[0], set()), _ranking_tiebreak_tuple(item[0]), item[1],
            ), reverse=True)
        chosen, selection_score, unique_bonus, overlap_penalty = near_tied[0]
        if competition_trace is not None:
            tie_positions = {item[0].get("project_id"): position
                             for position, item in enumerate(near_tied, 1)}
            competition_trace.append({
                "step": len(selected) + 1,
                "near_tie_margin": NEAR_TIE_MARGIN,
                "covered_requirement_ids_before_selection": sorted(covered_requirements),
                "candidates": [
                    {
                        "project_id": row.get("project_id"),
                        "title": row.get("display_title") or row.get("title"),
                        "base_score": row.get("final_score"),
                        "unique_coverage_bonus": round(bonus, 4),
                        "overlap_penalty": round(penalty, 4),
                        "selection_score": round(adjusted, 4),
                        "near_tie_order": tie_positions.get(row.get("project_id")),
                        "selected": row is chosen,
                        "decision": ("selected" if row is chosen else
                                     "outside_near_tie_window" if row.get("project_id") not in tie_positions
                                     else "lower_near_tie_order"),
                    }
                    for row, adjusted, bonus, penalty in candidates
                ],
            })
        chosen["selection_score"] = round(selection_score, 4)
        chosen["unique_coverage_bonus"] = round(unique_bonus, 4)
        chosen["overlap_penalty"] = round(overlap_penalty, 4)
        chosen["selection_rank"] = len(selected) + 1
        chosen_match_ids = {
            _clean_text(match.get("requirement_id"))
            for match in chosen.get("requirement_matches", []) or []
            if _clean_text(match.get("requirement_id"))
        }
        chosen_relevance = chosen.get("project_relevance")
        if isinstance(chosen_relevance, dict):
            chosen_relevance["unique_coverage_requirement_ids"] = sorted(
                chosen_match_ids - covered_requirements
            )
            chosen_relevance["overlapping_coverage_requirement_ids"] = sorted(
                chosen_match_ids & covered_requirements
            )
            chosen_relevance["coverage_comparison_scope"] = "selection_step"
            chosen_relevance["selected_by_complementary_policy"] = True
        selected.append(chosen)

        newly_covered = chosen_match_ids
        covered_requirements.update(newly_covered)

        selection_debug.append(
            {
                "selection_rank": len(selected),
                "project_id": chosen.get("project_id"),
                "title": chosen.get("display_title") or chosen.get("title"),
                "base_score": chosen.get("final_score", 0),
                "selection_score": round(selection_score, 4),
                "unique_coverage_bonus": round(unique_bonus, 4),
                "overlap_penalty": round(overlap_penalty, 4),
                "covered_requirement_ids_after_selection": sorted(covered_requirements),
                "near_tied_project_ids": [
                    item[0].get("project_id") for item in near_tied
                ],
            }
        )

        chosen_id = chosen.get("project_id")
        remaining = [row for row in remaining if row.get("project_id") != chosen_id]

    selected_ids = {row.get("project_id") for row in selected}
    unselected = [
        deepcopy(row)
        for row in ranked_rows
        if row.get("project_id") not in selected_ids
    ]
    for row in unselected:
        match_ids = {
            _clean_text(match.get("requirement_id"))
            for match in row.get("requirement_matches", []) or []
            if _clean_text(match.get("requirement_id"))
        }
        relevance = row.get("project_relevance")
        if isinstance(relevance, dict):
            relevance["unique_coverage_requirement_ids"] = sorted(
                match_ids - covered_requirements
            )
            relevance["overlapping_coverage_requirement_ids"] = sorted(
                match_ids & covered_requirements
            )
            relevance["coverage_comparison_scope"] = "final_selected_set"
            relevance["selected_by_complementary_policy"] = False
    final_order = selected + unselected

    return final_order, selection_debug


def _fallback_suitability_label(score: int) -> str:
    """Return a coarse evidence-quality label, not a JD-relevance score."""
    if score >= 18:
        return "high"
    if score >= 10:
        return "medium"
    return "low"


def _has_proven_project_jd_coverage(row: dict[str, Any]) -> bool:
    """Return whether deterministic project evidence supports any JD requirement."""
    coverage = float(
        row.get("deterministic_coverage_score", 0.0)
        or 0.0
    )
    matches = [
        match
        for match in row.get("requirement_matches", []) or []
        if isinstance(match, dict)
        and _normalise_match_label(
            match.get("match_label", "none")
        )
        != "none"
    ]
    return bool(coverage > 0.0 and matches)


def build_low_confidence_project_selection(
    *,
    ranked_rows: list[dict[str, Any]],
    selected_count: int,
) -> dict[str, Any]:
    """Describe fallback project slots without manufacturing JD relevance."""
    bounded_count = max(
        0,
        min(int(selected_count or 0), len(ranked_rows)),
    )
    selected_rows = list(ranked_rows[:bounded_count])
    selected_ids = {
        _clean_text(row.get("project_id"))
        for row in selected_rows
        if _clean_text(row.get("project_id"))
    }

    low_confidence_rows = [
        row
        for row in ranked_rows
        if not _has_proven_project_jd_coverage(row)
    ]
    selected_low_confidence_rows = [
        row
        for row in selected_rows
        if not _has_proven_project_jd_coverage(row)
    ]
    selected_low_confidence_ids = {
        _clean_text(row.get("project_id"))
        for row in selected_low_confidence_rows
        if _clean_text(row.get("project_id"))
    }

    eligible: list[dict[str, Any]] = []
    for row in low_confidence_rows:
        support_score = int(row.get("support_score", 0) or 0)
        components = row.get("support_components") or {}
        if not isinstance(components, dict):
            components = {}

        evidence_completeness = int(
            components.get("evidence_completeness", 0)
            or 0
        )
        impact_scope = int(
            components.get("impact_scope", 0)
            or 0
        )

        reasons: list[str] = []
        if evidence_completeness >= 12:
            reasons.append("rich concrete project evidence")
        elif evidence_completeness >= 6:
            reasons.append("usable concrete project evidence")
        else:
            reasons.append("limited concrete project evidence")

        if impact_scope >= 5:
            reasons.append("demonstrated project scope or impact")
        elif impact_scope >= 2:
            reasons.append("some demonstrated project scope")

        if bool(row.get("currently_in_resume")):
            reasons.append("already supported by the current resume")
        if bool(row.get("in_evidence_library")):
            reasons.append("has Evidence Library support")

        project_id = _clean_text(row.get("project_id"))
        eligible.append(
            {
                "project_id": project_id,
                "title": _clean_text(row.get("title")),
                "display_title": _clean_text(
                    row.get("display_title")
                    or row.get("title")
                ),
                "selected_by_default": project_id in selected_ids,
                "selected_as_low_confidence_fallback": (
                    project_id in selected_low_confidence_ids
                ),
                "selection_rank": (
                    int(row.get("selection_rank"))
                    if row.get("selection_rank") is not None
                    else None
                ),
                "jd_coverage": "none",
                "selection_basis": "deterministic_fallback_suitability_only",
                "has_proven_jd_coverage": False,
                "fallback_suitability": (
                    _fallback_suitability_label(support_score)
                ),
                "fallback_suitability_score": support_score,
                "support_components": {
                    "evidence_completeness": evidence_completeness,
                    "impact_scope": impact_scope,
                },
                "fallback_reasons": reasons,
            }
        )

    eligible.sort(
        key=lambda item: (
            0
            if item["selected_as_low_confidence_fallback"]
            else 1,
            (
                item["selection_rank"]
                if item["selection_rank"] is not None
                else 10**9
            ),
            -int(item["fallback_suitability_score"]),
            _normalise_key(
                item.get("display_title")
                or item.get("title")
            ),
        )
    )

    fallback_slot_count = len(selected_low_confidence_rows)
    active = fallback_slot_count > 0

    if active:
        reason = (
            f"{fallback_slot_count} configured project slot(s) could not be "
            "filled by projects with proven canonical JD coverage. The "
            "current choices are deterministic fallback recommendations; "
            "fallback suitability reflects evidence quality only."
        )
    else:
        reason = (
            "All currently selected project slots have proven deterministic "
            "canonical JD coverage; no low-confidence fallback choice is needed."
        )

    return {
        "policy_version": LOW_CONFIDENCE_SELECTION_VERSION,
        "active": active,
        "reason": reason,
        "selected_project_count": bounded_count,
        "evidence_grounded_selected_count": (
            bounded_count - fallback_slot_count
        ),
        "fallback_slot_count": fallback_slot_count,
        "default_selected_project_ids": [
            _clean_text(row.get("project_id"))
            for row in selected_rows
            if _clean_text(row.get("project_id"))
        ],
        "default_low_confidence_project_ids": [
            _clean_text(row.get("project_id"))
            for row in selected_low_confidence_rows
            if _clean_text(row.get("project_id"))
        ],
        "eligible_low_confidence_candidates": eligible,
        "selection_source": "deterministic_default",
        "user_override_project_ids": [],
    }


def apply_low_confidence_project_override(
    *,
    ranked_rows: list[dict[str, Any]],
    selected_count: int,
    override_project_ids: list[str] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Apply an application-local fallback choice without changing JD relevance."""
    rows = [deepcopy(row) for row in ranked_rows]
    policy = build_low_confidence_project_selection(
        ranked_rows=rows,
        selected_count=selected_count,
    )
    bounded_count = int(policy.get("selected_project_count", 0) or 0)
    system_selected = list(rows[:bounded_count])
    system_default_ids = [
        _clean_text(row.get("project_id"))
        for row in system_selected
        if _clean_text(row.get("project_id"))
    ]
    system_default_titles = [
        _clean_text(row.get("display_title") or row.get("title"))
        for row in system_selected
    ]
    system_low_rows = [
        row
        for row in system_selected
        if not _has_proven_project_jd_coverage(row)
    ]
    system_low_ids = [
        _clean_text(row.get("project_id"))
        for row in system_low_rows
        if _clean_text(row.get("project_id"))
    ]

    requested_ids: list[str] = []
    for value in override_project_ids or []:
        project_id = _clean_text(value)
        if project_id and project_id not in requested_ids:
            requested_ids.append(project_id)

    eligible_ids = {
        _clean_text(item.get("project_id"))
        for item in policy.get("eligible_low_confidence_candidates", []) or []
        if isinstance(item, dict)
        and _clean_text(item.get("project_id"))
    }
    fallback_slot_count = int(policy.get("fallback_slot_count", 0) or 0)

    override_status = "not_requested"
    selection_source = "deterministic_default"
    final_rows = rows

    requested_is_valid = bool(
        fallback_slot_count > 0
        and len(requested_ids) == fallback_slot_count
        and len(set(requested_ids)) == fallback_slot_count
        and set(requested_ids).issubset(eligible_ids)
    )

    if requested_ids and not policy.get("active"):
        override_status = "not_applicable"
    elif requested_ids and not requested_is_valid:
        override_status = "ignored_invalid"
    elif requested_is_valid and set(requested_ids) == set(system_low_ids):
        override_status = "matches_default"
    elif requested_is_valid:
        requested_set = set(requested_ids)
        chosen_low_rows = [
            row
            for row in rows
            if _clean_text(row.get("project_id")) in requested_set
            and not _has_proven_project_jd_coverage(row)
        ]
        low_slot_indexes = [
            index
            for index, row in enumerate(system_selected)
            if not _has_proven_project_jd_coverage(row)
        ]

        if (
            len(chosen_low_rows) == fallback_slot_count
            and len(low_slot_indexes) == fallback_slot_count
        ):
            final_selected = list(system_selected)
            for slot_index, replacement in zip(
                low_slot_indexes,
                chosen_low_rows,
            ):
                final_selected[slot_index] = replacement

            final_selected_ids = {
                _clean_text(row.get("project_id"))
                for row in final_selected
                if _clean_text(row.get("project_id"))
            }
            final_rows = final_selected + [
                row
                for row in rows
                if _clean_text(row.get("project_id"))
                not in final_selected_ids
            ]

            # Preserve the system rank for provenance, then make selection_rank
            # describe the actual project set that will enter bullet generation.
            for row in final_rows:
                if row.get("selection_rank") is not None:
                    row["system_selection_rank"] = row.get("selection_rank")
                row.pop("selection_rank", None)
            for index, row in enumerate(
                final_rows[:bounded_count],
                start=1,
            ):
                row["selection_rank"] = index

            override_status = "applied"
            selection_source = "user_override"
        else:
            override_status = "ignored_invalid"

    final_selected = list(final_rows[:bounded_count])
    final_ids = [
        _clean_text(row.get("project_id"))
        for row in final_selected
        if _clean_text(row.get("project_id"))
    ]
    final_titles = [
        _clean_text(row.get("display_title") or row.get("title"))
        for row in final_selected
    ]
    final_low_rows = [
        row
        for row in final_selected
        if not _has_proven_project_jd_coverage(row)
    ]
    final_low_ids = [
        _clean_text(row.get("project_id"))
        for row in final_low_rows
        if _clean_text(row.get("project_id"))
    ]

    title_by_id = {
        _clean_text(row.get("project_id")): _clean_text(
            row.get("display_title") or row.get("title")
        )
        for row in rows
        if _clean_text(row.get("project_id"))
    }
    removed_ids = [
        project_id
        for project_id in system_low_ids
        if project_id not in set(final_low_ids)
    ]
    added_ids = [
        project_id
        for project_id in final_low_ids
        if project_id not in set(system_low_ids)
    ]
    overrides = [
        {
            "removed_project_id": removed_id,
            "removed_title": title_by_id.get(removed_id, ""),
            "added_project_id": added_id,
            "added_title": title_by_id.get(added_id, ""),
        }
        for removed_id, added_id in zip(removed_ids, added_ids)
    ]

    policy.update(
        {
            "system_default": {
                "project_ids": system_default_ids,
                "titles": system_default_titles,
                "low_confidence_project_ids": system_low_ids,
            },
            "requested_override_project_ids": requested_ids,
            "user_override_project_ids": (
                list(requested_ids)
                if selection_source == "user_override"
                else []
            ),
            "override_scope": "application_local",
            "override_status": override_status,
            "selection_source": selection_source,
            "selection_timing": "pre_generation",
            "final_selection": {
                "project_ids": final_ids,
                "titles": final_titles,
                "low_confidence_project_ids": final_low_ids,
            },
            "overrides": overrides,
        }
    )
    return final_rows, policy


def build_project_selection_preview(
    *,
    project_candidates: list[dict[str, Any]],
    stable_analysis: dict[str, Any],
    selected_count: int,
) -> dict[str, Any]:
    """Build the Python-owned project selection before any model call.

    Phase 6B.1 replaces model-proposed requirement links and numeric project
    scores with deterministic evidence mapping. Seed neutral factual rows and
    run the same rank/select functions used by paid generation.
    """
    neutral_rows = [
        {
            "title": _clean_text(candidate.get("title") or candidate.get("display_title")),
            "display_title": _clean_text(candidate.get("display_title") or candidate.get("title")),
            "final_score": 0,
            "requirement_matches": [],
            "matched_jd_requirements": [],
            "transferable_jd_requirements": [],
        }
        for candidate in project_candidates
        if isinstance(candidate, dict)
        and _clean_text(candidate.get("title") or candidate.get("display_title"))
    ]

    ranked_rows, ranking_debug = rank_projects_deterministically(
        ranked_rows=neutral_rows,
        project_candidates=project_candidates,
        stable_analysis=stable_analysis,
    )
    ranked_rows, complementary_debug = select_complementary_projects(
        ranked_rows=ranked_rows,
        selected_count=selected_count,
    )
    low_confidence = build_low_confidence_project_selection(
        ranked_rows=ranked_rows,
        selected_count=selected_count,
    )

    bounded_count = int(low_confidence.get("selected_project_count", 0) or 0)
    selected_projects: list[dict[str, Any]] = []
    for row in ranked_rows[:bounded_count]:
        matches = [
            match
            for match in row.get("requirement_matches", []) or []
            if isinstance(match, dict)
            and _normalise_match_label(match.get("match_label", "none")) != "none"
        ]
        best_label = "none"
        if matches:
            best_label = max(
                (_normalise_match_label(match.get("match_label", "none")) for match in matches),
                key=lambda label: _MATCH_ORDER.get(label, 0),
            )
        selected_projects.append(
            {
                "project_id": _clean_text(row.get("project_id")),
                "title": _clean_text(row.get("title")),
                "display_title": _clean_text(row.get("display_title") or row.get("title")),
                "has_proven_jd_coverage": _has_proven_project_jd_coverage(row),
                "best_match_label": best_label,
                "deterministic_coverage_score": float(row.get("deterministic_coverage_score", 0.0) or 0.0),
                "final_score": int(row.get("final_score", 0) or 0),
                "project_relevance": deepcopy(
                    row.get("project_relevance", {}) or {}
                ),
            }
        )

    fingerprint_payload = {
        "ranking_version": ranking_debug["ranking_version"],
        "evidence_mapping_version": EVIDENCE_MAPPING_VERSION,
        "selected_count": bounded_count,
        "candidate_profile_fingerprint": (ranking_debug.get("candidate_profile", {}) or {}).get("fingerprint", ""),
        "ranked_rows": [
            {
                "project_id": _clean_text(row.get("project_id")),
                "final_score": int(row.get("final_score", 0) or 0),
                "coverage": float(row.get("deterministic_coverage_score", 0.0) or 0.0),
                "matches": [
                    {
                        "requirement_id": _clean_text(match.get("requirement_id")),
                        "match_label": _normalise_match_label(match.get("match_label", "none")),
                        "coverage_points": float(match.get("coverage_points", 0.0) or 0.0),
                    }
                    for match in row.get("requirement_matches", []) or []
                    if isinstance(match, dict)
                ],
            }
            for row in ranked_rows
        ],
    }
    preview_fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    return {
        "preview_version": "phase6b1-pre-generation-project-selection-v1",
        "project_relevance_metadata_version": (
            PROJECT_RELEVANCE_METADATA_VERSION
        ),
        "preview_fingerprint": preview_fingerprint,
        "selected_count": bounded_count,
        "system_selected_projects": selected_projects,
        "low_confidence_selection": low_confidence,
        "ranking_debug": {
            "ranking_version": ranking_debug.get("ranking_version"),
            "evidence_mapping_version": ranking_debug.get("evidence_mapping_version"),
            "complementary_selection": complementary_debug,
        },
    }


def _collect_supported_skill_candidates(
    *,
    resume_profile: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    selected_project_identity_index: dict[str, Any],
    raw_result: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    candidates: dict[str, dict[str, Any]] = {}

    # AI skill lines are retained elsewhere as diagnostics, but they do not
    # control the canonical display spelling or category. This keeps the final
    # Skills section stable across equivalent generations.

    def add(
        value: Any,
        *,
        source: str,
        category_hint: str = "",
        selected_project: bool = False,
        selected_project_match_method: str = "",
    ) -> None:
        display = _clean_text(value)
        key = _normalise_skill_key(display)
        if not key or key in _SOFT_SKILL_LINE_TERMS:
            return

        row = candidates.setdefault(
            key,
            {
                "skill": display,
                "skill_key": key,
                "sources": set(),
                "source_provenance": [],
                "category_hints": [],
                "selected_project_support": False,
                "selected_project_support_methods": set(),
                "resume_support": False,
                "evidence_titles": set(),
                "supporting_project_evidence": [],
            },
        )
        row["sources"].add(source)
        provenance = {
            "source": source,
            "evidence_id": "",
            "evidence_title": "",
            "source_field": source.rsplit(".", 1)[-1],
        }
        if provenance not in row["source_provenance"]:
            row["source_provenance"].append(provenance)

        # Equivalent skill identities may come from both the frozen resume
        # snapshot and the current Evidence Library. Keep one deterministic
        # identity, but prefer the user's current Evidence Library spelling for
        # new tailoring output (for example GitHub Actions (CI)).
        if source.startswith("evidence_library"):
            row["skill"] = display

        if category_hint:
            row["category_hints"].append(category_hint)
        if selected_project:
            row["selected_project_support"] = True
            if selected_project_match_method:
                row["selected_project_support_methods"].add(
                    selected_project_match_method
                )
        if source.startswith("resume"):
            row["resume_support"] = True

    resume_skills = resume_profile.get("skills", {}) or {}
    if isinstance(resume_skills, dict):
        for group, values in resume_skills.items():
            for value in values or []:
                add(value, source=f"resume.{group}", category_hint=group)

    for item in evidence_items:
        if not isinstance(item, dict):
            continue

        title = _clean_text(item.get("title"))
        selected, selected_match_method = (
            match_evidence_project_to_selected(
                item,
                selected_project_identity_index,
            )
        )

        for value in item.get("skills", []) or []:
            add(
                value,
                source="evidence_library.skill",
                category_hint="skill",
                selected_project=selected,
                selected_project_match_method=selected_match_method,
            )
            key = _normalise_skill_key(value)
            if key in candidates and title:
                candidates[key]["evidence_titles"].add(title)
            if key in candidates:
                candidates[key]["source_provenance"].append({
                    "source": "evidence_library",
                    "source_field": "skills",
                    "evidence_id": item.get("id") or item.get("evidence_id") or "",
                    "evidence_title": title,
                })

        for value in item.get("tools", []) or []:
            add(
                value,
                source="evidence_library.tool",
                category_hint="tool",
                selected_project=selected,
                selected_project_match_method=selected_match_method,
            )
            key = _normalise_skill_key(value)
            if key in candidates and title:
                candidates[key]["evidence_titles"].add(title)
            if key in candidates:
                candidates[key]["source_provenance"].append({
                    "source": "evidence_library",
                    "source_field": "tools",
                    "evidence_id": item.get("id") or item.get("evidence_id") or "",
                    "evidence_title": title,
                })

        for field in ("skills", "tools"):
            for value in item.get(field) or []:
                key = _normalise_skill_key(value)
                if key in candidates and title:
                    candidates[key]["supporting_project_evidence"].append({
                        "title": title,
                        "subtitle": _clean_text(item.get("subtitle")),
                        "display_title": _clean_text(item.get("display_title")),
                        "project_id": _clean_text(item.get("project_id")),
                        "evidence_id": item.get("id") or item.get("evidence_id"),
                        "content_fingerprint": item.get("content_fingerprint"),
                        "source_field": field,
                        "source_label": _clean_text(value),
                        "generated_project_support": selected,
                        "generated_match_method": selected_match_method,
                    })

    return candidates


def _skill_category(skill: str, hints: list[str]) -> str:
    key = _normalise_skill_key(skill)
    hint_text = " ".join(_normalise_key(value) for value in hints)
    from tailoring.technology_display import intrinsic_category

    intrinsic = intrinsic_category(skill)
    if intrinsic:
        return intrinsic

    if key in _GAME_ENGINE_HINTS or any(term in key for term in ("game ", "gameplay", "unity", "unreal", "fmod")):
        return "Frameworks & Libraries" if any(term in key for term in ("unity", "unreal", "fmod")) else "Technical Skills"
    if key in _AI_DATA_HINTS or any(term in key for term in ("machine learning", "rag", "llm", "data ", "openai")):
        return "Frameworks & Libraries" if "openai" in key else "Databases & Data"
    if key in _BACKEND_HINTS or any(term in key for term in ("database", "backend", "postgres", "supabase", "security", "api")):
        return "Databases & Data" if any(term in key for term in ("database", "postgres", "supabase", "sql")) else "Technical Skills"
    if key in _WEB_APP_HINTS or any(term in key for term in ("android", "frontend", "react", "web ", "mobile")):
        return "Frameworks & Libraries" if any(term in key for term in ("react", "jetpack", "streamlit", "angular", "vue")) else "Technical Skills"
    if key in _PROGRAMMING_LANGUAGE_KEYS or "language" in hint_text or "languages" in hint_text:
        return "Programming"
    if key in _TOOL_HINTS or "tool" in hint_text or "tools" in hint_text:
        return "Tools & Platforms"
    if "framework" in hint_text:
        return "Frameworks & Libraries"
    if "platform" in hint_text:
        return "Tools & Platforms"
    if "concept" in hint_text:
        return "Technical Skills"
    return "Technical Skills"


def _frozen_baseline_skill_match(skill_key: str, requirement: dict[str, Any]) -> str:
    """Prioritize *already credited* exact skill evidence; never grant new credit.

    This is a tailoring selection hint only. The native stable scorer and the
    Phase 8 actual-DOCX approval gate remain authoritative.
    """
    label = _normalise_match_label(requirement.get("match_label"))
    if label not in {"direct", "transferable"}:
        return ""
    for evidence in requirement.get("evidence") or []:
        if not isinstance(evidence, dict):
            continue
        if str(evidence.get("section") or "") != "skills":
            continue
        if not str(evidence.get("source") or "").startswith("resume_profile.skills."):
            continue
        if _normalise_skill_key(evidence.get("text")) == skill_key:
            return label
    return ""


@reuse_skill_relevance
def _skill_requirement_relevance(
    skill: str,
    requirements: dict[str, dict[str, Any]],
    *, qualification_first=True,
) -> tuple[int, bool, bool, list[str], list[dict[str, Any]]]:
    """Score one evidence-supported skill against canonical JD requirements.

    Recognised requirements remain wholly owned by the Phase 6D taxonomy. For
    unrecognised requirements, only explicit non-generic tokens may establish
    relevance; a skill such as ``data`` cannot become highly relevant merely
    because a JD says ``data structures and algorithms``.
    """
    key = _normalise_skill_key(skill)
    skill_tokens = _tokens(key)
    required_match = False
    preferred_match = False
    matched_ids: list[str] = []
    details: list[dict[str, Any]] = []
    best = 0

    for requirement_id, requirement in requirements.items():
        importance = _normalise_key(requirement.get("importance"))
        if qualification_first and importance not in _IMPORTANCE_POINTS:
            continue
        scoped = b229_recognition.evidence_requirement(requirement)
        if scoped:
            hit = b229_recognition.evaluate(scoped, skill, experience=False)
            if not hit:
                continue
            decision = {"label": hit[0], "b229": True}
        else:
            decision = match_requirement_to_candidate(
                requirement=requirement,
                candidate_evidence_text=skill,
            )
        taxonomy_label = decision.get("label")
        # frozen_baseline_exact_selected_skill_v1: The scorer already credited
        # this *exact* skill in the saved initial document. Preserve its JD
        # relevance for Skills selection when an isolated skill/requirement
        # ranking comparison misses a transferable relationship (e.g. cuDF/CUDA).
        # This changes no canonical requirement, match label, or score.
        if scoped is None and taxonomy_label not in {"direct", "transferable"}:
            baseline_label = (
                _frozen_baseline_skill_match(key, requirement)
                if importance in {"required", "core", "deal_breaker", "preferred"}
                else ""
            )
            if baseline_label:
                preferred = importance == "preferred"
                relevance = (
                    (5 if not preferred else 4)
                    if baseline_label == "direct"
                    else (4 if not preferred else 3)
                )
                best = max(best, relevance)
                matched_ids.append(requirement_id)
                details.append({
                    "requirement_id": requirement_id,
                    "requirement_text": _clean_text(requirement.get("text")),
                    "match_label": baseline_label,
                    "strategy": "frozen_baseline_exact_selected_skill_v1",
                    "capability_id": _clean_text(requirement.get("capability_id")),
                    "overlap": 1.0,
                })
                if preferred:
                    preferred_match = True
                else:
                    required_match = True
                continue


        if taxonomy_label is not None:
            label = _normalise_match_label(taxonomy_label)
            if label == "direct":
                relevance = 5 if importance in {"core", "deal_breaker", "required"} else 4
            elif label == "transferable":
                relevance = 4 if importance in {"core", "deal_breaker", "required"} else 3
            elif label == "weak":
                relevance = 2 if importance in {"core", "deal_breaker", "required"} else 1
            else:
                continue
            strategy = scoped.version if scoped else "phase6d_capability_taxonomy"
            capability_id = _clean_text(decision.get("capability_id"))
            overlap = 1.0
        else:
            requirement_tokens = _specific_requirement_tokens(requirement)
            specific_skill_tokens = skill_tokens - _GENERIC_SKILL_RANKING_TOKENS
            overlap_tokens = specific_skill_tokens & requirement_tokens
            if not specific_skill_tokens or not overlap_tokens:
                continue

            overlap = len(overlap_tokens) / len(specific_skill_tokens)
            exact_technical = bool(
                overlap_tokens & _EXPLICIT_TECHNICAL_TOKENS
            )
            if specific_skill_tokens <= requirement_tokens and (
                len(specific_skill_tokens) >= 2 or exact_technical
            ):
                label = "direct"
                relevance = 5 if importance in {"core", "deal_breaker", "required"} else 4
            elif len(overlap_tokens) >= 2 and overlap >= 0.75:
                label = "transferable"
                relevance = 4 if importance in {"core", "deal_breaker", "required"} else 3
            elif overlap >= 0.75 and len(specific_skill_tokens) >= 2:
                label = "weak"
                relevance = 2 if importance in {"core", "deal_breaker", "required"} else 1
            else:
                continue
            strategy = "unrecognised_explicit_skill_tokens"
            capability_id = ""

        if qualification_first and importance == "supporting":
            relevance = {"direct": 2, "transferable": 1, "weak": 0}[label]
        best = max(best, relevance)
        matched_ids.append(requirement_id)
        details.append(
            {
                "requirement_id": requirement_id,
                "requirement_text": _clean_text(requirement.get("text")),
                "match_label": label,
                "strategy": strategy,
                "capability_id": capability_id,
                "overlap": round(overlap, 4),
            }
        )
        # Weak evidence remains explainable, but does not make a candidate a
        # primary required/preferred skill by itself.
        if (
            label in {"direct", "transferable"}
            and importance in {"core", "deal_breaker", "required"}
        ):
            required_match = True
        elif label in {"direct", "transferable"} and importance == "preferred":
            preferred_match = True

    return (
        best,
        required_match,
        preferred_match,
        sorted(set(matched_ids)),
        sorted(
            details,
            key=lambda item: (
                -_MATCH_ORDER.get(item["match_label"], 0),
                item["requirement_id"],
                item["strategy"],
            ),
        ),
    )


def _skill_ranking_explanation(
    *,
    skill: str,
    match_details: list[dict[str, Any]],
    resume_support: bool,
    selected_project_support: bool,
) -> str:
    if match_details:
        primary = match_details[0]
        label = _clean_text(primary.get("match_label")).capitalize()
        reason = (
            f"{label} match to canonical JD requirement “{_clean_text(primary.get('requirement_text'))}” "
            f"through the evidence-supported skill “{_clean_text(skill)}”."
        )
        capability_id = _clean_text(primary.get("capability_id"))
        if capability_id:
            reason += f" Capability relationship: {capability_id}."
        return reason
    if selected_project_support:
        return (
            "No direct canonical JD requirement match; retained because the "
            "skill is supported by a Python-selected project."
        )
    if resume_support:
        return (
            "No direct canonical JD requirement match; retained because the "
            "skill is supported by the frozen résumé profile."
        )
    return "No direct canonical JD requirement match or supporting résumé evidence."


def build_deterministic_skills_result(
    *,
    raw_result: dict[str, Any],
    resume_profile: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    stable_analysis: dict[str, Any],
    selected_projects_result: dict[str, Any] | None = None,
    max_items: int = 20,
) -> dict[str, Any]:
    """Build stable Skills lines and Python-owned priority metadata."""
    requirements = _requirement_index(stable_analysis)
    if not requirements:
        raise ValueError(
            "Phase 6B Skills ranking requires stable_analysis.canonical_requirements."
        )
    qualification_scope = bool(stable_analysis.get("qualification_first_scope_sha256"))
    skill_version = QUALIFICATION_SKILL_RANKING_VERSION if qualification_scope else SKILL_RANKING_VERSION

    selected_projects = [
        project
        for project in (
            (selected_projects_result or {}).get(
                "recommended_projects",
                [],
            )
            or []
        )
        if isinstance(project, dict)
    ]
    selected_project_identity_index = (
        build_selected_project_identity_index(
            selected_projects=selected_projects,
            evidence_items=evidence_items,
        )
    )

    candidates = _collect_supported_skill_candidates(
        resume_profile=resume_profile,
        evidence_items=evidence_items,
        selected_project_identity_index=(
            selected_project_identity_index
        ),
        raw_result=raw_result,
    )

    rows: list[dict[str, Any]] = []

    prepared_relevance = prepare_skill_relevance(_skill_requirement_relevance, requirements)
    for candidate in candidates.values():
        (
            relevance,
            required_match,
            preferred_match,
            requirement_ids,
            match_details,
        ) = prepared_relevance(candidate["skill"], qualification_first=qualification_scope)

        source_count = len(candidate["sources"])
        evidence_strength = min(
            5,
            1
            + min(2, source_count)
            + (1 if candidate["resume_support"] else 0)
            + (1 if candidate["selected_project_support"] else 0),
        )

        raw_jd_relevance = relevance
        if relevance == 0:
            relevance = 3 if candidate["selected_project_support"] else 2 if candidate["resume_support"] else 1

        priority_score = (
            relevance * 12
            + evidence_strength * 6
            + (8 if candidate["selected_project_support"] else 0)
            + (3 if candidate["resume_support"] else 0)
        )

        rows.append(
            {
                "skill": candidate["skill"],
                "skill_key": candidate["skill_key"],
                "category": _skill_category(candidate["skill"], candidate["category_hints"]),
                "jd_relevance": relevance,
                "b243_jd_relevance": raw_jd_relevance,
                "evidence_strength": evidence_strength,
                "required_match": required_match,
                "preferred_match": preferred_match,
                "matched_requirement_ids": requirement_ids,
                "requirement_match_details": match_details,
                "matched_capability_ids": sorted(
                    {
                        _clean_text(item.get("capability_id"))
                        for item in match_details
                        if _clean_text(item.get("capability_id"))
                    }
                ),
                "selected_project_support": candidate["selected_project_support"],
                "selected_project_support_methods": sorted(
                    candidate["selected_project_support_methods"]
                ),
                "resume_support": candidate["resume_support"],
                "evidence_titles": sorted(candidate["evidence_titles"]),
                "supporting_project_evidence": candidate["supporting_project_evidence"],
                "skill_sources": sorted(candidate["sources"]),
                "source_provenance": candidate["source_provenance"],
                "deterministic_priority_score": priority_score,
                "reason": _skill_ranking_explanation(
                    skill=candidate["skill"],
                    match_details=match_details,
                    resume_support=candidate["resume_support"],
                    selected_project_support=candidate["selected_project_support"],
                ),
                "ranking_version": skill_version,
            }
        )

    rows.sort(
        key=lambda row: (
            row["deterministic_priority_score"],
            int(row["required_match"]),
            int(row["preferred_match"]),
            int(row["selected_project_support"]),
            int(row["resume_support"]),
            -_CATEGORY_ORDER.get(row["category"].lower(), 99),
            tuple(-ord(character) for character in _normalise_key(row["skill"])),
        ),
        reverse=True,
    )

    from tailoring.technology_first_skill_admission import (
        VERSION as visible_admission_version,
        assess_visible_skill_admission,
    )
    for row in rows:
        admission = assess_visible_skill_admission(
            row,
            stable_analysis=stable_analysis,
            candidate_rows=rows,
        )
        row["visible_skill_admission"] = admission
        row["initial_selection_state"] = (
            "eligible_for_initial_selection" if admission["eligible"] else "internal_only"
        )
        row["actual_rendered_inclusion"] = "pending_exact_document_readback"

    visible_rows = [row for row in rows if row["visible_skill_admission"]["eligible"]]
    primary_rows = [
        row
        for row in visible_rows
        if row["selected_project_support"]
        or row["required_match"]
        or row["preferred_match"]
    ]
    secondary_rows = [row for row in visible_rows if row not in primary_rows]
    from tailoring.unified_content_quality_b243 import initial_skill_order, policy_active
    ordered = primary_rows + secondary_rows
    if policy_active(stable_analysis):
        # Stable sort, actual JD matches before project-supported fallback.
        ordered.sort(key=initial_skill_order, reverse=True)
    selected_rows = ordered[: max(1, max_items)]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in selected_rows:
        grouped[row["category"]].append(row)

    skill_lines: list[dict[str, Any]] = []
    for category in sorted(
        grouped,
        key=lambda value: (_CATEGORY_ORDER.get(value.lower(), 99), value.lower()),
    ):
        category_rows = sorted(
            grouped[category],
            key=lambda row: (
                -row["deterministic_priority_score"],
                _normalise_key(row["skill"]),
            ),
        )
        skill_lines.append(
            {
                "category": category,
                "items": [row["skill"] for row in category_rows],
            }
        )

    result = deepcopy(raw_result or {})
    result["skill_lines"] = skill_lines
    result["skill_priorities"] = selected_rows
    result["deterministic_skill_ranking"] = rows
    result["skill_ranking_version"] = skill_version
    result["visible_skill_admission_policy_version"] = visible_admission_version
    result["visible_skill_admission_receipt"] = {
        "policy_version": visible_admission_version,
        "eligible_skill_keys": [row["skill_key"] for row in visible_rows],
        "initially_selected_skill_keys": [row["skill_key"] for row in selected_rows],
        "deferred_eligible_skill_keys": [row["skill_key"] for row in visible_rows if row not in selected_rows],
        "internal_only_skill_keys": [row["skill_key"] for row in rows if not row["visible_skill_admission"]["eligible"]],
        "actual_rendered_inclusion": "pending_exact_document_readback",
    }
    result["skill_selection_owner"] = "python_canonical_supported_evidence_pool"
    result["project_identity_version"] = PROJECT_IDENTITY_VERSION
    result["selected_project_identity_debug"] = (
        selected_project_identity_index["debug"]
    )
    result.setdefault("notes", [])
    result["notes"] = [
        *[_clean_text(value) for value in result.get("notes", []) or [] if _clean_text(value)],
        (
            "Python selected and ordered supported Skills using canonical JD "
            "requirements and the selected project set; AI numeric priorities "
            "were not used."
        ),
    ]
    # Use the same technology identity and display normalizer used by fitting
    # at the Generate Projects + Skills boundary. This keeps fresh drafts from
    # inheriting duplicate aliases or category labels that fitting would later
    # rewrite, while preserving the full deterministic candidate ranking.
    from tailoring.technology_display import skills_payload

    return skills_payload(result)
