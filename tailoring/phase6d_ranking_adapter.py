"""Phase 6D adapter for Phase 6B.1 deterministic project evidence mapping."""

from __future__ import annotations

from typing import Any

from analysis_stability import b229_recognition
from tailoring.capability_taxonomy import (
    capability_anchors,
    evaluate_evidence,
    get_default_taxonomy,
)


def taxonomy_evidence_anchors() -> dict[str, set[str]]:
    return capability_anchors(get_default_taxonomy())


def match_requirement_to_candidate(
    *,
    requirement: dict[str, Any],
    candidate_evidence_text: str,
) -> dict[str, Any]:
    """Apply scoped evidence where available, then use the published taxonomy."""
    scoped = b229_recognition.evidence_requirement(requirement)
    if scoped and scoped.kind == "interpersonal":
        hit = b229_recognition.evaluate(scoped, candidate_evidence_text)
        return {
            "capability_id": None,
            "label": hit[0] if hit else "none",
            "reason": hit[1] if hit else "no_visible_interpersonal_witness",
            "concepts": list(scoped.sources),
            "taxonomy_version": get_default_taxonomy().version,
            "does_not_prove": [],
            "recognition_version": scoped.version,
        }
    return evaluate_evidence(
        requirement,
        candidate_evidence_text,
        get_default_taxonomy(),
    )
