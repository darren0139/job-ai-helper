"""P3c.2c.1: narrow, source-based technical retrieval and fitting links.
No native score/approval authority. A partial compound witness stays partial.
"""
from __future__ import annotations
import re
from analysis_stability.qualification_duration_p3c2a import duration_spec
from tailoring.fullstack_direct_evidence_v312a14 import independent_fullstack_implementation

from analysis_stability import technical_recognition_p3c2d as recognition

VERSION = "p3c2d1b-single-witness-v1"
ORDER = {"none": 0, "weak": 1, "transferable": 2, "direct": 3}
VALUES = {"none": 0., "weak": .25, "transferable": .55, "direct": 1.}
CI = re.compile(r"\b(?:ci\s*/\s*cd|ci\s+and\s+cd|continuous integration|github actions|gitlab ci|jenkins|azure pipelines)\b", re.I)
JD_CI = re.compile(r"\b(?:ci\s*/\s*cd|ci\s+and\s+cd|continuous integration(?:\s+and\s+(?:continuous\s+)?delivery)?)\b", re.I)
JD_AUTO = re.compile(r"\b(?:test automation|automated (?:software )?tests?|automat(?:e|ing) (?:software )?tests?)\b", re.I)
AGILE = re.compile(r"\b(?:agile|scrum|kanban)\b", re.I)
PROCESS = re.compile(r"\b(?:methodolog\w*|practices?|process(?:es)?|experience|workflow)\b", re.I)
NEG = re.compile(r"\b(?:never|not|without|planned|planning to|will|would|tutorial|observed|learned about|team members?|colleagues?|third.party|vendor)\b", re.I)
TEST_ACTION = re.compile(
    r"\b(?:created|wrote|authored|developed|implemented|added|maintained|ran|executed|automated)\s+"
    r"(?:(?:automated|software|frontend|front-end|backend|back-end|unit|integration|system|regression|functional|api|end-to-end|e2e|application|and|the|new|test|builds|production)\b[\s,]+){0,10}"
    r"(?:tests?|testing|test suites?)\b", re.I)
AUTO = re.compile(r"\b(?:automated|automation|pytest|junit|vitest|jest|playwright|cypress)\b", re.I)
CI_ACTION = re.compile(r"\b(?:automated|built|configured|implemented|created|developed|maintained|set up|integrated|added|ran|executed)\b", re.I)
AGILE_ACTION = re.compile(r"\b(?:participated in|facilitated|conducted|led|managed|planned|worked in|worked with|used|implemented|maintained|organised|organized|delivered)\b", re.I)
AGILE_DETAIL = re.compile(r"\b(?:sprint planning|sprints?|stand.ups?|retrospectives?|backlog|kanban board|scrum ceremonies|scrum team|agile team|agile workflow|kanban workflow)\b", re.I)

def kind(requirement):
    text = str(requirement.get("atomic_focus") or requirement.get("text") or "")
    if recognition.kind(requirement):
        return "p3c2d_" + recognition.kind(requirement)
    if duration_spec(text):
        return "fullstack_duration"
    if JD_CI.search(text) and JD_AUTO.search(text) and re.search(r"\band\b", text, re.I):
        # Avoid granting a narrow two-part match to extra qualifications.
        if not re.search(r"\b(?:or|years?|certif\w*|leadership|manage\w*|governance|security|compliance)\b", text, re.I):
            return "test_automation_ci"
    if AGILE.search(text) and PROCESS.search(text) and not re.search(r"\b(?:years?|certif\w*|leadership|manage\w*)\b", text, re.I):
        return "agile_method"
    return None

def evaluate(requirement, text, *, experience=True):
    scope = kind(requirement)
    if scope is None:
        return None
    if scope.startswith("p3c2d_"):
        if not experience:
            return "none", "technical_activity_not_established"
        return recognition.evaluate(requirement, text)
    text = " ".join(str(text or "").split())
    if not experience or not text or NEG.search(text):
        return "none", "technical_activity_not_established"
    if scope == "fullstack_duration":
        from analysis_stability.context_stack_p3c2 import contextual_activity
        if (independent_fullstack_implementation(text) or contextual_activity(text)) and not duration_spec(requirement.get("atomic_focus") or requirement.get("text") or "")["professional_only"]:
            return "transferable", "fullstack_implementation_duration_unproven"
        return "none", "no_independent_fullstack_implementation"
    if scope == "agile_method":
        if AGILE.search(text) and AGILE_ACTION.search(text) and AGILE_DETAIL.search(text):
            return "transferable", "explicit_agile_practice"
        return "none", "no_explicit_agile_practice"
    # Only independently evidenced test automation and CI/CD activity count.
    # CI alone cannot establish the compound requirement; no cross-row union.
    test = bool(TEST_ACTION.search(text) and AUTO.search(text))
    ci = bool(CI.search(text) and CI_ACTION.search(text)
              and re.search(r"\b(?:builds?|pipelines?|workflows?|ci|cd|integration|delivery|deploy\w*|tests?|scans?|publishing)\b",text,re.I))
    if test and ci:
        return "direct", "explicit_automated_tests_and_ci_workflow"
    if test or ci:
        return "transferable", "partial_test_automation_or_ci_workflow"
    return "none", "no_explicit_test_automation_or_ci_activity"

def facets(text):
    """Distinct source-backed activity hints, not requirement coverage points."""
    text = " ".join(str(text or "").split())
    if NEG.search(text):
        return frozenset()
    result = set()
    if TEST_ACTION.search(text) and AUTO.search(text):
        result.add("test_automation")
        if re.search(r"\b(?:created|wrote|authored|developed|implemented|added|maintained)\s+(?:automated\s+)?(?:frontend|front-end|backend|back-end|unit|integration|system|regression|functional|api|end-to-end|e2e|application|software|test|tests)\b",text,re.I):
            result.add("test_authorship")
    if CI.search(text) and CI_ACTION.search(text):
        result.add("ci_workflow")
    return frozenset(result)

def project_witness(requirement, records):
    if kind(requirement) is None:
        return None
    eligible = []
    for r in records:
        if r.get("source") not in {"resume", "evidence_library"} or r.get("kind") not in {"bullet", "impact"}:
            continue
        hit = evaluate(requirement, r.get("text"))
        if hit and hit[0] != "none":
            eligible.append((hit, r))
    if not eligible:
        return "none", "no_scoped_technical_witness", None
    hit, row = min(eligible, key=lambda x:(-ORDER[x[0][0]], str(x[1].get("evidence_id") or "")))
    return hit[0], hit[1], row

def link_value(match, bullet):
    hit = evaluate({"text": match.get("requirement_text") or ""}, bullet)
    if hit is None:
        return None
    # Scale project-wide evidence points to the actual single-bullet witness.
    denominator = VALUES.get(match.get("match_label"), 0.)
    return min(1., VALUES[hit[0]] / denominator) if denominator else 0.
