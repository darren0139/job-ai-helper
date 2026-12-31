"""B2.37b: compare authenticated drafts under one current native authority."""
from tailoring.stable_document_parity_b237a import METRICS, observations

from tailoring.optimizer_quality_b233 import compatible_draft_reasons

VERSION = "b237b-current-native-historical-protection-v2"
_SEARCH_STATE_ONLY = frozenset({
    "fit_setting:fitting_search_algorithm_version",
    "fit_setting:joint_optimization_policy",
})
IDENTITY = ("application_id", "base_docx_sha256", "jd_sha256",
            "canonical_requirement_fingerprint", "native_identity")


def historical_draft_reasons(previous, current, *, context_matches, lifecycle):
    """Keep scope and user controls strict for a freshly checked document."""
    reasons = compatible_draft_reasons(
        previous, current, context_matches=context_matches, lifecycle=lifecycle,
        allowed_statuses=("draft", "approved"),
    )
    return [reason for reason in reasons if reason not in _SEARCH_STATE_ONLY]


def historical_preference(previous, current, old_analysis, new_analysis,
                          comparison, old_quality=None, new_quality=None, *, quality_mode=False):
    """Only choose a safe prior draft; never trade native requirement losses for gains.

    comparison is current -> historical (not historical -> current).
    The caller independently authenticates and freshly verifies the old artifact.
    """
    if previous.get("eligible") is not True:
        return "prior_ineligible"
    if any(not previous.get(k) or previous[k] != current.get(k) for k in IDENTITY):
        return "authority_mismatch"
    try:
        old, _ = observations(old_analysis)
        new, _ = observations(new_analysis)
    except (KeyError, TypeError, ValueError):
        return "invalid_native_metrics"
    if comparison.get("status") not in {"equivalent","improved","regressed"}:
        return "incomparable"
    if current.get("eligible") is not True:
        return "retain_only_eligible"
    # Evidence strength averages credited rows only. Restoring a previously
    # missing witness can lower the mean even though every row is maintained.
    gained_coverage = any(
        change["before"]["match_label"] == "none" for change in comparison.get("gained", ())
    )
    if (comparison["status"] not in {"equivalent", "improved"}
            or any(a < b for a, b in zip(old[:3], new[:3]))
            or (old[3] < new[3] and not gained_coverage)):
        return "prior_evidence_or_component_loss"
    if quality_mode:
        if old_quality is None or new_quality is None:
            return "quality_unavailable"
        if old_quality[:2] < new_quality[:2]:
            return "prior_redundancy_or_order_regression"
    if comparison["status"] == "improved" or old != new:
        return "retain_native_gain"
    if quality_mode and old_quality > new_quality:
        return "retain_quality_gain"
    return "keep_current_equivalent"
