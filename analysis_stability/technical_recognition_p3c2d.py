"""P3c.2d: narrowly scoped, visible same-project technical recognition."""
import re
from copy import deepcopy
from tailoring.software_testing_evidence_v312b219a import (
    automated_testing_familiarity, evaluate_software_testing,
)
VERSION = 'p3c2d-technical-recognition-v1.1'
def has(pattern, text): return bool(re.search(pattern,text,re.I))
def kind(req):
    t=' '.join(str(req.get('atomic_focus') or req.get('text') or '').lower().split()).strip(' .')
    if re.fullmatch(r'develop and execute automated tests(?: to ensure application quality and reliability)?',t): return 'tests'
    if automated_testing_familiarity(t): return 'test_familiarity'
    if re.fullmatch(r'(?:build responsive user interfaces and integrate them with backend services(?: and apis)?|experience building responsive user interfaces and integrating them with backend services(?: and apis)?)',t): return 'integration'
    if re.fullmatch(r'(?:equivalent )?real[- ]time user interface and graphics technologies',t): return 'graphics'
    return None

def evaluate(req,text):
    k=kind(req)
    if not k: return None
    t=' '.join(str(text or '').split())
    if has(r'\b(?:not|never|without|planned|tutorial|observed|teammate|learning|would|proposed)\b',t): return 'none','unverified_activity'
    if k=='test_familiarity':
        decision = evaluate_software_testing(req, t)
        if decision and decision['label'] in {'direct', 'transferable'}:
            return decision['label'], decision['reason']
    if k=='tests':
        authored=has(r'\b(?:created|wrote|authored|developed|implemented|added)\s+(?:(?:automated|frontend|backend|front-end|back-end|unit|integration|regression|software|api|and|end-to-end)\s+){0,8}tests?\b',t)
        automated=has(r'\b(?:automated|pytest|junit|vitest|jest|playwright|cypress)\b',t)
        executed=has(r'\b(?:ran|running|runs|executed|executing|automated)\b[^.;]{0,100}\b(?:tests?|test suite)\b',t)
        if authored and automated and executed and has(r'\b(?:ran|running|runs|executed|executing)\b[^.;]{0,100}\b(?:tests?|test suite)\b',t): return 'direct','explicit_test_authorship_and_execution'
        if (authored and automated) or (executed and automated): return 'transferable','explicit_partial_automated_testing_activity'
    if k=='integration':
        action=has(r'\b(?:built|developed|implemented|created|integrated|connected|engineered)\b',t)
        ui=has(r'\b(?:react|vue|angular|frontend|front-end|user interfaces?|ui)\b',t)
        backend=has(r'\b(?:backend|back-end|fastapi|supabase|rest(?:ful)? apis?|api integration)\b',t)
        connection=has(r'\b(?:integrated|connected|full[- ]stack|using|with)\b',t)
        if action and ui and backend and connection:
            return ('direct','explicit_responsive_ui_backend_integration') if has(r'\bresponsive\s+(?:ui|user interfaces?|design|layouts?)\b',t) else ('transferable','frontend_backend_integration_responsiveness_unproven')
    if k=='graphics':
        action=has(r'\b(?:built|developed|implemented|created|integrated|rendered|engineered)\b',t)
        engine=has(r'\b(?:unity|unreal engine|godot|opengl|vulkan|directx|imgui|imnodes|webgl)\b',t)
        ui=has(r'\b(?:ui|user[- ]interfaces?|graphics|rendering|visuali[sz]ation|gameplay|simulation)\b',t)
        if action and has(r'\b(?:gameplay|game development|game mechanics|game ui|game interfaces?)\b',t) and ui and not engine:
            return 'transferable','explicit_game_ui_activity'
        if action and engine and ui:
            return ('direct','explicit_realtime_graphics_activity') if has(r'\b(?:real[- ]time|rendering|graphics|gameplay)\b',t) else ('transferable','interactive_engine_ui_activity')
    return 'none','no_scoped_technical_activity'

def test_pair(req,a,b):
    if kind(req)!='tests' or evaluate(req,a)[0]!='transferable' or evaluate(req,b)[0]!='transferable': return False
    authored=has(r'\b(?:created|wrote|authored|developed|implemented|added)\s+(?:(?:automated|frontend|backend|front-end|back-end|unit|integration|regression|software|api|and|end-to-end)\s+){0,8}tests?\b',a)
    execution=has(r'\b(?:ran|running|runs|executed|executing|automated)\b[^.;]{0,100}\b(?:tests?|test suite)\b',b)
    ci=has(r'\b(?:github actions|gitlab ci|jenkins|ci/cd|continuous integration|ci)\b',b)
    return authored and execution and ci

def parent(e):
    if e.get('section') not in {'projects','experience'}: return None
    m=re.fullmatch(r'(.+)\.bullets\[\d+\]',str(e.get('source','')))
    return (e['section'],m.group(1)) if m else None

def paired_hits(req,entries):
    for a in entries:
        for b in entries:
            if a is b or not parent(a) or parent(a)!=parent(b) or a.get('source')==b.get('source'): continue
            if test_pair(req,a['text'],b['text']):
                yield ('direct','same_project_test_authorship_and_ci_execution',a,b)

ORDER={'none':0,'weak':1,'transferable':2,'direct':3}
def apply_policy(rows,index,raw,*,coverage,similarity,acronym_map):
    from analysis_stability.qualification_duration_p3c2a import visible
    for row in rows:
        if not kind(row) or row.get('score_eligible') is False or row.get('evidence_eligible') is False: continue
        hits=[]; entries=[]
        for e in index:
            if e.get('section') not in {'projects','experience'} or '.bullets[' not in str(e.get('source','')) or not visible(e.get('text',''),raw): continue
            entries.append(e)
            label,reason=evaluate(row,e['text'])
            if label!='none': hits.append((label,reason,e,None))
        hits.extend(paired_hits(row,entries))
        hits.sort(key=lambda h:(-ORDER[h[0]],str(h[2].get('source',''))))
        if not hits and kind(row)!='graphics': continue
        label,reason,e,other=hits[0] if hits else ('none','no_realtime_graphics_witness',None,None)
        if kind(row)!='graphics' and ORDER[label]<ORDER.get(row.get('match_label'),0): continue
        old=row.get('match_label'); proof=[deepcopy(e)] if e else []; t=e['text'] if e else ''
        if other: proof.append(deepcopy(other)); t += ' '+other['text']
        cov,overlap=coverage(row['text'],t,acronym_map) if e else (0,0)
        for witness in proof:
            wc,_=coverage(row['text'],witness['text'],acronym_map)
            witness.update(reason=reason,evidence_similarity=f'{wc:.3f}')
        for key in ('capability_evidence_reselection','capability_none_recovery','v312a17_policy_audit','v312a14_candidate_audit','v312b219b_policy_audit','v312b219c_policy_audit','b229_recognition'): row.pop(key,None)
        row.update(match_label=label,match_value={'none':0.,'transferable':.55,'direct':1.}[label],evidence_strength={'none':0,'transferable':3,'direct':5}[label],evidence=proof,match_source=VERSION if proof else 'missing',match_coverage=round(cov,3),match_overlap_count=overlap,match_similarity=round(similarity(row['text'],t,acronym_map),3) if proof else 0.,p3c2d_audit={'previous_label':old,'result':label,'reason':reason,'policy_version':VERSION})
