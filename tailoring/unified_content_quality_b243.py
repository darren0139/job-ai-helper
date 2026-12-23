"""B2.43 shared, deterministic content-quality hints. No native score changes."""
from collections import Counter
from functools import lru_cache
import re
VERSION="b2431-marginal-utility-refinement-v1"
ACTION=re.compile(r"^(?:Built|Developed|Created|Implemented|Designed|Engineered|Co-developed|Integrated|Configured|Deployed)\b",re.I)
NEG=re.compile(r"\b(?:not|never|without|planned|would|will|third.party|tutorial)\b",re.I)
GENERIC=set("project application app system individual team development software game using with the and for a an in of to based".split())
LEAD=re.compile(r"^(?:Built|Developed|Created|Implemented) ((?:a|an|the) full[- ]stack [^.;,]{3,75}?) with ",re.I)
MIGRATION_DETAIL=re.compile(r"^(?:Implemented|Developed|Automated|Created|Configured) Alembic migrations\b[^.;]*\b(?:schema changes|schema migration|migrations before startup|automated migrations)\b",re.I)
DEPLOY_MIGRATION=re.compile(r"^(?:Containerized|Deployed)\b[^.;]*(?:; deployed [^.;]*)?, and Alembic migrations\.$",re.I)

def key(text):
    return re.sub(r"[^a-z0-9+#]+"," ",str(text or "").casefold()).strip()

def requested(term,analysis):
    k=key(term)
    if not k:return False
    for row in analysis.get("canonical_requirements",[]):
        if any(row.get(x) is False for x in ("score_eligible","evidence_eligible","tailoring_eligible")):continue
        if re.search(r"(?<![a-z0-9+#])"+re.escape(k)+r"(?![a-z0-9+#])",key(row.get("text") or row.get("atomic_focus"))):
            return True
        if any(key(e.get("text"))==k and e.get("section")=="skills" for e in row.get("evidence",[])):
            return True
    return False

def real_skill_match(row):
    # New rankings retain the actual pre-fallback relevance. Older saved
    # rankings use 1/2/3 for support-only fallback, so conservatively
    # preserve stronger legacy relevance even without exact requirement IDs.
    raw=row.get("b243_jd_relevance")
    if raw is None:
        raw=max(0,float(row.get("jd_relevance") or 0)-3)
    return bool(row.get("selection_requirement_associations") or row.get("matched_requirement_ids")
                or row.get("requirement_match_details") or row.get("required_match")
                or row.get("preferred_match") or raw>0)

def header_keys(projects):
    return {key(t) for p in projects.get("recommended_projects",[]) for t in (p.get("resume_header_tools") or p.get("header_tools") or []) if isinstance(t,str)}

def redundant_skill(term, projects, analysis, rank=None):
    return key(term) in header_keys(projects) and not requested(term,analysis) and not real_skill_match(rank or {})

def migration_compaction(deploy,detail):
    # Only a generic terminal tool mention, with an explicit same-project
    # migration witness. Never remove a distinct deployment assertion.
    if not all(isinstance(t,str) and not NEG.search(t) for t in (deploy,detail)):return None
    if not DEPLOY_MIGRATION.fullmatch(deploy) or not MIGRATION_DETAIL.match(detail):return None
    if not re.search(r"\b(?:docker|kubernetes)\b",deploy,re.I):return None
    # Restore list grammar without changing the remaining facts.
    out=deploy[:-len(", and Alembic migrations.")] + "."
    head,sep,last=out.rpartition(", ")
    if sep:out=head+" and "+last
    return out

@lru_cache(maxsize=8192)
def representative(title,text):
    from tailoring.content_refinement_b239 import representative_score
    old=representative_score(title,text)
    if old:return old
    if not isinstance(text,str) or NEG.search(text) or not ACTION.search(text):return 0
    # Explicit title/subtitle-to-product relationship, not a named-project
    # allowlist. Require a primary product noun plus distinctive title terms.
    parts=key(title).split()
    distinctive={w for w in parts if w not in GENERIC and len(w)>2}
    if not distinctive:return 0
    body=set(key(text).split())
    product=bool(re.search(r"\b(?:application|app|assistant|tracker|platform|portal|service|system|engine|game|simulator|editor|dashboard|tool|pipeline|website|workflows?)\b",text,re.I))
    supporting=bool(re.match(r"^(?:Configured|Integrated|Implemented|Developed|Built) (?:an? |the )?(?:login|authentication|session history|database connectivity|migration|test|ci/cd|deployment|monitoring|game levels?)\b",text,re.I))
    return 3 if product and not supporting and len(distinctive&body)>=min(2,len(distinctive)) else 0

def audit(projects,skills,analysis):
    from tailoring.content_refinement_b239 import compact_deployment_wording
    rows=projects.get("recommended_projects",[])
    rep=leads=overlap=docker=duplicates=0
    issues=[]
    for row in rows:
        title=str(row.get("display_title") or row.get("title") or "")
        ts=[t for t in row.get("draft_bullets",[]) if isinstance(t,str)]
        rep+=max((representative(title,t) for t in ts),default=0)
        counts=Counter(m.group(1).casefold() for t in ts if (m:=LEAD.match(t)))
        n=sum(x-1 for x in counts.values())
        leads+=n
        if n:issues.append({"kind":"repeated_product_context","project":title,"count":n})
        n=sum(bool(compact_deployment_wording(t)) for t in ts)
        docker+=n
        if n:issues.append({"kind":"internal_deployment_repetition","project":title,"count":n})
        n=sum(any(t!=u and migration_compaction(t,u) for u in ts) for t in ts)
        overlap+=n
        if n:issues.append({"kind":"generic_migration_overlap","project":title,"count":n})
        duplicates+=len(ts)-len(set(map(key,ts)))
    from tailoring.technology_display import display_key

    ranked={display_key(r.get("skill")):r for r in skills.get("deterministic_skill_ranking",[]) if isinstance(r,dict)}
    visible={key(t):t for g in skills.get("skill_lines",[]) for t in g.get("items",[]) if isinstance(t,str)}
    good=sum(requested(t,analysis) or real_skill_match(ranked.get(display_key(t),{})) for t in visible.values())
    redundant=sorted(t for t in visible.values() if redundant_skill(t,projects,analysis,ranked.get(display_key(t))))
    # Native match and marginal activity protection remain independent gates.
    # Repeated technologies are diagnostic only; supported breadth is positive.
    # Native evidence and the marginal tradeoff gate govern any skill loss.
    vector=(rep,-leads,-overlap,-docker,good,len(visible),-duplicates)
    return {"version":VERSION,"quality":vector,"issues":issues,"redundant_header_skills":redundant, "low_relevance_header_skills":redundant,
            "header_overlap_is_diagnostic_only":True,"native_score_claim":False}

def quality(projects,skills,analysis):
    return audit(projects,skills,analysis)["quality"]

def regression(before,after):
    # For equivalent native score, disallow newly introduced known overlap,
    # loss of representative content or loss of relevant skills. Do not
    # mistake sharing a technology for repeating an achievement.
    return any(after[i]<before[i] for i in (0,1,2,3,4,6))

def initial_skill_order(row):
    return (int(real_skill_match(row)),float(row.get("b243_jd_relevance") or 0))


def skill_map(skills, identity=None):
    identity = identity or key
    return {identity(t):t for g in skills.get("skill_lines",[]) for t in g.get("items",[])
            if isinstance(t,str) and t.strip()}

def skill_relevance(term,skills,analysis):
    from tailoring.technology_display import display_key

    identity = display_key(term)
    row=next((r for r in skills.get("deterministic_skill_ranking",[])
              if isinstance(r,dict) and display_key(r.get("skill"))==identity),{})
    if requested(term,analysis): return 3
    if real_skill_match(row): return 2
    # Support-only skills have positive breadth utility, not negative relevance.
    return 1

def skill_tradeoff(before,after,analysis,*,before_pt=None,after_pt=None,
                   native_improved=False,distinct_gain=0,representative_gain=0,
                   identity=None):
    """Called only after native document/skill readback. Estimates never authorize loss."""
    import math
    left,right=skill_map(before,identity),skill_map(after,identity)
    lost,added=sorted(set(left)-set(right)),sorted(set(right)-set(left))
    result={"lost":[left[k] for k in lost],"added":[right[k] for k in added],
            "recovered_pt":None,"allowed":True,"reason":"no_distinct_skill_loss"}
    if not lost:return result
    try:
        if (not isinstance(before_pt,bool) and not isinstance(after_pt,bool)
                and math.isfinite(float(before_pt)) and math.isfinite(float(after_pt))):
            result["recovered_pt"]=round(float(after_pt)-float(before_pt),3)
    except (ValueError,TypeError,OverflowError):
        pass
    # Compare only the changed skills. A newly added low-relevance item
    # cannot compensate for losing a higher-value capability.
    incoming=sum(skill_relevance(right[k],after,analysis) for k in added)
    outgoing=sum(skill_relevance(left[k],before,analysis) for k in lost)
    result.update(incoming_utility=incoming,outgoing_utility=outgoing)
    if native_improved: result["reason"]="native_requirement_gain"
    elif incoming>outgoing: result["reason"]="positive_skill_exchange"
    elif distinct_gain>0 or representative_gain>0: result["reason"]="new_project_evidence"
    elif result["recovered_pt"] is not None and result["recovered_pt"]>=10.0:
        result["reason"]="native_usable_space_recovery"
    else: result.update(allowed=False,reason="no_meaningful_skill_tradeoff")
    return result

def migration_refinements(ts,authorized,meta,prior_owned,protected_rewrite,car,log):
    """Source-authorized, same-project partial compaction, not bullet removal.
    Retain metadata and immutable witness; the caller performs native checks.
    """
    for old in ts:
        for witness in ts:
            if witness==old:continue
            text=migration_compaction(old,witness)
            if not text:continue
            method="compact_generic_migration_overlap"
            def blocked(reason,**extra):
                log(reason,method=method,source=old,witness=witness,**extra)
            if old not in authorized or witness not in authorized:
                blocked("b2431_source_not_authorized");continue
            if old not in meta or witness not in meta:
                blocked("b2431_missing_metadata");continue
            if prior_owned(old) or protected_rewrite(meta[old]):
                blocked("b2431_immutable_proof_or_lead");continue
            if text in ts:
                blocked("b2431_duplicate_refinement");continue
            audit=car([old,witness],text+" "+witness)
            if not audit.get("preserves_minimum"):
                blocked("car_rejected",reasons=audit.get("reasons",[]));continue
            log("b2431_refinement_eligible",method=method,source=old,witness=witness,
                protected_metadata=bool(meta[old].get("protect_during_fitting")
                    or meta[old].get("protected_requirement_ids") or meta[old].get("unique_required_core_count")))
            yield old,witness,text,audit


def policy_active(analysis):
    return "p3c2-context-stack-v1" in str(analysis.get("scoring_version") or "")
