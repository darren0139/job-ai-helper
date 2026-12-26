"""Full-pool seed and conservative historical draft preference (no model calls)."""
from collections import defaultdict

VERSION = "b231a1-full-pool-protection-v4-canonical-seed-budget"


def seed_supported_rows(rows, skill_lines, *, source_ranking=None):
    """Use the existing Skills text footprint as a soft seed estimate, not a cap.

    Screen all rows. Protect high-relevance candidates, then fill existing
    category budgets in ranked order. Native rendering remains authoritative.
    """
    from tailoring.technology_display import skill_seed_footprints

    seed, footprints = skill_seed_footprints(rows, skill_lines or [], source_ranking=source_ranking)
    budgets = defaultdict(int)
    for line in seed:
        if isinstance(line, dict) and isinstance(line.get('category'), str):
            items = line.get('items') or []
            budgets[line['category']] += sum(len(str(item)) + 2 for item in items)
    chosen, used = [], defaultdict(int)
    for row, footprint in zip(rows, footprints):
        cat = footprint['category']
        cost = sum(len(item) + 2 for item in footprint['items'])
        relevant = int(row.get('selection_relevance_band') or 0) >= 2
        if relevant or used[cat] + cost <= budgets[cat]:
            chosen.append(row)
            used[cat] += cost
    # Keep the existing minimum-eight seed floor, not an upper limit.
    if len(chosen) < min(8, len(rows)):
        ids = {id(row) for row in chosen}
        for row in rows:
            if id(row) not in ids:
                chosen.append(row)
                ids.add(id(row))
            if len(chosen) >= min(8, len(rows)):
                break
    return chosen


def full_pool_horizontal_keys(rows, admitted, shortlist, key_fn, *, project_support_verified):
    """Screen admitted rows for safe reinvestment after selection.

    This returns strongly supported candidates outside the scored shortlist.
    The native fitter measures horizontal and vertical cost, enforces its page
    density ceiling, and chooses among rendered candidates. This function
    grants no relevance or evidence credit.
    """
    eligible = set(admitted) - set(shortlist)
    result = set()
    for row in rows:
        key = key_fn(row.get('skill_key') or row['skill'])
        if key not in eligible:
            continue
        supported = row.get('resume_support') is True
        retained_project_support = (
            project_support_verified
            and row.get('fit_selected_project_support') is True
            and int(row.get('evidence_strength') or 0) >= 3
            and any(ref.get('fit_selected_project') and ref.get('evidence_id') is not None
                    and ref.get('content_fingerprint')
                    for ref in row.get('supporting_project_evidence') or [])
        )
        if supported or retained_project_support:
            result.add(key)
    return result


def compatible_draft(previous, current, *, context_matches, lifecycle):
    """Do not substitute a historical draft for an explicitly changed input."""
    from tailoring.optimizer_quality_b233 import compatible_draft_reasons
    return not compatible_draft_reasons(previous, current, context_matches=context_matches, lifecycle=lifecycle)


def should_retain_previous(previous_decision, current_decision, comparison):
    """Prior exact native authority is mandatory; do not trade evidence for density."""
    if previous_decision.get('eligible') is not True:
        return False
    for field in ('base_docx_sha256', 'jd_sha256', 'canonical_requirement_fingerprint', 'native_identity'):
        if not previous_decision.get(field) or previous_decision[field] != current_decision.get(field):
            return False
    if comparison.get('status') not in ('regressed', 'equivalent', 'improved'):
        return False
    return current_decision.get('eligible') is not True or comparison['status'] == 'regressed'
