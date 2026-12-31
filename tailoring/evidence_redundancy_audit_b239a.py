"""B2.39a: read-only project evidence inventory and narrative review.

Pair signals are review hints, not equivalence/eligibility/score authority.
Never rewrite, delete, promote, refresh a frozen scope or adopt a candidate.
"""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import combinations
import re
import unicodedata
from tailoring.project_title_resolution_v1 import full_title, mutually_resolve_project
from tailoring.phase9f_bullet_redundancy import same_achievement, partial_overlap, activity_facets
from tailoring.canonical_achievement_b235 import canonical_covers

VERSION = 'b239a-project-evidence-audit-v1'
MAX_BULLETS = 1200
MAX_PAIRS = 100000
STOP = set('a an the and or to of in on for with by from as into using through across within at that which this it its their our users user team person project application app work working features feature support supporting systems system based including such also'.split())
VERBS = set('built developed implemented added created engineered designed led integrated configured set scripted contributed collaborated used established introduced delivered constructed wrote maintained managed'.split())
GENERIC = set('collaborated contributed supported assisted helped participated worked'.split())
# Signals based on narrative role, never on project title or application ID.
INTRO = re.compile(r'^(?:built|developed|created|designed|led|engineered|implemented)\b.{0,100}\b(?:application|app|platform|assistant|game|simulation|workflows?)\b', re.I)
GENERIC_OBJECT = re.compile(r'\b(?:engine.level systems|gameplay feature support|user.facing mobile app workflows|contributed to .*systems|supported .*workflows|integrate systems across)\b', re.I)


def clean(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Expected nonempty source bullet text')
    return ' '.join(text.split())


def key(text):
    return unicodedata.normalize('NFC', clean(text)).casefold()


def tokens(text):
    return re.findall(r'[^\W_]+(?:[+#]+)?', unicodedata.normalize('NFC', text).casefold(), flags=re.UNICODE)


def stem(t):
    # Small, transparent normalization: do not collapse languages or numbers.
    if len(t) > 5 and t.endswith('ies'): return t[:-3]+'y'
    if len(t) > 4 and t.endswith('s') and not t.endswith('ss'): return t[:-1]
    return t


def terms(text):
    return {stem(t) for t in tokens(text) if t not in STOP and t not in VERBS}


def first_verb(text):
    words = tokens(text)
    return words[0] if words and words[0] in VERBS else ''


def role(text):
    # A broad introduction signal only. A concrete action can also introduce.
    if INTRO.search(text): return 'possible_introduction'
    if first_verb(text) in GENERIC or GENERIC_OBJECT.search(text): return 'broad_contribution'
    return 'technical_detail'


def shared_phrases(a,b):
    def phrases(t):
        ts=tokens(t)
        return {' '.join(ts[i:i+n]) for n in (2,3) for i in range(len(ts)-n+1)
                if (ts[i] not in STOP and ts[i+n-1] not in STOP
                    and len(set(ts[i:i+n])-STOP-VERBS)>=2)
                or (n==2 and ts[i] in {'application','app','game','system'} and ts[i+1] not in STOP|VERBS)}
    return sorted(phrases(a)&phrases(b))


def relation(a,b):
    """Return a direct pair finding; no transitive clusters or deletion rules."""
    x,y=terms(a),terms(b); common=x&y; phrases=shared_phrases(a,b)
    facets=sorted(activity_facets(a)&activity_facets(b))
    directed=''
    if key(a)==key(b): kind='exact_wording'
    elif canonical_covers(a,b): kind='known_canonical_coverage'; directed='left_covers_right'
    elif canonical_covers(b,a): kind='known_canonical_coverage'; directed='right_covers_left'
    elif same_achievement(a,b): kind='recognized_same_work'
    elif partial_overlap(a,b): kind='recognized_partial_overlap'
    elif (len(common)>=3 and len(common)/max(1,min(len(x),len(y)))>=0.40) or phrases or facets or (len(common)>=2 and role(a)==role(b)=='broad_contribution'):
        kind='possible_lead_detail_overlap' if 'possible_introduction' in {role(a),role(b)} else 'possible_related_work'
    else: return None
    return {'kind':kind,'direction':directed,'shared_terms':sorted(common), 'shared_phrases':phrases,
            'shared_activity_facets':facets,'left_distinct_terms':sorted(x-y),'right_distinct_terms':sorted(y-x),
            'review_only':True}


def _records(rows, origin):
    if not isinstance(rows,list): raise ValueError(origin+' project rows missing')
    result=[]
    for i,row in enumerate(rows):
        if not isinstance(row,dict) or not full_title(row): raise ValueError(origin+' project identity missing')
        bs=row.get('bullets')
        if not isinstance(bs,list): raise ValueError(origin+' project bullets missing')
        result.append({'title':full_title(row),'project_id':row.get('project_id'), 'origin':origin,
                       'library_id':row.get('library_id'), 'row_index':i,
                       'bullets':[clean(b) for b in bs]})
    return result


def library_project_rows(items,to_candidate):
    """Use the application's existing parser, without imposing a shortlist."""
    result=[]
    for item in items:
        if not isinstance(item,dict): raise ValueError('Invalid Library row')
        if str(item.get('category','')).strip().casefold()!='project': continue
        c=to_candidate(item)
        if not isinstance(c,dict): raise ValueError('Cannot parse Library project '+str(item.get('id')))
        result.append({'title':full_title(c),'project_id':item.get('project_id') or c.get('project_id'), 'library_id':item.get('id'),
                       'bullets':c['evidence_library_evidence']['bullets']})
    return result


def read_fitted_projects(fit,data):
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _read_exact_docx_bullets
    if not isinstance(data,bytes) or len(data)>12*1024*1024: raise ValueError('Invalid DOCX bytes')
    audit=fit.get('portfolio_quality_b1_final_audit') or {}
    hashes=[h for h in (fit.get('docx_sha256'),audit.get('docx_sha256')) if h]
    digest=sha256(data).hexdigest()
    if not hashes or any(h!=digest for h in hashes): raise ValueError('Exact saved fitted DOCX hash mismatch or missing')
    projects=(fit.get('tailored_projects_used') or {}).get('recommended_projects')
    if not isinstance(projects,list) or not projects: raise ValueError('Saved fitted projects unavailable')
    actual,error=_read_exact_docx_bullets(BytesIO(data),[full_title(p) for p in projects],strict_layout=True)
    if error: raise ValueError(error)
    out=[]
    for p in projects:
        name=full_title(p)
        if [clean(t) for t in p.get('draft_bullets',[])] != actual[name]:
            raise ValueError('Saved fitted wording/order differs from DOCX: '+name)
        out.append({'title':name,'project_id':p.get('project_id'),'bullets':actual[name]})
    return out,digest


def audit_projects(*, base, frozen, live, fitted, generated=None, metadata=None):
    """Inventory every occurrence; mutually unique identity only; no cross-project joins."""
    cohorts={k:_records(v,k) for k,v in [('base',base),('frozen_library',frozen),('fitted',fitted)]}
    if generated is not None: cohorts['generated_draft']=_records(generated,'generated_draft')
    if live is not None: cohorts['live_library']=_records(live,'live_library')
    total=sum(len(row['bullets']) for rows in cohorts.values() for row in rows)
    if total>MAX_BULLETS: raise ValueError('Audit exceeds bullet safety bound; no partial audit reported')
    # Anchor each group on a single record. Other lanes may attach only if
    # mutually unique against the full anchor cohort and compatible with every
    # attached record. Never silently collapse ambiguous Library identities.
    groups=[]; used=set(); identity_notes=[]
    for origin,rows in cohorts.items():
        for row in rows:
            if id(row) in used: continue
            members={origin:row}; used.add(id(row))
            for target,others in cohorts.items():
                if target==origin: continue
                match,reason=mutually_resolve_project(row,rows,others)
                if match is None:
                    if reason not in ('no_title_match',):
                        identity_notes.append({'project':row['title'],'source':origin,'target':target,'reason':reason})
                    continue
                if id(match) in used or any(mutually_resolve_project(other,cohorts[lane],others)[0] is not match
                                           for lane,other in members.items() if lane!=origin):
                    identity_notes.append({'project':row['title'],'source':origin,'target':target,'reason':'non_unique_group_join'});continue
                members[target]=match;used.add(id(match))
            groups.append(members)
    report=[]; checked=0; counts=Counter()
    for members in groups:
        name=next(iter(members.values()))['title']; bullets=[]
        for lane,row in members.items():
            for i,text in enumerate(row['bullets']):
                bullets.append({'id':f'{lane}:{row["row_index"]}:{i+1}', 'origin':lane,'index':i+1,'text':text,
                                'library_id':row['library_id'],'role_hint':role(text),'opening_verb':first_verb(text)})
        pairs=[]; findings=[]
        for a,b in combinations(bullets,2):
            checked+=1
            if checked>MAX_PAIRS: raise ValueError('Audit exceeds pair safety bound; no partial audit reported')
            hint=relation(a['text'],b['text'])
            if hint:
                scope=('printed_pair' if a['origin']==b['origin']=='fitted' else
                       'generated_draft_pair' if a['origin']==b['origin']=='generated_draft' else
                       'generated_draft_reference' if 'generated_draft' in {a['origin'],b['origin']} else
                       'within_source_lane' if a['origin']==b['origin'] else
                       'fitted_source_reference' if 'fitted' in {a['origin'],b['origin']} else
                       'cross_library_snapshot' if {a['origin'],b['origin']}=={'frozen_library','live_library'} else
                       'base_library_comparison')
                pairs.append({'left':a['id'],'right':b['id'],'scope':scope,**hint})
                counts[scope+':'+hint['kind']]+=1
                if scope=='printed_pair': findings.append({'kind':hint['kind'],'bullet_ids':[a['id'],b['id']]})
        printed=[b for b in bullets if b['origin']=='fitted']; visible=set().union(*(terms(b['text']) for b in printed)) if printed else set()
        for verb in sorted({b['opening_verb'] for b in printed if b['opening_verb']}):
            ids=[b['id'] for b in printed if b['opening_verb']==verb]
            if len(ids)>1: findings.append({'kind':'repeated_opening_verb','verb':verb,'bullet_ids':ids})
        # Prefer literal, broad source introductions; no assertion that all
        # projects must have one. A later exact first-Base intro is a review hint.
        base_rows=[b for b in bullets if b['origin']=='base']
        if printed and base_rows:
            lead=base_rows[0]
            if lead['role_hint']=='possible_introduction':
                later=[b for b in printed[1:] if key(b['text'])==key(lead['text'])]
                if later: findings.append({'kind':'possible_introduction_out_of_order','bullet_ids':[printed[0]['id'],later[0]['id']],'source_id':lead['id']})
        for b in printed:
            if b['role_hint']=='broad_contribution': findings.append({'kind':'broad_contribution_review','bullet_ids':[b['id']]})
        frozen_keys={key(b['text']) for b in bullets if b['origin']=='frozen_library'}
        live_keys={key(b['text']) for b in bullets if b['origin']=='live_library'}
        new=[b['id'] for b in bullets if b['origin']=='live_library' and key(b['text']) not in frozen_keys] if live is not None else []
        absent=[b['id'] for b in bullets if b['origin']=='frozen_library' and key(b['text']) not in live_keys] if live is not None else []
        # Unprinted distinct wording is a review opportunity, not evidence loss.
        alternatives=[]
        if printed:
            for b in bullets:
                if b['origin'] not in ('base','frozen_library'): continue
                t=b['text']; extra=terms(t)-visible
                if len(extra)<3 or any(key(t)==key(p['text']) or canonical_covers(p['text'],t) or same_achievement(t,p['text']) for p in printed): continue
                alternatives.append({'source_id':b['id'],'distinct_terms':sorted(extra),'role_hint':b['role_hint'],'reason':'unprinted_source_with_distinct_wording_review_only'})
        for f in findings: counts['finding:'+f['kind']]+=1
        report.append({'project':name,'origins':list(members),'bullets':bullets,'pair_findings':pairs,'fitted_findings':findings,
                       'unprinted_source_review':alternatives,'live_only_wording_ids':new,'frozen_only_wording_ids':absent,
                       'library_identity_changed':bool('frozen_library' in members and 'live_library' in members and
                           members['frozen_library']['library_id']!=members['live_library']['library_id'])})
    return {'version':VERSION,'read_only':True,'score_authority':False,'automatic_removal':False,
            'metadata':metadata or {},'live_library_compared':live is not None,
            'inventory':{k:{'projects':len(v),'bullets':sum(len(r['bullets']) for r in v)} for k,v in cohorts.items()},
            'pair_comparisons':checked,'counts':dict(counts),'identity_notes':identity_notes,'projects':report}
