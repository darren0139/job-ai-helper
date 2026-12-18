"""Group authenticated alternatives when one exact source covers the other."""
from itertools import combinations

from tailoring.phase9f_bullet_redundancy import VERSION as RELATIONSHIP_VERSION, achievement_detail, preserves_achievement

VERSION = "project-achievement-admission-v2+" + RELATIONSHIP_VERSION

_REQUIREMENTS = (
    "supported_requirement_ids", "all_supported_requirement_ids",
    "weak_supported_requirement_ids", "direct_requirement_ids", "required_core_requirement_ids",
)
_METRICS = ("unique_required_core_count", "evidence_value", "weak_evidence_value",
            "ownership_score", "named_technical_term_count")


def _dominates(kept, removed):
    return (preserves_achievement(kept["bullet_text"], removed["bullet_text"])
            and all(set(removed[field]) <= set(kept[field]) for field in _REQUIREMENTS)
            and all(kept[field] >= removed[field] for field in _METRICS))


def group_records(state):
    records = state["records"]
    authenticated = [
        row for row in records
        if row.get("source_owners") and all(key in row for key in (*_REQUIREMENTS, *_METRICS))
    ]
    rejected = set()
    for first, second in combinations(authenticated, 2):
        if {first["bullet_id"], second["bullet_id"]} & rejected:
            continue
        choices = [(kept, removed) for kept, removed in ((first, second), (second, first))
                   if _dominates(kept, removed)]
        if not choices:
            continue
        kept, removed = min(choices, key=lambda pair: (-achievement_detail(pair[0]["bullet_text"]),
                             len(pair[0]["bullet_text"]), pair[0]["bullet_id"]))
        rejected.add(removed["bullet_id"])
        state.setdefault("same_work_groups_b249a", []).append({
            "policy": VERSION,
            "representative_id": kept["bullet_id"], "alternative_id": removed["bullet_id"],
            "representative_text": kept["bullet_text"], "alternative_text": removed["bullet_text"],
            "representative_sources": list(kept["source_owners"]),
            "alternative_sources": list(removed["source_owners"]),
            "retained_requirement_ids": {field: list(kept[field]) for field in _REQUIREMENTS},
        })
    if rejected:
        state["records"] = [row for row in records if row["bullet_id"] not in rejected]
