"""P3c2d1b: literal retained-project pair protection for native reductions."""
from analysis_stability.technical_recognition_p3c2d import kind
from tailoring.paired_witness_p3c2d1b import losses
VERSION = "p3c2d1b-native-reduction-protection-v1"

def project_texts(state):
    return [[t for t in p.get("draft_bullets", []) or [] if isinstance(t, str)]
            for p in (state or {}).get("recommended_projects", []) or []]

def scoped_requirements(state):
    found = {}
    for p in (state or {}).get("recommended_projects", []) or []:
        for m in p.get("requirement_matches", []) or []:
            if not isinstance(m, dict): continue
            if str(m.get("importance", "")).lower() not in {"required", "core", "deal_breaker"}: continue
            if any(m.get(k) is False for k in ("score_eligible", "evidence_eligible", "tailoring_eligible")): continue
            r = {"requirement_id": m.get("requirement_id"), "text": m.get("requirement_text", ""), "atomic_focus": m.get("atomic_focus")}
            if r["requirement_id"] and kind(r) == "tests": found[r["requirement_id"]] = r
    return list(found.values())

def protect_reductions(before, candidates):
    reqs = scoped_requirements(before)
    if not reqs: return candidates, []
    texts = project_texts(before)
    kept, rejected = [], []
    for candidate in candidates:
        lost = losses(reqs, texts, project_texts(candidate.get("projects")))
        if lost:
            rejected.append({"change_type": candidate.get("change", {}).get("change_type"), "requirement_ids": lost})
        else: kept.append(candidate)
    return kept, rejected

PREPARATION_VERSION = "p3c2d1b-preparation-v1"

def preparation_guard(before, after, stage, audit):
    reqs = scoped_requirements(before)
    lost = losses(reqs, project_texts(before), project_texts(after))
    audit.append({"stage": stage, "lost_requirement_ids": lost, "action": "retain_before" if lost else "accept"})
    return before if lost else after

def preparation_report(before, after, stage, audit):
    lost = losses(scoped_requirements(before), project_texts(before), project_texts(after))
    audit.append({"stage": stage, "lost_requirement_ids": lost, "action": "cap_loss" if lost else "accept"})


def cap_project_pair_aware(project, cap, reqs):
    from resume_builder.evidence_aware_fitting import remove_project_bullet, sync_project_bullet_metadata
    texts = project.get("draft_bullets", []) or []
    compact = project.get("compact_bullets", []) or []
    rows = project.get("bullet_evidence_priorities", []) or []
    if len(texts) <= cap or cap < 2 or not reqs or len(rows) != len(texts) or any(not isinstance(t,str) or not t.strip() for t in texts):
        return False
    if any(m.get("bullet_index") != i or m.get("bullet_text") != texts[i] for i,m in enumerate(rows)):
        return False
    if compact and len(compact) != len(texts): return False
    from tailoring.paired_witness_p3c2d1b import pairs, covered
    from itertools import combinations
    baseline = set(range(cap)); best = baseline
    def support(indices):
        return {r for i in indices for r in rows[i].get("supported_requirement_ids", []) or []}
    def value(indices):
        return sum(covered(r,[texts[i] for i in sorted(indices)]) for r in reqs if pairs(r,texts))
    protected = {i for i in baseline if i == 0 or rows[i].get("protect_during_fitting") or rows[i].get("protected_requirement_ids")}
    for r in reqs:
        for a,b in pairs(r,texts):
            wanted = {texts.index(a),texts.index(b)}
            added = wanted - baseline
            if not added: continue
            for donors in combinations(sorted(baseline-protected-wanted),len(added)):
                trial = (baseline-set(donors)) | added
                if support(baseline) <= support(trial) and value(trial)>value(best): best=trial
    if best == baseline: return False
    for i in reversed(range(len(texts))):
        if i not in best: remove_project_bullet(project,bullet_index=i)
    project["compact_bullets"] = [compact[i] for i in sorted(best)] if compact else []
    sync_project_bullet_metadata(project)
    return True
