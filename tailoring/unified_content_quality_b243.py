"""B2.43 shared, deterministic content-quality hints. No native score changes."""
from collections import Counter
from functools import lru_cache
import re
VERSION="b2431-marginal-utility-refinement-v5-authenticated-skill-coverage"
ACTION=re.compile(r"^(?:Built|Developed|Created|Implemented|Designed|Engineered|Co-developed|Integrated|Configured|Deployed)\b",re.I)
NEG=re.compile(r"\b(?:not|never|without|planned|would|will|third.party|tutorial)\b",re.I)
GENERIC=set("project application app system individual team development software game using with the and for a an in of to based".split())
GENERIC_CAPABILITY_LABEL=re.compile(r"\b(?:development|systems?|implementation|collaboration|teamwork|management|workflows?)\b",re.I)
LEAD=re.compile(r"^(?:Built|Developed|Created|Implemented) ((?:a|an|the) full[- ]stack [^.;,]{3,75}?) with ",re.I)
MIGRATION_DETAIL=re.compile(r"^(?:Implemented|Developed|Automated|Created|Configured) Alembic migrations\b[^.;]*\b(?:schema changes|schema migration|migrations before startup|automated migrations)\b",re.I)
DEPLOY_MIGRATION=re.compile(r"^(?:Containerized|Deployed)\b[^.;]*(?:; deployed [^.;]*)?, and Alembic migrations\.$",re.I)

@lru_cache(maxsize=8192)
def _key_text(text):
    return re.sub(r"[^a-z0-9+#]+"," ",text.casefold()).strip()


def key(text):
    text=str(text or "")
    return _key_text(text) if len(text)<=4096 else _key_text.__wrapped__(text)


def _prepared_requirements(analysis):
    rows=[]
    for index,row in enumerate(analysis.get("canonical_requirements",[]) or []):
        if any(row.get(flag) is False for flag in ("score_eligible","evidence_eligible","tailoring_eligible")):
            continue
        rows.append((key(row.get("text") or row.get("atomic_focus")),
                     frozenset(key(e.get("text")) for e in row.get("evidence",[]) or []
                               if e.get("section")=="skills"),
                     str(row.get("requirement_id") or row.get("id") or f"requirement-{index}")))
    return tuple(rows)


class _PreparedRequests:
    """Audit-local immutable JD projection; no reuse of candidate evidence."""
    def __init__(self,analysis):
        self.rows=_prepared_requirements(analysis)
        self.matches={}

    def coverage(self,term):
        k=key(term)
        if k in self.matches:
            return self.matches[k]
        pattern=re.compile(r"(?<![a-z0-9+#])"+re.escape(k)+r"(?![a-z0-9+#])") if k else None
        ids=frozenset(rid for text,evidence,rid in self.rows
                      if (pattern is not None and pattern.search(text)) or k in evidence)
        if len(self.matches)<512 and len(k)<=4096:
            self.matches[k]=ids
        return ids

    def requested(self,term):
        return bool(key(term) and self.coverage(term))


def _prepare_requests(analysis):
    rows=analysis.get("canonical_requirements",[])
    if not isinstance(rows,list) or any(not isinstance(row,dict) or
            not isinstance(row.get("evidence",[]),list) or
            any(not isinstance(e,dict) for e in row.get("evidence",[])) for row in rows):
        return None
    return _PreparedRequests(analysis)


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

def _visible_skill_coverage_ids(visible, ranked, analysis, *, prepared=None):
    """Return distinct JD requirements covered, never declarations per item."""
    from tailoring.technology_display import display_key
    prepared = prepared if prepared is not None else _prepare_requests(analysis)
    covered = set()
    for term in visible.values():
        row = ranked.get(display_key(term)) or {}
        sources = row.get("skill_sources", row.get("sources", [])) or []
        if isinstance(sources, str):
            sources = [sources]
        provenance = row.get("source_provenance") or row.get("supporting_project_evidence") or []
        if not any(str(source).strip() for source in sources) and not provenance:
            # A JD text collision is not evidence that the résumé owner has
            # the skill. Only ranked, source-backed candidates earn coverage.
            continue
        details = row.get("requirement_match_details") or []
        ids = {
            str(detail.get("requirement_id")) for detail in details
            if isinstance(detail, dict)
            and str(detail.get("match_label") or "").casefold() in {"direct", "transferable"}
            and detail.get("requirement_id")
        }
        ids.update(str(value) for value in row.get("matched_requirement_ids", []) or [] if value)
        ids.update(
            str(item.get("requirement_id")) for item in row.get("selection_requirement_associations", []) or []
            if isinstance(item, dict) and item.get("requirement_id")
            and item.get("classification") not in {"unrelated_supported_skill", "selected_project_supporting_skill"}
        )
        if ids:
            covered.update(ids)
            continue
        if prepared is not None:
            if prepared.requested(term) or real_skill_match(row):
                covered.update(prepared.coverage(term))
            continue
        if not (requested(term, analysis) or real_skill_match(row)):
            continue
        for index, requirement in enumerate(analysis.get("canonical_requirements", []) or []):
            if not isinstance(requirement, dict):
                continue
            text = key(requirement.get("text") or requirement.get("atomic_focus"))
            skill = key(term)
            evidence_hit = any(
                isinstance(item, dict) and item.get("section") == "skills" and key(item.get("text")) == skill
                for item in requirement.get("evidence", []) or []
            )
            if (skill and re.search(r"(?<![a-z0-9+#])" + re.escape(skill) + r"(?![a-z0-9+#])", text)) or evidence_hit:
                if any(requirement.get(flag) is False for flag in ("score_eligible", "evidence_eligible", "tailoring_eligible")):
                    continue
                covered.add(str(requirement.get("requirement_id") or requirement.get("id") or f"requirement-{index}"))
    return covered


def visible_skill_requirement_ids(skills, analysis):
    """Shared coverage identities used by quality comparison and packing."""
    from tailoring.technology_display import display_key

    ranked = {display_key(row.get("skill")): row
              for row in (skills or {}).get("deterministic_skill_ranking", []) if isinstance(row, dict)}
    visible = {key(text): text for group in (skills or {}).get("skill_lines", [])
               for text in group.get("items", []) if isinstance(text, str)}
    return _visible_skill_coverage_ids(visible, ranked, analysis or {})

def header_keys(projects):
    return {key(t) for p in projects.get("recommended_projects",[]) for t in (p.get("resume_header_tools") or p.get("header_tools") or []) if isinstance(t,str)}

def redundant_skill(term, projects, analysis, rank=None, *, prepared=None, headers=None):
    headers = header_keys(projects) if headers is None else headers
    return key(term) in headers and not (prepared.requested(term) if prepared is not None else requested(term,analysis)) and not real_skill_match(rank or {})


def _experience_bullets(resume_profile):
    if not isinstance(resume_profile, dict):
        return []
    result=[]
    rows=resume_profile.get("experience") or resume_profile.get("work_experience") or []
    if not isinstance(rows,list):
        return result
    for row in rows:
        if not isinstance(row,dict):
            continue
        bullets=row.get("bullets") or row.get("achievements") or []
        if isinstance(bullets,str):
            bullets=bullets.splitlines()
        result.extend(text for text in bullets if isinstance(text,str) and text.strip())
    return result


def marginally_redundant_capability(term, projects, analysis, rank=None, *, resume_profile=None, prepared=None):
    """Lower only generic capability value already shown by stronger claims.

    Registry-backed concrete technologies keep their positive repetition value.
    Required/JD-associated skills also remain protected. This is a selection
    tie-break hint and does not change authoritative JD scoring.
    """
    from tailoring.phase9f_bullet_redundancy import claim_facets
    from taxonomy_discovery.technology_registry import get_default_registry, normalise

    row=rank or {}
    if (prepared.requested(term) if prepared is not None else requested(term,analysis)) or real_skill_match(row) or row.get("technology_id"):
        return False
    # Specific domain mechanisms can be repeated usefully between a project
    # and Skills (for example Row-Level Security). Diminish broad capability
    # labels, not every skill sharing a demonstrated facet.
    if not GENERIC_CAPABILITY_LABEL.search(str(term or "")):
        return False
    normalized=normalise(term)
    if any(normalized in {normalise(alias) for alias in (entry.get("label"), *entry.get("aliases", []))}
           for entry in get_default_registry().entries):
        return False
    skill_facts=set(claim_facets(term))
    if not skill_facts:
        return False
    project_facts=set()
    for project in projects.get("recommended_projects",[]):
        for text in project.get("draft_bullets",[]):
            if isinstance(text,str): project_facts.update(claim_facets(text))
    experience_facts=set()
    for text in _experience_bullets(resume_profile):
        experience_facts.update(claim_facets(text))
    supported=skill_facts & (project_facts | experience_facts)
    if not supported:
        return False
    return {
        "skill":term,
        "facets":sorted(skill_facts),
        "demonstrated_facets":sorted(supported),
        "evidence_sections":(["projects"] if skill_facts & project_facts else []) +
                            (["experience"] if skill_facts & experience_facts else []),
        "disposition":"lower_marginal_selection_value",
        "native_score_claim":False,
    }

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

def audit(projects,skills,analysis,*,resume_profile=None):
    from tailoring.content_refinement_b239 import compact_deployment_wording
    from tailoring.claim_observations_b250a import analyze_project
    rows=projects.get("recommended_projects",[])
    rep=leads=overlap=docker=duplicates=group_summaries=0
    issues=[]
    for row in rows:
        title=str(row.get("display_title") or row.get("title") or "")
        ts=[t for t in row.get("draft_bullets",[]) if isinstance(t,str)]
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
        observations=analyze_project(title,row.get("resume_header_context") or [],ts)
        summaries=[item for item in observations if item.get("kind")=="group_covered_summary"]
        covered_summary_indexes={
            occurrence.get("index") for item in summaries
            for occurrence in (item.get("occurrences") or [])[:1]
            if occurrence.get("section")=="bullet" and isinstance(occurrence.get("index"),int)
        }
        rep+=max((representative(title,text) for index,text in enumerate(ts)
                  if index not in covered_summary_indexes),default=0)
        group_summaries+=len(summaries)
        issues.extend(summaries)
    from tailoring.technology_display import display_key

    ranked={display_key(r.get("skill")):r for r in skills.get("deterministic_skill_ranking",[]) if isinstance(r,dict)}
    visible={key(t):t for g in skills.get("skill_lines",[]) for t in g.get("items",[]) if isinstance(t,str)}
    prepared=_prepare_requests(analysis)
    headers=header_keys(projects)
    good=len(_visible_skill_coverage_ids(visible, ranked, analysis, prepared=prepared))
    redundant=sorted(t for t in visible.values() if redundant_skill(t,projects,analysis,ranked.get(display_key(t)),prepared=prepared,headers=headers))
    capability_overlap=[]
    for term in visible.values():
        finding=marginally_redundant_capability(term,projects,analysis,
            ranked.get(display_key(term)),resume_profile=resume_profile,prepared=prepared)
        if finding: capability_overlap.append(finding)
    # Native match and marginal activity protection remain independent gates.
    # Distinct requirement coverage is positive; repeated declarations are diagnostic only.
    # Native evidence and the marginal tradeoff gate govern any skill loss.
    contribution = project_contribution(projects, skills, resume_profile=resume_profile)
    # The first nine positions are the established content checks. Position 5
    # remains as a compatibility slot but is constant: raw item count is a
    # diagnostic, never a quality reward. The final
    # positions compare each project's distinct contribution, gradual recency,
    # and authenticated technical depth relative to the rest of the résumé.
    vector=(rep,-leads,-overlap,-docker,good,0,-duplicates,-len(capability_overlap),-group_summaries,
            contribution["marginal_activity_facets"],contribution["recency_preference"],
            contribution["technical_depth"])
    return {"version":VERSION,"quality":vector,"issues":issues,"redundant_header_skills":redundant, "low_relevance_header_skills":redundant,
            "generic_capability_overlap":capability_overlap,
            "visible_skill_count":len(visible),
            "visible_category_count":len([row for row in skills.get("skill_lines",[]) or []
                                           if isinstance(row,dict) and row.get("items")]),
            "group_covered_summary_count":group_summaries,
            "project_contribution":contribution,
            "header_overlap_is_diagnostic_only":True,"native_score_claim":False}

def quality(projects,skills,analysis,*,resume_profile=None):
    return audit(projects,skills,analysis,resume_profile=resume_profile)["quality"]

def regression(before,after):
    # For equivalent native score, disallow newly introduced known overlap,
    # loss of representative content or loss of relevant skills. Do not
    # mistake sharing a technology for repeating an achievement.
    # A candidate must preserve unique project evidence and cannot exchange it
    # for more recent or denser material. Recency/depth are preferences only;
    # their improvements never compensate for a loss of distinct contribution.
    protected = (0,1,2,3,4,6,7,8)
    if len(before) > 9 and len(after) > 9:
        protected += (9,)
    return any(after[i]<before[i] for i in protected if i < len(before) and i < len(after))


def compare(projects_before, skills_before, projects_after, skills_after, analysis, *,
            resume_profile=None, before_fit=None, after_fit=None):
    """One authoritative whole-résumé comparison for search and inspection."""
    left = audit(projects_before, skills_before, analysis, resume_profile=resume_profile)
    right = audit(projects_after, skills_after, analysis, resume_profile=resume_profile)
    regressed = regression(left["quality"], right["quality"])
    native_space = {
        "before": layout_utilization(before_fit),
        "after": layout_utilization(after_fit),
    }
    return {
        "version": VERSION,
        "status": "regressed" if regressed else "improved" if right["quality"] > left["quality"] else "equivalent",
        "before": left,
        "after": right,
        "quality_vector_delta": [b-a for a,b in zip(left["quality"],right["quality"])],
        "regression": regressed,
        "native_space": native_space,
        "native_score_modified": False,
    }


def layout_utilization(fit):
    """Summarize only measured native layout fields; estimates never authorize."""
    if not isinstance(fit, dict):
        return {"status":"unavailable"}
    geometry = fit.get("layout_geometry") or {}
    pages = geometry.get("pages") if isinstance(geometry, dict) else None
    if not isinstance(pages, list) or not pages:
        return {"status":"unavailable", "page_count":fit.get("page_count")}
    usable = [row for row in pages if isinstance(row, dict)]
    if not usable:
        return {"status":"unavailable", "page_count":fit.get("page_count")}
    return {
        "status":"measured_native_geometry",
        "page_count":fit.get("page_count"),
        "fit_one_page":fit.get("fit_one_page") is True and fit.get("page_count") == 1,
        "remaining_bottom_body_pt":round(sum(float(row.get("unused_bottom_body_pt") or 0) for row in usable),2),
        "text_extent_pt":round(sum(float(row.get("vertical_text_extent_pt") or 0) for row in usable),2),
        "available_width_pt":round(sum(float(row.get("usable_width_pt") or 0) for row in usable),2),
        "mean_horizontal_line_utilization":round(
            sum(float(row.get("mean_horizontal_line_utilization") or 0) for row in usable) / len(usable),4),
        "rendered_line_count":sum(int(row.get("line_count") or 0) for row in usable),
        "wrapped_skill_categories":sorted({category for row in usable
            for category,value in (row.get("skill_categories") or {}).items()
            if int(value.get("wrapped_lines") or 0)>0}),
        "horizontal_line_consumption":fit.get("b231a_horizontal_packing"),
        "native_render_only":True,
    }


def project_contribution(projects, skills=None, *, resume_profile=None):
    """Measure project contribution against Experience, Projects and Skills.

    This is a deterministic selection hint. It does not create evidence links
    or change JD scoring. Concrete registered technologies may repeat across
    sections; they contribute technical depth and are never treated as
    redundant capability claims.
    """
    from tailoring.phase9f_bullet_redundancy import claim_facets
    from tailoring.claim_observations_b250a import is_broad_summary
    from resume_builder.source_template_fidelity_b246 import parse_period, date_fact
    from taxonomy_discovery.technology_registry import get_default_registry, normalise

    profile = resume_profile if isinstance(resume_profile, dict) else {}
    experience = _experience_bullets(profile)
    experience_facets = set().union(*(claim_facets(text) for text in experience)) if experience else set()
    skill_items = [text for row in ((skills or {}).get("skill_lines") or []) if isinstance(row, dict)
                   for text in (row.get("items") or []) if isinstance(text, str)]
    profile_skills = profile.get("skills") or {}
    if isinstance(profile_skills, dict):
        skill_items.extend(text for values in profile_skills.values()
                           for text in (values if isinstance(values, list) else str(values).split(","))
                           if isinstance(text, str))
    skill_facets = set().union(*(claim_facets(text) for text in skill_items)) if skill_items else set()
    # Declared Skills do not replace demonstrated project achievements; only
    # demonstrated Experience facets establish the pre-project baseline.
    baseline_facets = experience_facets

    rows = [row for row in (projects or {}).get("recommended_projects", []) if isinstance(row, dict)]
    pool = (projects or {}).get("adaptive_fit_original_projects") or rows
    pool_dates = []
    for row in pool:
        match = parse_period(row.get("period") or row.get("date") or row.get("date_range")) if isinstance(row, dict) else None
        if match:
            try:
                _, year = date_fact(match["b"])
                if year:
                    pool_dates.append(year * 12 + (date_fact(match["b"])[0] or 12))
            except (KeyError, TypeError, ValueError):
                pass
    newest_month = max(pool_dates, default=None)
    registry = get_default_registry()
    known = set()
    for entry in registry.entries:
        for label in (entry.get("label"), *(entry.get("aliases") or [])):
            if isinstance(label, str) and label.strip():
                known.add(normalise(label))

    occupied = set(baseline_facets)
    contribution_rows = []
    marginal_count = recency = depth = 0
    # Date order makes the diminishing-contribution accounting independent of
    # whatever ordering the upstream candidate pool used.
    def period_month(row):
        match = parse_period(row.get("period") or row.get("date") or row.get("date_range"))
        if not match:
            return None
        try:
            month, year = date_fact(match["b"])
            return year * 12 + (month or 12) if year else None
        except (KeyError, TypeError, ValueError):
            return None

    ordered = sorted(rows, key=lambda row: (-(period_month(row) or -1),
                                             str(row.get("project_id") or row.get("title") or "").casefold()))
    for row in ordered:
        title = str(row.get("display_title") or row.get("title") or "")
        bullets = [text for text in (row.get("draft_bullets") or []) if isinstance(text, str)]
        context = [text for text in (row.get("resume_header_context") or []) if isinstance(text, str)]
        all_claims = [*bullets, *context]
        facets = set().union(*(claim_facets(text) for text in all_claims)) if all_claims else set()
        novel = facets - occupied
        bullet_terms = " " + normalise(" ".join(bullets)) + " "
        concrete = sorted({term for term in known if term and f" {term} " in bullet_terms})
        detailed = sum(not is_broad_summary(text) for text in bullets)
        marginal_count += len(novel)
        age_units = 0
        date_month = period_month(row)
        if newest_month is not None and date_month is not None and novel:
            years_behind = max(0, (newest_month - date_month) // 12)
            age_units = max(0, 8 - years_behind)  # gradual; recent projects gain, older work remains eligible
        depth_units = min(8, len(novel) + min(3, len(concrete)) + min(3, detailed))
        recency += age_units
        depth += depth_units
        contribution_rows.append({
            "project": title,
            "unique_activity_facets": sorted(novel),
            "marginal_activity_count": len(novel),
            "registered_concrete_technologies": concrete,
            "specific_bullet_count": detailed,
            "recency_preference_units": age_units,
            "technical_depth_units": depth_units,
            "selection_hint_only": True,
        })
        occupied.update(facets)

    return {
        "experience_facet_count": len(experience_facets),
        "skills_facet_count": len(skill_facets),
        "marginal_activity_facets": marginal_count,
        "recency_preference": recency,
        "technical_depth": depth,
        "projects": contribution_rows,
        "registered_technology_repetition_preserved": True,
        "native_score_claim": False,
    }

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
