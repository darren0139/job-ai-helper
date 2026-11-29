"""Opt-in offline B2.28d5 joint evidence/layout search. Never selects a live fit."""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import re
from time import perf_counter

VERSION = 'b228d5-native-gap-layout-campaign-v1.2'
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
    def candidate(kind,p=projects,s=skills,h=header,**details):
        c={'strategy':kind,'projects':p,'skills':s,'header_layout':h,**details}
        c['signature']=_signature(c); return c
    if not locked_projects:
        for i,(row,md) in enumerate(zip(rows,current_meta)):
            for j,(t,m) in enumerate(md.items()):
                if j==0 or len(md)<2 or t in witnesses or m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count') or any(coverage[x]<2 for x in m.get('supported_requirement_ids') or []): continue
                donors.append((float(m.get('evidence_value') or 0),-len(t),i,t))
            for t,m in _meta(source_map[_id(row)]).items():
                if t in md or any(t in other for other in current_meta): continue
                if m.get('fusion_source_count',1) not in (None,1): continue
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
            if di==i: texts.remove(dt)
            else: out[di]=_remap(rows[di],[x for x in rows[di]['draft_bullets'] if x!=dt],current_meta[di])
        if len(texts)>=ceiling: return None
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
    # Layout candidates retain all skill text and ordering within each category.
    layout=[]; original_lines=skills.get('skill_lines') or []
    if not locked_skills and settings.get('allow_skills_compaction') and original_lines:
        names={r['category']:i for i,r in enumerate(original_lines)}
        if 'Programming' in names and 'Web & App' in names and 'Languages & Frontend' not in names:
            a,b=names['Programming'],names['Web & App']; merged=deepcopy(skills)
            items=[*original_lines[a]['items'],*original_lines[b]['items']]
            merged['skill_lines']=[({'category':'Languages & Frontend','items':items} if i==a else deepcopy(r)) for i,r in enumerate(original_lines) if i!=b]
            if len({_key(x) for x in items})==len(items): layout.append(candidate('consolidate_skill_categories',s=merged))
    if not locked_projects and settings.get('project_header_layout')=='auto' and header=='stacked':
        layout.append(candidate('compact_project_headers',h='inline'))
    ranking={_key(r.get('skill')):r for r in skills.get('deterministic_skill_ranking') or [] if r.get('skill')}
    present={_key(x) for _,items in _skill_lines(skills) for x in items}
    eligible={_key(x) for x in selection.get('restoration_eligible_skill_keys') or []}
    protected={_key(x) for x in selection.get('protected_skill_keys') or []}
    skill_trials=[]
    if not locked_skills:
        for key in sorted(eligible-present,key=lambda k:(-float(ranking.get(k,{}).get('deterministic_priority_score') or 0),k)):
            r=ranking.get(key)
            if not r or int(r.get('selection_relevance_band') or 0)<2 or not r.get('category'): continue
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
    for c in [*family_first[:2],*combined[:1],*layout,*family_first[2:],*skill_trials,*candidates,*combined]:
        if c['signature']!=baseline:distinct.setdefault(c['signature'],c)
    cap=48
    if extended:
        cap=64
        # Reserve room for alternate donors even when the original pool is full.
        distinct=dict(list(distinct.items())[:48])
        for c in alternate:distinct.setdefault(c['signature'],c)
    return list(distinct.values())[:cap], {'missed_bullets':diag,'donor_count':len(donors),'shortlisted_additions':len(additions),'candidate_count':len(distinct),'candidate_pool_cap':cap,'alternate_donor_count':len(alternate),'retrieval_is_not_native_credit':True}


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


def review(*,source_projects,incumbent_fit,render,verify,bonus,settings,limit=MAX_REQUESTS):
    """Preserve the initial search, then reinvest verified space if improved.

    No live adoption; at most 15 requests, three per round. A same-score
    source-backed addition is a content expansion, not a scoring improvement.
    """
    from tailoring.portfolio_quality_v312b14 import _docx_authority,_score_receipt,native_floors
    from resume_builder.docx_projects_skills_replacer import count_pdf_pages
    from docx import Document
    limit=max(1,min(int(limit),MAX_REQUESTS)); started=perf_counter()
    receipt={'version':VERSION,'status':'hold_incumbent','render_request_limit':limit,'initial_request_limit':min(INITIAL_REQUESTS,limit),'probes':[],'rounds':[],'best_feasible':None,'review_only':True,'scorer_modified':False}
    def bound(f):
        authority_ok=bool(_docx_authority(f))
        pages=count_pdf_pages(f['pdf_path'])
        if not authority_ok or pages!=1:
            receipt.setdefault('document_gate_diagnostics',[]).append({'docx_authority_ok':authority_ok,'pdf_pages':pages,'header_layout_used':f.get('project_header_layout_used'),'fit_status':f.get('fit_status'),'docx_path':str(f.get('docx_path') or ''),'pdf_path':str(f.get('pdf_path') or '')})
            raise ValueError('native_document_authority_failed')
        if _geometry(f) is None:raise ValueError('native_geometry_unavailable_or_outside_body')
        doc=Path(f['docx_path']);digest=sha256(doc.read_bytes()).hexdigest()
        v=verify(f);s=_score_receipt(v)
        if not s or (v.get('document_analysis') or {}).get('final_document_sha256')!=digest or s['claim_review_required_count']!=0:raise ValueError('phase8_identity_or_claim_gate')
        b=bonus(v,f)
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
    def bonus_safe(left,right):
        if left.get('jd_sha256')!=right.get('jd_sha256') or left.get('before_docx_sha256')!=right.get('before_docx_sha256') or set(left['lanes'])!=set(right['lanes']):return False
        for k,l in left['lanes'].items():
            r=right['lanes'][k]
            if l['status']!=r['status']:return False
            if l['status']=='applicable' and (l['available_units']!=r['available_units'] or r['after_units']+1e-8<l['after_units']):return False
        return True
    def rank(f,s):
        rows=s['requirements'].values();hard=sum(RANK.get(r['label'],-1)*10+r['strength'] for r in rows if r['importance'] in HARD)
        other=sum(RANK.get(r['label'],-1)*10+r['strength'] for r in rows if r['importance'] in {'preferred','supporting'})
        sk=f.get('tailored_skills_used') or {}; rm={_key(r.get('skill')):r for r in sk.get('deterministic_skill_ranking') or []}; quality=sum(int(rm.get(_key(x),{}).get('selection_relevance_band') or 0) for _,items in _skill_lines(sk) for x in items)
        return (s['score'],hard,other,quality,_bullet_count(f),round(_geometry(f),1))
    try: basev,bases,baseb,basehash=bound(incumbent_fit)
    except Exception as exc:receipt['stop_reason']='incumbent_gate:'+str(exc);return receipt
    current=incumbent_fit;cv,cs,cb=basev,bases,baseb;seen=set();stagnant=0;best_rank=rank(current,cs);receipt['incumbent_rank']=best_rank;receipt['incumbent_docx_sha256']=basehash
    while len(receipt['probes'])<limit:
        extended=len(receipt['probes'])>=INITIAL_REQUESTS
        if extended and best_rank<=tuple(receipt['incumbent_rank']):
            receipt['stop_reason']='initial_search_no_verified_improvement';break
        reqs=cv['after_stable_analysis']['canonical_requirements']; proposals,diagnostic=propose(source_projects,current,reqs,settings,extended=extended)
        pending=[c for c in proposals if c['signature'] not in seen]
        size=min(3,limit-len(receipt['probes']))
        wave=_continuation_wave(pending,_geometry(current),size) if extended else pending[:size]
        receipt['rounds'].append({'index':len(receipt['rounds'])+1,'stage':'space_reinvestment' if extended else 'initial_search','diagnostic':diagnostic,'unseen_candidates':len(pending),'incumbent_free_pt':_geometry(current),'selected_strategies':[c['strategy'] for c in wave]})
        if not wave:receipt['stop_reason']='no_unseen_eligible_candidates';break
        winner=None
        for c in wave:
            seen.add(c['signature']);p={k:v for k,v in c.items() if k not in ('projects','skills')};receipt['probes'].append(p)
            try:
                f=render(c['projects'],c['skills'],c['header_layout'])
                v,s,b,digest=bound(f)
                if _project_signature(f.get('tailored_projects_used') or {})!=_project_signature(c['projects']) or _skill_lines(f.get('tailored_skills_used') or {})!=_skill_lines(c['skills']):raise ValueError('requested_candidate_not_exactly_retained')
                if f.get('project_header_layout_used')!=c['header_layout']:raise ValueError('requested_header_not_retained')
                for baseline in (basev,cv):
                    ok,reason,details=native_floors(baseline,v)
                    if not ok:raise ValueError(reason)
                for left in (bases,cs):
                    for rid,r in left['requirements'].items():
                        rr=s['requirements'][rid]
                        if r['importance'] in {'preferred','supporting'} and (RANK.get(rr['label'],-1)<RANK.get(r['label'],-1) or rr['strength']<r['strength']):raise ValueError('preferred_or_supporting_regression:'+rid)
                if not bonus_safe(baseb,b) or not bonus_safe(cb,b):raise ValueError('native_bonus_regression')
                candidate_rank=rank(f,s);p.update(status='verified_feasible',rank=candidate_rank,native=details,docx_sha256=digest,pdf_sha256=sha256(Path(f['pdf_path']).read_bytes()).hexdigest(),unused_bottom_body_pt=_geometry(f),bonus_lanes=b['lanes'])
                p.update(requirement_deltas_from_baseline=_requirement_deltas(bases,s),requirement_deltas_from_round_incumbent=_requirement_deltas(cs,s),project_bullet_count=_bullet_count(f),skill_count=sum(len(items) for _,items in _skill_lines(f.get('tailored_skills_used') or {})),skill_category_count=len(_skill_lines(f.get('tailored_skills_used') or {})),space_consumed_vs_round_incumbent_pt=round(_geometry(current)-_geometry(f),2),content_expansion_without_score_gain=(s['score']==cs['score'] and _bullet_count(f)>_bullet_count(current)))
                if candidate_rank>best_rank:
                    best_rank=candidate_rank;winner=(f,v,s,b,p)
            except Exception as exc:p.update(status='held',reason=str(exc),error_type=type(exc).__name__)
        if winner:
            stagnant=0
            current,cv,cs,cb,p=winner;receipt['best_feasible']={**p,'docx_path':str(Path(current['docx_path']).resolve()),'pdf_path':str(Path(current['pdf_path']).resolve())};receipt['status']='review_available'
        else:
            stagnant+=1
            if stagnant>=2:
                receipt['stop_reason']='two_rounds_without_strict_improvement';break
    receipt.setdefault('stop_reason','render_request_limit_reached');receipt['elapsed_seconds']=round(perf_counter()-started,3)
    receipt['render_requests_used']=len(receipt['probes']);receipt['space_reinvestment_requests']=sum(len(r['selected_strategies']) for r in receipt['rounds'] if r['stage']=='space_reinvestment')
    return receipt
