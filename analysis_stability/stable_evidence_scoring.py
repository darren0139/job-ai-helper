"""
Generic, deterministic requirement canonicalisation and evidence-linked scoring.

This module deliberately contains no role-specific aliases such as QA, cloud,
networking, game development, or DevOps. It learns acronym expansions from the
current JD text/profile and uses generic lexical normalisation plus fixed scoring
rules.

The AI may still extract the JD and match rows, but this module owns:
- canonical requirement IDs;
- deduplication;
- evidence-linked match labels;
- validation;
- deterministic scoring;
- alignment bands and tie margins.
"""

from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from typing import Any

from analysis_stability.reviewed_jd_exclusions import (
    apply_reviewed_exclusions,
    effective_scoring_version,
    matching_policy_identity,
    reviewed_exact_source_legacy_parser_active,
)
from analysis_stability.reviewed_jd_exclusions import verify_effective_analysis
from analysis_stability.evidence_support import (
    classify_verified_evidence_support,
)
from analysis_stability.jd_section_inference import (
    JD_STRUCTURE_INFERENCE_VERSION,
    infer_responsibility_subheading,
    infer_semantic_list_heading,
    is_understanding_requirement,
)
from analysis_stability import b229_recognition
from tailoring.fullstack_direct_evidence_v312a14 import independent_fullstack_implementation
from tailoring.phase9f_scoring_policy_registry_v312b2190 import (
    DEFAULT_NATIVE_SCORER, ROLLBACK_SCORER, NATIVE_POLICY_ACTIVE as _V312A17_RUNTIME_ACTIVE,
)
from tailoring.capability_taxonomy import (
    evaluate_capability_evidence,
    evaluate_evidence,
    get_default_taxonomy,
)
from tailoring.phase6d_stable_scoring_adapter import (
    apply_taxonomy_caps_to_requirements,
)
from tailoring.phase6d6_structured_matching import (
    apply_structured_requirement_matches,
)

from taxonomy_discovery.technology_registry import get_default_registry

# Context-local, exact-source compatibility only.  The 419 candidate bundle
# pins the pre-NCS canonical source scope.  New normal scoring stays on the
# corrected parser.  No global switch and no change to accepted review hashes.
_REVIEW419_LEGACY_PARSER = ContextVar("review419_legacy_jd_parser", default=False)
_PRE_B229_JD_PARSER = ContextVar("pre_b229_heading_and_acronym_parser", default=False)


@contextmanager
def pre_b229_jd_scope():
    """Reproduce historical JD geometry for exact-source transition diagnostics."""
    token = _PRE_B229_JD_PARSER.set(True)
    try:
        yield
    finally:
        _PRE_B229_JD_PARSER.reset(token)


def _b229_jd_context_active():
    return _V312A17_RUNTIME_ACTIVE and not (_REVIEW419_LEGACY_PARSER.get() or _PRE_B229_JD_PARSER.get())

# Candidate-only research scope. Normal application scoring is unchanged.
_V312A14_NATIVE_REPLAY_SCOPE = ContextVar("v312a14_native_replay_scope", default=False)


@contextmanager
def temporary_v312a14_candidate_scope():
    """Enable candidate rows for ONE explicit, in-process native replay."""
    token = _V312A14_NATIVE_REPLAY_SCOPE.set(True)
    try:
        yield
    finally:
        _V312A14_NATIVE_REPLAY_SCOPE.reset(token)

# A1.8 rollout: the previously validated A1.7 policy is ON by default.
# Operators can temporarily select the previous scoring behavior at startup via
# JOB_AI_HELPER_V312A17_NATIVE_FULLSTACK_POLICY=legacy.
# The startup setting is read ONCE so a session cannot mix scoring identities.
# B2.15 changes the default requirement eligibility scope. The existing
# explicit legacy startup rollback retains the prior parser/scorer contract.
_V312A17_POLICY_VERSION = "v312a17-fullstack-positive-single-row-v1"

# Recognition is part of the snapshot and native A/B identity.
_BASE_SCORING_VERSION = "stable-evidence-v1.16-phase6d20"
SCORING_VERSION = DEFAULT_NATIVE_SCORER if _V312A17_RUNTIME_ACTIVE else ROLLBACK_SCORER
CAPABILITY_NONE_RECOVERY_POLICY_VERSION = "capability-single-row-none-recovery-v1.1"
TECHNOLOGY_REGISTRY_RESOLUTION_VERSION = "technology-registry-stable-resolution-v1"
CAPABILITY_EVIDENCE_RESELECTION_POLICY_VERSION = "capability-single-row-reselection-v1"
NON_REQUIREMENT_FILTER_VERSION = "canonical-non-requirement-filter-v3"
JD_SEMANTIC_ELIGIBILITY_VERSION = "jd-semantic-eligibility-v1.3"


def _jd_structure_inference_version():
    return ("jd-structure-inference-v1.0.3" if _REVIEW419_LEGACY_PARSER.get()
            else JD_STRUCTURE_INFERENCE_VERSION)


def _jd_semantic_eligibility_version():
    return ("jd-semantic-eligibility-v1.2" if _REVIEW419_LEGACY_PARSER.get()
            else JD_SEMANTIC_ELIGIBILITY_VERSION)

CANONICAL_REQUIREMENT_DECOMPOSITION_VERSION = (
    "jd-atomic-requirement-decomposition-v1.1"
)
CREDENTIAL_EVIDENCE_POLICY_VERSION = "credential-evidence-policy-v1"

MATCH_VALUES = {
    "direct": 1.0,
    "transferable": 0.55,
    "weak": 0.20,
    "none": 0.0,
}

# Weak deterministic evidence must show more than a single generic-token
# collision. Keep the direct keyword builder aligned with the existing weak
# fallback gate so a one-token overlap cannot bypass the conservative policy.
_DETERMINISTIC_WEAK_MIN_SCORE = 0.28
_DETERMINISTIC_WEAK_MIN_COVERAGE = 0.25
_DETERMINISTIC_WEAK_MIN_OVERLAP = 2

IMPORTANCE_WEIGHTS = {
    "deal_breaker": 5.0,
    "required": 4.0,
    "core": 3.0,
    "supporting": 2.0,
    "preferred": 1.0,
}

BAND_BOUNDARIES = (
    (80, "strong alignment"),
    (65, "moderate alignment"),
    (50, "partial alignment"),
    (0, "weak alignment"),
)

GENERIC_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "being", "by", "for",
    "from", "good", "have", "having", "in", "including", "is", "it",
    "of", "on", "or", "our", "perform", "the", "their", "this", "to", "using",
    "with", "within", "work", "working", "experience",
}

_REQUIRED_HINTS = (
    "must",
    "required",
    "minimum",
    "need",
    "needs",
    "essential",
    "mandatory",
)

_PREFERRED_HINTS = (
    "preferred",
    "preferably",
    "nice to have",
    "nice-to-have",
    "plus",
    "advantage",
    "ideally",
    "desired",
    "highly desired",
)

# Conservative patterns for generic soft-skill / behavioural statements.
# These are deliberately anchored. Functional requirements with a concrete
# task/object (for example, "Ability to troubleshoot complex issues") are not
# downgraded by this policy.
_SUPPORTING_PATTERNS = (
    r"^(?:strong|excellent|good|effective)\s+"
    r"(?:analytical\s+and\s+)?problem[- ]solving(?:\s+skills?)?$",
    r"^(?:strong|excellent|good|effective)\s+"
    r"(?:written\s+and\s+verbal\s+)?communication"
    r"(?:\s+and\s+collaboration)?\s+skills?$",
    r"^(?:strong|excellent|good|effective)\s+"
    r"(?:collaboration|interpersonal|teamwork)\s+skills?$",
    r"^(?:ability\s+to\s+|comfortable\s+)"
    r"(?:work|working|thrive|thriving)\s+in\s+(?:a\s+)?"
    r"fast[- ]paced(?:\s+and)?(?:\s+dynamic)?\s+environment$",
    r"^(?:ability\s+to\s+)?work\s+independently\s+and\s+"
    r"(?:as\s+)?(?:part\s+of\s+)?a\s+team$",
    r"^(?:a\s+)?continuous\s+learning\s+mindset\b.*$",
    r"^(?:familiarity\s+with|exposure\s+to|awareness\s+of)\b.*$",
    r"^basic\s+(?:knowledge|understanding)\s+of\b.*$",
    # Generic project/team context: supporting, not a central technical gap.
    r"^(?:be\s+)?part\s+of\s+(?:a\s+)?project\s+team\s+to\s+deliver\s+project\s+objectives\b.*$",
    r"^work\s+closely\s+with\b.*\bas\s+part\s+of\s+(?:the\s+)?project\s+delivery\b.*$",
    # Engineering citizenship / learning expectations.
    r"^(?:contribute|participate|help)\s+(?:to|with)\s+continuous\s+improvement\s+of\b.*(?:best\s+practices|processes|ways\s+of\s+working)\b.*$",
    r"^(?:keep|keeping|stay|staying)\s+up[- ]to[- ]date\s+with\b.*(?:industry\s+trends|technology|technological)\b.*$",
    r"^ability\s+to\s+learn\s+new\s+(?:software|technologies?|tools?)(?:\s+and\s+(?:software|technologies?|tools?))?\s+(?:quickly|rapidly|fast)\b.*$",
    r"^(?:a\s+)?(?:good|strong)\s+team\s+player\b.*$",
)


def _looks_supporting_requirement(normalised: str) -> bool:
    return any(
        re.search(pattern, normalised)
        for pattern in _SUPPORTING_PATTERNS
    )


_MATCH_TYPE_MAP = {
    "exact": "direct",
    "equivalent": "direct",
    "direct": "direct",
    "strong": "direct",
    "partial": "transferable",
    "transferable": "transferable",
    "related": "weak",
    "weak": "weak",
    "none": "none",
    "missing": "none",
    "unsupported": "none",
}


# Subjective motivation or disposition claims cannot be inferred merely from
# education, projects, tools, or employment in the same domain. They need an
# explicit statement in the current resume, such as "passionate about games"
# or "strong interest in cybersecurity".
_SUBJECTIVE_CUE_PATTERNS = (
    re.compile(r"\bpassion(?:ate|ately)?\b", re.IGNORECASE),
    re.compile(r"\benthusias(?:m|tic|tically)\b", re.IGNORECASE),
    re.compile(r"\binterest(?:ed)?\b", re.IGNORECASE),
    re.compile(r"\bmotivat(?:e|ed|ion|ional)\b", re.IGNORECASE),
    re.compile(r"\beager(?:ness)?\b", re.IGNORECASE),
    re.compile(r"\bcommit(?:ted|ment)\b", re.IGNORECASE),
    re.compile(r"\bwilling(?:ness)?\b", re.IGNORECASE),
    re.compile(r"\benjoy(?:s|ed|ing)?\b", re.IGNORECASE),
    re.compile(r"\blove(?:s|d|ing)?\b", re.IGNORECASE),
    re.compile(r"\bcurios(?:ity|ous)\b", re.IGNORECASE),
    re.compile(r"\bdesire(?:s|d)?\b", re.IGNORECASE),
    re.compile(r"\bkeen\b", re.IGNORECASE),
)

_SUBJECTIVE_CUE_TOKEN_SOURCE = (
    "passion passionate enthusiasm enthusiastic interest interested "
    "motivation motivated eager eagerness committed commitment willing "
    "willingness enjoy enjoys enjoyed love loves loved curious curiosity "
    "desire desired keen strong personal demonstrated about toward towards"
)


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\u00a0", " ").split()).strip()


_RAW_RESUME_STRUCTURAL_HEADINGS = frozenset(
    {
        "summary",
        "professional summary",
        "profile",
        "professional profile",
        "objective",
        "career objective",
        "about me",
        "education",
        "academic background",
        "work experience",
        "professional experience",
        "employment history",
        "experience",
        "projects",
        "project experience",
        "selected projects",
        "personal projects",
        "skills",
        "technical skills",
        "core skills",
        "key skills",
        "competencies",
        "technical competencies",
        "certifications",
        "certificates",
        "licenses and certifications",
        "awards",
        "achievements",
        "publications",
        "languages",
        "interests",
        "references",
    }
)


def _normalise_resume_structural_heading(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        return ""
    text = re.sub(r"[\\s:;.\\-–—]+$", "", text)
    text = text.casefold()
    text = re.sub(r"[^a-z0-9+#]+", " ", text)
    return " ".join(text.split())


def _is_raw_resume_structural_heading(value: Any) -> bool:
    return (
        _normalise_resume_structural_heading(value)
        in _RAW_RESUME_STRUCTURAL_HEADINGS
    )

def _normalise_requirement_surface(value: Any) -> str:
    """Repair unambiguous presentation joins before deterministic tokenisation.

    This is deliberately narrower than a general spelling corrector.  It only
    separates sentence punctuation and well-known punctuation-adjacent technical
    tokens that otherwise make a raw-JD fact impossible to ground.  It does not
    add aliases, infer capabilities, or perform fuzzy matching.
    """
    text = _clean_text(value)
    if not text:
        return ""

    # The explicit 419 candidate's immutable scope used the pre-NCS
    # punctuation policy.  Only that exact-source candidate takes this path.
    if _REVIEW419_LEGACY_PARSER.get():
        text = re.sub(r"(?<=[.!?])(?=[A-Z])", " ", text)
    else:
        # Preserve the technical identifier .NET in ordinary JD scoring.
        text = re.sub(r"(?i)(?<!\w)\.\s+NET\b", ".NET", text)
        text = re.sub(r"(?<=[.!?])(?=[A-Z])(?!(?i:NET\b))", " ", text)

    # Repair the exact discourse-preamble join observed in the dConstruct PDF
    # extraction. This is intentionally narrow: it restores a missing layout
    # space in "At the same time" without becoming a general word splitter.
    text = re.sub(r"(?i)\bAtthe(?=\s+same\s+time\b)", "At the", text)

    # Keep C/C++, C++, C# and F# intact while separating an adjoining ordinary
    # word.  The surrounding boundaries prevent generic substring matching.
    text = re.sub(
        r"(?i)(C/C\+\+|C\+\+|C#|F#)(?=[a-z])",
        r"\1 ",
        text,
    )
    text = re.sub(
        r"(?<=[a-z])(?=(?:C/C\+\+|C\+\+|C#|F#)\b)",
        " ",
        text,
    )
    # A verb joined to an ordinary requirement object is another unambiguous
    # line-wrap/OCR seam.  Restrict this to grammatical action/object pairs so
    # it cannot become a broad dictionary-based word splitter.
    text = re.sub(
        r"(?i)\b(integrat(?:e|ing)|develop(?:ing)?|build(?:ing)?|"
        r"test(?:ing)?|deploy(?:ing)?)(functionality|features|services|"
        r"applications|software)\b",
        r"\1 \2",
        text,
    )
    # This catches a common OCR/layout join without treating arbitrary words
    # containing "and" as separate requirements.
    text = re.sub(r"(?<=[A-Z])and/or\b", " and/or", text)
    return _clean_text(text)


def _normalise_basic(value: Any) -> str:
    text = _normalise_requirement_surface(value).lower()
    text = text.replace("&", " and ")
    text = text.replace("/", " ")
    text = re.sub(r"[^a-z0-9+#.-]+", " ", text)
    return " ".join(text.split())


def _simple_stem(token: str) -> str:
    if len(token) <= 4:
        return token

    # Keep common verb forms aligned without a domain-specific vocabulary.
    # Example: collaborate / collaborated -> collabor.
    if token.endswith("ated") and len(token) >= 8:
        return token[:-4]
    if token.endswith("ate") and len(token) >= 7:
        return token[:-3]

    for suffix in ("isations", "izations", "ation", "ments", "ment", "ingly", "edly", "ing", "ers", "ies", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            root = token[: -len(suffix)]
            if suffix == "ies":
                return root + "y"
            return root

    return token


def _tokenise(value: Any, acronym_map: dict[str, str] | None = None) -> list[str]:
    text = _normalise_basic(value)

    if acronym_map:
        expanded: list[str] = []
        for token in text.split():
            expansion = acronym_map.get(token)
            if expansion:
                expanded.extend(_normalise_basic(expansion).split())
            else:
                expanded.append(token)
        tokens = expanded
    else:
        tokens = text.split()

    return [
        _simple_stem(token)
        for token in tokens
        if token and token not in GENERIC_STOPWORDS
    ]


def _contains_subjective_cue(value: Any) -> bool:
    text = _clean_text(value)
    return any(pattern.search(text) for pattern in _SUBJECTIVE_CUE_PATTERNS)


def _is_explicit_only_subjective_requirement(
    requirement: dict[str, Any],
) -> bool:
    focus = requirement.get("atomic_focus") or requirement.get("text", "")
    return _contains_subjective_cue(focus)


def _subjective_domain_tokens(
    value: Any,
    acronym_map: dict[str, str] | None = None,
) -> set[str]:
    cue_tokens = set(_tokenise(_SUBJECTIVE_CUE_TOKEN_SOURCE, acronym_map))
    return {
        token
        for token in _tokenise(value, acronym_map)
        if token not in cue_tokens
    }


def _explicit_subjective_evidence_supported(
    requirement: dict[str, Any],
    candidate_text: Any,
    acronym_map: dict[str, str],
) -> bool:
    """Return True only for an explicit motivation statement in the same domain."""
    candidate = _clean_text(candidate_text)
    if not _contains_subjective_cue(candidate):
        return False

    focus = requirement.get("atomic_focus") or requirement.get("text", "")
    required_domain = _subjective_domain_tokens(focus, acronym_map)
    if not required_domain:
        return True

    candidate_domain = _subjective_domain_tokens(candidate, acronym_map)
    return bool(required_domain & candidate_domain)


def _find_explicit_subjective_evidence(
    requirement: dict[str, Any],
    evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str],
) -> dict[str, str] | None:
    for row in evidence_index:
        if _explicit_subjective_evidence_supported(
            requirement,
            row.get("text", ""),
            acronym_map,
        ):
            return {
                **row,
                "reason": (
                    "The current resume explicitly states the motivation or "
                    "interest required by this subjective requirement."
                ),
                "evidence_similarity": "1.000",
            }
    return None


def _canonical_key(value: Any, acronym_map: dict[str, str] | None = None) -> str:
    tokens = _tokenise(value, acronym_map)
    return " ".join(sorted(dict.fromkeys(tokens)))


def _stable_id(prefix: str, canonical_key: str) -> str:
    digest = hashlib.sha256(canonical_key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def learn_acronym_map(text_values: list[str]) -> dict[str, str]:
    """
    Learn aliases from the current input instead of hard-coding a domain.

    Examples learned generically:
      "continuous integration (CI)" -> ci => continuous integration
      "service-level agreement (SLA)" -> sla => service-level agreement
    """
    acronym_map: dict[str, str] = {}
    contextual = _b229_jd_context_active()

    for raw_value in text_values:
        value = _clean_text(raw_value)
        if not value:
            continue

        for match in re.finditer(
            r"([A-Za-z][A-Za-z0-9 +/&.-]{2,80}?)\s*\(([A-Z][A-Z0-9/&+-]{1,9})\)",
            value,
        ):
            phrase = _clean_text(match.group(1))
            phrase = re.split(r"[.;:]\s*", phrase)[-1].strip()
            acronym = _normalise_basic(match.group(2))

            phrase_words = [
                word
                for word in _normalise_basic(phrase).split()
                if word not in GENERIC_STOPWORDS
            ]

            if contextual:
                phrase_words = phrase_words[-len(acronym):]
                if (_raw_section_for_heading(" ".join(phrase_words))
                        or "".join(word[0] for word in phrase_words) != acronym):
                    continue
            if acronym and len(phrase_words) >= 2:
                acronym_map[acronym] = " ".join(phrase_words)

    # Infer an acronym only when the acronym itself appears in the corpus and
    # its letters match a multi-word phrase from the same corpus.
    corpus_normalised = " ".join(_normalise_basic(value) for value in text_values)
    uppercase_tokens = {
        token.lower()
        for value in text_values
        for token in re.findall(r"\b[A-Z][A-Z0-9]{1,8}\b", value)
    }

    phrases: list[str] = []
    for value in text_values:
        for chunk in re.split(r"[,;:.()\n]+", value):
            words = [
                word
                for word in _normalise_basic(chunk).split()
                if word not in GENERIC_STOPWORDS
            ]
            if 2 <= len(words) <= 8 and not (contextual and _raw_section_for_heading(chunk)):
                phrases.append(" ".join(words))

    for acronym in uppercase_tokens:
        if acronym in acronym_map:
            continue

        candidates = list(dict.fromkeys(
            phrase for phrase in phrases
            if "".join(word[0] for word in phrase.split()) == acronym
        ))
        if candidates and (not contextual or len(candidates) == 1) and re.search(
            rf"\b{re.escape(acronym)}\b", corpus_normalised
        ):
            acronym_map[acronym] = candidates[0]

    return acronym_map


def _token_similarity(
    left: Any,
    right: Any,
    acronym_map: dict[str, str] | None = None,
) -> float:
    left_tokens = set(_tokenise(left, acronym_map))
    right_tokens = set(_tokenise(right, acronym_map))

    if not left_tokens or not right_tokens:
        return 0.0

    intersection = len(left_tokens & right_tokens)
    union = len(left_tokens | right_tokens)
    jaccard = intersection / union

    containment = max(
        intersection / len(left_tokens),
        intersection / len(right_tokens),
    )

    return max(jaccard, containment * 0.92)


def _importance_rank(value: str) -> int:
    order = {
        "preferred": 1,
        "supporting": 2,
        "core": 3,
        "required": 4,
        "deal_breaker": 5,
    }
    return order.get(value, 0)


def _importance_sensitive_fuzzy_merge_is_unsafe(
    left_text: str,
    left_importance: str,
    right_text: str,
    right_importance: str,
    acronym_map: dict[str, str],
) -> bool:
    """Block fuzzy merges that would collapse materially different scope.

    Exact duplicates may still take the strongest importance. For fuzzy
    matches, however, a high-containment score can hide that one row carries
    several extra capabilities. If the rows have different importance and one
    token set is materially broader, keep both rows so stronger importance
    cannot be transferred onto broader wording.
    """
    if _importance_rank(left_importance) == _importance_rank(right_importance):
        return False

    left_tokens = set(_tokenise(left_text, acronym_map))
    right_tokens = set(_tokenise(right_text, acronym_map))
    if not left_tokens or not right_tokens:
        return False

    overlap = len(left_tokens & right_tokens)
    left_coverage = overlap / len(left_tokens)
    right_coverage = overlap / len(right_tokens)
    narrower_coverage = max(left_coverage, right_coverage)
    broader_coverage = min(left_coverage, right_coverage)

    return (
        narrower_coverage >= 0.90
        and broader_coverage <= 0.75
        and abs(len(left_tokens) - len(right_tokens)) >= 2
    )


def _strip_nonqualification_hard_cues(normalised: str) -> str:
    """Mask duty-context vocabulary, not true applicant must-have signals.

    A role can deliver a *minimum viable product*, assist *as required*, or
    respond to *workforce needs*. Those strings do not establish a required
    applicant qualification. The reviewed-419 compatibility path is frozen.
    """
    if _REVIEW419_LEGACY_PARSER.get():
        return normalised
    for pattern in (
        r"\b(?:as|where)\s+(?:required|needed)\b",
        r"\bminimum\s+viable\s+product\b",
        r"\b(?:business|client|customer|user|stakeholder|operational|workforce|data)\s+needs\b",
        r"\bneeds\s+(?:into|in\s+mind|of)\b",
        r"\bneed\s+for\s+continuous\s+improvement\b",
    ):
        normalised = re.sub(pattern, " ", normalised)
    return normalised


def _classify_raw_importance(
    text: str,
    default: str = "core",
    *,
    preserve_required_default: bool = False,
) -> str:
    normalised = _normalise_basic(text)

    # Explicit employer preference remains preferred.
    if any(hint in normalised for hint in _PREFERRED_HINTS):
        return "preferred"

    # Explicit hard-requirement language wins over the supporting classifier.
    # 'needs of stakeholders/analysts' describes beneficiaries, not a must-have.
    benign_needs_phrase = (
        not _REVIEW419_LEGACY_PARSER.get()
        and (re.search(r"\bneeds\s+of\b", normalised)
             or re.search(r"\b(?:business|client|customer|user|stakeholder|operational)\s+needs\b", normalised))
        and not re.search(r"\b(?:must|required|minimum|essential|mandatory|need\s+to)\b", normalised)
    )
    hard_cue_surface = _strip_nonqualification_hard_cues(normalised)
    if any(hint in hard_cue_surface for hint in _REQUIRED_HINTS) and not benign_needs_phrase:
        return "required"

    # An explicit Preferred section is itself an optionality signal.
    # Generic wording such as "familiarity with" must not upgrade that row
    # into supporting. Explicit hard wording above can still override a
    # contradictory preferred-section placement.
    if default == "preferred":
        return "preferred"

    # A clearly hard section heading (for example "Required Qualifications")
    # is itself an explicit employer signal. Preserve it unless the row is
    # explicitly preferred.
    if preserve_required_default and default == "required":
        return "required"

    # Generic behavioural statements and low-threshold exposure wording are
    # expected/supportive context, not hard qualification gaps.
    if _looks_supporting_requirement(normalised):
        return "supporting"

    return default



_HARD_REQUIRED_SECTION_HEADINGS = frozenset(
    {
        "minimum requirements",
        "required qualifications",
        "required skills",
        "minimum qualifications",
    }
)


def _requirements_section_default_importance(section_heading: str) -> str:
    heading = _normalise_jd_section_heading(section_heading)
    if heading in _HARD_REQUIRED_SECTION_HEADINGS:
        return "required"
    return "core"


_RAW_SECTION_HEADINGS = {
    "responsibilities": frozenset(
        {
            "about the role",
            "job description",
            "role description",
            "role overview",
            "position overview",
            "overview",
            "key responsibilities",
            # Explicit job-duty list introductions.
            "your key responsibilities include",
            "key responsibilities include",
            "your responsibilities include",
            "responsibilities include",
            "other responsibilities include",
            "responsibilities",
            "job responsibilities",
            "role responsibilities",
            "duties",
            "key duties",
            "duties and responsibilities",
            "responsibilities and duties",
            "what you will do",
            "what you ll do",
            "what youll do",
            "what will you do",
            "in this role you will",
        }
    ),
    "requirements": frozenset(
        {
            "job requirements",
            "requirements",
            "requirements and skills",
            "role requirements",
            "candidate requirements",
            "minimum requirements",
            "required qualifications",
            "required skills",
            "minimum qualifications",
            "qualifications",
            "skills and experience",
            "what we are looking for",
            "what we re looking for",
            "what were looking for",
            "the ideal candidate should possess",
            "about you",
        }
    ),
    "core": frozenset(
        {
            "core requirements",
        }
    ),
    "preferred": frozenset(
        {
            "preferred",
            "preferred qualifications",
            "preferred requirements",
            "preferred skills",
            "bonus requirements and skills",
            "optional skills",
            "desired qualifications",
            "desired skills",
            "nice to have",
            "nice to haves",
            "bonus qualifications",
            "additional qualifications",
            "additional valuable skills",
        }
    ),
    "stop": frozenset(
        {
            "about us",
            "about the company",
            "company overview",
            "benefits",
            "what we offer",
            "compensation",
            "salary",
            "equal opportunity employer",
            "how to apply",
            "application process",
        }
    ),
}


def _normalise_jd_section_heading(value: Any) -> str:
    """Return a punctuation-insensitive exact key for a possible JD heading."""
    text = _clean_text(value)
    text = re.sub(
        r"^\s*(?:[-*•]+|\d+[.)])\s*",
        "",
        text,
    )
    text = re.sub(r"[\s:;.\-–—]+$", "", text)
    text = text.casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _raw_section_for_heading(value: Any) -> str:
    """Return the controlled section type for an exact heading, or empty."""
    heading = _normalise_jd_section_heading(value)
    if not heading:
        return ""

    if _REVIEW419_LEGACY_PARSER.get() and heading in {
        "what will you do", "in this role you will", "about you", "the ideal candidate should possess",
        # Preserve immutable exact-source reviewed-419 parser scope.
        "your key responsibilities include", "key responsibilities include",
        "your responsibilities include", "responsibilities include",
        "other responsibilities include", "additional valuable skills",
    }:
        return ""

    if not _REVIEW419_LEGACY_PARSER.get() and heading in {"period", "location", "working hours"}:
        return "stop"
    if _v312b215_eligibility_active() and heading in {
        "additional information", "further information", "other information",
    }:
        return "supplemental"
    for section, headings in _RAW_SECTION_HEADINGS.items():
        if heading in headings:
            return section

    return ""


def _raw_jd_section_heading_rows(
    raw_jd_text: str,
) -> list[dict[str, str]]:
    """Collect exact/inferred structural headings with legacy public shape."""
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    raw_lines = raw_jd_text.splitlines()

    for line_offset, raw_line in enumerate(raw_lines):
        value = _clean_text(raw_line).strip("-•* \t")
        section = _raw_section_for_heading(value)

        if not section:
            inferred = infer_semantic_list_heading(raw_lines, line_offset, recognise_understanding=_b229_jd_context_active())
            if not inferred.get("is_heading_candidate"):
                continue
            section = _clean_text(inferred.get("section"))
            if not section:
                continue

        key = (section, _normalise_jd_section_heading(value))
        if key in seen:
            continue
        seen.add(key)

        rows.append(
            {
                "text": value,
                "section": section,
                "source": "raw_jd",
            }
        )

    return rows


def classify_credential_requirement(value: Any) -> str:
    """Return the explicit credential evidence policy for one requirement."""
    surface = _normalise_requirement_surface(value).strip(" ,;:.-")
    text = _normalise_basic(surface)
    if not text:
        return ""

    if re.fullmatch(
        r"(?:skills and certifications|preferred certification(?:s)?(?: (?:and )?skills)?|"
        r"certifications in or from the following would be preferred)",
        text,
    ):
        return "generic_credential_narrative"
    if re.search(
        r"\b(?:certifications?|certified|certificates?)\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "explicit_certification"
    if _V312A17_RUNTIME_ACTIVE and not (_REVIEW419_LEGACY_PARSER.get() or _PRE_B229_JD_PARSER.get()):
        from analysis_stability.qualification_duration_p3c2a import qualification_spec
        if qualification_spec(surface):
            return "explicit_education"
    if re.search(
        r"\b(?:degree|bachelors?|master(?:'s|s)?|phd|doctorate|diploma|"
        r"academic qualifications?|educational background)\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "explicit_education"
    if re.search(
        r"\b(?:credentials?|licen[cs]e[sd]?)\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "ambiguous_credential"
    return ""


def _ineligible_semantic_metadata(
    metadata: dict[str, Any],
    *,
    semantic_type: str,
    rule: str,
) -> dict[str, Any]:
    return {
        **metadata,
        "semantic_type": semantic_type,
        "evidence_eligible": False,
        "score_eligible": False,
        "tailoring_eligible": False,
        "eligibility_rule": rule,
    }

def _v312b215_eligibility_active() -> bool:
    return _V312A17_RUNTIME_ACTIVE and not _REVIEW419_LEGACY_PARSER.get()


def _v312b215_footer_reason(text: str) -> str:
    """High-confidence whole-statement exclusions; never blacklist a skill token."""
    if re.match(r"^(?:(?:while|although) we (?:appreciate|thank) [^.!?]{1,180},\s*)?"
                r"(?:please note that )?only shortlisted (?:candidates|applicants) "
                r"(?:will|would) be (?:contacted|notified)\b", text, re.I):
        return "shortlist_contact_notice"
    if re.match(r"^we (?:are driven by|are guided by|live by|believe in) "
                r"(?:our |the )?[^.!?]{0,100}\b(?:beliefs|values)\b", text, re.I):
        return "employer_values_narrative"
    if re.match(r"^we are committed to (?:our )?(?:impact|mission|vision|values)\s*[:—–-]", text, re.I):
        return "employer_mission_narrative"
    if re.match(r"^learn more about (?:us|our company|our organisation|our organization)\b", text, re.I):
        return "employer_information_link"
    return ""


# Supplemental prose is not an extension of Qualifications. Explicit candidate
# qualifications remain admissible here, including degrees and experience.
_V312B215_SUPPLEMENTAL_QUALIFICATION = re.compile(
    r"^(?:(?:strong|good|solid|working|hands-on|demonstrated|proven|relevant|prior)\s+)?"
    r"(?:experience|familiarity|knowledge|proficiency|ability|skills?)\b|"
    r"^(?:(?:a |an )?(?:degree|diploma|bachelor(?:'s)?|master(?:'s)?)(?:\s+(?:in|of))\b|"
    r"(?:at least |minimum (?:of )?)?\d+\+?\s+years?\s+(?:of\s+)?(?:relevant\s+)?(?:work(?:ing)?\s+)?experience\b|"
    r"(?:minimum|required|mandatory)\s+(?:experience|qualification|certification)\b)", re.I,
)


def classify_jd_statement_semantics(
    value: Any,
    *,
    source: str = "",
    source_context: str = "",
    importance: str = "",
) -> dict[str, Any]:
    """Classify whether one JD statement is evidence-bearing for the candidate.

    This is deliberately conservative: only narrow, high-confidence role-context
    and future-training statements are excluded. Ordinary qualifications and
    demonstrable responsibilities remain evidence-bearing.
    """
    surface = _normalise_requirement_surface(value).strip(" ,;:.-")
    normalised = _normalise_basic(surface)
    source_value = _clean_text(source).casefold()

    metadata = {
        "semantic_type": "candidate_requirement",
        "evidence_eligible": True,
        "score_eligible": True,
        "tailoring_eligible": True,
        "eligibility_rule": "eligible_candidate_requirement",
        "semantic_eligibility_version": _jd_semantic_eligibility_version(),
    }
    if not normalised:
        return metadata

    if _v312b215_eligibility_active():
        footer_reason = _v312b215_footer_reason(surface)
        if footer_reason:
            return _ineligible_semantic_metadata(
                metadata,
                semantic_type=("application_process" if footer_reason == "shortlist_contact_notice"
                               else "company_context"),
                rule=footer_reason,
            )

    administrative_rules = (
        # High-confidence non-skill statements: never score recruiters' identities,
        # statutory citizenship eligibility, or invitations without experience.
        (
            "candidate_eligibility_citizenship_notice",
            re.compile(r"\bonly\s+(?:[A-Za-z-]+\s+){0,3}citizens\s+will\s+be\s+considered$", re.I),
        ),
        (
            "candidate_eligibility_no_experience_welcome",
            re.compile(
                r"^(?:those|applicants?|candidates?)\s+(?:without|with\s+no)\s+"
                r"(?:(?:prior|working|work|professional)\s+)?(?:experience|expereince)\b"
                r".*\b(?:are|is)\s+(?:welcome|encouraged)\s+to\s+apply$", re.I,
            ),
        ),
        (
            "recruiter_company_identity",
            re.compile(r"^[A-Za-z][A-Za-z0-9 .,()&'-]{4,120}\b(?:Pte|Pvt)\.?(?:\s+)Ltd\.?$", re.I),
        ),
        (
            "recruiter_registration_identity",
            re.compile(r"^(?:UEN(?:\s+No\.?)?|EA\s+Personnel(?:\s+Registration\s+No\.?)?)\s*:", re.I),
        ),
        (
            "employment_contract_notice",
            re.compile(r"^this\s+is\s+a\s+\d+[- ]year\s+contract$", re.I),
        ),
        (
            "application_status_notice",
            re.compile(
                r"^(?:please note that |we (?:wish to inform|regret) that |"
                r"we thank all applicants[^.!?]*?but regret to inform that )?"
                r"only shortlisted (?:applicants|candidates) (?:will|would) be notified$",
                re.IGNORECASE,
            ),
        ),
        (
            "application_status_notice",
            re.compile(
                r"^all applicants will be notified on whether they are shortlisted or not\b",
                re.IGNORECASE,
            ),
        ),
        (
            "candidate_eligibility_citizenship_notice",
            re.compile(r"^(?:singaporean(?:s)?|singapore\s+citizens\s+only|only\s+singapore\s+citizens)$", re.I),
        ),
        (
            "candidate_eligibility_citizenship_notice",
            re.compile(r"^only\s+(?:singaporeans?|singapore\s+citizens?)\s+(?:need|may|can|should)\s+apply$", re.I),
        ),
        (
            "application_instruction",
            re.compile(
                r"^(?:how to apply:\s*)?please submit your resume\b|"
                r"^interested applicants,? kindly send in a copy of your updated resume\b|"
                r"^interested applicants,? kindly (?:email|send)\b.{0,200}\b(?:resume|cv)\b",
                re.IGNORECASE,
            ),
        ),
        (
            "application_data_consent",
            re.compile(
                r"^by submitting your application\b.*\bconsent to the collection,? "
                r"use,? and disclosure of your personal data\b",
                re.IGNORECASE,
            ),
        ),
        (
            "candidate_screening_process",
            re.compile(
                r"^candidates? should be comfortable completing an online technical "
                r"coding assessment as part of the interview process$",
                re.IGNORECASE,
            ),
        ),
        (
            "employment_terms_notice",
            re.compile(r"^working hours$", re.IGNORECASE),
        ),
        (
            "recruiter_administrative_identity",
            re.compile(
                r"^.+\(ea licen[cs]e number:\s*[a-z0-9]+\)$|"
                r"^ea licen[cs]e no\.?\s*:\s*[a-z0-9]+$",
                re.IGNORECASE,
            ),
        ),
        (
            "recruiter_contact_information",
            re.compile(r"^(?:.+@[-a-z0-9.]+\.[a-z]{2,}.+\breg\s*no\s*:|t\s*:\s*\+?\d.+\bw\s*:\s*www\.)", re.I),
        ),
        (
            "application_privacy_notice",
            re.compile(r"^you may find out more information on the pdpa policies at\b", re.I),
        ),
        (
            "application_instruction",
            re.compile(r"^please ensure that applications sent through email are no bigger than\b", re.I),
        ),
        (
            "recruiter_postal_address",
            re.compile(
                r"^\d+\s+[^.!?]{1,100}\b(?:road|street|avenue|drive|boulevard|lane)\b"
                r"[^.!?]*\bsingapore\s+\d{6}$",
                re.IGNORECASE,
            ),
        ),
    )
    for rule, pattern in administrative_rules:
        # Exact reviewed source compatibility is deliberately opt-in and frozen.
        if _REVIEW419_LEGACY_PARSER.get() and rule in {
            "candidate_eligibility_citizenship_notice",
            "candidate_eligibility_no_experience_welcome",
            "recruiter_company_identity", "recruiter_registration_identity",
            "employment_contract_notice",
        }:
            continue
        if (
            _REVIEW419_LEGACY_PARSER.get()
            and rule == "application_instruction"
            and re.match(r"^interested applicants,? kindly (?:email|send)\b", surface, re.I)
            and not re.match(r"^interested applicants,? kindly send in a copy of your updated resume", surface, re.I)
        ):
            continue
        if _REVIEW419_LEGACY_PARSER.get() and rule in {
            "recruiter_contact_information", "application_privacy_notice",
        }:
            continue
        if _REVIEW419_LEGACY_PARSER.get() and rule == "application_instruction" and re.match(
            r"^please ensure that applications sent through email are no bigger than\b", surface, re.I,
        ):
            continue
        if pattern.search(surface):
            return _ineligible_semantic_metadata(
                metadata,
                semantic_type="application_process",
                rule=rule,
            )

    narrative_rules = (
        (
            "role_summary_context",
            re.compile(r"^this integrated role ensures\b", re.I),
        ),
        (
            "role_reporting_context",
            re.compile(r"^this role reports to\b", re.IGNORECASE),
        ),
        (
            "training_outcome_future_learning",
            re.compile(
                r"^throughout the project,? you will gain hands-on experience\b",
                re.IGNORECASE,
            ),
        ),
        (
            "employer_quality_narrative",
            re.compile(
                r"^at\s+[^,]{1,80},?\s+we recognize the vital role that\b",
                re.IGNORECASE,
            ),
        ),
        (
            "organisation_context",
            re.compile(
                r"^a part of .{1,120}\bwhich strives to\b",
                re.IGNORECASE,
            ),
        ),
        (
            "team_context",
            re.compile(
                r"^you(?:'ll| will) be a key member of\b.*\bsitting at the intersection of\b",
                re.IGNORECASE,
            ),
        ),
    )
    for rule, pattern in narrative_rules:
        if _REVIEW419_LEGACY_PARSER.get() and rule == "role_summary_context":
            continue
        if pattern.search(surface):
            semantic_type = (
                "training_outcome"
                if rule == "training_outcome_future_learning"
                else "role_context"
            )
            return _ineligible_semantic_metadata(
                metadata,
                semantic_type=semantic_type,
                rule=rule,
            )

    if classify_credential_requirement(surface) == "generic_credential_narrative":
        return _ineligible_semantic_metadata(
            metadata,
            semantic_type="credential_context",
            rule="generic_credential_narrative",
        )

    role_context_patterns = (
        re.compile(
            r"^(?:at\s+the\s+same\s+time[, ]+)?"
            r"(?:(?:you|the candidate)\s+will\s+(?:be\s+)?)?"
            r"work(?:ing)?\s+alongside\s+(?:industry\s+)?experts$",
            re.IGNORECASE,
        ),
    )
    if any(pattern.match(surface) for pattern in role_context_patterns):
        return {
            **metadata,
            "semantic_type": "role_context",
            "evidence_eligible": False,
            "score_eligible": False,
            "tailoring_eligible": False,
            "eligibility_rule": "role_context_working_environment",
        }

    programme_training_pattern = re.compile(
        r"^(?:through|as\s+part\s+of|under|via)\s+[^.!?]{0,120}?"
        r"\b(?:you|the\s+candidate)\s+(?:will|['’]ll)\s+"
        r"(?:get|gain|have|receive)\s+access\s+to\b[^.!?]{0,220}?"
        r"\b(?:training|learning|coaching|development\s+framework)\b",
        re.IGNORECASE,
    )
    training_patterns = (
        re.compile(
            r"^(?:at\s+the\s+same\s+time[, ]+)?"
            r"(?:(?:you|the candidate)\s+will\s+(?:be\s+)?)?"
            r"familiari[sz]ed\s+with\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"^(?:(?:you|the candidate)\s+will\s+)?"
            r"(?:learn|be\s+trained(?:\s+(?:in|on))?|receive\s+training|"
            r"gain\s+exposure\s+to|be\s+exposed\s+to)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"^(?:(?:you|the candidate)\s+will\s+have\s+)?"
            r"(?:the\s+)?opportunity\s+to\s+(?:learn|gain\s+exposure)\b",
            re.IGNORECASE,
        ),
        programme_training_pattern,
    )
    context_matches_programme_training = bool(
        source_context
        and any(
            programme_training_pattern.match(candidate.strip())
            for candidate in _split_requirement_sentences(str(source_context))
        )
    )
    if (
        any(pattern.match(surface) for pattern in training_patterns)
        or (
            context_matches_programme_training
            and re.match(r"^(?:get|gain|have|receive)\s+access\s+to\b", surface, re.IGNORECASE)
        )
    ):
        return {
            **metadata,
            "semantic_type": "training_outcome",
            "evidence_eligible": False,
            "score_eligible": False,
            "tailoring_eligible": False,
            "eligibility_rule": "training_outcome_future_learning",
        }

    role_source = (
        "responsibilities" in source_value
        or "unheaded_explicit_role_obligation" in source_value
    )
    explicit_role_surface = bool(
        re.search(
            r"\b(?:you|the candidate|successful applicant)\s+will\b|"
            r"\bwho\s+will\b|\bresponsible\s+for\b",
            surface,
            flags=re.IGNORECASE,
        )
    )
    if role_source or explicit_role_surface:
        metadata.update(
            {
                "semantic_type": "role_responsibility",
                "eligibility_rule": "eligible_role_responsibility",
            }
        )
    return metadata


def _semantic_metadata_for_exclusion(
    value: Any,
    reason: str,
    *,
    source: str = "",
    importance: str = "",
) -> dict[str, Any]:
    metadata = classify_jd_statement_semantics(
        value,
        source=source,
        importance=importance,
    )
    if not metadata["score_eligible"]:
        return {
            **metadata,
            "credential_policy": classify_credential_requirement(value),
            "credential_evidence_policy_version": CREDENTIAL_EVIDENCE_POLICY_VERSION,
        }

    semantic_type = "company_context"
    if reason in {
        "candidate_screening_process",
        "employment_terms_notice",
        "application_status_notice",
        "role_summary_context",
    }:
        semantic_type = "role_context"

    return {
        **metadata,
        "semantic_type": semantic_type,
        "evidence_eligible": False,
        "score_eligible": False,
        "tailoring_eligible": False,
        "eligibility_rule": reason or "non_evidence_bearing_context",
        "credential_policy": classify_credential_requirement(value),
        "credential_evidence_policy_version": CREDENTIAL_EVIDENCE_POLICY_VERSION,
    }


def requirement_is_score_eligible(requirement: dict[str, Any]) -> bool:
    """Return score eligibility, including deterministic legacy-row fallback."""
    if not isinstance(requirement, dict):
        return False
    if "score_eligible" in requirement:
        return bool(requirement.get("score_eligible"))
    source = " ".join(
        _clean_text(item) for item in requirement.get("sources", []) or []
    )
    metadata = classify_jd_statement_semantics(
        requirement.get("atomic_focus")
        or requirement.get("text")
        or requirement.get("parent_text"),
        source=source,
        importance=_clean_text(requirement.get("importance")),
    )
    return bool(metadata["score_eligible"])


def requirement_is_tailoring_eligible(requirement: dict[str, Any]) -> bool:
    """Return tailoring eligibility, including deterministic legacy-row fallback."""
    if not isinstance(requirement, dict):
        return False
    if "tailoring_eligible" in requirement:
        return bool(requirement.get("tailoring_eligible"))
    source = " ".join(
        _clean_text(item) for item in requirement.get("sources", []) or []
    )
    metadata = classify_jd_statement_semantics(
        requirement.get("atomic_focus")
        or requirement.get("text")
        or requirement.get("parent_text"),
        source=source,
        importance=_clean_text(requirement.get("importance")),
    )
    return bool(metadata["tailoring_eligible"])


def _classify_non_requirement_row(value: Any) -> str:
    """Return a deterministic exclusion reason for non-evidence-bearing JD text."""
    surface = _clean_text(value)
    text = _normalise_basic(value)
    if not text:
        return ""

    if not _REVIEW419_LEGACY_PARSER.get():
        if re.fullmatch(r"(?:period|permanent|location|working hours|salary)", text):
            return "employment_terms_notice"
        if re.fullmatch(r"(?:mon\s*[-–—]\s*fri|monday\s*[-–—]\s*friday)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\s*[-–—]\s*\d{1,2}(?::\d{2})?\s*(?:am|pm)?", surface, re.I):
            return "employment_terms_notice"
    semantic = classify_jd_statement_semantics(surface)
    if not semantic["score_eligible"]:
        return _clean_text(semantic.get("eligibility_rule"))

    if re.search(
        r"\bwe(?:['’]d| would)\s+love\s+to\s+(?:hear|meet)\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "recruiting_call_to_action"

    if re.match(
        r"^\s*(?:excited|interested)\s+about\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "recruiting_call_to_action"

    if (
        re.match(
            r"^\s*we(?:['’]re| are)\s+seeking\b",
            surface,
            flags=re.IGNORECASE,
        )
        and re.search(
            r"\bto\s+join\b.*\b(?:team|company|organisation|organization)\b",
            surface,
            flags=re.IGNORECASE,
        )
    ):
        return "recruiting_role_intro"

    if re.match(
        r"^\s*we(?:['’]re| are)\s+looking\s+for\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "recruiting_role_intro"

    if re.match(
        r"^\s*this\s+is\s+(?:an?\s+)?[^.!?]{0,160}\brole\b",
        surface,
        flags=re.IGNORECASE,
    ):
        return "role_summary_context"

    if re.fullmatch(r"#li[- ]?[a-z0-9-]+", text):
        return "recruiter_tracking_tag"

    if (
        ("applicant" in text or "applicants" in text)
        and ("updated" in text or "notified" in text)
        and "status" in text
        and ("application" in text or "applications" in text)
        and ("closing" in text or "advertisement" in text)
    ):
        return "application_status_notice"

    if (
        "shortlisting process" in text
        and (
            "medical declaration" in text
            or "further assessment" in text
            or "undergo further assessment" in text
        )
    ):
        return "candidate_screening_process"

    if (
        ("new hire" in text or "new hires" in text)
        and "contract" in text
        and (
            "permanent tenure" in text
            or "first instance" in text
            or "appointed" in text
        )
    ):
        return "employment_terms_notice"

    return ""


def _split_top_level_commas(value: str) -> list[str]:
    """Split a comma list without breaking text inside parentheses."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0

    for character in value:
        if character == "(":
            depth += 1
        elif character == ")" and depth:
            depth -= 1

        if character == "," and depth == 0:
            part = "".join(current).strip(" ,;.-")
            if part:
                parts.append(part)
            current = []
            continue

        current.append(character)

    final = "".join(current).strip(" ,;.-")
    if final:
        parts.append(final)

    if len(parts) >= 2:
        parts[-1] = re.sub(
            r"^(?:and|or)\s+",
            "",
            parts[-1],
            flags=re.IGNORECASE,
        ).strip()

        # A final "x and y" item is an ordinary list continuation only when
        # a preceding top-level comma already established list structure.
        final_parts = re.split(r"\s+and\s+", parts[-1], maxsplit=1, flags=re.I)
        if (
            len(final_parts) == 2
            and all(len(_tokenise(part)) >= 1 for part in final_parts)
        ):
            parts[-1:] = [part.strip(" ,;.-") for part in final_parts]

    return parts


_EXAMPLE_OR_ALTERNATIVE_INTRODUCER = re.compile(
    r"\b(?:including(?:\s+but\s+not\s+limited\s+to)?|"
    r"such\s+as|for\s+example|e\.?\s*g\.?|especially|"
    r"one\s+or\s+more\s+of)\b",
    re.IGNORECASE,
)


def _preserves_coherent_parent(value: str) -> bool:
    """Return whether a top-level example list remains one requirement.

    An example marker nested inside one member of an independently addressable
    compound requirement (for example, ``live handling (including bugs)``)
    must not suppress decomposition of the surrounding compound parent.
    """
    for match in _EXAMPLE_OR_ALTERNATIVE_INTRODUCER.finditer(value):
        depth = 0
        for character in value[: match.start()]:
            if character == "(":
                depth += 1
            elif character == ")" and depth:
                depth -= 1
        if depth:
            continue

        introducer = _normalise_basic(match.group(0))
        if introducer == "one or more of":
            return True

        # A preceding top-level comma establishes a larger independent list.
        # Its later example parent remains coherent, but the whole compound
        # requirement must still be decomposed at the independently scored
        # list boundary.
        prefix = value[: match.start()].strip(" ,;:.-")
        if len(_split_top_level_commas(prefix)) > 1:
            continue
        return True
    return False


def _context_label_from_head(head: str) -> str:
    """Return a short generic subject context for enumerated child clauses."""
    cleaned = _clean_text(head).strip(" ,;:.-")
    preposition_parts = re.split(
        r"\b(?:of|for)\b",
        cleaned,
        flags=re.IGNORECASE,
    )

    if len(preposition_parts) > 1:
        candidate = preposition_parts[-1].strip(" ,;:.-")
        candidate = re.sub(
            r"^(?:the|a|an)\s+",
            "",
            candidate,
            flags=re.IGNORECASE,
        )
        if 1 <= len(_tokenise(candidate)) <= 7:
            return candidate

    return ""


def _clause_record(
    *,
    text: str,
    importance: str,
    parent_text: str,
    focus_text: str | None = None,
    atomic_group_id: str = "",
    is_atomic: bool = False,
) -> dict[str, Any]:
    cleaned = _clean_text(text).strip(" ,;:.-")
    focus = _clean_text(focus_text or cleaned).strip(" ,;:.-")
    # Preserve a leading technical dot at the last clause-record trim seam.
    # Only the non-419 production parser is eligible for the corrected token.
    if not _REVIEW419_LEGACY_PARSER.get():
        if re.match(r"^\s*\.NET\b", _clean_text(text), re.IGNORECASE):
            cleaned = "." + cleaned if not cleaned.startswith(".") else cleaned
        if re.match(r"^\s*\.NET\b", _clean_text(focus_text or text), re.IGNORECASE):
            focus = "." + focus if not focus.startswith(".") else focus
    group_id = atomic_group_id or _stable_id(
        "grp",
        _normalise_basic(parent_text or cleaned),
    )

    return {
        "text": cleaned,
        "importance": importance,
        "parent_text": _clean_text(parent_text or cleaned),
        "atomic_focus": focus,
        "atomic_group_id": group_id,
        "is_atomic": bool(is_atomic),
    }



_SAFE_SECOND_CLAUSE_PREFIXES = (
    "ability to ",
    "comfortable ",
    "communicate ",
    "coordinate ",
    "develop ",
    "deploy ",
    "exposure to ",
    "familiarity with ",
    "investigate ",
    "knowledge of ",
    "maintain ",
    "proficiency in ",
    "resolve ",
    "support ",
    "verify ",
    "write ",
)


def _split_safe_independent_and_pair(value: str) -> list[str]:
    parts = re.split(
        r"\s+and\s+",
        value,
        maxsplit=1,
        flags=re.IGNORECASE,
    )
    if len(parts) != 2:
        return []

    first = parts[0].strip(" ,;.-")
    second = parts[1].strip(" ,;.-")
    second_normalised = _normalise_basic(second)

    # The reviewed 419 candidate has a frozen historical decomposition scope.
    # Never silently reinterpret the pinned review while evaluating it.
    if _REVIEW419_LEGACY_PARSER.get():
        if not any(second_normalised.startswith(prefix) for prefix in _SAFE_SECOND_CLAUSE_PREFIXES):
            return []
        if len(_tokenise(first)) < 2 or len(_tokenise(second)) < 2:
            return []
        return [first, second]

    # An incomplete first verb phrase shares its object with the second verb;
    # do not emit dangling items such as 'Continually improve'.  Preserve
    # genuine independent clauses where the first clause has its own object.
    if re.search(
        r"\b(?:improve|enhance|develop|design|build|create|maintain|"
        r"update|test|deploy|integrate|review|manage)$",
        first,
        flags=re.IGNORECASE,
    ):
        return []

    if not any(
        second_normalised.startswith(prefix)
        for prefix in _SAFE_SECOND_CLAUSE_PREFIXES
    ):
        return []

    if len(_tokenise(first)) < 2 or len(_tokenise(second)) < 2:
        return []

    return [first, second]


def _split_shared_head_and_list(value: str) -> list[str]:
    # Keep OR alternatives together until group-level ANY scoring is added.
    if re.search(r"(?:,\s*or\s+|\s+or\s+)", value, flags=re.IGNORECASE):
        return []

    # Example and alternative introducers describe a single competency.  The
    # current scorer has no ANY/one-or-more arithmetic, so preserve the parent
    # rather than converting examples into separately mandatory requirements.
    if _preserves_coherent_parent(value):
        return []

    # A foundation is one coherent competency even when it names several
    # constituent disciplines.  It is not equivalent to a list of separately
    # addressable tools or skills, so preserve it as one canonical requirement.
    # This is deliberately structural rather than subject-specific.
    if re.match(
        r"^(?:(?:good|strong|solid|working|basic)\s+)?foundation\s+in\s+",
        value,
        flags=re.IGNORECASE,
    ):
        return []

    match = re.match(
        r"^(?P<head>"
        r"(?:experience|familiarity|knowledge|proficiency|skills?|"
        r"(?:good|strong|solid|working|basic)\s+foundation|"
        r"understand(?:ing)?\s+concepts|comfortable)"
        r"\s+(?:using|with|in|of)\s+"
        r")(?P<tail>.+)$",
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        return []

    items = _split_top_level_commas(match.group("tail"))
    if len(items) < 2:
        return []

    # Modifiers connected to the same noun phrase are not independent skills:
    # e.g. 'translate datasets into clear, actionable insights' or
    # 'build dynamic, responsive interfaces'.
    if (not _REVIEW419_LEGACY_PARSER.get() and len(items) == 2
            and re.search(r"\b(?:into|as)\s+[a-z-]+$|\b(?:building|build|creating|create)\s+(?:dynamic|scalable|secure|robust)$", items[0], re.I)
            and re.match(r"^(?:actionable|responsive|maintainable|usable|secure|reliable)\s+", items[1], re.I)):
        return []

    # Rejoin adjectival modifiers that share a later noun phrase before
    # treating top-level commas as independently matchable skill boundaries.
    # For example: "building dynamic, responsive UIs" must not produce a
    # standalone "building dynamic" requirement. Likewise "static, dynamic
    # and manual source-code review" is one shared-object item, not two
    # naked adjectives. Only the current parser receives this change.
    if not _REVIEW419_LEGACY_PARSER.get():
        modifiers = (
            r"(?:dynamic|static|manual|complex|distributed|responsive|"
            r"actionable|scalable|secure|robust|maintainable|reliable|"
            r"efficient)"
        )
        fixed_items = list(items)
        index = 0
        merged = False
        while index < len(fixed_items) - 1:
            left, right = fixed_items[index:index + 2]
            adjective_run = re.fullmatch(rf"{modifiers}(?:,\s*{modifiers})*", left, re.I)
            if (re.search(rf"\b{modifiers}$", left, re.I)
                    and re.match(rf"^{modifiers}\b", right, re.I)
                    and (adjective_run or
                         re.search(r"\b(?:building|creating|within|into)\b", left, re.I))):
                fixed_items[index:index + 2] = [left + ", " + right]
                merged = True
            else:
                index += 1
        items = ([item[4:] if item.lower().startswith("and ") else item
                  for item in fixed_items] if merged else fixed_items)
        if len(items) < 2:
            return []

    head = match.group("head").strip()
    return [
        f"{head} {item}".strip()
        for item in items
        if len(_tokenise(item)) >= 1
    ]


def _is_bounded_named_term(value: str) -> bool:
    cleaned = _clean_text(value).strip(" ,;:.-")
    tokens = cleaned.split()
    if not 1 <= len(tokens) <= 4:
        return False
    if re.search(
        r"\b(?:expected|required|preferred|advantage|experience|knowledge|"
        r"skills?|tools?|frameworks?|platforms?|equivalent)\b",
        cleaned,
        flags=re.IGNORECASE,
    ):
        return False
    return bool(
        re.search(r"[A-Z][a-z]+|[A-Z]{2,}|[A-Za-z][+#]|\.[A-Za-z]", cleaned)
    )


def _split_bounded_named_terms(value: str) -> list[str]:
    """Split only explicit ALL lists of concrete named terms."""
    if _EXAMPLE_OR_ALTERNATIVE_INTRODUCER.search(value):
        return []
    if re.search(r"\b(?:or|and/or|equivalent)\b|/", value, flags=re.IGNORECASE):
        return []

    shared = re.match(
        r"^(?P<head>(?:experience|familiarity|knowledge|proficiency|skills?)\s+"
        r"(?:using|with|in|of)\s+)(?P<tail>.+)$",
        value,
        flags=re.IGNORECASE,
    )
    if shared:
        tail = re.sub(
            r"\s+(?:is|are)\s+(?:expected|required|preferred)\s*$",
            "",
            shared.group("tail"),
            flags=re.IGNORECASE,
        )
        parts = [part.strip(" ,;:.-") for part in re.split(r"\s+and\s+", tail, flags=re.I)]
        if (
            "," not in tail
            and len(parts) == 2
            and all(_is_bounded_named_term(part) for part in parts)
        ):
            head = shared.group("head").strip()
            return [f"{head} {part}" for part in parts]

    enumerated = re.match(r"^\([a-z0-9]+\)\s+(?P<tail>.+)$", value, flags=re.I)
    if enumerated:
        parts = _split_top_level_commas(enumerated.group("tail"))
        if 3 <= len(parts) <= 8 and all(_is_bounded_named_term(part) for part in parts):
            return parts
    return []

def _split_non_preference_clause(
    value: str,
    importance: str,
    parent_text: str,
) -> list[dict[str, Any]]:
    """Split clear compound clauses into stable, atomic requirements."""
    group_id = _stable_id("grp", _normalise_basic(parent_text))

    if _preserves_coherent_parent(value):
        return [
            _clause_record(
                text=value,
                importance=importance,
                parent_text=parent_text,
                focus_text=value,
                atomic_group_id=group_id,
                is_atomic=False,
            )
        ]

    named_parts = _split_bounded_named_terms(value)
    if named_parts:
        return [
            _clause_record(
                text=part,
                importance=importance,
                parent_text=parent_text,
                focus_text=part,
                atomic_group_id=group_id,
                is_atomic=True,
            )
            for part in named_parts
        ]

    shared_head_parts = _split_shared_head_and_list(value)
    if shared_head_parts:
        return [
            _clause_record(
                text=part,
                importance=importance,
                parent_text=parent_text,
                focus_text=part,
                atomic_group_id=group_id,
                is_atomic=True,
            )
            for part in shared_head_parts
        ]

    paired_parts = _split_safe_independent_and_pair(value)
    if paired_parts:
        return [
            _clause_record(
                text=part,
                importance=importance,
                parent_text=parent_text,
                focus_text=part,
                atomic_group_id=group_id,
                is_atomic=True,
            )
            for part in paired_parts
        ]

    for connector in (" along with ", " as well as "):
        if connector in value.lower():
            parts = re.split(
                re.escape(connector),
                value,
                maxsplit=1,
                flags=re.IGNORECASE,
            )
            cleaned = [part.strip(" ,;.-") for part in parts]
            if all(len(_tokenise(part)) >= 3 for part in cleaned):
                return [
                    _clause_record(
                        text=part,
                        importance=importance,
                        parent_text=parent_text,
                        focus_text=part,
                        atomic_group_id=group_id,
                        is_atomic=True,
                    )
                    for part in cleaned
                    if part
                ]

    knowledge_match = re.match(
        r"^(?P<first>.+?)\s+with\s+"
        r"(?P<second>(?:basic|strong|working|solid|good|deep|broad)\s+knowledge\b.+)$",
        value,
        flags=re.IGNORECASE,
    )
    if knowledge_match:
        parts = [
            knowledge_match.group("first").strip(" ,;.-"),
            knowledge_match.group("second").strip(" ,;.-"),
        ]
        if all(len(_tokenise(part)) >= 2 for part in parts):
            return [
                _clause_record(
                    text=part,
                    importance=importance,
                    parent_text=parent_text,
                    focus_text=part,
                    atomic_group_id=group_id,
                    is_atomic=True,
                )
                for part in parts
            ]

    enumeration = re.match(
        r"^(?P<head>.+?)\s+from\s+(?P<tail>.+)$",
        value,
        flags=re.IGNORECASE,
    )
    if enumeration:
        head = enumeration.group("head").strip(" ,;:.-")
        tail = enumeration.group("tail").strip(" ,;:.-")
        items = _split_top_level_commas(tail)

        if len(items) >= 3:
            context = _context_label_from_head(head)
            records = [
                _clause_record(
                    text=head,
                    importance=importance,
                    parent_text=parent_text,
                    focus_text=head,
                    atomic_group_id=group_id,
                    is_atomic=True,
                )
            ]

            for item in items:
                main = item
                nested = ""
                nested_match = re.match(
                    r"^(?P<main>.+?)\s*\(\s*including\s+(?P<nested>.+?)\s*\)$",
                    item,
                    flags=re.IGNORECASE,
                )
                if nested_match:
                    main = nested_match.group("main").strip(" ,;.-")
                    nested = nested_match.group("nested").strip(" ,;.-")

                display = f"{context} {main}".strip() if context else main
                records.append(
                    _clause_record(
                        text=display,
                        importance=importance,
                        parent_text=parent_text,
                        focus_text=main,
                        atomic_group_id=group_id,
                        is_atomic=True,
                    )
                )

                if nested:
                    parent_action = ""
                    main_tokens = _normalise_basic(main).split()
                    if main_tokens and main_tokens[-1] in {
                        "handling",
                        "management",
                        "monitoring",
                        "evaluation",
                        "maintenance",
                        "support",
                        "coordination",
                    }:
                        parent_action = main_tokens[-1]

                    nested_display = " ".join(
                        part
                        for part in (context, nested, parent_action)
                        if part
                    )
                    records.append(
                        _clause_record(
                            text=nested_display,
                            importance=importance,
                            parent_text=parent_text,
                            focus_text=nested,
                            atomic_group_id=group_id,
                            is_atomic=True,
                        )
                    )

            return records

    return [
        _clause_record(
            text=value,
            importance=importance,
            parent_text=parent_text,
            focus_text=value,
            atomic_group_id=group_id,
            is_atomic=False,
        )
    ]


def _split_single_requirement_clause(
    text: str,
    default_importance: str,
) -> list[dict[str, Any]]:
    """Split one requirement sentence into conservative atomic clauses."""
    value = _normalise_requirement_surface(text)
    if not value:
        return []

    parent_text = value
    # Split a parenthesized "Y is considered a plus" cue from its sibling
    # qualifications. The optionality applies only to Y, not the surrounding
    # shared-head knowledge list. Preserve the raw parent for lineage and
    # source-group budget; the reviewed-419 compatibility parser is frozen.
    if not _REVIEW419_LEGACY_PARSER.get():
        inline_plus = re.fullmatch(
            r"(?:[·•]\s*)?"
            r"(?P<head>(?:knowledge|experience|proficiency|familiarity)\s+"
            r"(?:in|with|of|using)\s+)"
            r"(?P<first>[^(),]{1,70}?)\s*\(\s*"
            r"(?P<bonus>[^(),]{1,45}?)\s+is\s+considered\s+a\s+plus\s*\)"
            r"(?P<rest>\s*,\s*[^()]+)?",
            value,
            flags=re.I,
        )
        if inline_plus:
            head = inline_plus.group("head")
            first = inline_plus.group("first").strip(" ,;.-")
            optional = inline_plus.group("bonus").strip(" ,;.-")
            remainder = (inline_plus.group("rest") or "").strip(" ,;.-")
            if (first and optional and _is_bounded_named_term(optional)
                    and (_is_bounded_named_term(first)
                         or re.fullmatch(r"[A-Z][+#]?", first))):
                base = f"{head}{first}" + (f", {remainder}" if remainder else "")
                main_importance = _classify_raw_importance(
                    base, default_importance,
                    preserve_required_default=(default_importance == "required"),
                )
                main = _split_non_preference_clause(base, main_importance, value)
                bonus = _split_non_preference_clause(f"{head}{optional}", "preferred", value)
                return main + bonus

    preference_match = re.search(
        r"\b(preferably|ideally|nice[- ]to[- ]have|would be preferred)\b",
        value,
        flags=re.IGNORECASE,
    )

    if preference_match:
        # A terminal 'would be preferred' applies to the entire qualification,
        # not an empty preference tail (which used to be reclassified as Core).
        if (not _REVIEW419_LEGACY_PARSER.get()
                and preference_match.group().casefold() == "would be preferred"
                and not value[preference_match.end():].strip(" ,;.-")):
            return _split_non_preference_clause(value, "preferred", parent_text)
        before = value[: preference_match.start()].strip(" ,;.-")
        after = value[preference_match.end() :].strip(" ,;.-")
        after_normalised = _normalise_basic(after)
        context_only = after_normalised.startswith(
            ("within ", "in ", "at ", "from ", "for ", "with ")
        )

        # A preference cue at the beginning applies to the whole requirement.
        # Keep the original wording for identity/display, but mark it preferred.
        if not before and after:
            return _split_non_preference_clause(
                value,
                "preferred",
                parent_text,
            )

        if before:
            # Classify the mandatory/base portion independently from its
            # preferred tail. Otherwise a generic Requirements section can
            # downgrade "Must have X, preferably Y" to core simply because the
            # preference transition asks the caller to pass the section
            # default into this splitter.
            before_importance = _classify_raw_importance(
                before,
                default_importance,
                preserve_required_default=(default_importance == "required"),
            )

            if after and not context_only and len(_tokenise(after)) >= 3:
                records = _split_non_preference_clause(
                    before,
                    before_importance,
                    parent_text,
                )
                records.extend(
                    _split_non_preference_clause(
                        after,
                        "preferred",
                        parent_text,
                    )
                )
                return records

            # Context-only or very short preference tails deliberately remain
            # attached to the parent requirement, but the parent's importance
            # must come from the base clause rather than the generic section
            # default.
            return _split_non_preference_clause(
                value,
                before_importance,
                parent_text,
            )

    return _split_non_preference_clause(
        value,
        default_importance,
        parent_text,
    )


def _split_requirement_sentences(value: str) -> list[str]:
    """Split only explicit sentence boundaries; keep abbreviations untouched."""
    text = _normalise_requirement_surface(value)
    if not text:
        return []

    def trim_sentence_boundary(part: str) -> str:
        # The old strip() deleted the leading dot of standalone .NET/.Net.
        # The opt-in reviewed-419 replay must retain the historical trim.
        if not _REVIEW419_LEGACY_PARSER.get():
            dotted = part.strip(" ,;:-").rstrip(".")
            if re.match(r"^\.NET\b", dotted, re.IGNORECASE):
                return dotted
        return part.strip(" ,;:.-")

    parts = [
        trim_sentence_boundary(part)
        # ``e.g.`` and ``i.e.`` are inline introducers, not sentence endings.
        # Keeping them intact also lets the coherent-example guard preserve the
        # full competency instead of treating the examples as a second row.
        for part in re.split(
            (r"(?<![Ee]\.[Gg]\.)(?<![Ii]\.[Ee]\.)(?<=[.!?])\s+(?=[A-Z])"
             + ("" if _REVIEW419_LEGACY_PARSER.get() else r"(?!(?i:NET\b))")),
            text,
        )
        if trim_sentence_boundary(part)
    ]
    return parts or [text]


def _split_requirement_clauses(
    text: str,
    default_importance: str,
) -> list[dict[str, Any]]:
    """Split raw/profile wording by explicit sentence and safe clause seams."""
    records: list[dict[str, Any]] = []
    for sentence in _split_requirement_sentences(text):
        records.extend(
            _split_single_requirement_clause(
                sentence,
                default_importance,
            )
        )
    return records


def _strip_inline_jd_heading(value: str) -> str:
    """Remove a presentation-only inline Job Description marker if present."""
    return re.sub(
        r"^(?:job|role|position)\s+description\s*:\s*",
        "",
        value,
        flags=re.IGNORECASE,
    ).strip()


def _introductory_list_kind(value: str) -> str:
    """Return a controlled kind for a multiline example/alternative list."""
    text = _normalise_requirement_surface(value)
    if not text or not re.search(r":\s*$", text):
        return ""

    if re.search(r"\bone\s+or\s+more\s+of\s*:\s*$", text, re.I):
        return "one_or_more_of"

    if re.search(
        r"\b(?:including(?:\s+but\s+not\s+limited\s+to)?|"
        r"such\s+as|for\s+example|e\.?\s*g\.?|especially)\s*:\s*$",
        text,
        re.I,
    ):
        return "example_list"

    return ""


def _looks_like_introductory_list_item(value: str) -> bool:
    """Conservatively recognise a short item under an explicit list introducer."""
    text = _normalise_requirement_surface(value).strip(" ,;:.-")
    tokens = _tokenise(text)
    # A middle-dot top-level bullet ends an 'including:' example list;
    # it is not another child of the preceding colon-introduced inventory.
    if not _REVIEW419_LEGACY_PARSER.get() and text.startswith("·"):
        return False
    if not tokens or len(tokens) > 9:
        return False
    if re.search(r"[.!?;:]$", text):
        return False

    if re.match(
        r"^(?:we|you|(?:the\s+)?candidate|successful applicant|"
        r"experience|strong|solid|good|working|proficiency|knowledge|"
        r"familiarity|ability|comfortable|build|develop|design|implement|"
        r"work|collaborate|maintain|write|support|diagnose|help|assess|"
        r"protect|coordinate|investigate|deploy|containerize|containerise|"
        r"diploma|degree|bachelor|excellent|interest|exposure)\b",
        text,
        re.I,
    ):
        return False

    return True


def _open_introductory_list_header(
    spans: list[dict[str, Any]],
    *,
    section: str,
    block_index: int,
) -> dict[str, Any] | None:
    """Find the active introducer immediately preceding short list items."""
    for span in reversed(spans):
        if span.get("section") != section or span.get("block_index") != block_index:
            break

        kind = _introductory_list_kind(_clean_text(span.get("text", "")))
        if kind:
            return span

        if not _looks_like_introductory_list_item(
            _clean_text(span.get("text", ""))
        ):
            break

    return None


def _coalesce_one_or_more_alternative_lists(
    spans: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep explicit multiline example/alternative lists as one requirement."""
    coalesced: list[dict[str, Any]] = []
    index = 0
    while index < len(spans):
        header = spans[index]
        header_text = _clean_text(header.get("text", ""))
        list_kind = _introductory_list_kind(header_text)
        if not list_kind:
            coalesced.append(header)
            index += 1
            continue

        item_index = index + 1
        item_spans: list[dict[str, Any]] = []
        while item_index < len(spans):
            item = spans[item_index]
            if (
                item.get("section") != header.get("section")
                or item.get("block_index") != header.get("block_index")
                or not _looks_like_introductory_list_item(
                    _clean_text(item.get("text", ""))
                )
            ):
                break
            item_spans.append(item)
            item_index += 1

        if not item_spans:
            coalesced.append(header)
            index += 1
            continue

        list_items = [_clean_text(item["text"]) for item in item_spans]
        text = f"{header_text} " + " ; ".join(list_items)
        raw_text = "\n".join(
            [_clean_text(header.get("raw_text", header_text))]
            + [
                _clean_text(item.get("raw_text", item["text"]))
                for item in item_spans
            ]
        )
        coalesced.append(
            {
                **header,
                "span_id": _stable_id(
                    "jdspan",
                    f"{header['line_index']}|{_normalise_basic(text)}",
                ),
                "text": text,
                "raw_text": raw_text,
                "is_bullet": False,
                "alternative_list": {
                    "kind": list_kind,
                    "items": list_items,
                    "item_span_ids": [item["span_id"] for item in item_spans],
                },
            }
        )
        index = item_index

    return coalesced


def _raw_jd_content_spans(raw_jd_text: str) -> list[dict[str, Any]]:
    """Return deterministic non-heading spans with explicit section provenance."""
    spans: list[dict[str, Any]] = []
    active_section = ""
    active_section_heading = ""
    active_section_detection = ""
    active_section_reason = ""
    pending: dict[str, Any] | None = None
    block_index = 0
    raw_lines = raw_jd_text.splitlines()

    def flush_pending() -> None:
        nonlocal pending
        if not pending:
            return
        spans.append(
            {
                "span_id": _stable_id(
                    "jdspan",
                    f"{pending['line_index']}|{_normalise_basic(pending['text'])}",
                ),
                "text": pending["text"],
                "raw_text": pending["raw_text"],
                "line_index": pending["line_index"],
                "section": pending["section"],
                "section_heading": pending.get("section_heading", ""),
                "section_detection": pending.get("section_detection", ""),
                "section_reason": pending.get("section_reason", ""),
                "jd_structure_inference_version": _jd_structure_inference_version(),
                "is_bullet": pending["is_bullet"],
                "block_index": pending["block_index"],
            }
        )
        pending = None

    def is_strong_grammatical_continuation(previous: str, current: str) -> bool:
        # An unbulleted, capitalised, self-contained "Using X to do Y" line
        # may be a new responsibility, not a continuation of the prior line.
        # A lowercase/wrapped "using ...", an incomplete previous preposition,
        # or a short fragment still follows the existing continuation rules.
        # Only ordinary scoring is affected: exact-source opt-in 419 replay
        # retains its historical source parser and authenticated scope hashes.
        if (
            active_section == "responsibilities"
            and not _REVIEW419_LEGACY_PARSER.get()
            and re.match(r"^Using\b", current)
            and re.search(r"\bto\s+[A-Za-z][A-Za-z-]*\b", current)
            and len(_tokenise(previous)) >= 5
            and len(_tokenise(current)) >= 7
            and not re.search(r"\b(?:and|or|with|for|to|in|of|using)$", previous, re.I)
        ):
            return False
        if re.match(r"^(?:and|or|with|for|to|in|of|using)\b", current, re.I):
            return True
        return bool(re.search(r"\b(?:with|using|for|to|in|of)$", previous, re.I))

    def is_unambiguous_continuation(previous: str, current: str) -> bool:
        if re.search(r"[.!?;:]$", previous):
            return False
        if is_strong_grammatical_continuation(previous, current):
            return True
        return bool(current[:1].islower())

    for line_offset, raw_line in enumerate(raw_lines):
        line_index = line_offset + 1
        original = _clean_text(raw_line).strip("-•* \t")
        # Some employer portals use middle-dot bullets and nested 'o ' bullets.
        # Consume markers only in ordinary parsing, never the 419 legacy replay.
        if not _REVIEW419_LEGACY_PARSER.get():
            if re.match(r"^·\s*additional valuable skills\s*$", original, re.I):
                original = "Additional Valuable Skills"
            if active_section in {"requirements", "preferred", "responsibilities", "core"}:
                original = re.sub(r"^o\s+(?=[A-Za-z])", "", original)
        value = _normalise_requirement_surface(original)
        if not value:
            flush_pending()
            block_index += 1
            continue

        section = _raw_section_for_heading(value)

        is_bullet = bool(re.match(r"^\s*(?:[-*•]+|\d+[.)])\s*", raw_line))
        if not _REVIEW419_LEGACY_PARSER.get():
            is_bullet = is_bullet or bool(re.match(r"^\s*·\s+", raw_line))
            if active_section in {"requirements", "preferred", "responsibilities", "core"}:
                is_bullet = is_bullet or bool(re.match(r"^\s*o\s+[A-Za-z]", raw_line))
        continues_pending = bool(
            pending
            and not is_bullet
            and pending["section"] == active_section
            and is_unambiguous_continuation(pending["text"], value)
        )
        is_requirement_list_intro = bool(_introductory_list_kind(value))

        # Preserve nested task groups ("Application Security", "Model Development
        # & Operations") under an explicit Responsibilities section. An inferred
        # title-like subsection is structural, never itself a scored capability.
        # Only admit this boundary when the following line is independently
        # action-led. The frozen reviewed-419 parser is not affected.
        next_raw = raw_lines[line_offset + 1].strip() if line_offset + 1 < len(raw_lines) else ""
        next_task = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", next_raw)
        if (
            not _REVIEW419_LEGACY_PARSER.get()
            and active_section == "responsibilities"
            and not section and not is_bullet and not continues_pending
            and infer_responsibility_subheading(raw_lines, line_offset).get("is_subheading")
        ):
            flush_pending()
            block_index += 1
            continue
        if (
            not _REVIEW419_LEGACY_PARSER.get()
            and active_section == "responsibilities"
            and not section and not is_bullet and not continues_pending
            and 1 <= len(_tokenise(value)) <= 8
            and not (_b229_jd_context_active() and is_understanding_requirement(value))
            and not re.search(r"[.!?;:]$", value)
            and not re.search(r"\b(?:must|should|experience|knowledge|proficiency|degree|"
                              r"qualifications?|requirements?|skills?|ability|familiarity)\b", value, re.I)
            and re.match(r"^\s*[-*•]\s+[A-Za-z]", next_raw)
            and re.match(r"^(?:develop|provide|review|track|monitor|participate|assess|organise|"
                         r"establish|serve|discover|integrate|collaborate|work|implement|"
                         r"recommend|present|enhance|stay|identify|design|build|test|"
                         r"deploy|collect|ensure|configure)\b", next_task, re.I)
            and len(_tokenise(next_task)) >= 6
        ):
            flush_pending()
            block_index += 1
            continue

        # Structural subheadings within Qualifications must not become one-word
        # scored requirements. Preserve the current explicit section for items.
        if (
            not _REVIEW419_LEGACY_PARSER.get()
            and active_section in {"requirements", "core", "preferred"}
            and _normalise_jd_section_heading(value) in {"skillset", "attributes"}
        ):
            flush_pending()
            block_index += 1
            continue

        # Protect independent action/gerund tasks in an authoritative
        # Responsibilities section from inferred-heading detection.  This is
        # not a global heading exemption: exact headings stay authoritative,
        # and the opt-in reviewed-419 legacy context is left untouched.
        is_unbulleted_action_in_role_section = bool(
            active_section == "responsibilities"
            and not _REVIEW419_LEGACY_PARSER.get()
            and re.match(r"^(?:identify|execute|suggest|using)\b", value, re.I)
            and len(_tokenise(value)) >= 4
        )
        if (
            not section
            and not continues_pending
            and not is_requirement_list_intro
            and not is_unbulleted_action_in_role_section
            and not (_v312b215_eligibility_active()
                     and active_section_detection == "supplemental_unheaded")
        ):
            inferred = infer_semantic_list_heading(raw_lines, line_offset, recognise_understanding=_b229_jd_context_active())
            if inferred.get("is_heading_candidate"):
                flush_pending()
                block_index += 1
                active_section = _clean_text(inferred.get("section"))
                active_section_heading = value
                active_section_detection = (
                    "inferred_child_list"
                    if active_section
                    else "ambiguous_child_list_boundary"
                )
                active_section_reason = _clean_text(inferred.get("reason"))
                continue

        if section:
            flush_pending()
            block_index += 1
            # "Job Description" is an umbrella heading, not proof that every
            # following sentence is a requirement. Under this generic heading,
            # admit only independently explicit unheaded obligations until an
            # actual Responsibilities / Qualifications heading appears.
            generic_container = (
                not _REVIEW419_LEGACY_PARSER.get()
                and _normalise_jd_section_heading(value) == "job description"
            )
            supplemental = section == "supplemental" and _v312b215_eligibility_active()
            active_section = "" if generic_container or supplemental else section
            active_section_heading = value
            active_section_detection = (
                "supplemental_unheaded" if supplemental else
                "structural_unheaded" if generic_container else "exact"
            )
            active_section_reason = (
                "generic_jd_container_not_requirement_section"
                if generic_container else "supplemental_information_requires_explicit_qualification"
                if supplemental else "controlled_exact_heading"
            )
            continue

        value = _strip_inline_jd_heading(value)
        if not value:
            flush_pending()
            block_index += 1
            continue

        intro_header = _open_introductory_list_header(
            spans,
            section=active_section,
            block_index=block_index,
        )
        preserve_list_boundary = bool(
            intro_header
            and _looks_like_introductory_list_item(value)
            and not is_strong_grammatical_continuation(
                pending["text"] if pending else "",
                value,
            )
        )
        if (
            pending
            and not is_bullet
            and not preserve_list_boundary
            and pending["section"] == active_section
            and is_unambiguous_continuation(pending["text"], value)
        ):
            pending["text"] = _normalise_requirement_surface(
                f"{pending['text']} {value}"
            )
            pending["raw_text"] = _clean_text(
                f"{pending['raw_text']} {original}"
            )
            continue

        flush_pending()
        pending = {
            "text": value,
            "raw_text": original,
            "line_index": line_index,
            "section": active_section,
            "section_heading": active_section_heading,
            "section_detection": active_section_detection,
            "section_reason": active_section_reason,
            "is_bullet": is_bullet,
            "block_index": block_index,
        }

    flush_pending()
    return _coalesce_one_or_more_alternative_lists(spans)

def _mark_generic_jd_unbulleted_task_runs(spans: list[dict[str, Any]]) -> None:
    """Admit contiguous, action-led duty lists under an exact JD umbrella.

    A lone unbulleted imperative under "Job Description" is not enough:
    marketing slogans can also start with "Build" or "Develop".  Require
    neighbouring independent task lines in the same source block and guard
    against career/recruitment slogans. Never run in reviewed-419 replay.
    """
    if _REVIEW419_LEGACY_PARSER.get():
        return

    def is_candidate(span: dict[str, Any]) -> bool:
        text = _clean_text(span.get("text", ""))
        return bool(
            span.get("section_detection") == "structural_unheaded"
            and _normalise_jd_section_heading(span.get("section_heading", ""))
            == "job description"
            and not span.get("is_bullet")
            and _GENERIC_JD_TASK_START.match(text)
            and len(_tokenise(text)) >= 7
            and not re.search(
                r"\b(?:your career|your future|your journey|join (?:our|the) team|"
                r"apply (?:today|now)|our mission|exciting opportunities)\b",
                text, re.IGNORECASE,
            )
        )

    candidates = [is_candidate(span) for span in spans]
    for index, span in enumerate(spans):
        if not candidates[index]:
            continue
        for other_index in (index - 1, index + 1):
            if not 0 <= other_index < len(spans) or not candidates[other_index]:
                continue
            other = spans[other_index]
            if (
                span.get("block_index") == other.get("block_index")
                and abs(int(span.get("line_index", 0))
                        - int(other.get("line_index", 0))) == 1
            ):
                span["inferred_unbulleted_task_run"] = True
                break


def _raw_jd_requirement_rows(
    raw_jd_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract direct rows from explicit sections and retain raw grounding spans."""
    rows: list[dict[str, Any]] = []
    spans = _raw_jd_content_spans(raw_jd_text)
    _mark_generic_jd_unbulleted_task_runs(spans)
    unheaded_exclusions: list[dict[str, Any]] = []

    for span in spans:
        active_section = _clean_text(span.get("section", ""))
        value = _clean_text(span.get("text", ""))

        if active_section == "stop":
            if value:
                unheaded_exclusions.append(
                    {
                        "text": value,
                        "span_id": span.get("span_id", ""),
                        "line_index": span.get("line_index", 0),
                        "section": "stop",
                        "section_heading": span.get("section_heading", ""),
                        "section_detection": span.get("section_detection", ""),
                        "reason": "explicit_non_scoring_section",
                        "jd_structure_inference_version": _jd_structure_inference_version(),
                    }
                )
            continue

        # Inside an explicitly recognised requirement section, short technical
        # entries such as "C++" are real requirements.  The section marker is
        # already consumed above, so require a meaningful token rather than a
        # presentation-length threshold.
        if active_section and _tokenise(value):
            # Evaluate the *whole source line* before sentence splitting. A company
            # such as 'Brunel International S.E.A. Pte. Ltd.' must not turn into
            # several scored rows when split on the periods of its abbreviation.
            if not _REVIEW419_LEGACY_PARSER.get():
                # Only full-line admin/eligibility patterns need early filtering;
                # classifying arbitrary multi-sentence spans here can suppress
                # legitimate duties alongside a non-skill sentence.
                protected_full_line = bool(
                    re.search(r"\b(?:Pte|Pvt)\.?\s+Ltd\.?$", value, re.I)
                    or re.match(r"^(?:UEN|EA\s+Personnel)\b", value, re.I)
                    or re.search(r"\bonly\s+(?:[A-Za-z-]+\s+){0,3}citizens\s+will\s+be\s+considered$", value, re.I)
                    or re.fullmatch(r"(?:singaporean(?:s)?|singapore citizens only|only singapore citizens)", value, re.I)
                    or re.match(r"^interested applicants,? kindly (?:email|send)\b", value, re.I)
                    or re.search(r"@[-a-z0-9.]+\.[a-z]{2,}.*\breg\s*no\s*:", value, re.I)
                    or re.match(r"^t\s*:\s*\+?\d", value, re.I)
                    or re.match(r"^(?:please ensure that applications sent through email|you may find out more information on the pdpa policies)", value, re.I)
                )
                span_non_skill = (_classify_non_requirement_row(value)
                                  if protected_full_line else "")
                if span_non_skill:
                    unheaded_exclusions.append({
                        "text": value, "span_id": span.get("span_id", ""),
                        "line_index": span.get("line_index", 0),
                        "section": active_section, "reason": span_non_skill,
                    })
                    continue
            default_importance = {
                "responsibilities": "core",
                "core": "core",
                "preferred": "preferred",
            }.get(active_section)
            hard_required_section = False
            if active_section == "requirements":
                default_importance = _requirements_section_default_importance(
                    span.get("section_heading", "")
                )
                hard_required_section = default_importance == "required"
            # A raw span can contain several independently punctuated sentences.
            # Importance cues such as "plus" or "must" are local to the sentence
            # that contains them; do not let one sentence reclassify its neighbours.
            for sentence_index, sentence in enumerate(
                _split_requirement_sentences(value),
                start=1,
            ):
                sentence_importance = _classify_raw_importance(
                    sentence,
                    default_importance,
                    preserve_required_default=hard_required_section,
                )
                has_explicit_preference_transition = bool(
                    re.search(
                        r"\b(preferably|ideally|nice[- ]to[- ]have|"
                        r"would be preferred)\b",
                        sentence,
                        flags=re.IGNORECASE,
                    )
                    or (not _REVIEW419_LEGACY_PARSER.get()
                        and re.search(r"\([^()]+\bis considered a plus\s*\)", sentence, re.I))
                )
                split_default_importance = (
                    default_importance
                    if has_explicit_preference_transition
                    else sentence_importance
                )

                for clause in _split_single_requirement_clause(
                    sentence,
                    split_default_importance,
                ):
                    grounding = {
                        "kind": "explicit_raw_section",
                        "span_id": span["span_id"],
                        "line_index": span["line_index"],
                        "section": active_section,
                        "section_heading": span.get("section_heading", ""),
                        "section_detection": span.get("section_detection", ""),
                        "section_reason": span.get("section_reason", ""),
                        "jd_structure_inference_version": _jd_structure_inference_version(),
                        "sentence_index": sentence_index,
                        "sentence_text": sentence,
                    }
                    alternative_list = span.get("alternative_list") or {}
                    if alternative_list:
                        grounding.update(
                            {
                                "list_structure": alternative_list.get("kind", ""),
                                "list_item_span_ids": alternative_list.get(
                                    "item_span_ids",
                                    [],
                                ),
                                "list_item_count": len(
                                    alternative_list.get("items", [])
                                ),
                            }
                        )
                    rows.append(
                        {
                            **clause,
                            "importance": clause["importance"],
                            "source": f"raw_jd.{active_section}",
                            # Keep the source spelling only as provenance.  The
                            # canonical display/ID continues to use the repaired
                            # deterministic surface in ``clause['parent_text']``.
                            "raw_parent_text": _clean_text(
                                span.get("raw_text", clause["parent_text"])
                            ).strip(" ,;:-"),
                            "source_parent_instance": (
                                f"raw|{span['span_id']}|"
                                f"{_normalise_basic(clause['parent_text'])}"
                            ),
                            "grounding": grounding,
                        }
                    )
            continue

        # Unheaded prose is admissible only when a sentence independently
        # establishes an applicant obligation or explicit qualification.  This
        # remains true even if formal sections occur later in the same JD.
        role_rows, diagnostics = _unheaded_role_rows(span)
        rows.extend(role_rows)
        unheaded_exclusions.extend(diagnostics)

    return rows, spans, unheaded_exclusions


_UNHEADED_CONTEXTUAL_PATTERNS = (
    re.compile(r"\bworking alongside (?:industry )?experts\b", re.I),
    re.compile(r"\bjoin(?:ing)? (?:a|our|the) team\b", re.I),
    re.compile(r"\babout (?:the )?(?:company|organisation|organization|role)\b", re.I),
    re.compile(r"\bwe(?:'re| are) (?:a|an|the)\b", re.I),
)

_RECRUITING_CALL_TO_ACTION_PATTERNS = (
    re.compile(r"\bapply\s+(?:now|today|here)\b", re.I),
    re.compile(r"\bwe(?:'d| would)\s+love\s+to\s+(?:hear|meet)\b", re.I),
    re.compile(r"^\s*(?:excited|interested)\s+about\b", re.I),
    re.compile(r"^\s*join(?:ing)?\b.*\bteam\b", re.I),
    re.compile(r"\bwe(?:'re| are)\s+seeking\b", re.I),
)

_UNHEADED_OBLIGATION_PATTERNS = (
    re.compile(r"\b(?:you|candidate|successful applicant)\s+(?:will|must|should)\b", re.I),
    re.compile(r"\bwho\s+will\b", re.I),
    re.compile(r"\bresponsible\s+for\b", re.I),
    re.compile(r"\b(?:must|required|minimum)\b", re.I),
    re.compile(
        r"^(?:(?:strong|good|solid|working)\s+)?"
        r"(?:experience|familiarity|knowledge|proficiency|ability|skills?)\b",
        re.I,
    ),
)


_EXPLICIT_APPLICANT_OBLIGATION_PATTERN = re.compile(
    r"\b(?:you|(?:the\s+)?candidate|successful applicant)\s+"
    r"(?:will|must|should)\b|"
    r"\bwho\s+will\b|\bresponsible\s+for\b|"
    r"\b(?:candidate|successful applicant)\s+must\b",
    re.I,
)


# The generic "Job Description" heading is an umbrella, never an automatic
# scoring section.  Bulleted, task-shaped duties beneath it are nevertheless
# explicit job requirements.  Keep this admission much narrower than general
# unheaded prose: only the exact generic heading, an actual bullet or explicit
# "Responsibilities include" wording, and a bounded action are eligible.
_GENERIC_JD_TASK_START = re.compile(
    r"^(?:operate|coordinate|collaborate|develop|implement|maintain|"
    r"build|design|test|deploy|monitor|manage|analy[sz]e|integrate|"
    r"configure|support|troubleshoot|review|investigate|deliver|"
    r"document|execute|prepare|perform|evaluate|improve)\b",
    re.IGNORECASE,
)
_GENERIC_JD_RESPONSIBILITIES_INCLUDE = re.compile(
    r"^Responsibilities\s+include\s+"
    r"(?:implementing|developing|maintaining|building|designing|testing|"
    r"deploying|monitoring|managing|analysing|analyzing|integrating|"
    r"configuring|supporting|reviewing|investigating|delivering|"
    r"documenting|executing|preparing|performing|evaluating|improving)\b",
    re.IGNORECASE,
)


def _explicit_generic_jd_task_kind(span: dict[str, Any]) -> str:
    """Recognise explicit duties, but only under a generic JD container."""
    if _REVIEW419_LEGACY_PARSER.get():
        return ""
    if span.get("section_detection") != "structural_unheaded":
        return ""
    if _normalise_jd_section_heading(span.get("section_heading", "")) != "job description":
        return ""
    value = _clean_text(span.get("text", ""))
    if len(_tokenise(value)) < 4:
        return ""
    if _GENERIC_JD_RESPONSIBILITIES_INCLUDE.match(value):
        return "explicit_generic_jd_responsibility_sentence"
    if span.get("is_bullet") and _GENERIC_JD_TASK_START.match(value):
        return "explicit_generic_jd_task_bullet"
    if span.get("inferred_unbulleted_task_run") and _GENERIC_JD_TASK_START.match(value):
        return "explicit_generic_jd_task_run"
    return ""


def _unheaded_span_status(span: dict[str, Any]) -> tuple[bool, str]:
    """Classify unheaded prose without treating company context as a requirement."""
    text = _clean_text(span.get("text", ""))
    if (
        any(pattern.search(text) for pattern in _RECRUITING_CALL_TO_ACTION_PATTERNS)
        and not _EXPLICIT_APPLICANT_OBLIGATION_PATTERN.search(text)
    ):
        return False, "recruiting_call_to_action"
    if any(pattern.search(text) for pattern in _UNHEADED_CONTEXTUAL_PATTERNS):
        return False, "contextual_company_or_team_prose"
    if _v312b215_eligibility_active():
        reason = _v312b215_footer_reason(text)
        if reason:
            return False, reason
        if span.get("section_detection") == "supplemental_unheaded":
            if _V312B215_SUPPLEMENTAL_QUALIFICATION.search(text):
                return True, "explicit_supplemental_qualification"
            if re.match(r"^(?:you|(?:the )?candidate|successful applicant) (?:must|should|will)\b", text, re.I):
                return True, "explicit_role_or_qualification_marker"
            if span.get("is_bullet") and _GENERIC_JD_TASK_START.match(text) and len(_tokenise(text)) >= 4:
                return True, "explicit_supplemental_task"
            return False, "supplemental_context_not_explicit_requirement"
    generic_duty = _explicit_generic_jd_task_kind(span)
    if generic_duty:
        return True, generic_duty
    if any(pattern.search(text) for pattern in _UNHEADED_OBLIGATION_PATTERNS):
        return True, "explicit_role_or_qualification_marker"
    return False, "ambiguous_unheaded_prose"


def _unheaded_obligation_content(sentence: str) -> str:
    """Remove only an explicit applicant-obligation wrapper from one sentence."""
    value = _normalise_requirement_surface(sentence).strip(" ,;:.-")
    if not value:
        return ""

    patterns = (
        # Employer introductions often establish the applicant obligation via
        # "who will".  The role/company preamble is context, not the
        # requirement itself.
        r"^.*?\bwho\s+will\s+(?:be\s+)?(?P<content>.+)$",
        # A short discourse preamble (for example, "At the same time") does
        # not weaken an otherwise explicit applicant obligation.
        r"^.*?\b(?:you|(?:the\s+)?candidate|successful applicant)\s+will\s+(?:be\s+)?"
        r"(?P<content>.+)$",
        r"^(?:you|(?:the\s+)?candidate|successful applicant)\s+(?:must|should)\s+"
        r"(?P<content>.+)$",
        r"^(?:you|(?:the\s+)?candidate|successful applicant)\s+(?:are|is)\s+"
        r"responsible\s+for\s+(?P<content>.+)$",
        r"^responsible\s+for\s+(?P<content>.+)$",
    )
    for pattern in patterns:
        match = re.match(pattern, value, flags=re.IGNORECASE)
        if match:
            return _clean_text(match.group("content")).strip(" ,;:.-")

    if re.match(
        r"^(?:(?:strong|good|solid|working)\s+)?"
        r"(?:experience|familiarity|knowledge|proficiency|ability|skills?)\b",
        value,
        flags=re.IGNORECASE,
    ):
        return value
    return ""


def _is_explicit_unheaded_qualification(sentence: str) -> bool:
    return bool(
        re.match(
            r"^(?:(?:strong|good|solid|working)\s+)?"
            r"(?:experience|familiarity|knowledge|proficiency|ability|skills?)\b",
            _normalise_requirement_surface(sentence),
            flags=re.IGNORECASE,
        )
    )


def _unheaded_role_importance(sentence: str) -> str:
    """Classify explicit unheaded obligations without over-promoting context."""
    if _is_explicit_unheaded_qualification(sentence):
        return _classify_raw_importance(sentence, "core")
    if re.search(
        r"\b(?:must|required|minimum|essential|mandatory)\b",
        _strip_nonqualification_hard_cues(_normalise_basic(sentence)),
        flags=re.IGNORECASE,
    ):
        return "required"

    # The wrapper ("You will ...") establishes a real role obligation, but some
    # obligations are generic team/delivery context rather than central
    # technical qualifications.
    content = _unheaded_obligation_content(sentence)
    if content and _looks_supporting_requirement(_normalise_basic(content)):
        return "supporting"

    return "core"


def _unheaded_role_rows(
    span: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Admit explicit role obligations sentence-by-sentence from raw JD text."""
    rows: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    parent_text = _clean_text(
        span.get("raw_text", span.get("text", ""))
    ).strip(" ,;:-")
    sentences = _split_requirement_sentences(_clean_text(span.get("text", "")))
    # All admitted clauses from one raw span share the source parent's bounded
    # scoring allocation. Excluded contextual sentences never enter this group.
    group_id = _stable_id("grp", _normalise_basic(parent_text))
    parent_instance = (
        f"raw|{span.get('span_id', '')}|"
        f"{_normalise_basic(parent_text)}"
    )

    for sentence_index, sentence in enumerate(sentences, start=1):
        sentence_span = {**span, "text": sentence}
        eligible, reason = _unheaded_span_status(sentence_span)
        if not eligible:
            semantic = _semantic_metadata_for_exclusion(sentence, reason)
            diagnostics.append(
                {
                    "text": sentence,
                    "span_id": span.get("span_id", ""),
                    "line_index": span.get("line_index", 0),
                    "sentence_index": sentence_index,
                    "reason": reason,
                    **semantic,
                }
            )
            continue

        content = _unheaded_obligation_content(sentence)
        # For explicit generic-container duties, the role task itself is the
        # requirement; there is no "you will" prefix to remove. Retain the
        # complete task wording and its raw-source provenance.
        if reason in {
            "explicit_generic_jd_task_bullet",
            "explicit_generic_jd_responsibility_sentence",
            "explicit_generic_jd_task_run",
            "explicit_supplemental_qualification",
            "explicit_supplemental_task",
        }:
            content = _normalise_requirement_surface(sentence).strip(" ,;:.-")
        minimum_tokens = 1 if _is_explicit_unheaded_qualification(sentence) else 2
        if len(_tokenise(content)) < minimum_tokens:
            diagnostics.append(
                {
                    "text": sentence,
                    "span_id": span.get("span_id", ""),
                    "line_index": span.get("line_index", 0),
                    "sentence_index": sentence_index,
                    "reason": "explicit_role_marker_without_admissible_content",
                }
            )
            continue

        exclusion_reason = _classify_non_requirement_row(content)
        if exclusion_reason:
            semantic = _semantic_metadata_for_exclusion(
                content,
                exclusion_reason,
                source="raw_jd.unheaded_explicit_role_obligation",
                importance=_unheaded_role_importance(sentence),
            )
            diagnostics.append(
                {
                    "text": sentence,
                    "span_id": span.get("span_id", ""),
                    "line_index": span.get("line_index", 0),
                    "sentence_index": sentence_index,
                    "reason": f"non_requirement_{exclusion_reason}",
                    **semantic,
                }
            )
            continue

        for clause in _split_single_requirement_clause(
            content,
            _unheaded_role_importance(sentence),
        ):
            clause["parent_text"] = parent_text
            clause["atomic_group_id"] = group_id
            rows.append(
                {
                    **clause,
                    "source": "raw_jd.unheaded_explicit_role_obligation",
                    "raw_parent_text": _clean_text(
                        span.get("raw_text", parent_text)
                    ).strip(" ,;:-"),
                    "source_parent_instance": parent_instance,
                    "grounding": {
                        "kind": "unheaded_explicit_role_obligation",
                        "admission_method": "explicit_role_obligation_sentence",
                        "span_id": span.get("span_id", ""),
                        "line_index": span.get("line_index", 0),
                        "sentence_index": sentence_index,
                        "sentence_text": sentence,
                        "section": "",
                    },
                }
            )

    return rows, diagnostics


def _ordered_token_coverage(required: list[str], available: list[str]) -> float:
    """Return ordered coverage for one raw span without fuzzy synonym matching."""
    if not required:
        return 0.0
    cursor = 0
    matched = 0
    for token in required:
        while cursor < len(available) and available[cursor] != token:
            cursor += 1
        if cursor == len(available):
            break
        matched += 1
        cursor += 1
    return matched / len(required)


def _ground_profile_requirement_to_raw_span(
    value: str,
    spans: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Ground one structured row to exactly one admissible raw-JD span."""
    profile_text = _normalise_requirement_surface(value)
    profile_normalised = _normalise_basic(profile_text)
    profile_tokens = _tokenise(profile_text)
    diagnostics: list[dict[str, Any]] = []
    if len(profile_tokens) < 2:
        return None, diagnostics

    candidates: list[tuple[int, float, int, dict[str, Any], str]] = []
    for span in spans:
        span_text = _clean_text(span.get("text", ""))
        if not span_text:
            continue
        if _v312b215_eligibility_active() and span.get("section_detection") == "supplemental_unheaded":
            continue
        if not span.get("section"):
            eligible, reason = _unheaded_span_status(span)
            if not eligible:
                diagnostics.append(
                    {
                        "text": profile_text,
                        "span_id": span.get("span_id", ""),
                        "line_index": span.get("line_index", 0),
                        "reason": reason,
                    }
                )
                continue

        span_normalised = _normalise_basic(span_text)
        span_tokens = _tokenise(span_text)
        exact = bool(
            profile_normalised
            and profile_normalised in span_normalised
        )
        coverage = _ordered_token_coverage(profile_tokens, span_tokens)
        if not exact and coverage < 1.0:
            continue

        candidates.append(
            (
                1 if exact else 0,
                coverage,
                -int(span.get("line_index", 0)),
                span,
                "normalised_substring" if exact else "ordered_token_coverage",
            )
        )

    if not candidates:
        return None, diagnostics

    _, coverage, _, span, method = max(candidates, key=lambda item: item[:3])
    return {
        "kind": "profile_grounded_to_raw_jd",
        "span_id": span.get("span_id", ""),
        "line_index": span.get("line_index", 0),
        "section": span.get("section", ""),
        "method": method,
        "token_coverage": round(coverage, 6),
    }, diagnostics


def _coverage_metrics(
    requirement_text: str,
    candidate_text: str,
    acronym_map: dict[str, str] | None = None,
) -> tuple[float, int]:
    required_tokens = set(_tokenise(requirement_text, acronym_map))
    candidate_tokens = set(_tokenise(candidate_text, acronym_map))

    if not required_tokens or not candidate_tokens:
        return 0.0, 0

    intersection = required_tokens & candidate_tokens
    return len(intersection) / len(required_tokens), len(intersection)


def deterministic_evidence_coverage_metrics(
    requirement_text: str,
    candidate_text: str,
    acronym_map: dict[str, str] | None = None,
) -> tuple[float, int]:
    """Expose deterministic requirement coverage for evidence selectors."""
    return _coverage_metrics(
        requirement_text,
        candidate_text,
        acronym_map,
    )


def _negative_reason_segments(reason: str) -> list[str]:
    value = _clean_text(reason)
    if not value:
        return []

    segments: list[str] = []
    pattern = re.compile(
        r"\b(?:but|however|although|yet|without|"
        r"does\s+not|do\s+not|did\s+not|cannot|can't|"
        r"not\s+explicitly|not\s+specified|not\s+stated|"
        r"not\s+identified|not\s+established|no\s+explicit|"
        r"no\s+evidence)\b",
        flags=re.IGNORECASE,
    )

    for match in pattern.finditer(value):
        tail = value[match.start() :]
        tail = re.split(r"[.;]", tail, maxsplit=1)[0]
        if tail:
            segments.append(tail)

    return segments


def _reason_limits_requirement(
    reason: str,
    requirement_focus: str,
    acronym_map: dict[str, str] | None = None,
) -> bool:
    focus_tokens = set(_tokenise(requirement_focus, acronym_map))
    if not focus_tokens:
        return False

    for segment in _negative_reason_segments(reason):
        segment_tokens = set(_tokenise(segment, acronym_map))
        overlap = focus_tokens & segment_tokens
        if overlap and (
            len(overlap) >= 2
            or len(overlap) / len(focus_tokens) >= 0.25
        ):
            return True

    return False


def _requirement_sources(
    jd_profile: dict[str, Any],
    raw_jd_text: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    raw_rows, raw_spans, unheaded_raw_exclusions = _raw_jd_requirement_rows(
        raw_jd_text
    )
    rows.extend(raw_rows)
    rejected_unheaded: list[dict[str, Any]] = []
    grounded_profile_count = 0
    ungrounded_profile_rows: list[dict[str, Any]] = []

    field_specs = (
        ("deal_breakers", "deal_breaker"),
        ("required_skills", "required"),
        ("responsibilities", "core"),
        ("soft_skills", "supporting"),
        ("preferred_skills", "preferred"),
        ("tools_technologies", "core"),
    )

    for field_name, default_importance in field_specs:
        for profile_index, raw_value in enumerate(
            jd_profile.get(field_name, []) or []
        ):
            value = _clean_text(raw_value)
            if not value:
                continue
            if _raw_section_for_heading(value):
                continue

            importance = default_importance
            if field_name in {
                "responsibilities",
                "soft_skills",
                "tools_technologies",
            }:
                importance = _classify_raw_importance(
                    value,
                    default_importance,
                )

            for clause in _split_requirement_clauses(
                value,
                importance,
            ):
                grounding, rejected = _ground_profile_requirement_to_raw_span(
                    clause["text"],
                    raw_spans,
                )
                rejected_unheaded.extend(rejected)
                if grounding:
                    # An explicit section is already canonicalised directly
                    # from its raw wording.  Do not let an LLM profile add a
                    # differently phrased second allocation for that same
                    # authoritative span.
                    if grounding.get("section"):
                        continue
                    grounded_profile_count += 1
                    rows.append(
                        {
                            **clause,
                            "source": f"jd_profile.{field_name}",
                            "profile_field": field_name,
                            "source_parent_instance": (
                                f"profile|{field_name}|{profile_index}|"
                                f"{_normalise_basic(clause['parent_text'])}"
                            ),
                            "grounding": grounding,
                        }
                    )
                elif not raw_spans:
                    # Existing stored/profile-only inputs have no raw text to
                    # validate.  Keep the legacy compatibility path explicit
                    # in provenance; all current JD intake paths provide raw
                    # text and therefore use the stricter grounded path.
                    rows.append(
                        {
                            **clause,
                            "source": f"jd_profile.{field_name}",
                            "profile_field": field_name,
                            "source_parent_instance": (
                                f"profile|{field_name}|{profile_index}|"
                                f"{_normalise_basic(clause['parent_text'])}"
                            ),
                            "grounding": {
                                "kind": "legacy_profile_only_raw_unavailable",
                            },
                        }
                    )
                else:
                    ungrounded_profile_rows.append(
                        {
                            "text": clause["text"],
                            "source": f"jd_profile.{field_name}",
                            "reason": "not_grounded_to_admissible_raw_jd_span",
                        }
                    )

    section_inference = []
    seen_section_inference: set[tuple[str, str, str]] = set()
    for span in raw_spans:
        heading = _clean_text(span.get("section_heading", ""))
        detection = _clean_text(span.get("section_detection", ""))
        section = _clean_text(span.get("section", ""))
        if not heading or not detection:
            continue
        key = (heading, section, detection)
        if key in seen_section_inference:
            continue
        seen_section_inference.add(key)
        section_inference.append(
            {
                "heading": heading,
                "section": section,
                "detection": detection,
                "reason": _clean_text(span.get("section_reason", "")),
            }
        )

    return rows, {
        "raw_span_count": len(raw_spans),
        "grounded_profile_requirement_count": grounded_profile_count,
        "ungrounded_profile_requirements": ungrounded_profile_rows,
        "rejected_unheaded_spans": rejected_unheaded,
        "unheaded_raw_exclusions": unheaded_raw_exclusions,
        "section_inference": section_inference,
        "jd_structure_inference_version": _jd_structure_inference_version(),
    }


def canonicalise_requirements(
    jd_profile: dict[str, Any],
    raw_jd_text: str = "",
) -> dict[str, Any]:
    """Canonicalise with exact-source 419 historical parser policy if active.

    ContextVar is reset in finally: no spillover into unrelated JDs, requests,
    Streamlit reruns or worker execution. The candidate context is opt-in and
    authenticated by raw JD SHA-256 in reviewed_jd_exclusions._selected().
    """
    token = _REVIEW419_LEGACY_PARSER.set(
        reviewed_exact_source_legacy_parser_active(raw_jd_text)
    )
    try:
        return _canonicalise_requirements_impl(jd_profile, raw_jd_text)
    finally:
        _REVIEW419_LEGACY_PARSER.reset(token)


def _canonicalise_requirements_impl(
    jd_profile: dict[str, Any],
    raw_jd_text: str = "",
) -> dict[str, Any]:
    """Build stable atomic requirement rows from the raw JD/profile."""
    source_rows, decomposition_debug = _requirement_sources(
        jd_profile,
        raw_jd_text,
    )
    filtered_section_headings = _raw_jd_section_heading_rows(raw_jd_text)
    filtered_non_requirement_rows: list[dict[str, str]] = []

    clean_source_rows: list[dict[str, Any]] = []
    seen_filtered = {
        (
            row.get("section", ""),
            _normalise_jd_section_heading(row.get("text", "")),
            row.get("source", ""),
        )
        for row in filtered_section_headings
    }

    for source_row in source_rows:
        section = _raw_section_for_heading(source_row.get("text", ""))
        if section:
            diagnostic = {
                "text": _clean_text(source_row.get("text", "")),
                "section": section,
                "source": _clean_text(source_row.get("source", "")),
            }
            key = (
                diagnostic["section"],
                _normalise_jd_section_heading(diagnostic["text"]),
                diagnostic["source"],
            )
            if key not in seen_filtered:
                seen_filtered.add(key)
                filtered_section_headings.append(diagnostic)
            continue

        exclusion_reason = _classify_non_requirement_row(
            source_row.get("text", "")
        )
        if exclusion_reason:
            semantic = _semantic_metadata_for_exclusion(
                source_row.get("text", ""),
                exclusion_reason,
                source=_clean_text(source_row.get("source", "")),
                importance=_clean_text(source_row.get("importance", "")),
            )
            filtered_non_requirement_rows.append(
                {
                    "text": _clean_text(source_row.get("text", "")),
                    "reason": exclusion_reason,
                    "source": _clean_text(source_row.get("source", "")),
                    **semantic,
                }
            )
            continue

        clean_source_rows.append(source_row)

    source_rows = clean_source_rows
    text_values = [row["text"] for row in source_rows]
    text_values.append(raw_jd_text)
    acronym_map = learn_acronym_map(text_values)

    # Source parent provenance is intentionally descriptive.  The scorer still
    # derives group fractions dynamically from the canonical rows below.
    occurrence_focuses: dict[str, set[str]] = {}
    for source_row in source_rows:
        occurrence_base = _clean_text(
            source_row.get("source_parent_instance", "")
        ) or "|".join(
            (
                _clean_text(source_row.get("source", "")),
                _clean_text(source_row.get("profile_field", "")),
                _normalise_basic(source_row.get("parent_text", source_row["text"])),
            )
        )
        source_row["parent_occurrence_id"] = _stable_id(
            "srcgrp",
            occurrence_base,
        )
        occurrence_focuses.setdefault(
            source_row["parent_occurrence_id"],
            set(),
        ).add(
            _canonical_key(
                source_row.get("atomic_focus", source_row["text"]),
                acronym_map,
            )
        )

    for source_row in source_rows:
        focus_count = len(
            occurrence_focuses.get(source_row["parent_occurrence_id"], set())
        )
        source_row["source_group_fraction"] = round(
            1.0 / max(1, focus_count),
            6,
        )

    canonical_rows: list[dict[str, Any]] = []
    merge_debug: list[dict[str, Any]] = []

    for source_row in source_rows:
        text = source_row["text"]
        key = _canonical_key(text, acronym_map)
        focus_key = _canonical_key(
            source_row.get("atomic_focus", text),
            acronym_map,
        )
        if not key:
            continue

        activity = b229_recognition.requirement(source_row) if _b229_jd_context_active() else None
        best_index: int | None = None
        best_similarity = 0.0
        conflicting_key = False

        for index, existing in enumerate(canonical_rows):
            exact_key = key == existing["canonical_key"]
            same_group_different_focus = (
                source_row.get("atomic_group_id")
                and source_row.get("atomic_group_id")
                == existing.get("atomic_group_id")
                and focus_key != existing.get("atomic_focus_key")
            )
            if same_group_different_focus and not exact_key:
                continue

            similarity = _token_similarity(
                text,
                existing["text"],
                acronym_map,
            )
            focus_similarity = _token_similarity(
                source_row.get("atomic_focus", text),
                existing.get("atomic_focus", existing["text"]),
                acronym_map,
            )

            either_atomic = bool(
                source_row.get("is_atomic")
                or existing.get("is_atomic")
            )
            importance_sensitive_scope_mismatch = (
                not exact_key
                and _importance_sensitive_fuzzy_merge_is_unsafe(
                    text,
                    source_row["importance"],
                    existing["text"],
                    existing["importance"],
                    acronym_map,
                )
            )
            threshold_met = (
                exact_key
                or (
                    not importance_sensitive_scope_mismatch
                    and similarity >= (0.94 if either_atomic else 0.86)
                    and focus_similarity >= (0.90 if either_atomic else 0.80)
                )
            )

            if threshold_met:
                if _b229_jd_context_active() and activity != b229_recognition.requirement(existing):
                    conflicting_key = conflicting_key or exact_key
                    continue
                if exact_key:
                    similarity = 1.0
                if similarity > best_similarity:
                    best_index = index
                    best_similarity = similarity

        if best_index is None:
            if conflicting_key:
                key = f"{key} | {activity!r}"
            canonical_rows.append(
                {
                    "requirement_id": _stable_id("req", key),
                    "text": text,
                    "canonical_key": key,
                    "importance": source_row["importance"],
                    "sources": [source_row["source"]],
                    "variants": [text],
                    "parent_text": source_row.get("parent_text", text),
                    "atomic_focus": source_row.get("atomic_focus", text),
                    "atomic_focus_key": focus_key,
                    "atomic_group_id": source_row.get(
                        "atomic_group_id",
                        _stable_id("grp", key),
                    ),
                    "is_atomic": bool(source_row.get("is_atomic")),
                    **({"b229_context_version": activity.version} if activity else {}),
                    "scoring_parent_occurrence_id": source_row[
                        "parent_occurrence_id"
                    ],
                    "source_provenance": [
                        {
                            "parent_occurrence_id": source_row[
                                "parent_occurrence_id"
                            ],
                            "parent_text": source_row.get("parent_text", text),
                            "raw_parent_text": source_row.get(
                                "raw_parent_text",
                                source_row.get("parent_text", text),
                            ),
                            "source": source_row["source"],
                            "profile_field": source_row.get("profile_field", ""),
                            "source_group_fraction": source_row[
                                "source_group_fraction"
                            ],
                            "grounding": source_row.get("grounding", {}),
                            "contributes_scoring_allocation": True,
                        }
                    ],
                }
            )
            continue

        existing = canonical_rows[best_index]
        existing["sources"] = list(
            dict.fromkeys(existing["sources"] + [source_row["source"]])
        )
        existing["variants"] = list(
            dict.fromkeys(existing["variants"] + [text])
        )
        existing.setdefault("source_provenance", []).append(
            {
                "parent_occurrence_id": source_row["parent_occurrence_id"],
                "parent_text": source_row.get("parent_text", text),
                "raw_parent_text": source_row.get(
                    "raw_parent_text",
                    source_row.get("parent_text", text),
                ),
                "source": source_row["source"],
                "profile_field": source_row.get("profile_field", ""),
                "source_group_fraction": source_row["source_group_fraction"],
                "grounding": source_row.get("grounding", {}),
                "contributes_scoring_allocation": False,
            }
        )

        if _importance_rank(source_row["importance"]) > _importance_rank(
            existing["importance"]
        ):
            existing["importance"] = source_row["importance"]

        merge_debug.append(
            {
                "kept_requirement_id": existing["requirement_id"],
                "kept_text": existing["text"],
                "merged_text": text,
                "similarity": round(best_similarity, 3),
            }
        )

    group_counts: dict[str, int] = {}
    for row in canonical_rows:
        group_id = row.get("atomic_group_id") or row["requirement_id"]
        group_counts[group_id] = group_counts.get(group_id, 0) + 1

    for row in canonical_rows:
        group_id = row.get("atomic_group_id") or row["requirement_id"]
        row["group_weight_fraction"] = round(
            1.0 / group_counts[group_id],
            6,
        )
        semantic = classify_jd_statement_semantics(
            row.get("atomic_focus") or row.get("text"),
            source=" ".join(row.get("sources", []) or []),
            source_context=" ".join(
                str(item.get("raw_parent_text") or item.get("parent_text") or "")
                for item in row.get("source_provenance", []) or []
                if isinstance(item, dict) and item.get("contributes_scoring_allocation", True)
            ),
            importance=_clean_text(row.get("importance")),
        )
        semantic["credential_policy"] = classify_credential_requirement(
            row.get("atomic_focus") or row.get("text")
        )
        semantic["credential_evidence_policy_version"] = (
            CREDENTIAL_EVIDENCE_POLICY_VERSION
        )
        # Non-evidence-bearing statements were filtered before canonical merging.
        # Keep eligibility explicit on survivors so importance never doubles as
        # a semantic-type flag downstream.
        row.update(semantic)

    return {
        "requirements": canonical_rows,
        "acronym_map": acronym_map,
        "merge_debug": merge_debug,
        "filtered_section_headings": filtered_section_headings,
        "filtered_non_requirement_rows": filtered_non_requirement_rows,
        "jd_structure_inference_version": _jd_structure_inference_version(),
        "non_requirement_filter_version": NON_REQUIREMENT_FILTER_VERSION,
        "semantic_eligibility_version": _jd_semantic_eligibility_version(),
        "canonical_requirement_decomposition_version": (
            CANONICAL_REQUIREMENT_DECOMPOSITION_VERSION
        ),
        "decomposition_debug": decomposition_debug,
    }


def build_resume_evidence_index(
    resume_profile: dict[str, Any] | None,
    raw_resume_text: str = "",
) -> list[dict[str, str]]:
    """Build stable, source-labelled evidence rows from the current résumé."""
    profile = resume_profile or {}
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    structured_texts: set[str] = set()

    def add(section: str, text: Any, source: str) -> None:
        cleaned = _clean_text(text)
        if not cleaned:
            return
        normalised = _normalise_basic(cleaned)

        if section == "raw_text":
            if any(
                normalised == structured
                or (
                    len(normalised) >= 8
                    and normalised in structured
                )
                for structured in structured_texts
            ):
                return
        else:
            structured_texts.add(normalised)

        key = (section, normalised)
        if key in seen:
            return
        seen.add(key)
        rows.append(
            {
                "evidence_id": _stable_id(
                    "ev",
                    f"{section}|{_normalise_basic(cleaned)}",
                ),
                "section": section,
                "text": cleaned,
                "source": source,
            }
        )

    for index, education in enumerate(profile.get("education", []) or []):
        if not isinstance(education, dict):
            continue
        add(
            "education",
            " — ".join(
                part
                for part in (
                    _clean_text(education.get("degree")),
                    _clean_text(education.get("school")),
                    _clean_text(education.get("graduation_date")),
                )
                if part
            ),
            f"resume_profile.education[{index}]",
        )
        for course_index, course in enumerate(education.get("courses", []) or []):
            add(
                "education",
                course,
                f"resume_profile.education[{index}].courses[{course_index}]",
            )

    for index, certification in enumerate(profile.get("certifications", []) or []):
        if isinstance(certification, dict):
            heading = " — ".join(
                part
                for part in (
                    _clean_text(certification.get("name") or certification.get("title")),
                    _clean_text(certification.get("issuer")),
                    _clean_text(certification.get("date")),
                )
                if part
            )
            if heading:
                heading = f"Certification: {heading}"
            add(
                "certification",
                heading,
                f"resume_profile.certifications[{index}]",
            )
            for detail_index, detail in enumerate(certification.get("details", []) or []):
                add(
                    "certification",
                    detail,
                    f"resume_profile.certifications[{index}].details[{detail_index}]",
                )
        else:
            add(
                "certification",
                f"Certification: {_clean_text(certification)}",
                f"resume_profile.certifications[{index}]",
            )

    for field_name in ("projects", "experience"):
        for index, item in enumerate(profile.get(field_name, []) or []):
            if not isinstance(item, dict):
                continue
            heading = " — ".join(
                part
                for part in (
                    _clean_text(item.get("title")),
                    _clean_text(item.get("company")),
                    _clean_text(item.get("date")),
                )
                if part
            )
            add(
                field_name,
                heading,
                f"resume_profile.{field_name}[{index}]",
            )
            for bullet_index, bullet in enumerate(item.get("bullets", []) or []):
                add(
                    field_name,
                    bullet,
                    f"resume_profile.{field_name}[{index}].bullets[{bullet_index}]",
                )

    skills = profile.get("skills", {}) or {}
    if isinstance(skills, dict):
        for category, values in skills.items():
            for index, value in enumerate(values or []):
                add(
                    "skills",
                    value,
                    f"resume_profile.skills.{category}[{index}]",
                )

    for index, line in enumerate(raw_resume_text.splitlines()):
        cleaned = _clean_text(line).strip("-•* \t")
        if (
            len(cleaned) >= 8
            and not _is_raw_resume_structural_heading(cleaned)
        ):
            add("raw_text", cleaned, f"raw_resume_text[{index}]")

    return rows


def _deterministic_weak_evidence_is_sufficient(
    *,
    score: float,
    focus_coverage: float,
    overlap_count: int,
) -> bool:
    """Return whether lexical evidence is sufficient for weak credit."""
    return bool(
        score >= _DETERMINISTIC_WEAK_MIN_SCORE
        and focus_coverage >= _DETERMINISTIC_WEAK_MIN_COVERAGE
        and overlap_count >= _DETERMINISTIC_WEAK_MIN_OVERLAP
    )


def build_deterministic_keyword_match(
    *,
    requirements: list[dict[str, Any]],
    acronym_map: dict[str, str],
    resume_profile: dict[str, Any] | None,
    raw_resume_text: str = "",
    include_interpersonal: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Build conservative zero-cost keyword rows from the complete résumé."""
    evidence_index = build_resume_evidence_index(
        resume_profile,
        raw_resume_text,
    )
    present: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue
        focus = _clean_text(
            requirement.get("atomic_focus")
            or requirement.get("text")
        )
        scoped = b229_recognition.evidence_requirement(requirement, include_interpersonal=include_interpersonal)
        if scoped is not None and requirement_is_score_eligible(requirement) and requirement.get("evidence_eligible") is not False:
            hit = b229_recognition.resume_witness(scoped, evidence_index, raw_resume_text)
            if not hit:
                missing.append({"keyword": focus})
                continue
            (label, reason), witness = hit
            present.append({"keyword": focus, "matched_resume_term": witness["text"],
                            "match_type": label, "evidence_type": label, "found_in": witness["section"],
                            "match_reason": reason})
            continue
        best, similarity, coverage, overlap = _best_resume_evidence(
            requirement,
            "",
            evidence_index,
            acronym_map,
        )
        matched_skill = bool(best and best.get("section") == "skills")
        label = classify_verified_evidence_support(
            coverage=coverage,
            best_similarity=similarity,
            strong_evidence_count=(1 if similarity >= 0.72 else 0),
            has_matched_skills=matched_skill,
        )
        if best is None or overlap <= 0:
            label = "none"
        elif (
            label == "weak"
            and not _deterministic_weak_evidence_is_sufficient(
                score=similarity,
                focus_coverage=coverage,
                overlap_count=overlap,
            )
        ):
            label = "none"
        if label == "none":
            missing.append({"keyword": focus})
            continue
        present.append(
            {
                "keyword": focus,
                "matched_resume_term": best.get("text", ""),
                "match_type": label,
                "evidence_type": label,
                "found_in": best.get("section", ""),
                "match_reason": (
                    "Deterministic full-snapshot evidence support using the "
                    "shared stable evidence thresholds."
                ),
                "evidence_similarity": f"{similarity:.3f}",
            }
        )
    return {"present": present, "missing": missing}



_CREDENTIAL_REQUIREMENT_CUES = (
    "degree",
    "bachelor",
    "master",
    "phd",
    "doctorate",
    "diploma",
    "education",
    "academic",
    "qualification",
    "certification",
    "certified",
    "graduate",
    "university",
    "college",
)


def _evidence_source_is_requirement_compatible(
    requirement: dict[str, Any],
    row: dict[str, str],
) -> bool:
    """Reject source/claim combinations that lexical overlap cannot prove.

    Degree headings can prove education/credential requirements, but a degree
    title containing a generic word such as \"design\" is not evidence of
    practical design/implementation experience. Explicit course rows remain
    eligible for subject-matter requirements.
    """
    section = _clean_text(row.get("section"))
    focus = _normalise_basic(
        requirement.get("atomic_focus")
        or requirement.get("text")
        or ""
    )
    credential_policy = _clean_text(
        requirement.get("credential_policy")
    ) or classify_credential_requirement(focus)
    source = _clean_text(row.get("source"))

    # Explicit credentials are source-constrained. Project, experience, skill,
    # and raw-text overlap cannot prove that a certificate or degree exists.
    if credential_policy == "explicit_certification":
        return section == "certification"
    if credential_policy == "explicit_education":
        return section == "education" and ".courses[" not in source
    if credential_policy == "ambiguous_credential":
        return section in {"certification", "education"}

    # Structural résumé labels describe document layout, not a
    # candidate claim. Reject them even if a raw-text evidence row
    # is constructed directly by a caller.
    if (
        section == "raw_text"
        and _is_raw_resume_structural_heading(row.get("text"))
    ):
        return False

    # A short Skills label can win lexical ranking but cannot witness
    # an experience duration, even when the actual role earns partial credit.
    if (section == "skills" and _V312A17_RUNTIME_ACTIVE
            and re.search(r"\b\d+(?:\.\d+)?\s*\+?\s+years?\b", focus)
            and re.search(r"\bexperience\b", focus)):
        return False

    if section != "education":
        return True

    if ".courses[" in source:
        return True

    focus_tokens = set(focus.split())
    return any(cue in focus_tokens for cue in _CREDENTIAL_REQUIREMENT_CUES)




_LABEL_ORDER_FOR_RESELECTION = {
    "none": 0,
    "weak": 1,
    "transferable": 2,
    "direct": 3,
}


def _single_row_taxonomy_evidence_text(row: dict[str, Any]) -> str:
    return "\n".join(
        _clean_text(item.get("text", ""))
        for item in row.get("evidence", []) or []
        if isinstance(item, dict) and _clean_text(item.get("text", ""))
    )


def _apply_capability_single_row_reselection(
    rows: list[dict[str, Any]],
    *,
    evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Repair taxonomy-caused under-credit with one stronger compatible row.

    This policy never promotes a preliminary ``none`` match, never combines
    evidence rows, and never exceeds the preliminary match label. It only runs
    for capabilities that explicitly opt in through the taxonomy.
    """
    taxonomy = get_default_taxonomy()
    capabilities = taxonomy.by_id()
    output = deepcopy(rows)
    audit_rows: list[dict[str, Any]] = []

    for row in output:
        preliminary_label = _clean_text(row.get("match_label")).lower()
        preliminary_rank = _LABEL_ORDER_FOR_RESELECTION.get(
            preliminary_label,
            0,
        )
        if preliminary_rank <= 0:
            continue

        original_evidence_text = _single_row_taxonomy_evidence_text(row)
        original_decision = evaluate_evidence(
            row,
            original_evidence_text,
            taxonomy,
        )
        capability_id = _clean_text(original_decision.get("capability_id"))
        taxonomy_label = _clean_text(
            original_decision.get("label")
        ).lower()

        if not capability_id or taxonomy_label not in _LABEL_ORDER_FOR_RESELECTION:
            continue

        capability = capabilities.get(capability_id) or {}
        if capability.get("allow_stronger_single_row_reselection") is not True:
            continue

        original_taxonomy_rank = _LABEL_ORDER_FOR_RESELECTION[taxonomy_label]
        if original_taxonomy_rank >= preliminary_rank:
            continue

        baseline_final_rank = min(
            preliminary_rank,
            original_taxonomy_rank,
        )
        best_final_rank = baseline_final_rank
        selected_row: dict[str, str] | None = None
        selected_decision: dict[str, Any] | None = None
        selected_coverage = 0.0
        selected_overlap = 0

        focus = _clean_text(
            row.get("atomic_focus") or row.get("text")
        )

        for evidence_row in evidence_index:
            if not _evidence_source_is_requirement_compatible(
                row,
                evidence_row,
            ):
                continue

            decision = evaluate_evidence(
                row,
                str(evidence_row.get("text") or ""),
                taxonomy,
            )
            if _clean_text(decision.get("capability_id")) != capability_id:
                continue

            candidate_taxonomy_label = _clean_text(
                decision.get("label")
            ).lower()
            candidate_taxonomy_rank = _LABEL_ORDER_FOR_RESELECTION.get(
                candidate_taxonomy_label,
                0,
            )
            candidate_final_rank = min(
                preliminary_rank,
                candidate_taxonomy_rank,
            )
            if candidate_final_rank <= best_final_rank:
                continue

            coverage, overlap = deterministic_evidence_coverage_metrics(
                focus,
                str(evidence_row.get("text") or ""),
                acronym_map,
            )
            best_final_rank = candidate_final_rank
            selected_row = evidence_row
            selected_decision = decision
            selected_coverage = coverage
            selected_overlap = overlap

            if candidate_final_rank == preliminary_rank:
                break

        if selected_row is None or selected_decision is None:
            continue

        original_evidence = [
            deepcopy(item)
            for item in row.get("evidence", []) or []
            if isinstance(item, dict)
        ]
        selected_evidence = {
            **deepcopy(selected_row),
            "reason": (
                "One existing resume row independently supports the same "
                "recognised capability more strongly after the originally "
                "linked evidence would have been taxonomy-capped; evidence "
                "rows were not combined."
            ),
            "evidence_similarity": f"{selected_coverage:.3f}",
        }
        row["evidence"] = [selected_evidence]
        row["capability_evidence_reselection"] = {
            "policy_version": CAPABILITY_EVIDENCE_RESELECTION_POLICY_VERSION,
            "status": "stronger_single_row_selected",
            "capability_id": capability_id,
            "preliminary_match_ceiling": preliminary_label,
            "original_taxonomy_label": taxonomy_label,
            "selected_taxonomy_label": _clean_text(
                selected_decision.get("label")
            ).lower(),
            "original_evidence": original_evidence,
            "selected_evidence_id": _clean_text(
                selected_row.get("evidence_id")
            ),
            "selected_evidence_source": _clean_text(
                selected_row.get("source")
            ),
            "selected_requirement_coverage": round(
                selected_coverage,
                6,
            ),
            "selected_requirement_overlap_count": selected_overlap,
            "combined_evidence_rows": False,
        }
        audit_rows.append(
            {
                "requirement_id": _clean_text(
                    row.get("requirement_id")
                ),
                **deepcopy(row["capability_evidence_reselection"]),
            }
        )

    return output, audit_rows



def _apply_capability_none_recovery(
    rows: list[dict[str, Any]],
    *,
    evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Recover one real evidence row when lexical matching produced ``none``.

    Only canonical-taxonomy resolutions are eligible. Registry-resolved rows
    remain semantic-only because safe cross-technology evidence transfer is a
    separate policy problem.
    """
    taxonomy = get_default_taxonomy()
    capability_by_id = {
        str(item.get("capability_id") or ""): item
        for item in taxonomy.capabilities
        if isinstance(item, dict) and item.get("capability_id")
    }
    output = deepcopy(rows)
    audit_rows: list[dict[str, Any]] = []
    evidence_strength_by_label = {
        "weak": 2,
        "transferable": 3,
        "direct": 5,
    }

    for row in output:
        previous_label = _clean_text(row.get("match_label")).lower()
        capability_id = _clean_text(row.get("capability_id"))
        resolution_source = _clean_text(row.get("capability_resolution_source"))
        if not capability_id or resolution_source != "canonical_taxonomy":
            continue

        capability_record = capability_by_id.get(capability_id) or {}

        # Explicit-only requirements (for example subjective motivation) have
        # requirement-specific grounding rules in the normal stable matcher.
        # Generic capability evaluation is intentionally not allowed to rescue
        # a preliminary none because doing so can cross domains.
        if bool(capability_record.get("explicit_only")):
            continue
        # A bare language label must not suppress implementation evidence
        # that would independently be recovered in its absence. Preserve the
        # capability's existing taxonomy requirements for each candidate row.
        witnesses = row.get("evidence") or []
        skill_only = (
            _V312A17_RUNTIME_ACTIVE and previous_label == "transferable"
            and capability_record.get("evidence_policy") == "c_cpp_v1"
            and capability_record.get("allow_stronger_single_row_reselection") is True
            and len(witnesses) == 1 and witnesses[0].get("section") == "skills"
            and evaluate_capability_evidence(
                capability_id, row, witnesses[0].get("text") or "", taxonomy,
            ).get("reason") == "language_skill_only"
        )
        if previous_label != "none" and not skill_only:
            continue

        best_row: dict[str, str] | None = None
        best_decision: dict[str, Any] | None = None
        best_rank = 0
        best_coverage = 0.0
        best_overlap = 0
        focus = _clean_text(row.get("atomic_focus") or row.get("text"))

        for evidence_row in evidence_index:
            if not _evidence_source_is_requirement_compatible(row, evidence_row):
                continue
            if skill_only and evidence_row.get("section") not in {"projects", "experience"}:
                continue
            evidence_text = str(evidence_row.get("text") or "")
            if not _clean_text(evidence_text):
                continue

            decision = evaluate_capability_evidence(
                capability_id,
                row,
                evidence_text,
                taxonomy,
            )
            if _clean_text(decision.get("capability_id")) != capability_id:
                continue

            label = _clean_text(decision.get("label")).lower()
            rank = _LABEL_ORDER_FOR_RESELECTION.get(label, 0)
            if rank <= 0 or (skill_only and label != "direct"):
                continue

            coverage, overlap = deterministic_evidence_coverage_metrics(
                focus,
                evidence_text,
                acronym_map,
            )
            candidate_key = (rank, coverage, overlap)
            best_key = (best_rank, best_coverage, best_overlap)
            if candidate_key <= best_key:
                continue

            best_row = evidence_row
            best_decision = decision
            best_rank = rank
            best_coverage = coverage
            best_overlap = overlap

        if best_row is None or best_decision is None:
            continue

        recovered_label = _clean_text(best_decision.get("label")).lower()

        # Weak is the least specific positive capability label. When the
        # preliminary lexical result was none, require at least one grounded
        # requirement/evidence token before allowing a weak recovery.
        if recovered_label == "weak" and best_overlap <= 0:
            continue

        selected_evidence = {
            **deepcopy(best_row),
            "reason": (
                "One existing resume row independently satisfies the already "
                "resolved canonical capability. No evidence rows were combined."
            ),
            "capability_evidence_reason": _clean_text(best_decision.get("reason")),
            "evidence_similarity": f"{best_coverage:.3f}",
        }

        row["match_label"] = recovered_label
        row["match_value"] = MATCH_VALUES[recovered_label]
        row["evidence_strength"] = evidence_strength_by_label[recovered_label]
        row["evidence"] = [selected_evidence]
        row["match_source"] = "capability_none_recovery"
        row["match_coverage"] = round(best_coverage, 3)
        row["match_overlap_count"] = best_overlap
        row["capability_none_recovery"] = {
            "policy_version": CAPABILITY_NONE_RECOVERY_POLICY_VERSION,
            "status": "stronger_implementation_reselected" if skill_only else "recovered_from_none",
            "capability_id": capability_id,
            "resolution_source": resolution_source,
            "recovered_label": recovered_label,
            "selected_evidence_id": _clean_text(best_row.get("evidence_id")),
            "selected_evidence_source": _clean_text(best_row.get("source")),
            "selected_requirement_coverage": round(best_coverage, 6),
            "selected_requirement_overlap_count": best_overlap,
            "taxonomy_reason": _clean_text(best_decision.get("reason")),
            "combined_evidence_rows": False,
        }
        audit_rows.append(
            {
                "requirement_id": _clean_text(row.get("requirement_id")),
                **deepcopy(row["capability_none_recovery"]),
            }
        )

    return output, audit_rows

def _apply_b229a0_ci_cd_reselection(
    rows: list[dict[str, Any]], *, evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str], raw_resume_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Repair skill shadowing for the already admitted CI/CD capability only.

    Reuse the exact existing taxonomy Direct decision, not lexical similarity,
    a new capability mapping, or an aggregation of unrelated evidence. Require
    a real project/experience bullet in the current document. Never override an
    applied taxonomy cap or a structured/credential/explicit-only decision.
    """
    output = deepcopy(rows)
    audit = []
    document = _normalise_basic(raw_resume_text)
    if not document:
        return output, audit
    taxonomy = get_default_taxonomy()
    capability = taxonomy.by_id().get('devops.ci_cd') or {}
    if not capability or capability.get('explicit_only'):
        return output, audit
    for row in output:
        old_label = row.get('match_label')
        original = row.get('evidence') or []
        if (
            old_label not in {'weak', 'transferable'}
            or row.get('capability_id') != 'devops.ci_cd'
            or row.get('capability_resolution_source') != 'canonical_taxonomy'
            or row.get('capability_taxonomy_cap_status') != 'not_needed'
            or row.get('score_eligible') is not True
            or row.get('evidence_eligible') is not True
            or row.get('explicit_only_requirement')
            or row.get('credential_policy')
            or row.get('is_atomic')
            or row.get('structured_match_status') != 'not_applicable'
            or len(original) != 1
            or not isinstance(original[0], dict)
            or original[0].get('section') != 'skills'
        ):
            continue
        focus = _clean_text(row.get('atomic_focus') or row.get('text'))
        candidates = []
        for item in evidence_index:
            if item.get('section') not in {'projects', 'experience'}:
                continue
            source = str(item.get('source') or '')
            if not re.fullmatch(r'resume_profile\.(?:projects|experience)\[\d+\]\.bullets\[\d+\]', source):
                continue
            if not _evidence_source_is_requirement_compatible(row, item):
                continue
            text = str(item.get('text') or '')
            surface = _normalise_basic(text)
            if not surface or (' ' + surface + ' ') not in (' ' + document + ' '):
                continue
            decision = evaluate_capability_evidence('devops.ci_cd', row, text, taxonomy)
            if (decision.get('capability_id') != 'devops.ci_cd'
                or decision.get('label') != 'direct'
                or decision.get('reason') != 'explicit_ci_cd_automation'):
                continue
            coverage, overlap = deterministic_evidence_coverage_metrics(focus, text, acronym_map)
            # Deterministic tie-break independent of input enumeration.
            key = (-coverage, -overlap, surface, str(item.get('evidence_id') or ''), source)
            candidates.append((key, item, decision, coverage, overlap))
        if not candidates:
            continue
        _, item, decision, coverage, overlap = min(candidates, key=lambda c: c[0])
        selected = deepcopy(item)
        selected.update(reason='Current-document project or experience bullet independently satisfies the existing CI/CD taxonomy; replaces a weaker skill-only witness.',
                        capability_evidence_reason=decision['reason'], evidence_similarity=f'{coverage:.3f}')
        receipt = {
            'policy_version': 'v312b229a0-ci-cd-single-witness-v1',
            'status': 'stronger_document_witness_selected',
            'requirement_id': row.get('requirement_id'),
            'capability_id': 'devops.ci_cd',
            'original_match_label': old_label,
            'original_match_source': row.get('match_source'),
            'original_evidence_strength': row.get('evidence_strength'),
            'original_evidence': deepcopy(original),
            'selected_evidence_id': item.get('evidence_id'),
            'selected_evidence_source': item.get('source'),
            'selected_taxonomy_label': 'direct',
            'taxonomy_reason': decision['reason'],
            'selected_requirement_coverage': round(coverage, 6),
            'selected_requirement_overlap_count': overlap,
            'combined_evidence_rows': False,
        }
        row.update(match_label='direct', match_value=MATCH_VALUES['direct'], evidence_strength=5,
                   evidence=[selected], match_source='b229a0_ci_cd_reselection',
                   match_coverage=round(coverage, 3), match_overlap_count=overlap,
                   match_similarity=round(_token_similarity(focus, selected['text'], acronym_map), 3),
                   b229a0_ci_cd_reselection=receipt)
        audit.append(deepcopy(receipt))
    return output, audit


def _apply_v312a14_fullstack_candidate(
    rows: list[dict[str, Any]],
    *,
    evidence_index: list[dict[str, str]],
    raw_resume_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Experimental, conservative preferred full-stack project-bullet reselection.

    No extra evidence rows, no model calls, no scores changed by this helper.
    A separate scoped build_stable_analysis call must explicitly use it.
    """
    output = deepcopy(rows)
    audit = []
    raw_normalised = " ".join(str(raw_resume_text or "").split()).casefold()
    if not raw_normalised:
        return output, audit
    taxonomy = get_default_taxonomy()
    for row in output:
        if (
            row.get("capability_id") != "fullstack.integration"
            or row.get("capability_resolution_source") != "canonical_taxonomy"
            or row.get("importance") != "preferred"
            or row.get("score_eligible") is not True
            or row.get("explicit_only_requirement") is True
            or row.get("match_label") != "transferable"
            or row.get("match_source") != "present"
        ):
            continue
        focus = _normalise_basic(row.get("atomic_focus") or row.get("text"))
        if not all(word in focus.split() for word in ("frontend", "backend", "web", "applic", "develop")):
            # The normal stemmer uses applic/develop, but preserve false negatives
            # for other requirement wording instead of broadening this experiment.
            if not ("frontend" in focus and "backend" in focus and "web" in focus
                    and "application" in focus and "development" in focus):
                continue
        for evidence in evidence_index:
            if (evidence.get("section") != "projects"
                    or not re.fullmatch(r"resume_profile\.projects\[\d+\]\.bullets\[\d+\]", str(evidence.get("source") or ""))):
                continue
            sentence = " ".join(str(evidence.get("text") or "").split())
            if not sentence or sentence.casefold() not in raw_normalised:
                continue
            if not independent_fullstack_implementation(sentence):
                continue
            if not _evidence_source_is_requirement_compatible(row, evidence):
                continue
            decision = evaluate_capability_evidence("fullstack.integration", row, sentence, taxonomy)
            if decision.get("capability_id") != "fullstack.integration" or decision.get("label") != "direct":
                continue
            prior_label = row["match_label"]
            prior_evidence = deepcopy(row.get("evidence", []))
            row["match_label"] = "direct"
            row["match_value"] = MATCH_VALUES["direct"]
            row["evidence_strength"] = 5
            row["match_source"] = "v312a14_experimental_fullstack_single_row"
            selected = {**deepcopy(evidence),
                        "reason": "Experimental native replay: one fitted project bullet independently supports application implementation",
                        "capability_evidence_reason": str(decision.get("reason") or "")}
            row["evidence"] = [selected]
            receipt = {
                "requirement_id": row.get("requirement_id"),
                "policy_version": "v312a14-fullstack-positive-single-row-experiment-v1",
                "previous_match_label": prior_label,
                "previous_evidence": prior_evidence,
                "selected_source": evidence.get("source"),
                "selected_evidence_id": evidence.get("evidence_id"),
                "taxonomy_reason": str(decision.get("reason") or ""),
                "combined_evidence_rows": False,
            }
            row["v312a14_candidate_audit"] = deepcopy(receipt)
            audit.append(receipt)
            break
    return output, audit


def _best_resume_evidence(
    requirement: dict[str, Any],
    matched_term: str,
    evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str],
) -> tuple[dict[str, str] | None, float, float, int]:
    best: dict[str, str] | None = None
    best_score = 0.0
    best_focus_coverage = 0.0
    best_overlap_count = 0
    focus = requirement.get("atomic_focus") or requirement.get("text", "")

    for row in evidence_index:
        if not _evidence_source_is_requirement_compatible(
            requirement,
            row,
        ):
            continue

        term_similarity = _token_similarity(
            matched_term,
            row.get("text", ""),
            acronym_map,
        ) if matched_term else 0.0
        requirement_similarity = _token_similarity(
            focus,
            row.get("text", ""),
            acronym_map,
        )
        focus_coverage, overlap_count = _coverage_metrics(
            focus,
            row.get("text", ""),
            acronym_map,
        )
        score = max(
            term_similarity,
            requirement_similarity * 0.85,
            focus_coverage * 0.90,
        )

        if score > best_score:
            best = row
            best_score = score
            best_focus_coverage = focus_coverage
            best_overlap_count = overlap_count

    return best, best_score, best_focus_coverage, best_overlap_count


def _fallback_weak_evidence(
    requirement: dict[str, Any],
    evidence_index: list[dict[str, str]],
    acronym_map: dict[str, str],
) -> dict[str, str] | None:
    best, score, focus_coverage, overlap_count = _best_resume_evidence(
        requirement,
        "",
        evidence_index,
        acronym_map,
    )
    if best is None or not _deterministic_weak_evidence_is_sufficient(
        score=score,
        focus_coverage=focus_coverage,
        overlap_count=overlap_count,
    ):
        return None

    return {
        **best,
        "reason": (
            "The current résumé contains a lexically related but incomplete "
            "piece of evidence, so only weak credit was assigned."
        ),
        "evidence_similarity": f"{score:.3f}",
    }

def _normalise_match_label(row: dict[str, Any]) -> str:
    raw_match = _normalise_basic(row.get("match_type"))
    raw_evidence_type = _normalise_basic(row.get("evidence_type"))

    label = _MATCH_TYPE_MAP.get(raw_match, "")
    if not label:
        label = _MATCH_TYPE_MAP.get(raw_evidence_type, "")

    if label == "direct" and raw_evidence_type == "transferable":
        return "transferable"

    return label or "none"


def _evidence_reference(row: dict[str, Any]) -> dict[str, str] | None:
    found_in = _clean_text(row.get("found_in"))
    matched_term = _clean_text(row.get("matched_resume_term"))
    reason = _clean_text(row.get("match_reason"))

    if not matched_term:
        return None

    identity_text = f"{found_in}|{matched_term}"
    evidence_id = _stable_id(
        "ev",
        _normalise_basic(identity_text),
    )

    return {
        "evidence_id": evidence_id,
        "section": found_in,
        "text": matched_term,
        "reason": reason,
    }



def _best_keyword_row(
    requirement: dict[str, Any],
    keyword_rows: list[dict[str, Any]],
    acronym_map: dict[str, str],
) -> tuple[dict[str, Any] | None, float, float, int]:
    best_row: dict[str, Any] | None = None
    best_score = 0.0
    best_coverage = 0.0
    best_overlap = 0
    focus = requirement.get("atomic_focus") or requirement.get("text", "")

    for row in keyword_rows:
        if not isinstance(row, dict):
            continue

        keyword = row.get("keyword", "")
        coverage, overlap_count = _coverage_metrics(
            focus,
            keyword,
            acronym_map,
        )
        focus_tokens = set(_tokenise(focus, acronym_map))
        keyword_tokens = set(_tokenise(keyword, acronym_map))
        precision = (
            len(focus_tokens & keyword_tokens) / len(keyword_tokens)
            if keyword_tokens
            else 0.0
        )
        score = coverage * 0.78 + min(precision, 1.0) * 0.22

        if score > best_score:
            best_row = row
            best_score = score
            best_coverage = coverage
            best_overlap = overlap_count

    return best_row, best_score, best_coverage, best_overlap


def link_requirement_matches(
    requirements: list[dict[str, Any]],
    keyword_match: dict[str, Any],
    acronym_map: dict[str, str],
    *,
    resume_profile: dict[str, Any] | None = None,
    raw_resume_text: str = "",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Link canonical requirements conservatively to current-résumé evidence."""
    present_rows = [
        row
        for row in keyword_match.get("present", []) or []
        if isinstance(row, dict)
    ]
    missing_rows = [
        row
        for row in keyword_match.get("missing", []) or []
        if isinstance(row, dict)
    ]
    evidence_index = build_resume_evidence_index(
        resume_profile,
        raw_resume_text,
    )

    linked_rows: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for requirement in requirements:
        explicit_only = _is_explicit_only_subjective_requirement(requirement)
        present_row, present_score, present_coverage, present_overlap = _best_keyword_row(
            requirement,
            present_rows,
            acronym_map,
        )
        missing_row, missing_score, missing_coverage, missing_overlap = _best_keyword_row(
            requirement,
            missing_rows,
            acronym_map,
        )

        selected_row: dict[str, Any] | None = None
        selected_source = "unmatched"
        selected_score = 0.0
        selected_coverage = 0.0
        selected_overlap = 0

        present_qualified = bool(
            present_row
            and _reason_limits_requirement(
                _clean_text(present_row.get("match_reason")),
                requirement.get("atomic_focus") or requirement["text"],
                acronym_map,
            )
        )

        if present_row is not None and (
            present_score >= 0.48
            or present_coverage >= 0.50
        ):
            selected_row = present_row
            selected_source = "present"
            selected_score = present_score
            selected_coverage = present_coverage
            selected_overlap = present_overlap

        if missing_row is not None and (
            missing_score >= 0.48
            or missing_coverage >= 0.50
        ) and (
            selected_row is None
            or missing_score > selected_score + 0.05
            or (
                present_qualified
                and missing_coverage >= 0.70
                and missing_score >= selected_score - 0.05
            )
        ):
            selected_row = missing_row
            selected_source = "missing"
            selected_score = missing_score
            selected_coverage = missing_coverage
            selected_overlap = missing_overlap

        match_label = "none"
        evidence: list[dict[str, str]] = []
        focus = requirement.get("atomic_focus") or requirement["text"]

        if selected_source == "present" and selected_row is not None:
            match_label = _normalise_match_label(selected_row)
            matched_term = _clean_text(selected_row.get("matched_resume_term"))
            reason = _clean_text(selected_row.get("match_reason"))

            best_evidence, evidence_score, evidence_coverage, evidence_overlap = _best_resume_evidence(
                requirement,
                matched_term,
                evidence_index,
                acronym_map,
            )

            if best_evidence is not None and (
                evidence_score >= 0.18
                or evidence_coverage >= 0.20
                or not evidence_index
            ):
                reference = {
                    **best_evidence,
                    "reason": reason,
                    "evidence_similarity": f"{evidence_score:.3f}",
                }
            elif matched_term and not evidence_index:
                reference = _evidence_reference(selected_row)
                evidence_coverage, evidence_overlap = _coverage_metrics(
                    focus,
                    matched_term,
                    acronym_map,
                )
                evidence_score = _token_similarity(
                    focus,
                    matched_term,
                    acronym_map,
                )
                if reference is not None:
                    reference["evidence_similarity"] = f"{evidence_score:.3f}"
            else:
                reference = None

            reason_limited = _reason_limits_requirement(
                reason,
                focus,
                acronym_map,
            )

            if explicit_only and reference is not None:
                explicit_candidate = " ".join(
                    (
                        matched_term,
                        reference.get("text", ""),
                    )
                )
                if _explicit_subjective_evidence_supported(
                    requirement,
                    explicit_candidate,
                    acronym_map,
                ):
                    # Subjective motivation is binary for scoring: explicitly
                    # stated in the same domain, or unsupported. Related work
                    # alone does not receive transferable or weak credit.
                    match_label = "direct"
                else:
                    match_label = "none"
                    reference = None
                    warnings.append(
                        {
                            "requirement_id": requirement["requirement_id"],
                            "code": "subjective_requirement_requires_explicit_evidence",
                            "message": (
                                "Related education, projects, or employment do not "
                                "prove this subjective motivation requirement. An "
                                "explicit resume statement is required."
                            ),
                        }
                    )

            if reference is None:
                if match_label != "none":
                    warnings.append(
                        {
                            "requirement_id": requirement["requirement_id"],
                            "code": "positive_match_not_found_in_resume_profile",
                            "message": (
                                "The claimed match could not be tied to the current "
                                "résumé profile and was downgraded to none."
                            ),
                        }
                    )
                match_label = "none"
            else:
                atomic = bool(requirement.get("is_atomic"))

                if explicit_only:
                    # Explicit-only requirements were already resolved above.
                    pass
                elif reason_limited and match_label in {"direct", "transferable"}:
                    match_label = "weak" if (evidence_coverage >= 0.35 or not evidence_index) else "none"
                    warnings.append(
                        {
                            "requirement_id": requirement["requirement_id"],
                            "code": "qualified_evidence_capped",
                            "message": (
                                "The match explanation limits this atomic claim, "
                                "so it received weak or no credit."
                            ),
                        }
                    )

                # A compound upstream row may be labelled partial because another
                # clause is unsupported. Once split, a fully covered atomic child
                # can receive direct credit when its own evidence is explicit.
                if (
                    not explicit_only
                    and atomic
                    and match_label == "transferable"
                    and not reason_limited
                    and selected_coverage >= 0.90
                    and (evidence_coverage >= 0.20 or evidence_score >= 0.45)
                ):
                    match_label = "direct"
                    warnings.append(
                        {
                            "requirement_id": requirement["requirement_id"],
                            "code": "atomic_clause_promoted",
                            "message": (
                                "The compound match fully and explicitly supports "
                                "this atomic clause, so it received direct credit."
                            ),
                        }
                    )

                if not explicit_only and match_label == "direct":
                    minimum_keyword_coverage = 0.72 if atomic else 0.45
                    if selected_coverage < minimum_keyword_coverage:
                        match_label = "none"
                        warnings.append(
                            {
                                "requirement_id": requirement["requirement_id"],
                                "code": "partial_phrase_not_atomic_proof",
                                "message": (
                                    "The matched keyword covered only part of the "
                                    "requirement and could not prove the full claim."
                                ),
                            }
                        )
                    elif evidence_coverage < 0.08 and evidence_score < 0.08:
                        match_label = "weak"
                        warnings.append(
                            {
                                "requirement_id": requirement["requirement_id"],
                                "code": "low_evidence_overlap_capped",
                                "message": (
                                    "The résumé evidence had too little overlap for "
                                    "direct credit, so the label was capped at weak."
                                ),
                            }
                        )

                elif not explicit_only and match_label == "transferable":
                    minimum_keyword_coverage = 0.55 if atomic else 0.35
                    if selected_coverage < minimum_keyword_coverage:
                        match_label = "none"
                        warnings.append(
                            {
                                "requirement_id": requirement["requirement_id"],
                                "code": "insufficient_atomic_coverage",
                                "message": (
                                    "The transferable keyword did not cover enough "
                                    "of the atomic requirement."
                                ),
                            }
                        )
                    elif evidence_overlap < 1:
                        match_label = "weak"

                if (
                    reference is not None
                    and match_label == "weak"
                    and evidence_index
                    and not _deterministic_weak_evidence_is_sufficient(
                        score=evidence_score,
                        focus_coverage=evidence_coverage,
                        overlap_count=evidence_overlap,
                    )
                ):
                    warnings.append(
                        {
                            "requirement_id": requirement["requirement_id"],
                            "code": "insufficient_weak_evidence_context",
                            "message": (
                                "Weak credit was removed because the actual "
                                "resume evidence did not overlap enough of the "
                                "requirement under the shared deterministic "
                                "weak-evidence thresholds."
                            ),
                        }
                    )
                    match_label = "none"
                    reference = None

                if reference is not None:
                    evidence.append(reference)

        if explicit_only and match_label == "none":
            explicit_evidence = _find_explicit_subjective_evidence(
                requirement,
                evidence_index,
                acronym_map,
            )
            if explicit_evidence is not None:
                match_label = "direct"
                evidence = [explicit_evidence]
                selected_source = "explicit_resume_evidence"
                warnings.append(
                    {
                        "requirement_id": requirement["requirement_id"],
                        "code": "explicit_subjective_evidence_found",
                        "message": (
                            "An explicit motivation or interest statement was found "
                            "in the current resume and received direct credit."
                        ),
                    }
                )
            else:
                evidence = []

        elif selected_source in {"missing", "unmatched"} or match_label == "none":
            fallback = _fallback_weak_evidence(
                requirement,
                evidence_index,
                acronym_map,
            )
            if fallback is not None:
                match_label = "weak"
                evidence = [fallback]
                warnings.append(
                    {
                        "requirement_id": requirement["requirement_id"],
                        "code": "deterministic_weak_fallback",
                        "message": (
                            "A stable, incomplete résumé overlap was found, so "
                            "weak credit was assigned consistently."
                        ),
                    }
                )

        evidence_strength = 0
        if evidence:
            if match_label == "direct":
                evidence_strength = 5 if evidence[0].get("reason") else 4
            elif match_label == "transferable":
                evidence_strength = 3
            elif match_label == "weak":
                evidence_strength = 2

        linked_rows.append(
            {
                **deepcopy(requirement),
                "explicit_only_requirement": explicit_only,
                "match_label": match_label,
                "match_value": MATCH_VALUES[match_label],
                "evidence_strength": evidence_strength,
                "evidence": evidence,
                "matched_keyword": (
                    _clean_text(selected_row.get("keyword"))
                    if selected_row is not None
                    else ""
                ),
                "match_similarity": round(selected_score, 3),
                "match_coverage": round(selected_coverage, 3),
                "match_overlap_count": selected_overlap,
                "match_source": selected_source,
            }
        )

    return linked_rows, warnings

def validate_linked_matches(
    linked_requirements: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply generic consistency checks without role-specific assumptions."""
    validated = deepcopy(linked_requirements)
    warnings: list[dict[str, Any]] = []

    seen_ids: set[str] = set()

    for row in validated:
        requirement_id = _clean_text(row.get("requirement_id"))

        if requirement_id in seen_ids:
            warnings.append(
                {
                    "requirement_id": requirement_id,
                    "code": "duplicate_requirement_id",
                    "message": "Duplicate requirement ID detected.",
                }
            )
        seen_ids.add(requirement_id)

        label = _clean_text(row.get("match_label")).lower()
        if label not in MATCH_VALUES:
            row["match_label"] = "none"
            row["match_value"] = 0.0
            warnings.append(
                {
                    "requirement_id": requirement_id,
                    "code": "invalid_match_label",
                    "message": "Invalid match label was downgraded to none.",
                }
            )
            label = "none"

        evidence = row.get("evidence", []) or []
        if label != "none" and not evidence:
            row["match_label"] = "none"
            row["match_value"] = 0.0
            row["evidence_strength"] = 0
            warnings.append(
                {
                    "requirement_id": requirement_id,
                    "code": "missing_evidence",
                    "message": "Positive match was downgraded because no evidence was linked.",
                }
            )

        if label == "none":
            row["evidence_strength"] = 0

    return validated, warnings



def _weighted_coverage(
    rows: list[dict[str, Any]],
    accepted_importance: set[str],
) -> tuple[float, float, float]:
    numerator = 0.0
    denominator = 0.0

    eligible_rows = [
        row
        for row in rows
        if requirement_is_score_eligible(row)
        and _clean_text(row.get("importance")).lower() in accepted_importance
    ]
    group_counts: dict[str, int] = {}
    for row in eligible_rows:
        group_id = _clean_text(
            row.get("atomic_group_id") or row.get("requirement_id")
        )
        group_counts[group_id] = group_counts.get(group_id, 0) + 1

    for row in eligible_rows:
        importance = _clean_text(row.get("importance")).lower()
        group_id = _clean_text(
            row.get("atomic_group_id") or row.get("requirement_id")
        )
        group_fraction = 1.0 / max(1, group_counts.get(group_id, 1))
        weight = IMPORTANCE_WEIGHTS.get(importance, 0.0) * group_fraction
        numerator += weight * float(row.get("match_value", 0.0))
        denominator += weight

    score = 100.0 * numerator / denominator if denominator else 0.0
    return score, numerator, denominator

def _alignment_band(score: int) -> str:
    for boundary, label in BAND_BOUNDARIES:
        if score >= boundary:
            return label
    return "weak alignment"


def _boundary_margin(score: int, margin: int = 3) -> dict[str, Any]:
    boundaries = [50, 65, 80]
    nearest = min(boundaries, key=lambda boundary: abs(score - boundary))

    return {
        "margin_points": margin,
        "nearest_boundary": nearest,
        "is_borderline": abs(score - nearest) <= margin,
    }



def compute_deterministic_alignment(
    linked_requirements: list[dict[str, Any]],
    *,
    bullet_quality_score: int | float = 0,
    structure_score: int | float = 0,
) -> dict[str, Any]:
    """Compute role alignment without mixing in document-quality scores."""
    scoring_rows = [
        row for row in linked_requirements if requirement_is_score_eligible(row)
    ]
    excluded_non_scoring_count = len(linked_requirements) - len(scoring_rows)

    required_score, _, required_denominator = _weighted_coverage(
        scoring_rows,
        {"deal_breaker", "required", "core"},
    )
    preferred_score, _, preferred_denominator = _weighted_coverage(
        scoring_rows,
        {"preferred"},
    )

    evidence_values = [
        min(5, max(0, int(row.get("evidence_strength", 0))))
        for row in scoring_rows
        if row.get("match_label") != "none"
    ]
    evidence_score = (
        round(100 * sum(evidence_values) / (5 * len(evidence_values)))
        if evidence_values
        else 0
    )

    bullet_score = max(0.0, min(100.0, float(bullet_quality_score or 0)))
    structure = max(0.0, min(100.0, float(structure_score or 0)))

    if preferred_denominator:
        required_weight = 0.80
        preferred_weight = 0.10
    else:
        required_weight = 0.90
        preferred_weight = 0.0

    overall = round(
        required_score * required_weight
        + preferred_score * preferred_weight
        + evidence_score * 0.10
    )
    overall = int(max(0, min(100, overall)))

    group_ids = {
        row.get("atomic_group_id") or row.get("requirement_id")
        for row in scoring_rows
    }

    return {
        "deterministic_alignment_score": overall,
        "alignment_band": _alignment_band(overall),
        "required_core_coverage_score": round(required_score),
        "preferred_coverage_score": round(preferred_score),
        "evidence_strength_score": evidence_score,
        "bullet_quality_component": round(bullet_score),
        "structure_component": round(structure),
        "score_weights": {
            "required_core_coverage": required_weight,
            "preferred_coverage": preferred_weight,
            "evidence_strength": 0.10,
            "bullet_quality": 0.0,
            "structure": 0.0,
        },
        "quality_components_excluded_from_role_alignment": True,
        "requirement_count": len(scoring_rows),
        "excluded_non_scoring_requirement_count": excluded_non_scoring_count,
        "requirement_group_count": len(group_ids),
        "credited_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("match_label") != "none"
        ),
        "direct_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("match_label") == "direct"
        ),
        "transferable_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("match_label") == "transferable"
        ),
        "weak_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("match_label") == "weak"
        ),
        "required_core_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("importance") in {"deal_breaker", "required", "core"}
        ),
        "supporting_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("importance") == "supporting"
        ),
        "preferred_requirement_count": sum(
            1
            for row in scoring_rows
            if row.get("importance") == "preferred"
        ),
        "boundary_status": _boundary_margin(overall),
        "score_interpretation": (
            "Deterministic résumé-to-JD role-alignment estimate based only on "
            "requirement coverage and credited evidence. Document quality is "
            "reported separately and is not part of this score."
        ),
    }


def stable_analysis_input_fingerprint(raw_resume_text, raw_jd_text, taxonomy_version,
                                      registry_version, scoring_version, scope=None):
    parts = (
        _normalise_basic(raw_resume_text), _normalise_basic(raw_jd_text),
        taxonomy_version, registry_version, TECHNOLOGY_REGISTRY_RESOLUTION_VERSION,
        CAPABILITY_NONE_RECOVERY_POLICY_VERSION, scoring_version,
    )
    if scope:
        parts += (scope["effective_requirement_scope_sha256"],)
    return hashlib.sha256("\n---INPUT-PART---\n".join(parts).encode("utf-8")).hexdigest()


def _apply_b229_recognition(rows, evidence_index, raw_resume_text, acronym_map):
    """Arbitrate the scoped rows after taxonomy without changing canonical weights."""
    for row in rows:
        spec = b229_recognition.evidence_requirement(row, include_unmarked_data=True)
        if spec is None or not requirement_is_score_eligible(row) or row.get("evidence_eligible") is False:
            continue
        selected = b229_recognition.resume_witnesses(spec, evidence_index, raw_resume_text)
        previous = row.get("match_label", "none")
        if selected:
            (label, reason), witnesses = selected
            evidence = [{**witness, "reason": reason} for witness in witnesses]
            text = " ".join(witness["text"] for witness in witnesses)
            coverage, overlap = deterministic_evidence_coverage_metrics(row["text"], text, acronym_map)
            similarity = _token_similarity(row["text"], text, acronym_map)
        else:
            label, reason = "none", "no_visible_witness_for_requested_activity"
            evidence, coverage, overlap, similarity = [], 0.0, 0, 0.0
        for key in ("capability_evidence_reselection", "capability_none_recovery", "capability_taxonomy_cap_reason"):
            row.pop(key, None)
        row.update(match_label=label, match_value=MATCH_VALUES[label],
                   evidence_strength=b229_recognition.EVIDENCE_STRENGTH[label], evidence=evidence,
                   match_source=spec.version if evidence else "missing", match_coverage=round(coverage, 3),
                   match_overlap_count=overlap, match_similarity=round(similarity, 3),
                   b229_recognition={"version": spec.version, "kind": spec.kind, "required_sources": list(spec.sources),
                                     "previous_label": previous, "result": label, "reason": reason,
                                     "selected_evidence_id": evidence[0]["evidence_id"] if evidence else None})


def build_stable_analysis(
    *,
    jd_profile: dict[str, Any],
    keyword_match: dict[str, Any],
    raw_jd_text: str = "",
    raw_resume_text: str = "",
    resume_profile: dict[str, Any] | None = None,
    bullet_quality_score: int | float = 0,
    structure_score: int | float = 0,
    retrieval_mode_override: str | None = None,
) -> dict[str, Any]:
    """Build the complete Phase 6A.1C stable-analysis payload."""
    policy_identity = matching_policy_identity(raw_jd_text)
    canonical = canonicalise_requirements(
        jd_profile=jd_profile,
        raw_jd_text=raw_jd_text,
    )

    canonical = apply_reviewed_exclusions(raw_jd_text, canonical)
    linked, link_warnings = link_requirement_matches(
        requirements=canonical["requirements"],
        keyword_match=keyword_match,
        acronym_map=canonical["acronym_map"],
        resume_profile=resume_profile,
        raw_resume_text=raw_resume_text,
    )

    structured_linked, structured_warnings = (
        apply_structured_requirement_matches(
            linked,
            resume_profile=resume_profile,
            raw_resume_text=raw_resume_text,
        )
    )

    validated, validation_warnings = validate_linked_matches(
        structured_linked
    )

    evidence_index = build_resume_evidence_index(
        resume_profile,
        raw_resume_text,
    )
    reselected, evidence_reselection_audit = (
        _apply_capability_single_row_reselection(
            validated,
            evidence_index=evidence_index,
            acronym_map=canonical["acronym_map"],
        )
    )

    taxonomy_version = get_default_taxonomy().version
    registry_version = get_default_registry().version
    taxonomy_validated = apply_taxonomy_caps_to_requirements(
        reselected,
        retrieval_mode_override=retrieval_mode_override,
    )
    taxonomy_validated, capability_none_recovery_audit = (
        _apply_capability_none_recovery(
            taxonomy_validated,
            evidence_index=evidence_index,
            acronym_map=canonical["acronym_map"],
        )
    )
    b229a0_audit = []
    if _V312A17_RUNTIME_ACTIVE:
        taxonomy_validated, b229a0_audit = _apply_b229a0_ci_cd_reselection(
            taxonomy_validated, evidence_index=evidence_index,
            acronym_map=canonical["acronym_map"], raw_resume_text=raw_resume_text,
        )
    experimental_audit = []
    if (_V312A14_NATIVE_REPLAY_SCOPE.get() or _V312A17_RUNTIME_ACTIVE) and retrieval_mode_override == "lexical":
        taxonomy_validated, experimental_audit = _apply_v312a14_fullstack_candidate(
            taxonomy_validated,
            evidence_index=evidence_index,
            raw_resume_text=raw_resume_text,
        )
        # Under explicit startup activation this becomes a versioned production
        # policy, not an experimental replay label. Keep one selected evidence row.
        if _V312A17_RUNTIME_ACTIVE and not _V312A14_NATIVE_REPLAY_SCOPE.get():
            for row in taxonomy_validated:
                previous = row.pop("v312a14_candidate_audit", None)
                if previous is None:
                    continue
                row["match_source"] = "v312a17_fullstack_single_row"
                evidence = row.get("evidence") or []
                if len(evidence) == 1:
                    evidence[0]["reason"] = (
                        "Verified single project bullet independently supports "
                        "full-stack application implementation"
                    )
                receipt = {
                    **previous,
                    "policy_version": _V312A17_POLICY_VERSION,
                }
                row["v312a17_policy_audit"] = receipt
            experimental_audit = [
                {**receipt, "policy_version": _V312A17_POLICY_VERSION}
                for receipt in experimental_audit
            ]
    technology_database_audit = []
    application_development_audit = []
    if _V312A17_RUNTIME_ACTIVE:
        from tailoring.technology_database_evidence_v312b219b import apply_policy
        taxonomy_validated, technology_database_audit = apply_policy(
            taxonomy_validated, evidence_index, raw_resume_text,
        )
        from tailoring.application_development_evidence_v312b219c import apply_policy as apply_development_policy
        application_development_audit = apply_development_policy(taxonomy_validated, evidence_index, raw_resume_text)
        # Report actual lexical overlap for the newly selected evidence, not
        # the earlier missing/skill-only match's metrics.
        for row in taxonomy_validated:
            if not (row.get('v312b219b_policy_audit') or row.get('v312b219c_policy_audit')):
                continue
            evidence = row.get('evidence') or []
            text = evidence[0]['text'] if evidence else ''
            coverage, overlap = deterministic_evidence_coverage_metrics(
                row['text'], text, canonical['acronym_map'],
            )
            row['match_coverage'] = round(coverage, 3)
            row['match_overlap_count'] = overlap
            row['match_similarity'] = round(_token_similarity(row['text'], text, canonical['acronym_map']), 3)
            if evidence:
                evidence[0]['evidence_similarity'] = f'{coverage:.3f}'
    if _V312A17_RUNTIME_ACTIVE and not reviewed_exact_source_legacy_parser_active(raw_jd_text):
        _apply_b229_recognition(taxonomy_validated, evidence_index, raw_resume_text, canonical["acronym_map"])
    p3c2a_audit = []
    if _V312A17_RUNTIME_ACTIVE and not reviewed_exact_source_legacy_parser_active(raw_jd_text):
        from analysis_stability.qualification_duration_p3c2a import apply_policy as apply_qualification_duration
        p3c2a_audit = apply_qualification_duration(
            taxonomy_validated, evidence_index, resume_profile, raw_resume_text,
            coverage=deterministic_evidence_coverage_metrics, similarity=_token_similarity,
            acronym_map=canonical["acronym_map"],
        )
    p3c2_stack_audit = []
    p3c2_scope_proposals = []
    if _V312A17_RUNTIME_ACTIVE and not reviewed_exact_source_legacy_parser_active(raw_jd_text):
        from analysis_stability.context_stack_p3c2 import apply_stack_cap, classification_proposals
        p3c2_stack_audit = apply_stack_cap(taxonomy_validated, evidence_index, raw_resume_text,
            coverage=deterministic_evidence_coverage_metrics, similarity=_token_similarity,
            acronym_map=canonical["acronym_map"])
        p3c2_scope_proposals = classification_proposals(taxonomy_validated)
        from analysis_stability.technical_recognition_p3c2d import apply_policy as apply_p3c2d
        apply_p3c2d(taxonomy_validated, evidence_index, raw_resume_text, coverage=deterministic_evidence_coverage_metrics, similarity=_token_similarity, acronym_map=canonical["acronym_map"])
    taxonomy_warnings: list[dict[str, Any]] = []
    for row in taxonomy_validated:
        for warning in row.pop("validation_warnings", []) or []:
            taxonomy_warnings.append(
                {
                    "requirement_id": row.get("requirement_id", ""),
                    **warning,
                }
            )

    score = compute_deterministic_alignment(
        taxonomy_validated,
        bullet_quality_score=bullet_quality_score,
        structure_score=structure_score,
    )

    scope = canonical.get("effective_requirement_scope")
    scoring_version = effective_scoring_version(SCORING_VERSION, policy_identity)
    result = {
        **({"native_fullstack_policy_v312a17": {
            "policy_version": _V312A17_POLICY_VERSION,
            "activation": "default_on_process_startup",
            "selection_count": len(experimental_audit),
            "audit": experimental_audit,
        }} if _V312A17_RUNTIME_ACTIVE and not _V312A14_NATIVE_REPLAY_SCOPE.get() else {}),
        **({"experimental_native_replay_v312a14": {
            "scope": "opt_in_only", "not_a_saved_phase8_receipt": True,
            "selection_count": len(experimental_audit), "audit": experimental_audit,
        }} if _V312A14_NATIVE_REPLAY_SCOPE.get() else {}),
        **({'native_application_development_policy_v312b219c': application_development_audit}
           if application_development_audit else {}),
        **({'native_technology_database_policy_v312b219b': {
            'policy_version': 'v312b219b-technology-database-v1',
            'selection_count': len(technology_database_audit),
            'audit': technology_database_audit,
        }} if _V312A17_RUNTIME_ACTIVE else {}),
        **({"native_ci_cd_reselection_b229a0": {
            "policy_version": "v312b229a0-ci-cd-single-witness-v1",
            "selection_count": len(b229a0_audit), "audit": b229a0_audit,
        }} if _V312A17_RUNTIME_ACTIVE else {}),
        **({"native_qualification_duration_p3c2a": {
            "policy_version": "p3c2a-qualification-duration-v1",
            "selection_count": len(p3c2a_audit),
            "audit": p3c2a_audit,
        }} if p3c2a_audit else {}),
        "scoring_version": scoring_version,
        **({"matching_policy_identity": policy_identity,
            "effective_requirement_scope": canonical["effective_requirement_scope"]} if policy_identity else {}),
        "capability_taxonomy_version": taxonomy_version,
        "technology_registry_version": registry_version,
        "technology_registry_resolution_version": (
            TECHNOLOGY_REGISTRY_RESOLUTION_VERSION
        ),
        "capability_none_recovery_policy_version": (
            CAPABILITY_NONE_RECOVERY_POLICY_VERSION
        ),
        "credential_evidence_policy_version": CREDENTIAL_EVIDENCE_POLICY_VERSION,
        "jd_structure_inference_version": _jd_structure_inference_version(),
        "input_fingerprint": stable_analysis_input_fingerprint(
            raw_resume_text, raw_jd_text, taxonomy_version, registry_version, scoring_version, scope
        ),
        "canonical_requirements": taxonomy_validated,
        "p3c2_named_stack_audit": p3c2_stack_audit,
        "p3c2_scope_review_proposals": p3c2_scope_proposals,
        "capability_evidence_reselection": {
            "policy_version": CAPABILITY_EVIDENCE_RESELECTION_POLICY_VERSION,
            "selection_count": len(evidence_reselection_audit),
            "audit": evidence_reselection_audit,
        },
        "capability_none_recovery": {
            "policy_version": CAPABILITY_NONE_RECOVERY_POLICY_VERSION,
            "selection_count": len(capability_none_recovery_audit),
            "audit": capability_none_recovery_audit,
        },
        "canonicalisation_debug": {
            "acronym_map": canonical["acronym_map"],
            "merged_requirements": canonical["merge_debug"],
            "filtered_section_headings": canonical.get(
                "filtered_section_headings",
                [],
            ),
            "filtered_section_heading_count": len(
                canonical.get("filtered_section_headings", [])
            ),
            "filtered_non_requirement_rows": canonical.get(
                "filtered_non_requirement_rows",
                [],
            ),
            "filtered_non_requirement_count": len(
                canonical.get("filtered_non_requirement_rows", [])
            ),
            "non_requirement_filter_version": canonical.get(
                "non_requirement_filter_version",
                NON_REQUIREMENT_FILTER_VERSION,
            ),
            "semantic_eligibility_version": canonical.get(
                "semantic_eligibility_version",
                JD_SEMANTIC_ELIGIBILITY_VERSION,
            ),
            "canonical_requirement_decomposition_version": canonical.get(
                "canonical_requirement_decomposition_version",
                CANONICAL_REQUIREMENT_DECOMPOSITION_VERSION,
            ),
            "decomposition": canonical.get("decomposition_debug", {}),
            "atomic_requirement_count": sum(
                1
                for row in taxonomy_validated
                if row.get("is_atomic")
            ),
        },
        "validation_warnings": (
            link_warnings
            + structured_warnings
            + validation_warnings
            + taxonomy_warnings
        ),
        **score,
    }
    if policy_identity:
        verify_effective_analysis(raw_jd_text, result, require_active=True)
    return result
