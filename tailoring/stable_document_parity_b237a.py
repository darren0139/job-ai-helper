"""B2.37a: identical document scoring parity, without changing native weights."""
from copy import deepcopy

METRICS = ("deterministic_alignment_score", "required_core_coverage_score",
           "preferred_coverage_score", "evidence_strength_score")
VERSION = "b237a-exact-document-parity-v1"


def exact_reference(text, jd, baseline, initial, validate):
    """Return an authenticated source only when actual text and JD are identical."""
    for role, report in (("selected_base", baseline), ("initial", initial)):
        if report.get("raw_resume_text") == text and report.get("raw_jd_text") == jd:
            authority = validate(report)
            return role, report, authority
    return None


def observations(stable):
    metrics = tuple(stable.get(k) for k in METRICS)
    if any(type(x) is not int or not 0 <= x <= 100 for x in metrics):
        raise ValueError("Invalid parity component metrics")
    rows = {}
    for row in stable["canonical_requirements"]:
        rid = row["requirement_id"]
        if not rid or rid in rows:
            raise ValueError("Ambiguous parity requirement identity")
        label, strength = row["match_label"], row["evidence_strength"]
        if label not in {"none","weak","transferable","direct"} or type(strength) is not int or not 0 <= strength <= 5:
            raise ValueError("Invalid parity requirement outcome")
        rows[rid] = (row.get("importance"), row.get("score_eligible"),
                     row.get("evidence_eligible"), label, row["match_value"], strength)
    if not rows:
        raise ValueError("Missing parity requirements")
    return metrics, rows


def parity(reference, actual):
    """Compare material native outcomes, never substitute saved score values."""
    try:
        before, old = observations(reference)
        after, new = observations(actual)
        changed = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
        metric_changes = {k: {"source": a, "recomputed": b}
                          for k,a,b in zip(METRICS,before,after) if a != b}
        same_policy = reference.get("scoring_version") == actual.get("scoring_version") and bool(reference.get("scoring_version"))
        return {"status": "matched" if same_policy and not changed and not metric_changes else "mismatch",
                "same_scoring_policy": same_policy, "changed_requirement_ids": changed,
                "changed_metrics": metric_changes}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "unavailable", "reason": str(exc)}


def parity_profile(reference, fallback):
    return deepcopy(reference[1]["resume_profile"] if reference else fallback)
