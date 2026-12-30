"""Opt-in offline B2.28d5 joint evidence/layout search. Never selects a live fit."""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import re
from time import perf_counter

from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
from tailoring.b35_capacity_settings import campaign_capacity

VERSION = 'b228d5-native-gap-layout-campaign-v1.7-directional-restoration'
INITIAL_REQUESTS = 9
MAX_REQUESTS = 15
SPACE_REINVEST_THRESHOLD_PT = 27.0
RANK = {'none':0,'weak':1,'transferable':2,'direct':3,'full':3}
HARD = {'required','core','deal_breaker'}
# These are retrieval cues, NOT evidence labels or score rules. The native
# document scorer alone determines whether any of these suggestions earns credit.
FAMILIES = (
    ('testing', r'\b(?:test(?:ing|s)?|quality assurance|uat)\b', r'\b(?:tests?|testing|tested|verification checks|test suites?)\b'),
    ('deployment', r'\b(?:deploy\w*|build automation|configuration management|ci/cd)\b', r'\b(?:deploy\w*|builds?|ci/cd|version.control(?:led)?|containeriz\w*|image publishing)\b'),
    ('development', r'\b(?:develop\w*|implement\w*|enhanc\w*)\b.{0,80}\b(?:software|applications?|systems?)\b', r'\b(?:developed|built|implemented|created|enhanced)\b.{0,150}\b(?:application|workflow|frontend|backend|software|api|service|system)\w*\b'),
    ('maintenance', r'\b(?:maintain\w*|maintenance|improv\w*)\b', r'\b(?:maintained|improved|optimised|optimized|refactored|migrated|fixed|debugged|monitoring|observability|recovery)\b'),
    ('database', r'\b(?:database|databases|sql)\b', r'\b(?:database|postgresql|sqlite|sql|schema|rds|migrations)\b'),
)

def _key(s):
    return re.sub(r'[^\w+#]+', '', str(s).casefold())

def _id(row):
    return str(row.get('project_id') or row.get('display_title') or row.get('title') or '').strip()

def _meta(row):
    texts, metas = row.get('draft_bullets'), row.get('bullet_evidence_priorities')
    if not isinstance(texts,list) or not isinstance(metas,list) or len(texts)!=len(metas): return None
    out={}
    for i,(t,m) in enumerate(zip(texts,metas)):
        if not isinstance(t,str) or not t.strip() or t in out or not isinstance(m,dict) or m.get('bullet_text')!=t or m.get('bullet_index')!=i: return None
        out[t]=m
    return out

def _gap_hits(text, meta, requirements):
    hits=[]
    for req in requirements:
        rid=str(req.get('requirement_id') or '')
        label=str(req.get('match_label') or 'none').lower()
        imp=str(req.get('importance') or '').lower()
        if not rid or label not in ('none','weak','transferable') or imp not in HARD|{'preferred','supporting'}: continue
        from analysis_stability.b229_recognition import evaluate, evidence_requirement

        scoped = evidence_requirement(req)
        if scoped:
            hit = evaluate(scoped, text)
            if hit and RANK[hit[0]] > RANK[label]:
                hits.append({'requirement_id': rid, 'importance': imp, 'incumbent_label': label,
                             'reasons': ['scoped_activity_witness:' + hit[1]]})
            continue
        focus=' '.join(str(req.get(k) or '') for k in ('text','atomic_focus','parent_text'))
        reasons=[]
        if rid in (meta.get('supported_requirement_ids') or []): reasons.append('saved_link_to_current_gap')
        for family, q, b in FAMILIES:
            if re.search(q,focus,re.I) and re.search(b,text,re.I): reasons.append('retrieval_cue:'+family)
        if reasons: hits.append({'requirement_id':rid,'importance':imp,'incumbent_label':label,'reasons':reasons})
    return hits

def _skill_lines(skills):
    return [(str(r['category']),tuple(r['items'])) for r in skills.get('skill_lines',[])]

def _project_signature(projects):
    return [(_id(r),tuple(r['draft_bullets'])) for r in projects.get('recommended_projects',[])]

def _prefers_tied_project_evidence(reference, candidate, best):
    """Prefer strict preservation of prior claims after native and quality ties."""
    if (tuple(candidate["rank"]) != tuple(best["rank"])
            or candidate.get("requirement_deltas_from_baseline") != best.get("requirement_deltas_from_baseline")
            or json.dumps(candidate.get("retained_skills")) != json.dumps(best.get("retained_skills"))):
        return False
    if "retained_projects" not in candidate or "retained_projects" not in best:
        return False
    from tailoring.phase9f_bullet_redundancy import preserves_achievement

    def lost(projects):
        current = dict(projects)
        return {(project, text) for project, texts in reference for text in texts
                if not any(preserves_achievement(other, text) for other in current.get(project, ()))}

    return lost(candidate["retained_projects"]) < lost(best["retained_projects"])


def _signature(candidate):
    return sha256(json.dumps([_project_signature(candidate['projects']),_skill_lines(candidate['skills']),candidate['header_layout']],ensure_ascii=False).encode()).hexdigest()

def _remap(row, texts, metadata):
    out=deepcopy(row)
    out['draft_bullets']=list(texts)
    out['bullet_evidence_priorities']=[{**deepcopy(metadata[t]),'bullet_index':i,'bullet_text':t} for i,t in enumerate(texts)]
    out['protected_bullet_indexes']=[i for i,m in enumerate(out['bullet_evidence_priorities']) if m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count')]
    out['compact_bullets']=[]
    out['allocated_bullet_count']=len(texts)
    return out

def propose(source, fit, requirements, settings, *, extended=False):
    """Bounded candidate retrieval, exact saved wording only; no native credit assigned."""
    from tailoring.phase9f_bullet_redundancy import restoration_coverage

    projects=fit.get('tailored_projects_used') or {}; skills=fit.get('tailored_skills_used') or {}
    rows=projects.get('recommended_projects') or []; originals=source.get('recommended_projects') or []
    source_map={_id(r):r for r in originals}; current_meta=[_meta(r) for r in rows]
    if not rows or len(source_map)!=len(originals) or len({_id(r) for r in rows})!=len(rows) or any(not _id(r) or _id(r) not in source_map or m is None or _meta(source_map[_id(r)]) is None for r,m in zip(rows,current_meta)):
        return [], {'reason':'source_or_current_metadata_unavailable'}
    header=fit.get('project_header_layout_used') or settings.get('project_header_layout') or 'stacked'
    if header not in ('stacked','inline'): header='stacked'
    selection=skills.get('adaptive_fit_selection') or {}; locked_skills=bool(settings.get('lock_skills')) or selection.get('mode') in ('manual','legacy')
    locked_projects=bool(settings.get('lock_projects'))
    min_skills=int(settings.get('minimum_total_skills') or 0)
    ceiling=int(settings.get('max_bullets_per_project') or 30)
    coverage=Counter(rid for m in current_meta for v in m.values() for rid in (v.get('supported_requirement_ids') or []))
    # Keep every exact native witness, first bullet, and saved protected bullet.
    witnesses={str(e.get('text') or '').strip() for r in requirements if str(r.get('match_label') or 'none').lower()!='none' for e in r.get('evidence') or [] if isinstance(e,dict)}
    donors=[]; additions=[]; diag=[]; candidates=[]
    already_visible = fused_withheld = 0
    def candidate(kind,p=projects,s=skills,h=header,**details):
        c={'strategy':kind,'projects':p,'skills':s,'header_layout':h,**details}
        c['signature']=_signature(c); return c
    if not locked_projects:
        for i,(row,md) in enumerate(zip(rows,current_meta)):
            for j,(t,m) in enumerate(md.items()):
                if j==0 or len(md)<2 or t in witnesses or m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count') or any(coverage[x]<2 for x in m.get('supported_requirement_ids') or []): continue
                donors.append((float(m.get('evidence_value') or 0),-len(t),i,t))
            for t,m in _meta(source_map[_id(row)]).items():
                if t in md or any(t in other for other in current_meta):
                    already_visible += 1
                    continue
                if m.get('fusion_source_count',1) not in (None,1):
                    fused_withheld += 1
                    continue
                hits=_gap_hits(t,m,requirements)
                diag.append({'project':_id(row),'bullet':t,'gap_hits':hits,'status':'shortlisted' if hits else 'no_retrieval_signal'})
                if hits:
                    hard=sum(h['importance'] in HARD for h in hits)
                    # Prioritize specific deployment/testing cues before generic maintenance.
                    specific=sum(any(x in ('retrieval_cue:testing','retrieval_cue:deployment') for x in h['reasons']) for h in hits)
                    additions.append((-hard,-specific,-len(hits),-float(m.get('evidence_value') or 0),len(t),i,t,hits))
    donors.sort(); additions.sort(key=lambda x:x[:-1])
    def changed(i,t,donor=None):
        new=deepcopy(projects); out=new['recommended_projects']; m=deepcopy(current_meta[i]); m[t]=deepcopy(_meta(source_map[_id(rows[i])])[t]); texts=list(rows[i]['draft_bullets'])
        if donor:
            _,_,di,dt=donor
            if di==i:
                if restoration_coverage(t, texts) == "collectively_covered": return None
                texts.remove(dt)
            else: out[di]=_remap(rows[di],[x for x in rows[di]['draft_bullets'] if x!=dt],current_meta[di])
        if len(texts)>=ceiling: return None
        if restoration_coverage(t, texts):
            return None
        out[i]=_remap(rows[i],[*texts,t],m); return new
    # Diverse top additions: do not spend the entire budget on the same exact bullet.
    for *_,i,t,hits in additions[:12]:
        details={'bullet_added':t,'bullet_project':_id(rows[i]),'gap_hits':hits}
        eligible_donors=[d for d in donors if d[2]==i or len(rows[d[2]]['draft_bullets'])>2]
        eligible_donors.sort(key=lambda d:(d[2]!=i,d[0],d[1],d[2],d[3]))
        if eligible_donors:
            d=eligible_donors[0]; p=changed(i,t,d)
            if p: candidates.append(candidate('exchange_gap_bullet',p=p,bullet_removed=d[3],donor_project=_id(rows[d[2]]),**details))
        p=changed(i,t)
        if p: candidates.append(candidate('restore_gap_bullet',p=p,**details))
    # Retain the original first-stage search. In the continuation, admit a
    # bounded second donor for each addition, including another project when safe.
    alternate=[]
    if extended:
        for *_,i,t,hits in additions[:12]:
            ds=[d for d in donors if d[2]==i or len(rows[d[2]]['draft_bullets'])>2]
            ds.sort(key=lambda d:(d[2]!=i,d[0],d[1],d[2],d[3]))
            if not ds:continue
            second=next((d for d in ds[1:] if d[2]!=ds[0][2]),None) or (ds[1] if len(ds)>1 else None)
            if second:
                p=changed(i,t,second)
                if p:alternate.append(candidate('exchange_gap_bullet_alternate_donor',p=p,bullet_removed=second[3],donor_project=_id(rows[second[2]]),bullet_added=t,bullet_project=_id(rows[i]),gap_hits=hits))
    # Layout candidates preserve the standardized five-category taxonomy (no ad-hoc category merging).
    layout=[]; original_lines=skills.get('skill_lines') or []
    if not locked_projects and settings.get('project_header_layout')=='auto' and header=='stacked':
        layout.append(candidate('compact_project_headers',h='inline'))
    ranking={_key(r.get('skill')):r for r in skills.get('deterministic_skill_ranking') or [] if r.get('skill')}
    present={_key(x) for _,items in _skill_lines(skills) for x in items}
    eligible={_key(x) for x in selection.get('restoration_eligible_skill_keys') or []}
    protected={_key(x) for x in selection.get('protected_skill_keys') or []}
    skill_trials=[]
    restorable_skills = [k for k in eligible - present if k in ranking
                         and int(ranking[k].get('selection_relevance_band') or 0) >= 2 and ranking[k].get('category')]
    if not locked_skills:
        for key in sorted(restorable_skills, key=lambda k:(-float(ranking[k].get('deterministic_priority_score') or 0),k)):
            r=ranking[key]
            s=deepcopy(skills); line=next((x for x in s['skill_lines'] if x['category']==r['category']),None)
            if line is None:s['skill_lines'].append({'category':r['category'],'items':[r['skill']]})
            else:line['items'].append(r['skill'])
            skill_trials.append(candidate('restore_relevant_skill',s=s,skill_added=r['skill']));break
        # Only remove project-only skills, never explicit native witnesses or protected keys.
        lower=sorted((k for k in present & ranking.keys() if k not in protected and int(ranking[k].get('selection_relevance_band') or 0)<2 and ranking[k]['skill'] not in witnesses),key=lambda k:(float(ranking[k].get('deterministic_priority_score') or 0),k))
        if lower and len(present)>min_skills and candidates:
            k=lower[0];s=deepcopy(skills)
            for line in s['skill_lines']:line['items']=[x for x in line['items'] if _key(x)!=k]
            s['skill_lines']=[r for r in s['skill_lines'] if r['items']]
            skill_trials.append(candidate('exchange_skill_for_gap_bullet',p=candidates[0]['projects'],s=s,skill_removed=ranking[k]['skill'],gap_hits=candidates[0]['gap_hits'],bullet_added=candidates[0]['bullet_added']))
    combined=[]
    # Test joint layout + content even when all shortlisted skills are retained.
    for l in layout:
        for c in candidates[:4]:
            combined.append(candidate('joint_layout_and_gap_bullet',p=c['projects'],s=l['skills'],h=l['header_layout'],layout_operation=l['strategy'],bullet_added=c['bullet_added'],bullet_removed=c.get('bullet_removed'),gap_hits=c['gap_hits']))
    for s in skill_trials:
        if s['strategy']=='restore_relevant_skill' and candidates:
            c=candidates[0];combined.append(candidate('joint_skill_and_gap_bullet',p=c['projects'],s=s['skills'],bullet_added=c['bullet_added'],bullet_removed=c.get('bullet_removed'),gap_hits=c['gap_hits'],skill_added=s['skill_added']))
    # First wave includes evidence and combined layout, then individual layout,
    # then alternatives. A signature prevents repeat rendering across rounds.
    distinct={}; baseline=_signature(candidate('incumbent'))
    # Reserve early probes for distinct high-value gap families.
    family_first=[]
    for family in ('deployment','testing','development','maintenance','database'):
        first=next((c for c in candidates if any('retrieval_cue:'+family in hit['reasons'] for hit in c.get('gap_hits',[])) and c.get('bullet_added') not in {x.get('bullet_added') for x in family_first}),None)
        if first:family_first.append(first)
    # Keep the testing family from being crowded out by broad multi-gap cues.
    for family in ('testing','deployment'):
        found=next((a for a in additions if any('retrieval_cue:'+family in h['reasons'] for h in a[-1])),None)
        if found and not any(c.get('bullet_added')==found[-2] for c in candidates):
            *_,i,t,hits=found
            d=next((x for x in donors if x[2]==i),None); p=changed(i,t,d)
            if p:family_first.append(candidate('exchange_gap_bullet' if d else 'restore_gap_bullet',p=p,bullet_added=t,bullet_removed=d[3] if d else None,bullet_project=_id(rows[i]),gap_hits=hits))
    ordered = [*family_first[:2], *combined[:1], *layout, *family_first[2:], *skill_trials, *candidates, *combined]
    baseline_duplicates = sum(c['signature'] == baseline for c in ordered)
    for c in ordered:
        if c['signature'] != baseline:
            distinct.setdefault(c['signature'], c)
    repeated = len(ordered) - len(distinct) - baseline_duplicates
    cap=48
    if extended:
        cap=64
        # Reserve room for alternate donors even when the original pool is full.
        distinct=dict(list(distinct.items())[:48])
        for c in alternate:distinct.setdefault(c['signature'],c)
    return list(distinct.values())[:cap], {
        'missed_bullets': diag, 'donor_count': len(donors), 'shortlisted_additions': len(additions),
        'candidate_count': len(distinct), 'candidate_pool_cap': cap, 'alternate_donor_count': len(alternate),
        'source_bullet_count': sum(len(row['draft_bullets']) for row in originals),
        'already_visible_source_bullets': already_visible, 'fused_source_bullets_withheld': fused_withheld,
        'bullet_addition_limit': 12, 'pre_dedup_candidate_entries': len(ordered),
        'incumbent_signature_duplicates': baseline_duplicates, 'repeated_candidate_entries': repeated,
        'candidate_families': dict(Counter(c['strategy'] for c in distinct.values())),
        'ranked_skill_count': len(ranking), 'eligible_skill_count': len(eligible),
        'present_skill_count': len(present), 'restorable_ranked_skills': len(restorable_skills),
        'proposed_skill_trials': len(skill_trials), 'project_substitution_generated': False,
        'retrieval_is_not_native_credit': True,
    }


def _geometry(fit):
    g=(fit.get('layout_geometry') or {}).get('pages') or []
    if len(g)!=1:return None
    p=g[0]
    if any(k not in p for k in ('unused_bottom_body_pt','text_above_body_pt','text_below_body_pt')):return None
    if float(p['text_above_body_pt'])>1 or float(p['text_below_body_pt'])>1:return None
    return float(p['unused_bottom_body_pt'])


def _bullet_count(f):
    return sum(len(ts) for _,ts in _project_signature(f.get('tailored_projects_used') or {}))


def _continuation_wave(pending, free_pt, size):
    """Reserve distinct additions for recovered space; estimates never certify fit."""
    chosen=[]
    def pick(group):
        for c in group:
            if c in chosen:continue
            if c.get('bullet_added') and c['bullet_added'] in {x.get('bullet_added') for x in chosen}:continue
            chosen.append(c);return
    if free_pt>=SPACE_REINVEST_THRESHOLD_PT:
        additions=[c for c in pending if c['strategy']=='restore_gap_bullet']
        pick([c for c in additions if any('retrieval_cue:testing' in h.get('reasons',[]) for h in c.get('gap_hits',[]))])
        pick(additions)
    pick([c for c in pending if c['strategy']=='exchange_gap_bullet_alternate_donor'])
    while len(chosen)<size:
        n=len(chosen);pick(pending)
        if len(chosen)==n:break
    for c in pending:
        if len(chosen)>=size:break
        if c not in chosen:chosen.append(c)
    return chosen[:size]


def _requirement_deltas(before,after):
    out=[]
    for rid,a in before['requirements'].items():
        b=after['requirements'][rid]
        if (a['label'],a['strength'])!=(b['label'],b['strength']):
            out.append({'requirement_id':rid,'importance':a['importance'],'before_label':a['label'],'after_label':b['label'],'before_strength':a['strength'],'after_strength':b['strength']})
    return out


@campaign_capacity
def review(*,source_projects,incumbent_fit,render,verify,bonus,settings,limit=MAX_REQUESTS):
    """Review bounded candidates while the live adapter owns exact adoption.

    Historical shortlist settings keep the original rounds and stop policy.
    Complete screening can also use verified neutral layout frontiers.
    """
    from tailoring.b228_base_preservation import compare_native_evidence, compare_phase8_to_base
    from tailoring.phase9f_v361_approval_floor import assess_phase9f_approval_floor
    from tailoring.portfolio_quality_v312b14 import _docx_authority, _score_receipt
    from resume_builder.docx_projects_skills_replacer import count_pdf_pages
    from docx import Document
    complete = settings.get("joint_screening_mode") == "complete"
    final_density = complete and settings.get("final_density_restoration") is True
    full_pool = complete and (settings.get("adaptive_skills_mode") == "full_pool_optimized" or final_density)
    if full_pool:
        from tailoring.adaptive_skill_selection_v2 import full_pool_skill_identity
        from tailoring.phase9f_bullet_redundancy import repeated_achievements
    automatic_consolidation = full_pool and (settings.get("allow_bullet_fusion") is True or final_density)
    if automatic_consolidation:
        from tailoring.optimizer_consolidation_b234 import consolidation_credit, reintroduced_sources
        from tailoring.canonical_achievement_b235 import conflict_set, introduced_conflicts
        from tailoring.project_narrative_b236 import quality as narrative_quality, reintroduced as narrative_reintroduced
        from tailoring.project_narrative_b239b import quality as general_quality, reintroduced as general_reintroduced, PROOF as GENERAL_PROOF, literal_credit, component_floors, overlap_regression, specific_integration_credit
    started = perf_counter()
    if complete:
        from tailoring.b228h_candidate_search import VERSION as complete_version, propose_complete, signature
        from tailoring.technology_first_skill_admission import VERSION as admission_policy_version
        from tailoring.b35_joint_skill_admission import assess_verified_additions

        admission_checkpoint_version = complete_version + ":" + admission_policy_version

        limit = max(1, min(int(limit), 200))
        initial = max(1, min(int(settings.get("joint_initial_render_limit", limit)), limit))
        elapsed_limit = float(settings.get("joint_elapsed_limit_seconds", 240))
    else:
        limit = max(1, min(int(limit), MAX_REQUESTS))
        initial = min(INITIAL_REQUESTS, limit)
    receipt={'version':complete_version if complete else VERSION,'status':'hold_incumbent','render_request_limit':limit,'initial_request_limit':initial,'probes':[],'rounds':[],'best_feasible':None,'review_only':True,'scorer_modified':False}
    if full_pool:
        from tailoring.portfolio_quality_v311 import SCORING_WEIGHTS, VERSION as portfolio_score_version, WEIGHT_CALIBRATION
        receipt['b2550_project_selection_scoring'] = {
            'version': portfolio_score_version,
            'weights': dict(SCORING_WEIGHTS),
            'weight_calibration': WEIGHT_CALIBRATION,
            'rank_position': 'final portfolio tie-break after native and established quality safeguards',
            'uses_native_candidate_geometry': True,
            'native_scores_changed': False,
        }
    if complete:
        receipt.update(screening_mode="complete", elapsed_limit_seconds=elapsed_limit,
                       cheap_evaluation_count=0, constructed_candidate_count=0, actual_renders=0,
                       native_verifications=0, candidate_cache_hits=0, render_cache_hits=0,
                       render_cache_measurement_available=True,
                       screening_seconds=0.0, render_seconds=0.0, verification_seconds=0.0,
                       incumbent_verification_seconds=0.0, incumbent_ranking_seconds=0.0,
                       candidate_selection_seconds=0.0,
                       overlap_screen_seconds=0.0,
                       candidate_evaluation_seconds=0.0, queue_maintenance_seconds=0.0,
                       checkpoint_payload_seconds=0.0, construction_timing={})
    budget = settings.get("joint_execution_budget") if complete else None
    control = budget.control if budget is not None else FitExecutionControl(
        deadline=started + elapsed_limit if complete else None,
        cancel_requested=settings.get("cancel_requested"),
    )

    def interruption_reason(exc):
        if (budget is not None and exc.reason == "elapsed_time_budget_exhausted"
                and budget.remaining() > 0 and control.deadline < budget.control.deadline):
            return "restoration_time_reserved"
        return exc.reason

    def admit(stage):
        nonlocal control
        if budget is None:
            return True
        restoration_eligible = bool(settings.get("joint_restoration_available") and
            (receipt.get("best_feasible") or incumbent_fit.get("page_density_mode") != settings.get("page_density_mode")))
        reserved = budget.reserve(restoration_eligible)
        if budget.admit(stage, reserve_restoration=reserved):
            control = FitExecutionControl(budget.control.deadline - budget.reservation,
                                          budget.control.cancel_requested)
            return True
        receipt["stop_reason"] = "restoration_time_reserved" if reserved else "insufficient_operation_time"
        return False

    def bound(f):
        control.check()
        authority_ok=bool(_docx_authority(f))
        pages=count_pdf_pages(f['pdf_path'])
        if not authority_ok or pages!=1:
            receipt.setdefault('document_gate_diagnostics',[]).append({'docx_authority_ok':authority_ok,'pdf_pages':pages,'header_layout_used':f.get('project_header_layout_used'),'fit_status':f.get('fit_status'),'docx_path':str(f.get('docx_path') or ''),'pdf_path':str(f.get('pdf_path') or '')})
            raise ValueError('native_document_authority_failed')
        if _geometry(f) is None:raise ValueError('native_geometry_unavailable_or_outside_body')
        doc=Path(f['docx_path']);digest=sha256(doc.read_bytes()).hexdigest()
        if complete:
            receipt['native_verifications'] += 1
        control.check()
        v = verify(f, control=control) if settings.get("joint_controlled_verify") else verify(f)
        s = _score_receipt(v)
        control.check()
        uniqueness = v.get('b249d_uniqueness') or {}
        if f is not incumbent_fit:
            if uniqueness.get('status') == 'confirmed_duplicates':
                raise ValueError('candidate_repeats_project_achievement')
            from tailoring.technology_display import enforce_display_uniqueness

            if enforce_display_uniqueness(f):
                display = v.get("technology_display_audit") or {}
                if uniqueness.get("status") != "checked" or uniqueness.get("document_sha256") != digest:
                    raise ValueError("candidate_achievement_audit_not_verified")
                if (display.get("document_sha256") != digest or display.get("duplicates")
                        or display.get("skills_outside_selected_payload")
                        or display.get("selected_skills_missing_from_document")):
                    raise ValueError("candidate_skill_readback_not_verified")
        if not s or (v.get('document_analysis') or {}).get('final_document_sha256')!=digest:
            raise ValueError('phase8_identity_or_claim_gate')
        if s['claim_review_required_count'] != 0:
            raise ValueError('candidate_claim_review_required' if complete else 'phase8_identity_or_claim_gate')
        control.check()
        b=bonus(v,f)
        control.check()
        if b.get('status')!='verified' or b.get('after_docx_sha256')!=digest:
            receipt.setdefault('bonus_gate_diagnostics',[]).append({
                'status': b.get('status'), 'reason': b.get('reason') or b.get('message'),
                'expected_docx_sha256': digest, 'receipt_docx_sha256': b.get('after_docx_sha256'),
                'has_starting_document_contract': bool(v.get('starting_document_contract')),
                'has_selected_base_bonus_binding': bool(v.get('selected_base_bonus_binding')),
            })
            raise ValueError('native_bonus_identity_unavailable')
        lines=[cat+': '+', '.join(items) for cat,items in _skill_lines(f.get('tailored_skills_used') or {})]
        actual=Counter(p.text.strip() for p in Document(str(doc)).paragraphs)
        if any(actual[t]!=1 for t in lines):raise ValueError('skills_readback_failed')
        return v,s,b,digest
    from tailoring.phase9f_native_bonus_v312b220 import preserves_native_bonus as bonus_safe

    def portfolio_score_detail(fit):
        if not full_pool or not isinstance(fit, dict):
            return None
        try:
            from tailoring.portfolio_quality_v311 import explain_candidate_portfolio
            quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
            return explain_candidate_portfolio(
                fit.get('tailored_projects_used') or {}, resume_profile=quality_profile,
                skills=fit.get('tailored_skills_used') or {},
                analysis=basev['after_stable_analysis'],
                native_fit=fit,
            )
        except Exception as exc:
            return {'status':'unavailable', 'reason':f'{type(exc).__name__}:{exc}',
                    'native_job_match_changed':False,
                    'native_core_or_evidence_score_changed':False}

    def rank(s, fit, density_skill_quality=(), portfolio_breakdown=None):
        rows = s['requirements'].values()
        hard = sum(RANK.get(r['label'], -1) * 10 + r['strength'] for r in rows if r['importance'] in HARD)
        other = sum(RANK.get(r['label'], -1) * 10 + r['strength']
                    for r in rows if r['importance'] in {'preferred', 'supporting'})
        rank = (s['score'], hard, other)
        if full_pool and automatic_consolidation:
            from tailoring.unified_content_quality_b243 import quality as shared_quality
            quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
            shared = shared_quality(fit['tailored_projects_used'], fit['tailored_skills_used'],
                                    basev['after_stable_analysis'], resume_profile=quality_profile)
            # Supported breadth remains diagnostic. Eligibility and tie-breaks
            # need distinct relevant evidence, project quality or native gains.
            rank += shared[:5] + shared[6:]
        if full_pool:
            duplicates = sum(len(repeated_achievements(texts))
                             for _, texts in _project_signature(fit['tailored_projects_used']))
            skill_identities = [full_pool_skill_identity(label)
                                for _, labels in _skill_lines(fit['tailored_skills_used']) for label in labels]
            unique_skills = set(skill_identities)
            if automatic_consolidation:
                # Repeated activities are the primary narrative risk, even
                # when exact-duplicate or canonical-covered counts are zero.
                rank += (general_quality(fit['tailored_projects_used'])[0],)
                # Only a bound, native-verified fit reaches rank(). The same
                # canonical scope is used for every candidate in this campaign.
                from tailoring.space_aware_marginal_b239g1 import scope as marginal_scope, quality as marginal_quality
                rank += marginal_quality(fit['tailored_projects_used'], marginal_scope(basev['after_stable_analysis']))
                # Shared content quality is ranked once, before legacy tie-breaks.
            rank += (-duplicates,)
            if automatic_consolidation:
                # Reward a retained, reproducible consolidation decision, not
                # an arbitrary deletion of a bullet that shares JD keywords.
                rank += (-len(conflict_set(fit['tailored_projects_used'])), consolidation_credit(fit['tailored_projects_used']),)
            if automatic_consolidation:
                # Lead/detail redundancy is a quality priority, ahead of
                # adding more skills, but after all native evidence floors.
                rank += (narrative_quality(fit['tailored_projects_used'])[1],)
                # Quality is compared from exact rendered content, after native
                # scores and retained known consolidation credit. Shared terms
                # alone do not decrease this rank.
                rank += (literal_credit(fit['tailored_projects_used']),) + general_quality(fit['tailored_projects_used'])[:5]
            if automatic_consolidation:
                rank += (specific_integration_credit(fit['tailored_projects_used']),)
            rank += (-(len(skill_identities) - len(unique_skills)),)
            if automatic_consolidation:
                rank += narrative_quality(fit['tailored_projects_used'])
        if full_pool:
            breakdown = portfolio_breakdown if portfolio_breakdown is not None else portfolio_score_detail(fit)
            if isinstance(breakdown, dict) and breakdown.get('weighted_score') is not None:
                rank += (float(breakdown['weighted_score']),)
        return (*rank, density_skill_quality) if final_density else rank
    incumbent_started = perf_counter()
    try:
        basev,bases,baseb,basehash=bound(incumbent_fit)
        control.check()
    except FitInterrupted as exc:
        receipt.update(stop_reason=interruption_reason(exc), elapsed_seconds=round(perf_counter()-started, 3),
                       render_requests_used=0)
        return receipt
    except Exception as exc:
        receipt['stop_reason'] = 'verification_or_artifact_integrity_failure' if complete else 'incumbent_gate:'+str(exc)
        receipt["incumbent_gate_detail"] = str(exc)
        return receipt
    finally:
        if complete:
            receipt["incumbent_verification_seconds"] = perf_counter() - incumbent_started
            if budget is not None:
                budget.observe("incumbent_verification", receipt["incumbent_verification_seconds"])
    incumbent_rank_started = perf_counter()
    current=incumbent_fit;cv,cs,cb=basev,bases,baseb;seen=set();stagnant=0;best_rank=rank(cs, incumbent_fit)
    receipt['incumbent_rank']=best_rank
    density_credits = {}
    if full_pool and automatic_consolidation:
        from tailoring.unified_content_quality_b243 import audit as content_audit
        quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
        receipt['b243_incumbent_content_audit'] = content_audit(
            incumbent_fit['tailored_projects_used'],incumbent_fit['tailored_skills_used'],
            basev['after_stable_analysis'],resume_profile=quality_profile)
    from tailoring.b35_space_ledger import snapshot, extend, summarize, resume_path
    space_initial = space_current = snapshot(incumbent_fit, basehash)
    space_path = []
    receipt['incumbent_docx_sha256']=basehash
    receipt['normal_fit_vs_selected_base'] = compare_phase8_to_base(basev)
    receipt['incumbent_search_eligible'] = True
    if complete:
        receipt["incumbent_ranking_seconds"] = perf_counter() - incumbent_rank_started
    pending_complete = {}
    queue_root_signature = signature(incumbent_fit['tailored_projects_used'], incumbent_fit['tailored_skills_used'],
                                     incumbent_fit.get('project_header_layout_used')) if complete else None
    checkpoint = settings.get("joint_checkpoint") if complete else None
    checkpoint_before = checkpoint.diagnostics() if checkpoint is not None else {}
    saved_search = {}
    conclusive = {}
    promising_revisits = {}
    try:
        control.check()
    except FitInterrupted as exc:
        receipt.update(stop_reason=interruption_reason(exc), elapsed_seconds=round(perf_counter()-started, 3),
                       render_requests_used=0)
        return receipt
    if checkpoint is not None:
        from tailoring.optimizer_search_checkpoint import CONCLUSIVE_REJECTIONS

        stored = checkpoint.load()
        queue_started = perf_counter()
        saved_search = stored.get("search") or {}
        # Older search queues and verdicts predate visible admission. A render
        # cache may still be reused, but selection must be screened anew.
        if (not isinstance(saved_search, dict)
                or saved_search.get("visible_admission_search_version") != admission_checkpoint_version):
            receipt["b35c2_incompatible_checkpoint_ignored"] = bool(stored)
            stored, saved_search = {}, {}
        # A malformed or partially written queue is a cache miss, never a search result.
        def valid_move(item):
            return (isinstance(item, dict) and isinstance(item.get("signature"), str)
                    and isinstance(item.get("projects"), dict) and isinstance(item.get("skills"), dict)
                    and isinstance(item.get("header_layout"), str) and isinstance(item.get("strategy"), str))
        saved_pending = saved_search.get("pending", [])
        if (not isinstance(saved_pending, list) or any(not valid_move(item) for item in saved_pending)
                or any(saved_search.get(key) is not None and not valid_move(saved_search[key]) for key in ("best", "frontier"))):
            saved_search = {}
            checkpoint.record_error("load", "invalid_queue_shape")
        conclusive = {
            key: value for key, value in stored.items()
            if key != "search" and isinstance(value, dict) and value.get("conclusive") is True
            and value.get("visible_admission_search_version") == admission_checkpoint_version
        }
        pending_complete = {
            candidate["signature"]: candidate for candidate in saved_search.get("pending", [])
            if isinstance(candidate, dict) and isinstance(candidate.get("signature"), str)
            and candidate["signature"] not in conclusive
        }
        # Reverify promising layouts against the current generation rather than
        # copying any historical verdict or approval status.
        revisit = {
            item["signature"]: item for item in (saved_search.get("best"), saved_search.get("frontier"))
            if isinstance(item, dict) and isinstance(item.get("signature"), str) and item["signature"] not in conclusive
        }
        # The checkpoint key binds the exact source pool, fit policy, incumbent
        # slate and renderer. Recheck the stored complete-slate signature before
        # retaining a promising move that a root re-screen cannot reconstruct.
        for key, item in revisit.items():
            try:
                if signature(item["projects"], item["skills"], item["header_layout"]) == key:
                    promising_revisits[key] = item
            except (KeyError, TypeError, ValueError):
                pass
            if key not in promising_revisits:
                pending_complete.pop(key, None)
        pending_complete = {**promising_revisits, **pending_complete}
        receipt["checkpoint_revisit"] = {"restored": len(revisit),
            "revalidated": len(promising_revisits), "rejected": len(revisit) - len(promising_revisits),
            "revisited": 0, "pending_restored": len(saved_search.get("pending", []))}
        receipt["queue_maintenance_seconds"] += perf_counter() - queue_started
        receipt.update(
            checkpoint_restored=bool(stored), persisted_candidates_reused=len(conclusive),
            overflow_candidates_avoided=sum(item.get("reason") == "native_overflow" for item in conclusive.values()),
        )
    checkpoint_best = saved_search.get("best")
    checkpoint_frontier = saved_search.get("frontier")
    saved_paths = saved_search.get("space_paths")
    saved_paths = saved_paths if isinstance(saved_paths, dict) else {}
    checkpoint_paths = {key: saved_paths.get(key) for key in ("best", "frontier")}

    def candidate_space_path(target, candidate, kind):
        fallback = extend(space_path, space_current, target, candidate['strategy'], kind)
        for key in ("best", "frontier"):
            move = saved_search.get(key) or {}
            if move.get("signature") == candidate['signature']:
                restored = resume_path(saved_paths.get(key), space_initial, target, fallback)
                if restored is not fallback:
                    receipt["b35_checkpoint_space_path_reverified"] = True
                    return restored
        return fallback

    def save_search():
        if checkpoint is not None:
            payload_started = perf_counter()
            payload = {
                "pending": list({**pending_complete, **retryable}.values()), "best": checkpoint_best,
                "frontier": checkpoint_frontier, "space_paths": checkpoint_paths, "stop_reason": receipt.get("stop_reason"),
                "visible_admission_search_version": admission_checkpoint_version,
                "pending_root_signature": queue_root_signature,
            }
            receipt["checkpoint_payload_seconds"] += perf_counter() - payload_started
            persistence_started = perf_counter()
            checkpoint.save("search", payload)
            if budget is not None:
                budget.observe("checkpoint", perf_counter() - persistence_started)
    last_frontier = current if (saved_search.get("pending_root_signature") == queue_root_signature and
        (saved_search.get("pending") or saved_search.get("stop_reason") in
         {"candidate_space_exhausted", "no_promising_candidates"})) else None
    evaluated = {}
    retryable = {}
    if complete and (settings.get("joint_source_pool") or {}).get("base_sha256") != baseb.get("before_docx_sha256"):
        receipt["stop_reason"] = "verification_or_artifact_integrity_failure"
        return receipt
    while len(receipt['probes'])<limit:
        try:
            control.check()
        except FitInterrupted as exc:
            receipt["stop_reason"] = interruption_reason(exc)
            break
        extended=len(receipt['probes'])>=(initial if complete else INITIAL_REQUESTS)
        if not complete and extended and best_rank<=tuple(receipt['incumbent_rank']):
            receipt['stop_reason']='initial_search_no_verified_improvement';break
        size = min(3, limit - len(receipt["probes"]))
        if complete and not extended:
            size = min(size, initial - len(receipt["probes"]))
        if complete:
            diagnostic = {}
            if current is not last_frontier:
                try:
                    screening_admitted = admit("screening")
                    if not screening_admitted:
                        if not promising_revisits or not admit("native_trial"):
                            break
                        receipt.pop("stop_reason", None)
                        pending_complete = dict(promising_revisits)
                        receipt["checkpoint_revisit"]["screening_deferred_for_revisit"] = True
                except FitInterrupted as exc:
                    receipt["stop_reason"] = interruption_reason(exc)
                    break
                if screening_admitted:
                    screening_started = perf_counter()
                    from tailoring.b35_screening_profile import screening_profile
                    try:
                        with screening_profile(receipt):
                            proposals, diagnostic = propose_complete(
                                settings["joint_source_pool"], source_projects, current, cv["after_stable_analysis"],
                                basev["selected_base_analysis"]["stable_analysis"], settings, control=control)
                            control.check()
                    except FitInterrupted as exc:
                        receipt["stop_reason"] = interruption_reason(exc)
                        break
                    finally:
                        receipt["screening_seconds"] += perf_counter() - screening_started
                        if budget is not None and not receipt.get("stop_reason"):
                            budget.observe("screening", perf_counter() - screening_started)
                    last_frontier = current
                    queue_root_signature = signature(current["tailored_projects_used"], current["tailored_skills_used"], current.get("project_header_layout_used"))
                    for key, value in diagnostic.get("search_timing", {}).items():
                        receipt["construction_timing"][key] = receipt["construction_timing"].get(key, 0) + value
                    receipt["constructed_candidate_count"] += diagnostic["constructed_candidate_count"]
                    receipt["cheap_evaluation_count"] += diagnostic["cheap_evaluation_count"]
                    receipt.setdefault("initial_pool", diagnostic)
                    if "b35_literal_fusion_counts" in diagnostic:
                        receipt.setdefault("b35_literal_fusion_screenings", []).append({
                            "frontier_signature": queue_root_signature,
                            "counts": diagnostic["b35_literal_fusion_counts"],
                        })
                    if final_density:
                        receipt["density_frontiers_screened"] = receipt.get("density_frontiers_screened", 0) + 1
                        receipt["last_density_frontier_docx_sha256"] = (
                            cv.get("document_analysis") or {}
                        ).get("final_document_sha256")
                    # Reuse exact verdicts. Proposals from an older slate cannot
                    # be applied as edits to a newly verified frontier.
                    queue_started = perf_counter()
                    unseen = {}
                    for candidate in proposals:
                        key = candidate["signature"]
                        if key in evaluated or key in conclusive:
                            receipt["candidate_cache_hits"] += 1
                        else:
                            unseen[key] = candidate
                    # Retain only exact compatible promising checkpoint slates;
                    # ordinary pending edits still belong to their original frontier.
                    pending_complete = {**promising_revisits, **unseen}
                    receipt["queue_maintenance_seconds"] += perf_counter() - queue_started
                    save_search()
            try:
                control.check()
            except FitInterrupted as exc:
                receipt["stop_reason"] = interruption_reason(exc)
                break
            selection_started = perf_counter()
            if automatic_consolidation:
                overlap_started = perf_counter()
                stale = [key for key,c in pending_complete.items() if not c.get('gap_hits') and overlap_regression(current['tailored_projects_used'],c['projects'])]
                for key in stale:
                    pending_complete.pop(key)
                    if promising_revisits.pop(key, None) is not None:
                        receipt["checkpoint_revisit"]["rejected"] += 1
                receipt['b239b1_stale_overlap_candidates_skipped'] = receipt.get('b239b1_stale_overlap_candidates_skipped',0)+len(stale)
                receipt["overlap_screen_seconds"] += perf_counter() - overlap_started
            pending = list(pending_complete.values())
            cost_deferred = False
            if final_density:
                def exceeds(candidate):
                    return (candidate.get('density_cost_hint') or {}).get('affordability') == 'exceeds_measured_slack'

                def cost_family(candidate):
                    return 'project_evidence' if candidate.get('bullet_added') else candidate.get('strategy')

                previous_overflows = [probe for probe in receipt['probes']
                    if probe.get('reason') == 'native_overflow' and probe.get('density_frontier_signature') == queue_root_signature
                    and exceeds(probe)]
                affordable = [candidate for candidate in pending if not exceeds(candidate)]
                expensive = [candidate for candidate in pending if exceeds(candidate) and not any(
                    cost_family(candidate) == cost_family(probe) and candidate['header_layout'] == probe['header_layout']
                    and candidate['density_cost_hint']['estimated_cost_pt'] >= probe['density_cost_hint']['estimated_cost_pt']
                    for probe in previous_overflows)]
                # Preserve one exploratory native trial when estimates are
                # pessimistic. A measured overflow defers comparable or
                # costlier shapes on the same verified frontier only.
                allowed = affordable or sorted(expensive, key=lambda c: c['density_cost_hint']['estimated_cost_pt'])[:1]
                if len(allowed) < len(pending):
                    allowed_keys = {c['signature'] for c in allowed}
                    deferred = {c['signature'] for c in pending if c['signature'] not in allowed_keys}
                    earlier = set(receipt.get('density_cost_deferred_signatures', []))
                    receipt['density_cost_deferred_signatures'] = sorted(earlier | deferred)
                cost_deferred = bool(pending and not allowed)
                pending = allowed
            from tailoring.candidate_quality_b241b_b239g import pick_wave
            wave = pick_wave(pending, size, receipt["probes"], cv["after_stable_analysis"],
                             current_projects=current["tailored_projects_used"] if automatic_consolidation else None)
            receipt["candidate_selection_policy"] = "b2431-marginal-utility-refinement-v1" if automatic_consolidation else "b241b-b239g-candidate-quality-v1"
            if not final_density:
                from tailoring.b228h_candidate_search import reconsideration_probes
                reserved = reconsideration_probes(pending, current, source_projects,
                                                  cv["after_stable_analysis"], settings, receipt["probes"], size)
                if reserved:
                    reserved_keys = {move["signature"] for move in reserved}
                    wave = (reserved + [move for move in wave if move["signature"] not in reserved_keys])[:size]
                    receipt["candidate_selection_policy"] = "b3-underfilled-portfolio-reconsideration-v1"
            if final_density:
                families = ("restore_distinct_achievement", "restore_inline_skill",
                            "restore_achievement_and_inline_skills", "restore_inline_skill_pack",
                            "restore_compaction_and_achievement", "restore_compaction_and_inline_skill",
                            "restore_vertical_skill")
                attempts = Counter(probe["strategy"] for probe in receipt["probes"])
                reserved = []
                for strategy in sorted(families, key=lambda value: attempts[value]):
                    candidate = next((move for move in pending if move["strategy"] == strategy), None)
                    if candidate:
                        reserved.append(candidate)
                wave = (reserved + [move for move in wave if move not in reserved])[:size]
                receipt["candidate_selection_policy"] = "b35-measured-cost-additive-restoration-lanes"
            if promising_revisits:
                saved_move = next((move for move in pending if move["signature"] in promising_revisits), None)
                if saved_move:
                    wave = ([saved_move] + [move for move in wave if move["signature"] != saved_move["signature"]])[:size]
            receipt["candidate_selection_seconds"] += perf_counter() - selection_started
            callback = settings.get("joint_search_progress")
            if callback and diagnostic:
                callback(f'Joint optimization: screened {diagnostic["counts"]["skills"]["total"]} skills and '
                         f'{diagnostic["counts"]["bullets"]["total"]} bullets. '
                         f'{len(pending)} distinct candidates queued, {len(evaluated)} evaluated.')
        else:
            reqs=cv['after_stable_analysis']['canonical_requirements']; proposals,diagnostic=propose(source_projects,current,reqs,settings,extended=extended)
            pending=[c for c in proposals if c['signature'] not in seen]
            wave=_continuation_wave(pending,_geometry(current),size) if extended else pending[:size]
        receipt['rounds'].append({'index':len(receipt['rounds'])+1,'stage':'space_reinvestment' if extended else 'initial_search',
            'diagnostic':({key: value for key, value in diagnostic.items() if key not in {"skills", "bullets", "projects"}} if complete else diagnostic),
            'unseen_candidates':len(pending),'incumbent_free_pt':_geometry(current),'selected_strategies':[c['strategy'] for c in wave]})
        if complete:
            receipt['rounds'][-1]['portfolio_reconsideration_candidates'] = [
                {"signature": c["signature"], "project": c["project_added"]}
                for c in wave if c.get("portfolio_reconsideration")]
        if not wave:
            receipt["stop_reason"] = ('native_cost_estimates_deferred' if complete and final_density and cost_deferred
                                      else ("candidate_space_exhausted" if evaluated else "no_promising_candidates")
                                      if complete else "no_unseen_eligible_candidates")
            break
        winner = neutral = None
        winner_space = neutral_space = None
        for c in wave:
            try:
                control.check()
                if not admit("native_trial"):
                    break
            except FitInterrupted as exc:
                receipt["stop_reason"] = interruption_reason(exc)
                break
            probe_started = perf_counter()
            probe_render_seconds = probe_verification_seconds = 0.0
            seen.add(c['signature']);p={k:v for k,v in c.items() if k not in ('projects','skills')};receipt['probes'].append(p)
            if final_density:
                p['density_frontier_signature'] = queue_root_signature
            if complete:
                pending_complete.pop(c["signature"])
                if promising_revisits.pop(c["signature"], None) is not None:
                    receipt["checkpoint_revisit"]["revisited"] += 1
                evaluated[c["signature"]] = p
            try:
                if automatic_consolidation and (reintroduced_sources(c['projects']) or general_reintroduced(c['projects']) or introduced_conflicts(current['tailored_projects_used'], c['projects'])):
                    raise ValueError('consolidated_source_reintroduced')
                render_started = perf_counter()
                try:
                    control.check()
                    if settings.get("joint_controlled_render"):
                        f = render(c['projects'], c['skills'], c['header_layout'], control=control)
                    else:
                        f = render(c['projects'], c['skills'], c['header_layout'])
                    control.check()
                    if f.get("fit_status") == "verification_failed":
                        raise ValueError("renderer_timeout" if f.get("libreoffice_timeout_count") else "renderer_failure")
                finally:
                    probe_render_seconds = perf_counter() - render_started
                    if complete:
                        receipt["render_seconds"] += probe_render_seconds
                if complete:
                    for target, metric in (("actual_renders", "candidate_states_rendered"),
                                           ("render_cache_hits", "render_cache_hits")):
                        if type(f.get(metric)) is int:
                            receipt[target] += f[metric]
                        else:
                            receipt["render_cache_measurement_available"] = False
                    p["rendered_docx_sha256"] = sha256(Path(f["docx_path"]).read_bytes()).hexdigest()
                    p["pages"] = count_pdf_pages(f["pdf_path"])
                    if (p['pages'] or 0) > 1:
                        receipt.setdefault('document_gate_diagnostics', []).append({
                            'docx_authority_ok': bool(_docx_authority(f)), 'pdf_pages': p['pages'],
                            'header_layout_used': f.get('project_header_layout_used'), 'fit_status': f.get('fit_status'),
                            'docx_path': str(f.get('docx_path') or ''), 'pdf_path': str(f.get('pdf_path') or '')})
                        raise ValueError('native_overflow')
                verification_started = perf_counter()
                try:
                    v,s,b,digest=bound(f)
                finally:
                    probe_verification_seconds = perf_counter() - verification_started
                    if complete:
                        receipt["verification_seconds"] += probe_verification_seconds
                if complete and any(v.get(key) != basev.get(key) for key in ("application_id", "generation_id")):
                    raise ValueError("live_phase8_document_identity_failed")
                if _project_signature(f.get('tailored_projects_used') or {})!=_project_signature(c['projects']) or _skill_lines(f.get('tailored_skills_used') or {})!=_skill_lines(c['skills']):raise ValueError('requested_candidate_not_exactly_retained')
                if f.get('project_header_layout_used')!=c['header_layout']:raise ValueError('requested_header_not_retained')
                if complete:
                    control.check()
                    decisions = assess_verified_additions(
                        settings["joint_source_pool"], incumbent_fit, f,
                        v["after_stable_analysis"], settings,
                    )
                    control.check()
                    if decisions:
                        p["b35c2_verified_skill_admission"] = {
                            "document_sha256": digest, "decisions": decisions,
                            "policy_version": admission_policy_version,
                        }
                    if any(not decision["eligible"] for decision in decisions):
                        raise ValueError("candidate_visible_skill_admission_failed")
                if automatic_consolidation:
                    if (reintroduced_sources(f['tailored_projects_used']) or narrative_reintroduced(f['tailored_projects_used']) or general_reintroduced(f['tailored_projects_used']) or introduced_conflicts(current['tailored_projects_used'], f['tailored_projects_used'])):
                        raise ValueError('consolidated_source_reintroduced')
                    p['b235_canonical_overlap_count'] = len(conflict_set(f['tailored_projects_used']))
                    proposed_credit = consolidation_credit(c['projects'])
                    actual_credit = consolidation_credit(f['tailored_projects_used'])
                    if c.get('b234_consolidation') and (not proposed_credit or actual_credit != proposed_credit):
                        raise ValueError('consolidation_provenance_not_retained')
                    p['b234_retained_consolidation_count'] = actual_credit
                    p['b239b_actual_quality'] = general_quality(f['tailored_projects_used'])
                    if c.get('b239b_method') or c.get('b234_consolidation') or c.get('narrative_method'):
                        from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
                        actual_rows, actual_hash = read_fitted_projects(f, Path(f['docx_path']).read_bytes())
                        if actual_hash != digest:
                            raise ValueError('b239b_docx_quality_readback_identity_failed')
                        from tailoring.project_narrative_b236 import PROOF as PRIOR_NARRATIVE_PROOF
                        proposed_proofs = [(r.get(GENERAL_PROOF, []), r.get(PRIOR_NARRATIVE_PROOF, [])) for r in c['projects']['recommended_projects']]
                        actual_proofs = [(r.get(GENERAL_PROOF, []), r.get(PRIOR_NARRATIVE_PROOF, [])) for r in f['tailored_projects_used']['recommended_projects']]
                        if proposed_proofs != actual_proofs:
                            raise ValueError('b239b_narrative_provenance_not_retained')
                        p['b239b_exact_document_quality_verified'] = True
                after = v['after_stable_analysis']
                normal = compare_native_evidence(basev['after_stable_analysis'], after)
                previous = compare_native_evidence(cv['after_stable_analysis'], after)
                selected = compare_phase8_to_base(v)
                if automatic_consolidation and normal['status'] == 'equivalent' and (
                        overlap_regression(incumbent_fit['tailored_projects_used'], f['tailored_projects_used'])
                        or overlap_regression(current['tailored_projects_used'], f['tailored_projects_used'])):
                    raise ValueError('b239b1_known_overlap_regressed')
                if automatic_consolidation and (c.get('b239b_method') or c.get('b234_consolidation') or c.get('narrative_method')):
                    if normal['status'] not in {'equivalent','improved'} or previous['status'] not in {'equivalent','improved'}:
                        raise ValueError('b239b_native_requirement_floor')
                    # Per-row native floors plus the exact native component
                    # scores; fail closed when a component is unavailable.
                    component = component_floors(basev['after_stable_analysis'], cv['after_stable_analysis'], after)
                    if component:
                        raise ValueError('b239b_native_component_floor:' + component)
                    if not bonus_safe(cb,b):
                        raise ValueError('b239b_round_bonus_floor')
                floor = assess_phase9f_approval_floor(v, generation_id=f.get('generation_id') or v.get('generation_id'),
                                                      docx_sha256=digest)
                p.update(normal_fit_comparison=normal, round_comparison=previous,
                         selected_base_comparison=selected, final_approval_floor=floor)
                if not bonus_safe(baseb,b):
                    raise ValueError('native_bonus_regression')
                if complete:
                    p["native_component_scores"] = {key: after[key] for key in
                        ("deterministic_alignment_score", "required_core_coverage_score", "evidence_strength_score")
                        if key in after}
                    p["retained_skills"] = _skill_lines(f["tailored_skills_used"])
                    p["retained_projects"] = _project_signature(f["tailored_projects_used"])
                # B2.43.1: native readback already authenticated exact skills.
                # Run before neutral frontiers as well as final adoption.
                if automatic_consolidation and full_pool:
                    from tailoring.unified_content_quality_b243 import skill_tradeoff, quality as shared_content_quality
                    from tailoring.space_aware_marginal_b239g1 import scope as utility_scope, delta as utility_delta
                    frozen=basev['after_stable_analysis']
                    quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
                    activity_delta=utility_delta(current['tailored_projects_used'],f['tailored_projects_used'],utility_scope(frozen))
                    old_rep=shared_content_quality(current['tailored_projects_used'],current['tailored_skills_used'],frozen,
                                                   resume_profile=quality_profile)[0]
                    new_rep=shared_content_quality(f['tailored_projects_used'],f['tailored_skills_used'],frozen,
                                                   resume_profile=quality_profile)[0]
                    tradeoff=skill_tradeoff(current['tailored_skills_used'],f['tailored_skills_used'],frozen,
                        before_pt=_geometry(current),after_pt=_geometry(f),
                        native_improved=previous['status']=='improved',distinct_gain=activity_delta[0],
                        representative_gain=new_rep-old_rep,identity=full_pool_skill_identity)
                    p['b2431_skill_tradeoff']=tradeoff
                    if tradeoff['lost']:
                        component=component_floors(basev['after_stable_analysis'],cv['after_stable_analysis'],after)
                        if (previous['status'] not in {'equivalent','improved'} or normal['status'] not in {'equivalent','improved'}
                                or component or not bonus_safe(cb,b)):
                            raise ValueError('b2431_skill_native_floor')
                        if not tradeoff['allowed']:
                            raise ValueError('b2431_no_meaningful_skill_tradeoff')
                if complete:
                    from tailoring.b35_packing_telemetry import packing_observation
                    p['b35_packing_observation'] = packing_observation(
                        current, f, space_current, snapshot(f, digest))
                if (complete and normal["status"] in {"equivalent", "improved"}
                        and previous["status"] == "equivalent" and bonus_safe(cb, b)
                        and (not automatic_consolidation or general_quality(f['tailored_projects_used'])[:5] >= general_quality(current['tailored_projects_used'])[:5])
                        and _geometry(f) > _geometry(current) + 1
                        and (neutral is None or _geometry(f) > _geometry(neutral[0]))):
                    neutral = (f, v, s, b)
                    target_space = snapshot(f, digest)
                    neutral_space = (target_space, candidate_space_path(target_space, c, "neutral_frontier"))
                    checkpoint_frontier = c
                    checkpoint_paths["frontier"] = summarize(neutral_space[1], space_initial, neutral_space[0])
                if automatic_consolidation and normal["status"] == "equivalent":
                    from tailoring.space_aware_marginal_b239g1 import scope as marginal_scope, quality as marginal_quality
                    active_facets = marginal_scope(basev["after_stable_analysis"])
                    if active_facets:
                        prior_marginal = marginal_quality(current["tailored_projects_used"], active_facets)
                        next_marginal = marginal_quality(f["tailored_projects_used"], active_facets)
                        p["b241b1_marginal_quality_before"] = list(prior_marginal)
                        p["b241b1_marginal_quality_after"] = list(next_marginal)
                        if next_marginal[0] < prior_marginal[0]:
                            raise ValueError("b241b1_distinct_activity_regression")
                        if next_marginal > prior_marginal:
                            component = component_floors(basev["after_stable_analysis"], cv["after_stable_analysis"], after)
                            if previous["status"] not in {"equivalent", "improved"} or component or not bonus_safe(cb,b):
                                raise ValueError("b241b1_marginal_native_floor")
                            from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
                            _, actual_hash = read_fitted_projects(f, Path(f["docx_path"]).read_bytes())
                            if actual_hash != digest:
                                raise ValueError("b241b1_marginal_docx_readback_failed")
                if automatic_consolidation:
                    from tailoring.unified_content_quality_b243 import audit as content_audit
                    quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
                    p['b243_candidate_audit'] = content_audit(
                        f['tailored_projects_used'],f['tailored_skills_used'],
                        basev['after_stable_analysis'],resume_profile=quality_profile)
                if automatic_consolidation and normal['status'] == 'equivalent':
                    from tailoring.resume_quality_inspector_b254e import compare_whole_resume
                    quality_profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
                    content_comparison = compare_whole_resume(
                        current['tailored_projects_used'], current['tailored_skills_used'],
                        f['tailored_projects_used'], f['tailored_skills_used'],
                        basev['after_stable_analysis'], resume_profile=quality_profile,
                        before_fit=current, after_fit=f)
                    p['b254e_whole_resume_quality_comparison'] = content_comparison
                    if content_comparison['regression']:
                        raise ValueError('b254e_whole_resume_quality_regression')
                    if content_comparison['status'] == 'improved':
                        component = component_floors(basev['after_stable_analysis'], cv['after_stable_analysis'], after)
                        if previous['status'] not in {'equivalent','improved'} or component or not bonus_safe(cb,b):
                            raise ValueError('b254e_content_native_floor')
                        from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
                        _, actual_hash = read_fitted_projects(f, Path(f['docx_path']).read_bytes())
                        if actual_hash != digest:
                            raise ValueError('b254e_content_readback_failed')
                credit = ()
                if final_density:
                    from resume_builder.docx_projects_skills_replacer import _PAGE_DENSITY_MAX_FILL
                    from resume_builder.horizontal_skill_packing_b231a import horizontal_layout_preserved

                    mode = settings["page_density_mode"]
                    target = _PAGE_DENSITY_MAX_FILL[mode]
                    fill = f.get("page_fill_ratio")
                    if (target is None or f.get("page_density_mode") != mode or f.get("density_target_max") != target
                            or type(fill) not in (int, float) or not 0 < fill <= target):
                        raise ValueError("final_density_target_not_verified")
                    if v.get("approval_ready") is not True:
                        raise ValueError("final_density_approval_not_ready")
                    component = component_floors(basev["after_stable_analysis"], cv["after_stable_analysis"], after)
                    if component or not bonus_safe(cb, b):
                        raise ValueError("final_density_native_floor:" + (component or "bonus"))
                    horizontal_preserved = bool(c.get('skills_added')) and horizontal_layout_preserved(
                        current.get('layout_geometry'), f.get('layout_geometry'))
                    meaningful = (previous['status'] == 'improved'
                                  or (p.get('b254e_whole_resume_quality_comparison') or {}).get('status') == 'improved'
                                  or tuple(p.get('b241b1_marginal_quality_after') or ()) >
                                     tuple(p.get('b241b1_marginal_quality_before') or ()))
                    if c.get('skills_added') and not horizontal_preserved:
                        if c.get('density_vertical_skill') is not True:
                            raise ValueError('final_density_skills_wrapped')
                        if not meaningful:
                            raise ValueError('final_density_vertical_skill_no_meaningful_gain')
                    if c.get('bullet_added') and c.get('density_cost_hint') and _geometry(f) < _geometry(current) and not meaningful:
                        raise ValueError('final_density_achievement_no_meaningful_gain')
                    new_credits = c.get("density_skill_credits") or {}
                    if set(new_credits) != set(c.get("skills_added") or []) or new_credits.keys() & density_credits.keys():
                        raise ValueError("final_density_skill_credit_not_distinct")
                    candidate_credits = {**density_credits, **new_credits}
                    # Reuse the admitted qualities. A stronger item takes
                    # precedence over any number of weaker additions.
                    credit = tuple(sorted(candidate_credits.values(), reverse=True))
                    p["final_density_verified"] = {"mode": mode, "fill": fill, "target": target,
                                                   "horizontal_lines_preserved": horizontal_preserved,
                                                   "accepted_frontier_credits": candidate_credits}
                portfolio_breakdown = portfolio_score_detail(f) if full_pool else None
                if portfolio_breakdown is not None:
                    p['b2550_project_portfolio_score_breakdown'] = portfolio_breakdown
                candidate_rank = rank(s, f, credit, portfolio_breakdown=portfolio_breakdown)
                if full_pool and previous["status"] not in {"equivalent", "improved"}:
                    raise ValueError("current_frontier:" + previous["reason"])
                skill_only = (
                    full_pool and _project_signature(f["tailored_projects_used"])
                    == _project_signature(current["tailored_projects_used"])
                )
                if skill_only and normal["status"] == "equivalent" and not final_density:
                    from tailoring.unified_content_quality_b243 import skill_map, skill_relevance

                    old_skills, new_skills = current["tailored_skills_used"], f["tailored_skills_used"]
                    old = skill_map(old_skills, full_pool_skill_identity)
                    new = skill_map(new_skills, full_pool_skill_identity)
                    frozen = basev["after_stable_analysis"]
                    gained = sum(skill_relevance(new[key], new_skills, frozen) - 1 for key in new.keys() - old.keys())
                    lost = sum(skill_relevance(old[key], old_skills, frozen) - 1 for key in old.keys() - new.keys())
                    if gained <= lost:
                        raise ValueError("skill_only_no_distinct_jd_relevance_gain")
                score_neutral_quality = (full_pool and normal["status"] == "equivalent"
                                         and candidate_rank > tuple(receipt["incumbent_rank"]))
                if normal['status'] != 'improved' and not score_neutral_quality:
                    raise ValueError('normal_fit:' + normal['reason'])
                if selected['status'] == 'unavailable':
                    raise ValueError('selected_base:' + selected['reason'])
                eligible = selected['status'] == 'improved' and floor['ready']
                p.update(score_neutral_quality_improvement=score_neutral_quality, status='verified_feasible' if eligible else 'verified_intermediate',
                         reason='clears_both_document_comparisons' if eligible else
                                'selected_base:' + selected['reason'] if selected['status'] != 'improved' else floor['reason'],
                         rank=candidate_rank, native={'incumbent': normal['before_score'],
                                                      'challenger': normal['after_score'],
                                                      'score_delta': normal['score_delta'],
                                                      'claim_reviews': s['claim_review_required_count']}, docx_sha256=digest,
                         pdf_sha256=sha256(Path(f['pdf_path']).read_bytes()).hexdigest(),
                         unused_bottom_body_pt=_geometry(f), bonus_lanes=b['lanes'])
                p.update(requirement_deltas_from_baseline=_requirement_deltas(bases,s),requirement_deltas_from_round_incumbent=_requirement_deltas(cs,s),project_bullet_count=_bullet_count(f),skill_count=sum(len(items) for _,items in _skill_lines(f.get('tailored_skills_used') or {})),skill_category_count=len(_skill_lines(f.get('tailored_skills_used') or {})),space_consumed_vs_round_incumbent_pt=round(_geometry(current)-_geometry(f),2),content_expansion_without_score_gain=(s['score']==cs['score'] and _bullet_count(f)>_bullet_count(current)))
                control.check()
                best = receipt['best_feasible']
                if eligible and (best is None or candidate_rank > tuple(best['rank'])
                                 or (automatic_consolidation and candidate_rank == tuple(best['rank'])
                                     and _prefers_tied_project_evidence(
                                         _project_signature(incumbent_fit['tailored_projects_used']), p, best))):
                    receipt['best_feasible'] = {**p, 'docx_path': str(Path(f['docx_path']).resolve()),
                                                'pdf_path': str(Path(f['pdf_path']).resolve())}
                    receipt['status']='review_available'
                    target_space = snapshot(f, digest)
                    receipt['best_feasible_space_path'] = summarize(
                        candidate_space_path(target_space, c, 'best_feasible'),
                        space_initial, target_space)
                    checkpoint_best = c
                    checkpoint_paths["best"] = receipt["best_feasible_space_path"]
                if (previous['status'] == 'improved'
                        or (score_neutral_quality and previous['status'] == 'equivalent')
                        ) and bonus_safe(cb,b) and candidate_rank > best_rank:
                    best_rank=candidate_rank;winner=(f,v,s,b)
                    target_space = snapshot(f, digest)
                    winner_space = (target_space, candidate_space_path(target_space, c, "quality_frontier"))
                    if final_density:
                        winner_density_credits = candidate_credits
                    checkpoint_frontier = c
                    checkpoint_paths["frontier"] = summarize(winner_space[1], space_initial, winner_space[0])
                    if automatic_consolidation and not final_density and (general_quality(f['tailored_projects_used'])[:5] > general_quality(current['tailored_projects_used'])[:5]
                            or tuple(p.get('b239_content_quality_after') or ()) > tuple(p.get('b239_content_quality_before') or ())):
                        # Adopt the verified quality frontier immediately;
                        # re-screen next round on its actual recovered space.
                        receipt['b239b1_cumulative_quality_frontiers'] = receipt.get('b239b1_cumulative_quality_frontiers', 0) + 1
                        break
            except FitInterrupted as exc:
                p.update(status="interrupted", reason=exc.reason)
                receipt["stop_reason"] = interruption_reason(exc)
                break
            except Exception as exc:
                p.update(status='held',reason=str(exc),error_type=type(exc).__name__)
                if complete and str(exc) in {"phase8_identity_or_claim_gate", "live_phase8_document_identity_failed",
                                            "native_bonus_identity_unavailable", "incumbent_artifact_changed"}:
                    receipt["stop_reason"] = "verification_or_artifact_integrity_failure"
                    receipt.update(status="hold_incumbent", best_feasible=None, best_feasible_space_path=None)
                    checkpoint_paths = {}
                    break
            finally:
                if complete:
                    p["elapsed_seconds"] = round(perf_counter() - started, 3)
                    evaluation_seconds = max(0.0, perf_counter() - probe_started - probe_render_seconds - probe_verification_seconds)
                    receipt["candidate_evaluation_seconds"] += evaluation_seconds
                    if budget is not None:
                        budget.observe("render", probe_render_seconds)
                        budget.observe("verification", probe_verification_seconds + evaluation_seconds)
                    p["processing_timing"] = {"render_seconds": probe_render_seconds,
                                              "verification_seconds": probe_verification_seconds,
                                              "evaluation_seconds": evaluation_seconds}
                if checkpoint is not None:
                    conclusive_result = p.get("status") != "interrupted" and (
                        (p.get("reason") == "native_overflow" and type(p.get("pages")) is int and p["pages"] > 1)
                        or (p.get("reason") == "candidate_visible_skill_admission_failed"
                            and bool(p.get("b35c2_verified_skill_admission")))
                        or (p.get("reason") in CONCLUSIVE_REJECTIONS - {"native_overflow"}
                            and bool(p.get("normal_fit_comparison")))
                        or (p.get("normal_fit_comparison") or {}).get("status") == "regressed"
                    )
                    if p.get("status") != "interrupted":
                        checkpoint.save(c["signature"], {**p, "conclusive": conclusive_result,
                            "visible_admission_search_version": admission_checkpoint_version})
                    if not conclusive_result and (
                        p.get("status") in {None, "interrupted"} or
                        (p.get("status") == "held" and not p.get("normal_fit_comparison"))
                    ):
                        # Includes interruption during rendering or verification.
                        retryable[c["signature"]] = c
                    # Persist the remaining queue after every completed probe, not just at round/end boundaries.
                    # An in-flight probe is still present in the preceding durable snapshot.
                    save_search()
        if complete and receipt.get("stop_reason"):
            break
        if winner:
            stagnant=0
            current,cv,cs,cb=winner
            space_path = winner_space[1]
            space_current = winner_space[0]
            if final_density:
                density_credits = winner_density_credits
        elif complete:
            if neutral and not final_density:
                current,cv,cs,cb=neutral
                space_path = neutral_space[1]
                space_current = neutral_space[0]
                stagnant=0
                receipt["neutral_frontiers_explored"] = receipt.get("neutral_frontiers_explored", 0) + 1
            else:
                stagnant+=1
                if automatic_consolidation:
                    from tailoring.performance_b238_b241 import should_stop
                    if should_stop(list(pending_complete.values()), receipt["probes"], stagnant,
                                   bool(receipt.get("best_feasible"))):
                        receipt["stop_reason"]="b241_adaptive_convergence"
                        receipt["b241_adaptive_stop"]={"stagnant_rounds":stagnant,
                            "pending_candidates":len(pending_complete),"optimality_claim":False}
                        break
        else:
            stagnant+=1
            if stagnant>=2:
                receipt['stop_reason']='two_rounds_without_strict_improvement';break
    if not receipt.get("stop_reason"):
        try:
            control.check()
        except FitInterrupted as exc:
            receipt["stop_reason"] = interruption_reason(exc)
    receipt.setdefault('stop_reason', 'render_budget_exhausted' if complete else 'render_request_limit_reached')
    # Retry inconclusive I/O or integrity failures on a later attempt, never in
    # the same bounded invocation. A verifier outage does not exhaust the pool.
    if checkpoint is not None:
        pending_complete.update(retryable)
        save_search()
        receipt["checkpoint_errors"] = checkpoint.errors
        receipt["checkpoint_storage"] = checkpoint.diagnostics()
        receipt["checkpoint_timing"] = {
            key: value - checkpoint_before.get(key, 0)
            for key, value in receipt["checkpoint_storage"].items()
            if key == "load_seconds" or key.endswith(("_save_attempts", "_bytes_total"))
            or (key.endswith("_seconds") and "_max_" not in key)
        }
    receipt['elapsed_seconds']=round(perf_counter()-started,3)
    if budget is not None:
        receipt["joint_scheduling"] = budget.receipt()
    receipt['render_requests_used']=len(receipt['probes'])
    if complete:
        storage = receipt.get("checkpoint_timing") or {}
        receipt["unattributed_seconds"] = max(0.0, receipt['elapsed_seconds'] - sum(
            receipt[key] for key in ("screening_seconds", "render_seconds", "verification_seconds",
                                     "incumbent_verification_seconds", "incumbent_ranking_seconds", "candidate_selection_seconds",
                                     "candidate_evaluation_seconds", "queue_maintenance_seconds",
                                     "checkpoint_payload_seconds")) - sum(storage.get(key, 0.0) for key in
                                     ("load_seconds", "queue_save_seconds", "outcome_save_seconds")))
        receipt["challenger_native_verifications"] = max(0, receipt["native_verifications"] - 1)
        receipt["verified_feasible_candidates"] = sum(p["status"] == "verified_feasible" for p in receipt["probes"])
        receipt["distinct_rendered_candidate_count"] = len(evaluated)
        receipt["unexplored_shortlist_count"] = len(pending_complete)
    receipt['space_reinvestment_requests']=sum(len(r['selected_strategies']) for r in receipt['rounds'] if r['stage']=='space_reinvestment')
    return receipt
