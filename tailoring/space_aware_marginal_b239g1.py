"""B2.39g.1 / B2.41b.1: proposal-only, scoped activity quality and space recovery.

No native scores, source edits, model calls or database writes. Only literal
source bullets enter new proposals; existing native document gates own adoption.
"""
from collections import Counter
from functools import lru_cache
import re
from tailoring.technical_evidence_linking_p3c2c1 import facets as testing_facets, NEG, kind

VERSION = "b239g1-b241b1-space-aware-marginal-v2"
_WEIGHTS = {
    "test_automation": 2, "test_authorship": 4, "ci_workflow": 2,
    "application_implementation": 2, "authentication": 3, "authorization": 3,
    "database_design": 2, "schema_migration": 2, "migration_automation": 2,
    "containerization": 2, "orchestration": 2, "persistent_storage": 1,
    "ingress": 1, "health_probes": 1, "cloud_configuration": 2,
    "monitoring": 2,
}
_ACTION = re.compile(r"\b(?:built|created|designed|developed|implemented|integrated|configured|enforced|managed|deployed|containerized|automated|added|provisioned|exposed|served|secured|migrated)\b", re.I)
_AUTH = re.compile(r"\b(?:jwt|json web tokens?|authentication|authenticated sessions?|login|registration)\b", re.I)
_AUTHZ = re.compile(r"\b(?:rbac|role.based access control|authorization|protected routes?|admin(?:istrator)?[- ]only|role.specific|row[- ]level security|\brls\b)\b", re.I)
_TEST_FOCUS = re.compile(r"\b(?:tests?|testing|test suites?)\b", re.I)
_WEB = re.compile(r"\b(?:full[ -]?stack|web (?:apps?|applications?|development)|front[ -]?end|back[ -]?end|server.side|react|fastapi)\b", re.I)
_DB = re.compile(r"\b(?:database|sql|nosql|postgresql|schema)\b", re.I)
_DEPLOY = re.compile(r"\b(?:docker|kubernetes|container(?:isation|ization|s)?|deployment|devops)\b", re.I)
_CLOUD = re.compile(r"\b(?:cloud|aws|azure|gcp)\b", re.I)
_MON = re.compile(r"\b(?:monitoring|observability|prometheus|grafana|devops|ci\s*/\s*cd)\b", re.I)

def scope(analysis):
    """Only eligible JD lanes enable facets. These are quality hints, not matches."""
    active=set()
    for row in analysis.get("canonical_requirements", []):
        if any(row.get(k) is False for k in ("score_eligible","evidence_eligible","tailoring_eligible")):
            continue
        text=str(row.get("atomic_focus") or row.get("text") or "")
        if not text or row.get("importance") not in {"required","core","deal_breaker","preferred","supporting"}:
            continue
        if kind(row)=="test_automation_ci" or _TEST_FOCUS.search(text):
            active.update(("test_automation","test_authorship"))
        if kind(row)=="test_automation_ci" or re.search(r"\b(?:ci\s*/\s*cd|continuous integration|devops)\b",text,re.I):
            active.add("ci_workflow")
        if _WEB.search(text):
            active.update(("application_implementation","authentication","authorization"))
        if re.search(r"\b(?:secure coding|application security|access control|authentication|authorization)\b",text,re.I):
            active.update(("authentication","authorization"))
        if _DB.search(text) or _WEB.search(text):
            active.update(("database_design","schema_migration","migration_automation"))
        if _DEPLOY.search(text):
            active.update(("containerization","orchestration","persistent_storage","ingress","health_probes"))
        if _CLOUD.search(text):
            active.add("cloud_configuration")
        if _MON.search(text):
            active.add("monitoring")
    return frozenset(active)

@lru_cache(maxsize=8192)
def activity(text):
    text=" ".join(str(text or "").split())
    if not text or NEG.search(text):
        return frozenset()
    result=set(testing_facets(text))
    # Test coverage is not evidence of implementing the features under test.
    # A separately stated action may establish another activity.
    for clause in text.split(";"):
        if not _ACTION.search(clause):
            continue
        if re.match(r"^\s*(?:created|wrote|authored|developed|implemented|added|ran|executed|maintained)\s+(?:(?:automated|unit|integration|functional|backend|frontend|and|api|regression|system|end.to.end|software)\s+){0,8}tests?\b",clause,re.I):
            continue
        if re.search(r"\b(?:built|developed|implemented|created)\b",clause,re.I) and re.search(r"\b(?:full[ -]?stack|web (?:app|application))\b",clause,re.I):
            result.add("application_implementation")
        if re.search(r"\b(?:built|implemented|developed|added|secured|enforced|configured)\b",clause,re.I):
            if _AUTH.search(clause): result.add("authentication")
            if _AUTHZ.search(clause): result.add("authorization")
        if re.search(r"\b(?:database design|designed (?:the )?(?:database|schema)|database schema design)\b",clause,re.I):
            result.add("database_design")
        if re.search(r"\b(?:alembic|schema migrations?|database migrations?)\b",clause,re.I):
            result.add("schema_migration")
            if re.search(r"\b(?:automated migrations|migrations before startup|migration automation)\b",clause,re.I):
                result.add("migration_automation")
        if re.search(r"\bcontainerized\b|\b(?:built|created|configured|deployed)\b[^.;]*\bdocker\b",clause,re.I):
            result.add("containerization")
        if re.search(r"\bkubernetes\b",clause,re.I) and re.search(r"\b(?:deployed|deployments?|statefulset|orchestrat\w*)\b",clause,re.I):
            result.add("orchestration")
        if re.search(r"\b(?:persistent storage|persistentvolumeclaims?|persistent volumes?|statefulset)\b",clause,re.I):
            result.add("persistent_storage")
        if re.search(r"\b(?:traefik ingress|ingress controller|ingress routing)\b",clause,re.I):
            result.add("ingress")
        if re.search(r"\b(?:health/readiness probes|readiness probes|liveness probes|startup probes)\b",clause,re.I):
            result.add("health_probes")
        if re.search(r"\b(?:configured|provisioned|deployed|managed)\b",clause,re.I) and _CLOUD.search(clause):
            result.add("cloud_configuration")
        if re.search(r"\b(?:monitoring|observability|metrics|alerts?|dashboards?)\b",clause,re.I) and re.search(r"\b(?:prometheus|grafana|monitoring|observability)\b",clause,re.I):
            result.add("monitoring")
    return frozenset(result)

def _rows(projects):
    return projects.get("recommended_projects", [])

def quality(projects, active):
    """Unique scoped activities across document; repeated facets only a tie-break.
    Different details of the same activity are NOT declared equivalent.
    """
    if not active:
        return (0,0)
    seen=set(); redundant=0
    for row in _rows(projects):
        groups=[activity(t)&active for t in row.get("draft_bullets",[]) if isinstance(t,str)]
        counts=Counter(f for group in groups for f in group)
        seen.update(counts)
        redundant+=sum(bool(group) and all(counts[f]>1 for f in group) for group in groups)
    return (sum(_WEIGHTS[f] for f in seen), -redundant)

def delta(before, after, active):
    a,b=quality(before,active),quality(after,active)
    return (b[0]-a[0],b[1]-a[1])

def protected_proof_texts(row):
    # Preserve all existing proof-bearing source/retained/lead text. The native
    # consolidation proof verifier remains the authority.
    result=set()
    for key,value in row.items():
        if not isinstance(value,list) or not ("proof" in key or "consolidation_trials" in key or "narrative" in key):
            continue
        for proof in value:
            if not isinstance(proof,dict): continue
            for field in ("retained","lead","witness","sources","replaced"):
                v=proof.get(field)
                if isinstance(v,str): result.add(v)
                elif isinstance(v,list): result.update(t for t in v if isinstance(t,str))
    return result

def donor_allowed(projects,pos,text,meta_reader,witnesses):
    rows=_rows(projects)
    row=rows[pos]
    texts=row.get("draft_bullets",[])
    meta=meta_reader(row)
    if not meta or len(texts)<=1 or text not in texts[1:] or text in witnesses or text in protected_proof_texts(row):
        return False
    m=meta[text]
    if m.get("protect_during_fitting") or m.get("protected_requirement_ids") or m.get("unique_required_core_count"):
        return False
    # Require well-formed metadata across all rows before removal.
    counts=Counter()
    for other in rows:
        om=meta_reader(other)
        if not om: return False
        counts.update(rid for v in om.values() for rid in v.get("supported_requirement_ids",[]))
    return all(counts[rid]>1 for rid in m.get("supported_requirement_ids",[]))

def variants(*, projects, skills, header, admission, allowed_donors, active, witnesses,
             max_bullets, geometry_cost, meta_reader, project_variant, title, same_achievement,
             max_results=12):
    """Bounded literal add/swap, including already consolidated frontiers.
    At most one donor; cross-project donor never removes a project lead.
    Returns only quality-increasing variants. No evidence or score synthesized.
    """
    if not active: return []
    rows=_rows(projects)
    before=quality(projects,active)
    base_cost=geometry_cost(projects,skills,header)
    visible={t for row in rows for t in row.get("draft_bullets",[])}
    proof_texts=set().union(*(protected_proof_texts(r) for r in rows))
    seen=set().union(*(activity(t)&active for t in visible))
    incoming=[]
    for item in admission.get("bullets",[]):
        t=item.get("text")
        if not isinstance(t,str) or not t or t in visible or t in proof_texts or item.get("admission")!="eligible" or not item.get("sources"):
            continue
        m=item.get("metadata")
        if not isinstance(m,dict) or m.get("bullet_text")!=t: continue
        gain=(activity(t)&active)-seen
        if not gain: continue
        positions=[i for i,r in enumerate(rows) if title(r)==item.get("current_project")]
        if len(positions)!=1: continue
        pos=positions[0]
        incoming.append((sum(_WEIGHTS[f] for f in gain),t,pos,item,gain))
    incoming.sort(key=lambda x:(-x[0],len(x[1]),x[1]))
    # Every individual row is screened above; bound combinatorial proposals.
    out=[]
    for _,t,pos,item,gain in incoming[:6]:
        meta=meta_reader(rows[pos])
        if not meta: continue
        options=[None]
        for donor_pos,donor in allowed_donors:
            if donor_pos>=len(rows) or not donor_allowed(projects,donor_pos,donor,meta_reader,witnesses):
                continue
            options.append((donor_pos,donor))
        local=[]
        for option in options:
            p=projects
            if option is not None:
                dp,dt=option
                donor_row=rows[dp]
                p=project_variant(p,rows,dp,meta_reader(donor_row),[x for x in donor_row["draft_bullets"] if x!=dt],[])
            moved=_rows(p)
            target=moved[pos]; m=meta_reader(target)
            if not m or len(target["draft_bullets"])>=max_bullets: continue
            from tailoring.phase9f_bullet_redundancy import restoration_coverage
            if restoration_coverage(t, target["draft_bullets"]): continue
            p=project_variant(p,moved,pos,{**m,t:item["metadata"]},[*target["draft_bullets"],t],[item])
            new=quality(p,active)
            if new[0]<=before[0]: continue
            cost=geometry_cost(p,skills,header)-base_cost
            local.append({"projects":p,"item":item,"project":title(target),
                          "donor":option,"delta":(new[0]-before[0],new[1]-before[1]),
                          "new_facets":sorted(gain),"cost":cost})
        # Prefer a swap that uses no additional estimated line space; keep
        # one additive alternative only if affordable, for actual render.
        local.sort(key=lambda x:(max(0,x["cost"]),-x["delta"][0],-x["delta"][1],
                                 x["cost"],str(x["donor"])))
        out.extend(local[:2])
    return sorted(out,key=lambda x:(max(0,x["cost"]),-x["delta"][0],-x["delta"][1],
                                    x["cost"],x["item"]["text"],str(x["donor"])))[:max_results]
