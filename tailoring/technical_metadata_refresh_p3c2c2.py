"""Refresh only scoped technical links in transient fitting/search inputs.

No native scoring, generation history or receipt writes. Prior protection flags
remain conservative; an existing protected bullet never becomes removable here.
"""
from collections import Counter
from copy import deepcopy

from tailoring.technical_evidence_linking_p3c2c1 import evaluate, kind, VALUES

VERSION = "p3c2c2-technical-metadata-refresh-v1"
LANES = {"core":36., "deal_breaker":36., "required":30., "preferred":12., "supporting":4.}
HARD = {"core", "deal_breaker", "required"}

def scope_rows(analysis):
    rows = {}
    for row in analysis.get("canonical_requirements", []):
        rid = row.get("requirement_id")
        if (rid and row.get("score_eligible") is not False
                and row.get("evidence_eligible") is not False
                and row.get("tailoring_eligible") is not False and kind(row)):
            if rid in rows:
                raise ValueError("Ambiguous technical requirement identity")
            rows[rid] = row
    return rows

def refresh_bullet(text, metadata, scope, prior_matches=()):
    """Source row or incumbent literal text; not a native score assertion."""
    meta = deepcopy(metadata or {})
    if not scope:
        return meta
    old_ids = set(meta.get("supported_requirement_ids") or [])
    old_protected = set(meta.get("protected_requirement_ids") or [])
    old_scoped = old_ids & scope.keys()
    prior = {r.get("requirement_id"): r for r in prior_matches if isinstance(r, dict)}
    hits = {}
    points = 0.
    for rid, req in scope.items():
        hit = evaluate(req, text, experience=True)
        if hit and hit[0] != "none":
            hits[rid] = {"label":hit[0], "reason":hit[1]}
            points += LANES.get(req.get("importance"), 0.) * float(req.get("group_weight_fraction",1.) or 1.) * VALUES[hit[0]]
    # Retain unrelated supported IDs; use prior ranking contributions to
    # subtract stale technical points. Missing attribution is conservative:
    # do not pretend to know how the old unrelated scalar was allocated.
    previous = float(meta.get("evidence_value") or 0.)
    last = meta.get("technical_metadata_refresh") or {}
    if last.get("version")==VERSION and last.get("scope_ids")==sorted(scope) and last.get("literal_text")==text and "unscoped_value" in last:
        residual = float(last["unscoped_value"])
    elif (last.get("version") == VERSION and last.get("scope_ids") == sorted(scope)
          and "unscoped_value" in last and isinstance(last.get("links"), dict)
          and old_scoped == set(last["links"])
          and all(isinstance(link, dict) and link.get("label") in VALUES
                  for link in last["links"].values())
          and abs(previous - float(last["unscoped_value"]) - sum(
              LANES.get(scope[rid].get("importance"), 0.)
              * float(scope[rid].get("group_weight_fraction", 1.) or 1.)
              * VALUES[link["label"]] for rid, link in last["links"].items())) <= 0.0001):
        # A coherent prior refresh receipt already separates scoped points.
        # Reuse its residual even when the candidate changes literal wording.
        residual = float(last["unscoped_value"])
    elif old_ids <= scope.keys():
        residual = 0.
    elif all(rid in prior and "coverage_points" in prior[rid] for rid in old_scoped):
        residual = max(0., previous - sum(float(prior[rid]["coverage_points"] or 0.) for rid in old_scoped))
    else:
        residual = previous
    meta.update(
        bullet_text=text,
        supported_requirement_ids=sorted((old_ids - scope.keys()) | hits.keys()),
        protected_requirement_ids=sorted(old_protected - scope.keys()),
        evidence_value=round(residual + points, 4),
        protect_during_fitting=bool(meta.get("protect_during_fitting") or old_protected),
        unique_required_core_count=(int(meta.get("unique_required_core_count") or 0)
                                    if old_protected - scope.keys() else 0),
        technical_metadata_refresh={"version":VERSION, "links":hits, "scope_ids":sorted(scope), "unscoped_value":residual, "literal_text":text,
                                    "removed_stale_ids":sorted(old_scoped - hits.keys()),
                                    "unattributed_old_value":bool(old_scoped and old_ids - scope.keys()
                                        and not all(rid in prior and "coverage_points" in prior[rid] for rid in old_scoped)),
                                    "native_score_claim":False},
    )
    return meta

def refresh_projects(projects, analysis):
    scope = scope_rows(analysis)
    if not scope:
        return projects
    out = deepcopy(projects)
    for row in out.get("recommended_projects", []):
        texts = row.get("draft_bullets")
        metas = row.get("bullet_evidence_priorities")
        # Never invent deletion authority for missing/malformed old metadata.
        if (not isinstance(texts,list) or not isinstance(metas,list)
                or len(texts)!=len(metas) or any(not isinstance(t,str) or not t.strip() for t in texts)
                or len(set(texts))!=len(texts)
                or any(not isinstance(m,dict) or m.get("bullet_text")!=t or m.get("bullet_index")!=i
                       for i,(t,m) in enumerate(zip(texts,metas)))):
            continue
        fresh = [refresh_bullet(t,m,scope,row.get("requirement_matches",[])) for t,m in zip(texts,metas)]
        counts = Counter(rid for m in fresh for rid in m["supported_requirement_ids"])
        for m in fresh:
            unique = {rid for rid in m["supported_requirement_ids"] if rid in scope
                      and counts[rid]==1 and scope[rid].get("importance") in HARD}
            m["protected_requirement_ids"] = sorted(set(m["protected_requirement_ids"]) | unique)
            m["protect_during_fitting"] = bool(m["protect_during_fitting"] or unique)
            m["unique_required_core_count"] += sum(
                m["technical_metadata_refresh"]["links"][rid]["label"] in {"direct","transferable"} for rid in unique)
        for priority,index in enumerate(sorted(range(len(fresh)),key=lambda i:
                (-fresh[i]["evidence_value"],-fresh[i]["unique_required_core_count"],i)),1):
            fresh[index]["evidence_priority"]=priority
        row["bullet_evidence_priorities"]=fresh
    return out
