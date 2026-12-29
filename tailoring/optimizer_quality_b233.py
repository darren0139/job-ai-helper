"""Read-only optimizer hints. No scoring, approval, or persistence authority."""
from copy import deepcopy
from collections import defaultdict

VERSION = "b233-evidence-first-v1"


def protect_base_witnesses(projects, baseline):
    """Protect exact already-credited project text in a copied fitting payload.

    Caller must provide the authenticated frozen native baseline. No invented
    requirement links or proxy points; this is a fit-time retention hint only.
    """
    result = deepcopy(projects)
    rows = result.get("recommended_projects") or []
    locations = defaultdict(list)
    for row in rows:
        texts = row.get("draft_bullets") or []
        metas = row.get("bullet_evidence_priorities") or []
        if len(texts) != len(metas) or any(not isinstance(m, dict) or m.get("bullet_text") != t or m.get("bullet_index") != i for i, (t,m) in enumerate(zip(texts,metas))):
            continue
        for i, text in enumerate(texts):
            locations[text].append((row, i, metas[i]))
    protected = []
    for requirement in (baseline or {}).get("canonical_requirements", []):
        if (requirement.get("score_eligible") is False or requirement.get("evidence_eligible") is False
                or requirement.get("match_label") not in {"weak", "transferable", "direct"}):
            continue
        rid = requirement.get("requirement_id")
        if not rid:
            continue
        for ev in requirement.get("evidence") or []:
            text = ev.get("text")
            if ev.get("section") != "projects" or not isinstance(text, str) or len(locations[text]) != 1:
                continue
            row, i, meta = locations[text][0]
            meta["protect_during_fitting"] = True
            meta["protected_requirement_ids"] = sorted(set(meta.get("protected_requirement_ids") or []) | {rid})
            row["protected_bullet_indexes"] = sorted(set(row.get("protected_bullet_indexes") or []) | {i})
            attribution = "current_support_and_frozen_base" if rid in (meta.get("supported_requirement_ids") or []) else "frozen_base_only"
            origins = meta.setdefault("b249b_protection_attribution", {})
            origins[rid] = attribution
            protected.append({"requirement_id": rid, "bullet": text, "project": row.get("display_title") or row.get("title"), "attribution": attribution})
    return result, protected


def compatible_draft_reasons(previous, current, *, context_matches, lifecycle, allowed_statuses=("draft",)):
    """Explain the existing strict compatibility predicate without relaxing it."""
    if previous.get("generation_id") == current.get("generation_id"):
        return ["same_generation"]
    if previous.get("application_id") != current.get("application_id"):
        return ["different_application"]
    if previous.get("status") not in allowed_statuses or not context_matches:
        return ["draft_or_context_mismatch"]
    p, c = lifecycle(previous), lifecycle(current)
    reasons = []
    if not p.get("generation_input_fingerprint") or p.get("generation_input_fingerprint") != c.get("generation_input_fingerprint"):
        reasons.append("generation_input_fingerprint")
    pf, cf = p.get("fit") or {}, c.get("fit") or {}
    if pf.get("status") != "completed" or cf.get("status") != "completed":
        reasons.append("fit_not_completed")
    ps, cs = pf.get("settings") or {}, cf.get("settings") or {}
    if not cs or ps != cs:
        reasons.extend("fit_setting:" + str(k) for k in sorted(set(ps) | set(cs)) if ps.get(k) != cs.get(k) or (k in ps) != (k in cs))
        if not cs:
            reasons.append("fit_settings_missing")
    if cs.get("adaptive_skills_mode") not in {"preserve_supported", "full_pool_optimized"} or cs.get("adaptive_projects_mode") == "manual":
        reasons.append("selection_policy")
    if any((g.get("generation_settings") or {}).get("jd_rephrase_preview") for g in (previous, current)):
        reasons.append("manual_rephrase_preview")
    for section, name in (("projects", "adaptive_fit_original_projects"), ("skills", "adaptive_fit_original_skill_ranking")):
        a, b = (previous.get(section) or {}).get(name), (current.get(section) or {}).get(name)
        if a is None or a != b:
            reasons.append(name)
    return reasons


def compatible_search_policy_revision(previous, current):
    """Only recognized search-only version revisions, never unknown policies."""
    from tailoring.b228_live_joint import VERSION as live_version
    from tailoring.b228h_candidate_search import VERSION as current_search_version

    known = {live_version + '+' + v for v in (
        'b228h-complete-pool-search-v7-b236a',
        'b228h-complete-pool-search-v8-b239b',
        'b228h-complete-pool-search-v9-b239b1',
        'b228h-complete-pool-search-v10-b239b2',
        'b228h-complete-pool-search-v11-b241b-b239g',
        'b228h-complete-pool-search-v12-p3c2c2',
        'b228h-complete-pool-search-v13-b239g1-b241b1',
        'b228h-complete-pool-search-v14-b239-content',
        'b228h-complete-pool-search-v15-b238-b241-performance',
        'b228h-complete-pool-search-v16-b243-unified-content',
        'b228h-complete-pool-search-v17-b2431-marginal-utility',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248+b249c',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248+b249c+b250ef-v2',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248+b249c+b250ef-v2+b250ef1',
        'b228h-complete-pool-search-v17-b2431-marginal-utility+b247b2b1+b248+b249c+b250ef-v2+b250ef1+b250ef2',
        'b228h-complete-pool-search-v28-compound-coverage',
        'b228h-complete-pool-search-v29-deadline-revisit',
        current_search_version)}
    return isinstance(previous,str) and isinstance(current,str) and previous in known and current in known and previous != current
