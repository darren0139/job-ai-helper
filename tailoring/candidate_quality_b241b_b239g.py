"""B2.41b/B2.39g proposal-only utilities. No native scoring, adoption or I/O."""
from collections import Counter
import re

VERSION = "b241b-b239g-candidate-quality-v1+b247b2b1+b248"
HARD = {"core", "required", "deal_breaker"}
RANK = {"none":0, "weak":1, "transferable":2, "direct":3, "full":3}

def family(candidate):
    strategy = str(candidate.get("strategy") or "")
    if strategy in {"restore_bullet","exchange_bullet","restore_complementary_bullets"}:
        return "bullet_exchange"
    if strategy in {"substitute_project","add_project"}:
        return "project_substitution"
    if strategy in {"auto_consolidate_project_bullets","auto_consolidate_two_projects",
                    "remove_canonical_redundancy","remove_repeated_achievement"}:
        return "consolidation"
    if strategy == "merge_and_reinvest":
        return "merge_and_reinvest"
    if "narrative" in strategy:
        return "narrative"
    return strategy

def unique_gains(candidate, incumbent):
    best = {}
    for hit in candidate.get("gap_hits") or []:
        rid = hit.get("requirement_id")
        if not rid or rid not in incumbent:
            continue
        row = incumbent[rid]
        if row.get("score_eligible") is False or row.get("evidence_eligible") is False:
            continue
        current = RANK.get(row.get("match_label"),0)
        predicted = RANK.get(hit.get("proposed_label"),0)
        restore = hit.get("restores_base") is True
        # A retrieval hint is not native proof; prefer independent grounded hints.
        grounded = hit.get("reason") != "retrieval_signal"
        delta = max(0,predicted-current)
        if restore:
            delta = max(1,delta)
        hard = row.get("importance") in HARD
        value = (int(restore and hard),int(restore),
                 int(hard and delta>0),delta*(3 if hard else 1)*(2 if grounded else 1))
        best[rid] = max(best.get(rid,(0,0,0,0)),value)
    return tuple(sum(x[i] for x in best.values()) for i in range(4))

def pick_wave(pending, size, probes, stable_analysis, *, current_projects=None):
    """Deterministic family-diverse shortlist. Never discard or adopt a candidate.
    Exact Base recoveries remain first; among promising hard-gap/quality moves,
    give underexplored families a chance before repeating one family.
    """
    if size<=0 or not pending:
        return []
    incumbent = {r["requirement_id"]:r for r in stable_analysis.get("canonical_requirements",[])
                 if r.get("requirement_id")}
    from tailoring.space_aware_marginal_b239g1 import scope as marginal_scope, delta as marginal_delta
    active = marginal_scope(stable_analysis) if current_projects is not None else frozenset()
    attempted = Counter(family(p) for p in probes)
    entries=[]
    for ordinal,c in enumerate(pending):
        restore_hard,restore,hard,gain=unique_gains(c,incumbent)
        marginal = marginal_delta(current_projects, c["projects"], active) if active and isinstance(c.get("projects"), dict) else (0,0)
        quality = bool(c.get("b234_consolidation") or c.get("b239b_method") or
                       c.get("strategy") == "merge_and_reinvest" or marginal[0]>0 or c.get("b239_content"))
        tier = (0 if restore_hard else 1 if restore else 2 if hard or quality
                else 3 if gain else 4)
        try:
            cost=max(0,float(c.get("layout_line_estimate_delta") or 0))
        except (ValueError,TypeError):
            cost=0.
        # Normalize repeated hits and use space cost only as a cheap tie-break.
        # A quality proof is not a score increase; it only prioritizes a trial.
        benefit = gain/(1+cost)
        content = tuple(c.get("b239_content_quality_delta") or (0,0,0,0,0))
        entries.append((ordinal,c,tier,restore_hard,restore,benefit,quality,cost,marginal,content))
    selected=[]
    # Reserve at most one existing, genuinely improving narrative trial per
    # campaign, after exact Base recovery. Native verification remains decisive.
    quality_trial = None
    if current_projects is not None:
        from tailoring.project_narrative_b239b import quality as narrative_quality, overlap_regression
        baseline = narrative_quality(current_projects)[:5]
        eligible = []
        for entry in entries:
            ordinal, candidate, tier, _, _, _, _, _, _, _ = entry
            if any(p.get("b247b2b1_quality_trial") and (not candidate.get("signature") or p.get("signature")==candidate.get("signature")) for p in probes):
                continue
            if not candidate.get("b239b_method") or not isinstance(candidate.get("projects"), dict):
                continue
            cost = candidate.get("layout_line_estimate_delta")
            if not isinstance(cost, (int, float)) or not cost <= 0:
                continue
            proposed = narrative_quality(candidate["projects"])[:5]
            if proposed <= baseline or any(a < b for a,b in zip(proposed, baseline)):
                continue
            if overlap_regression(current_projects, candidate["projects"]):
                continue
            eligible.append((tuple(-v for v in proposed), cost, ordinal))
        if eligible:
            quality_trial = min(eligible)[2]
    # B2.50: reserve a trial for a proven reduction of observed cross-bullet
    # overlap, after exact Base recovery. Native adoption gates stay unchanged.
    if current_projects is not None:
        from tailoring.claim_observations_b250a import analyze_project
        from tailoring.project_title_resolution_v1 import full_title
        def overlap_counts(projects):
            return {full_title(r): sum(f['kind'] in {'team_integration_overlap', 'frontend_service_overlap', 'publication_context_repeat'}
                       for f in analyze_project(full_title(r), [], r.get('draft_bullets', [])))
                    for r in projects.get('recommended_projects', [])}
        before = overlap_counts(current_projects)
        improvements = []
        for entry in entries:
            ordinal, candidate, tier, _, _, _, _, _, _, _ = entry
            if not (candidate.get('b234_consolidation') or candidate.get('b239b_method')):
                continue
            if not isinstance(candidate.get('projects'), dict):
                continue
            cost = candidate.get('layout_line_estimate_delta')
            if not isinstance(cost, (int, float)) or not cost <= 0:
                continue
            if any(p.get('b247b2b1_quality_trial') and p.get('signature') == candidate.get('signature') for p in probes):
                continue
            after = overlap_counts(candidate['projects'])
            if set(before) != set(after) or any(after[k] > before[k] for k in before):
                continue
            gain = sum(before.values()) - sum(after.values())
            if gain <= 0 or overlap_regression(current_projects, candidate['projects']):
                continue
            proposed = narrative_quality(candidate['projects'])[:5]
            if any(a < b for a,b in zip(proposed, baseline)):
                continue
            improvements.append((-gain, tuple(-v for v in proposed), cost, ordinal))
        if improvements:
            quality_trial = min(improvements)[3]
    while entries and len(selected)<size:
        i=min(range(len(entries)),key=lambda i:(
            entries[i][2] if entries[i][0] != quality_trial else min(2, entries[i][2]),
            -entries[i][3],-entries[i][4],
            -int(entries[i][0] == quality_trial),
            -int(entries[i][1].get("b239b_method")=="compact_generic_migration_overlap"
                 and not any(x.get("b239b_method")=="compact_generic_migration_overlap" for x in selected)),
            -int(bool(entries[i][1].get("b243_priority")) and not any(x.get("b243_priority") for x in selected)),
            attempted[family(entries[i][1])],
            -entries[i][8][0]/(1+entries[i][7]),-entries[i][8][1],
            tuple(-v for v in entries[i][9]),
            -entries[i][5],-int(entries[i][6]),entries[i][7],entries[i][0]))
        ordinal,candidate,*_=entries.pop(i)
        if ordinal == quality_trial:
            candidate = {**candidate, "b247b2b1_quality_trial": True}
        selected.append(candidate)
        attempted[family(candidate)]+=1
    return selected

# Conservative literal clause grammar: preserve both deployment contexts.
_CONTAINER = re.compile(r"^Containerized (?P<object>[^.;:]+?) with Docker(?P<tail>, [^.;:]+)\.$",re.I)
_DEPLOY = re.compile(r"^Containerized and deployed (?P<object>[^.;:]+?) using Docker and Kubernetes(?P<tail> with [^.;:]+)\.$",re.I)
_UNSAFE = re.compile(r"\b(?:not|never|without|instead|replaced|planned|would|will|another|third.party)\b",re.I)

def deployment_wording(a,b):
    if not all(isinstance(x,str) for x in (a,b)) or any(_UNSAFE.search(x) for x in (a,b)):
        return None
    for first,second in ((a,b),(b,a)):
        m,n=_CONTAINER.fullmatch(first),_DEPLOY.fullmatch(second)
        if not m or not n:
            continue
        # Require explicit app/service context, not mere shared Docker tool.
        if not re.search(r"\b(?:services?|applications?|apps?|frontend|backend)\b",m["object"],re.I):
            continue
        if not re.search(r"\b(?:applications?|apps?|services?|platform|system)\b",n["object"],re.I):
            continue
        # Preserve the complete first assertion; remove only repeated opening
        # containerization action. Never move Nginx under Kubernetes's scope.
        merged=first[:-1]+"; deployed "+n["object"]+" using Docker and Kubernetes"+n["tail"]+"."
        if len(merged)+8<=len(a)+len(b) and len(merged.split())<=65:
            return merged
    return None

def reinvest_items(items, visible, removed, normal_rows):
    """Authorized unprinted same-project evidence with distinct JD activity.
    A score-neutral test-authorship facet can compete, but earns no fake hit.
    """
    from tailoring.technical_evidence_linking_p3c2c1 import facets,kind
    testing_scope=any(kind(r)=="test_automation_ci" and r.get("score_eligible") is not False
                      and r.get("evidence_eligible") is not False for r in normal_rows)
    present=set().union(*(facets(t) for t in visible)) if testing_scope else set()
    selected=[]
    for item in items:
        text=item.get("text")
        if not text or text in visible or text in removed or item.get("admission")!="eligible" or not item.get("sources"):
            continue
        # Reuse the authenticated metadata of the exact source, never invent IDs.
        meta=item.get("metadata")
        if not isinstance(meta,dict) or meta.get("bullet_text")!=text:
            continue
        gain=facets(text)-present if testing_scope else set()
        if item.get("hits") or gain:
            selected.append((item,gain))
    return sorted(selected,key=lambda pair:(
        -sum(h.get("restores_base") is True for h in pair[0].get("hits",[])),
        -len(pair[1]),-len({h["requirement_id"] for h in pair[0].get("hits",[]) if h.get("requirement_id")}),
        len(pair[0]["text"]),pair[0]["text"]))[:4]
