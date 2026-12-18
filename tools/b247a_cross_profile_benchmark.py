"""B2.47a: frozen exact-document and screening benchmark. No production runner.

Run from the Job-AI-Helper checkout with its Python environment. Reports and
private packets are outside the checkout. Native fit/optimizer replay is a
separate acceptance stage; this tool never renders or approves a generation.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager, closing
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

VERSION = 'b247a-cross-profile-benchmark-v1'
REFERENCE_HEAD = 'c4ec2a45aec9f760761c7a9b1644422ea90d389d'
REQUIRED = {'darren162_old': ('darren',162,'690286d252dd4e3487d6906df572e843'),
            'darren162_best': ('darren',162,'ff295ec1437147a1b3dcc767767eaaad'),
            'darren162_new': ('darren',162,'7d5ba1fc1d26455bb4d62034f2f6b61e'),
            'keith25': ('keith',25,None), 'keith26': ('keith',26,None)}
METRICS = ('deterministic_alignment_score','required_core_coverage_score','preferred_coverage_score','evidence_strength_score')
RANK = {'none':0,'weak':1,'transferable':2,'direct':3}
HARD = {'required','core','deal_breaker'}
SCOPE_FIELDS = ('text','importance','score_eligible','evidence_eligible','tailoring_eligible','atomic_group_id','group_weight_fraction','scoring_parent_occurrence_id','source_provenance')

class Blocked(ValueError): pass

def require(test, message):
    if not test: raise Blocked(message)

def sha(data): return hashlib.sha256(data).hexdigest()
def file_sha(path): return sha(Path(path).read_bytes())
def canonical(value): return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
def norm(value): return ' '.join(str(value or '').split()).casefold()
def load(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def emit(path,value):
    with Path(path).open('x',encoding='utf-8') as out:
        json.dump(value,out,indent=2,ensure_ascii=False,allow_nan=False);out.write('\n')
def seal(value): return {**value,'digest':sha(canonical(value))}
def unseal(value):
    payload={k:v for k,v in value.items() if k!='digest'}
    require(value.get('digest')==sha(canonical(payload)), 'Manifest/report digest mismatch')
    return payload

def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.PIPE).decode('utf-8',errors='replace').strip()
def outside(path,repo):
    p=Path(path).expanduser().resolve(); root=Path(repo).resolve()
    require(not p.is_relative_to(root),f'Private output must be outside checkout: {p}')
    return p

def code_identity(repo):
    # Tracked runtime edits are allowed for candidate experiments, but identify
    # them exactly. Untracked runtime modules are reported and hashed as well.
    head=git(repo,'rev-parse','HEAD')
    branch=git(repo,'branch','--show-current')
    diff=subprocess.check_output(['git','-C',str(repo),'diff','--binary','HEAD','--'])
    names=subprocess.check_output(['git','-C',str(repo),'ls-files','--others','--exclude-standard','-z']).decode('utf-8',errors='strict').split('\0')
    files={}
    for name in names:
        if name and (Path(name).suffix.lower() in {'.py','.json','.toml','.yaml','.yml'}):
            p=Path(repo)/name
            if p.is_file(): files[name]=file_sha(p)
    return {'head':head,'branch':branch,'tracked_diff_sha256':sha(diff),'tracked_clean':not bool(diff),'untracked_code_hashes':files,
            'native_policy_env':os.environ.get('JOB_AI_HELPER_V312A17_NATIVE_FULLSTACK_POLICY','<default>')}

def template(downloads):
    d=Path(downloads)
    cases=[]
    for key,(profile,app,gid) in REQUIRED.items():
        known={
            'darren162_old':('app_162_openai_gpt-5.6-luna_debug_bundle_20261216_153805.json','Junior Software Application Engineer.docx',None),
            'darren162_new':('app_162_openai_gpt-5.6-luna_debug_bundle_20261216_222504.json','app_162_tailored_resume_20261216_221731_236551.docx','phase8_verification_7d5ba1fc.json'),
        }.get(key)
        cases.append({'case_id':key,'profile':profile,'application_id':app,'generation_id':gid or 'REPLACE_WITH_EXACT_GENERATION_ID',
            'bundle':str(d/(known[0] if known else 'REPLACE_'+key+'_debug_bundle.json')),
            'base_docx':str(d/('app162_exact_base/app162_exact_base.docx' if profile=='darren' else 'REPLACE_'+key+'_base.docx')),
            'final_docx':str(d/(known[1] if known else 'REPLACE_'+key+'_final.docx')),
            'phase8':str(d/known[2]) if known and known[2] else None,
            'protected_claims':[], 'protected_skills':[]})
    return {'version':VERSION,'cases':cases}

def source_path(value,root):
    require(isinstance(value,str) and value.strip(),'Missing source path')
    p=Path(value).expanduser();p=(p if p.is_absolute() else root/p).resolve()
    require(p.is_file(),f'Missing source: {p}')
    return p

def indexed_rows(stable):
    rows=stable.get('canonical_requirements')
    require(isinstance(rows,list) and rows,'Missing canonical requirements')
    by={}
    for r in rows:
        rid=r.get('requirement_id'); require(isinstance(rid,str) and rid and rid not in by,'Invalid or duplicate canonical ID')
        require(r.get('match_label') in RANK,'Unknown match label: '+rid)
        strength=r.get('evidence_strength');require(type(strength) in (int,float) and math.isfinite(strength),'Invalid evidence strength: '+rid)
        by[rid]=r
    return by

def scope(stable): return {rid:{k:r.get(k) for k in SCOPE_FIELDS} for rid,r in indexed_rows(stable).items()}

def scores(stable):
    out={k:stable.get(k) for k in METRICS}
    require(all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=100 for v in out.values()),'Missing or invalid native metrics')
    return out

def validate(case,bundle,base,final,receipt=None, *, allow_additional=False):
    key=case['case_id']
    require(isinstance(key,str) and bool(re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}',key)),
            'Invalid benchmark case key')
    if key in REQUIRED:
        profile,app,pinned=REQUIRED[key]
    else:
        require(allow_additional,'Unknown benchmark case: '+key)
        profile,app,pinned=case['profile'],case['application_id'],None
        require(isinstance(profile,str) and profile and type(app) is int and app > 0,
                'Missing private case profile or application')
    require(case['profile']==profile and case['application_id']==app,'Profile/application mismatch: '+key)
    gid=case['generation_id']; require(isinstance(gid,str) and re.fullmatch(r'[a-f0-9]{32}',gid) and (pinned is None or gid==pinned),'Wrong exact generation ID: '+key)
    fit=bundle['one_page_fitting_result']; report=bundle['analysis_report']; meta=bundle['debug_meta']
    require(meta.get('application_id')==app and fit.get('generation_id')==gid,'Debug bundle belongs to another application/generation')
    require(fit.get('fit_one_page') is True and fit.get('page_count')==1,'Saved generation is not one-page verified')
    require(fit.get('tailored_projects_used') and fit.get('tailored_skills_used'),'Missing exact fitted sections')
    require(bundle.get('tailored_projects_result') and bundle.get('tailored_skills_result'),'Missing original Projects/Skills inputs')
    source=fit['fitting_input_snapshot']['source_artifact']; require(source.get('artifact_type')=='docx','Non-DOCX selected source')
    base_hash,final_hash=sha(base),sha(final)
    require(source.get('sha256')==base_hash and source.get('byte_size')==len(base),'Exact Base bytes do not match source receipt')
    jd=report.get('raw_jd_text'); require(isinstance(jd,str) and jd.strip(),'Missing original raw JD')
    jd_hash=sha(jd.encode('utf-8')); scope(report['stable_analysis'])
    provenance=((report.get('meta') or {}).get('phase9f_b_document_score_provenance') or {}).get('identity') or {}
    require(not provenance or provenance.get('artifact_sha256')==base_hash,'Base provenance conflicts with fit source')
    decision=(fit.get('b228_base_preservation') or {}).get('fitted_candidate_vs_selected_base') or {}
    if decision:
        require(decision.get('application_id')==app and decision.get('generation_id')==gid and decision.get('candidate_docx_sha256')==final_hash and decision.get('base_docx_sha256')==base_hash and decision.get('jd_sha256')==jd_hash,'Saved native preservation receipt does not bind exact case')
    if receipt is not None:
        doc=receipt.get('document_analysis') or {}; starting=receipt.get('starting_document_contract') or {}
        require(receipt.get('application_id')==app and receipt.get('generation_id')==gid,'Wrong Phase 8 application/generation')
        require(doc.get('final_document_sha256')==final_hash and (doc.get('final') or {}).get('jd_text_sha256')==jd_hash,'Phase 8 exact document/JD mismatch')
        require(receipt.get('comparison_valid') is True and receipt.get('fit_one_page') is True and receipt.get('page_count')==1,'Phase 8 not a comparable one-page receipt')
        require(not starting.get('selected_base_docx_sha256') or starting['selected_base_docx_sha256']==base_hash,'Phase 8 Base hash mismatch')
    require(bool(decision) or receipt is not None,'No exact final DOCX binding; supply matching Phase 8 receipt')
    require(isinstance(bundle.get('project_tailoring_inputs',{}).get('evidence_items'),list),'Missing saved evidence pool')
    for field in ('protected_claims','protected_skills'):
        require(isinstance(case.get(field,[]),list) and all(isinstance(s,str) and s.strip() for s in case.get(field,[])),f'Invalid {field}')
    return {'base_sha256':base_hash,'final_sha256':final_hash,'jd_sha256':jd_hash,
            'saved_scoring_version':report['stable_analysis'].get('scoring_version'),
            'saved_base_score':decision.get('before_score'),'saved_final_score':decision.get('after_score'),
            'saved_page_count':fit['page_count'],'receipt_source':'phase8_and_or_native_preservation' if receipt is not None else 'native_preservation'}

def freeze(spec_path,target,repo,partial=False):
    target=outside(target,repo); require(not target.exists(),'Packet target already exists')
    spec=load(spec_path);require(spec.get('version')==VERSION,'Wrong spec version')
    cases=spec.get('cases');require(isinstance(cases,list) and cases,'No cases')
    ids=[c['case_id'] for c in cases];require(len(ids)==len(set(ids)) and set(ids)<=set(REQUIRED),'Duplicate or unknown case')
    require(partial or set(ids)==set(REQUIRED),'Full packet requires all five cases (use --partial for exploratory runs)')
    root=Path(spec_path).resolve().parent; target.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.b247a-',dir=target.parent)); inventory=[]
    try:
        for c in cases:
            paths={k:source_path(c[k],root) for k in ('bundle','base_docx','final_docx')}
            if c.get('phase8'): paths['phase8']=source_path(c['phase8'],root)
            content={k:p.read_bytes() for k,p in paths.items()}
            evidence=validate(c,json.loads(content['bundle'].decode('utf-8-sig')),content['base_docx'],content['final_docx'],json.loads(content['phase8'].decode('utf-8-sig')) if 'phase8' in content else None)
            folder=stage/c['case_id'];folder.mkdir()
            files={}
            for k,data in content.items():
                name=k+('.docx' if k.endswith('docx') else '.json');(folder/name).write_bytes(data)
                files[k]={'path':c['case_id']+'/'+name,'sha256':sha(data),'size':len(data)}
            inventory.append({**{k:c[k] for k in ('case_id','profile','application_id','generation_id')},'protected_claims':c.get('protected_claims',[]),'protected_skills':c.get('protected_skills',[]),'files':files,'identity':evidence})
        darren=[c['identity'] for c in inventory if c['profile']=='darren']
        require(len({(x['base_sha256'],x['jd_sha256']) for x in darren})<=1,'Darren comparison does not share exact Base/JD')
        # Distinct profiles are never inferred from application ID alone. Reject
        # accidentally using Darren's same Base as Keith's reference.
        require(not ({c['identity']['base_sha256'] for c in inventory if c['profile']=='keith'} & {x['base_sha256'] for x in darren}),'Cross-profile Base collision')
        manifest=seal({'version':VERSION,'cases':inventory,'complete':set(ids)==set(REQUIRED)})
        emit(stage/'manifest.json',manifest);require(not target.exists(),'Packet target appeared during capture');stage.rename(target)
        return {'status':'FROZEN' if manifest['complete'] else 'FROZEN_PARTIAL','packet':str(target),'digest':manifest['digest'],'cases':ids,'missing_cases':sorted(set(REQUIRED)-set(ids))}
    finally:
        if stage.exists():shutil.rmtree(stage)

def packet_cases(packet, *, allow_additional=False):
    root=Path(packet).resolve(); manifest=load(root/'manifest.json'); unseal(manifest)
    require(manifest.get('version')==VERSION,'Wrong packet version')
    cases=manifest['cases'];ids=[c['case_id'] for c in cases]; require(len(ids)==len(set(ids)) and (allow_additional or set(ids)<=set(REQUIRED)) and manifest['complete']==(set(ids)==set(REQUIRED)),'Invalid packet inventory')
    loaded=[]
    for c in cases:
        content={}
        for key,entry in c['files'].items():
            p=(root/entry['path']).resolve();require(p.is_relative_to(root),'Packet path escapes root')
            data=p.read_bytes();require(len(data)==entry['size'] and sha(data)==entry['sha256'],'Packet file tampered: '+entry['path']);content[key]=data
        b=json.loads(content['bundle'].decode('utf-8-sig'))
        actual=validate(c,b,content['base_docx'],content['final_docx'],json.loads(content['phase8'].decode('utf-8-sig')) if 'phase8' in content else None,
                        allow_additional=allow_additional)
        require(actual==c['identity'],'Case identity changed');loaded.append((c,b,content))
    return manifest,loaded

@contextmanager
def native_guard():
    # Exact-document analysis and candidate screening must not open a production
    # SQLite file or make a network call. No rendering/subprocess in this stage.
    original=sqlite3.connect
    def connect(database,*args,**kwargs):
        if str(database)!=':memory:': raise Blocked('Native benchmark attempted to open a SQLite file; use a separately reviewed isolated adapter')
        return original(database,*args,**kwargs)
    from unittest.mock import patch
    import socket
    def network(*a,**kw): raise Blocked('B2.47a forbids network access')
    with patch('sqlite3.connect',connect),patch('sqlite3.dbapi2.connect',connect),patch.object(socket.socket,'connect',network),patch.object(socket.socket,'connect_ex',network),patch('subprocess.Popen',network):
        from taxonomy_discovery.offline_execution import offline_execution
        with offline_execution('B2.47a forbids network access'): yield

def summarized(stable):
    return {'scoring_version':stable.get('scoring_version'),'metrics':scores(stable),'scope':scope(stable),
            'requirements':{rid:{'match_label':r['match_label'],'evidence_strength':r['evidence_strength'],'evidence':r.get('evidence',[]),'match_source':r.get('match_source')} for rid,r in indexed_rows(stable).items()}}

def generation(b,fit):
    return {'application_id':b['debug_meta']['application_id'],'generation_id':fit['generation_id'],'status':'draft','projects':deepcopy(b['tailored_projects_result']),'skills':deepcopy(b['tailored_skills_result']),'fit_result':fit}

def screening_settings(b):
    recorded=(b.get('generation_settings_provenance_v312b214') or {}).get('recorded') or {}
    fitting=recorded.get('fitting') or {}; effective=recorded.get('effective_fitting') or {}; gen=recorded.get('generation') or {}
    require(recorded.get('generation_id')==b['one_page_fitting_result']['generation_id'],'Missing exact recorded generation settings')
    require('adaptive_skills_mode' in fitting and 'adaptive_projects_mode' in fitting and 'allow_bullet_fusion' in fitting,'Incomplete recorded screening settings')
    settings={**fitting,**effective}
    # Use requested caller limits, not lock flags from an already-rendered
    # challenger. This is a fixed-frontier screening probe, not campaign replay.
    settings['max_bullets_per_project']=effective.get('requested_max_bullets_per_project') or gen.get('max_bullets')
    settings['max_projects']=effective.get('requested_max_projects') or gen.get('max_projects')
    require(type(settings['max_bullets_per_project']) is int and type(settings['max_projects']) is int,'Missing requested candidate limits')
    return settings

def screening(b,base_path,base_hash,fit,base,after):
    from tailoring.b228h_evidence_pool import build_source_pool
    from tailoring.b228h_candidate_search import propose_complete
    settings=screening_settings(b)
    pool=build_source_pool(base_path=base_path,base_sha256=base_hash,resume_profile=b['analysis_report']['resume_profile'],evidence_items=b['project_tailoring_inputs']['evidence_items'])
    moves,diagnostics=propose_complete(pool,deepcopy(b['tailored_projects_result']),deepcopy(fit),after,base,settings)
    require(isinstance(diagnostics,dict) and isinstance(diagnostics.get('bullets'),list),'Native screening receipt unavailable')
    return {'status':'screened_fixed_frontier','settings':settings,'source_limitations':pool.get('limitations',[]),
            'bullets':[{k:i.get(k) for k in ('text','current_project','admission','hits','shortlisted','shortlist_reason','candidate_families','metadata')} for i in diagnostics['bullets']],
            'skills':[{k:i.get(k) for k in ('text','admission','hits','shortlisted','shortlist_reason')} for i in diagnostics.get('skills',[])],
            'candidate_families':dict(Counter(m.get('strategy') or 'unknown' for m in moves)),
            'candidates':[{'strategy':m.get('strategy'),'project':m.get('project'),'bullet_added':m.get('bullet_added'),'bullet_removed':m.get('bullet_removed'),'skill_added':m.get('skill_added'),'skill_removed':m.get('skill_removed'),'gap_hits':m.get('gap_hits',[]),'marginal':m.get('b239g1_marginal',False)} for m in moves],
            'counters':{k:v for k,v in diagnostics.items() if k not in {'bullets','skills','projects'} and type(v) in (int,float,str,bool)}}

def evaluate(c,b,content,work,with_screen):
    from parse import read_resume_docx
    from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
    from tailoring.phase8_verification import build_phase8_verification,build_final_resume_profile
    from tailoring.document_grounded_analysis import represented_profile
    from tailoring.unified_content_quality_b243 import audit
    from tailoring.space_aware_marginal_b239g1 import activity,scope as active_scope,quality as marginal_quality
    from tailoring.technical_metadata_refresh_p3c2c2 import refresh_projects
    from tailoring.project_title_resolution_v1 import full_title
    bp=work/'base.docx'; fp=work/'final.docx';bp.write_bytes(content['base_docx']);fp.write_bytes(content['final_docx'])
    report=deepcopy(b['analysis_report']); jd=report['raw_jd_text'];old_scope=scope(report['stable_analysis'])
    source=deepcopy(b['one_page_fitting_result']['fitting_input_snapshot']['source_artifact']); source['artifact_bytes']=content['base_docx']
    require(not report.get('frozen_initial_resume_report'),'Separate Initial document requires its own authenticated adapter')
    # Exports for Phase9F selected-base sessions contain phase9f_b provenance,
    # not meta.document_analysis. If a separate authoritative path exists, stop
    # instead of quietly discarding it.
    require(not (report.get('meta') or {}).get('document_analysis'),'Existing Initial authority requires separate benchmark adapter')
    sealed,contract=build_frozen_selected_base_document_report(baseline_report=report,jd_text=jd,source_artifact=source)
    base=sealed['stable_analysis']; require(scope(base)==old_scope,'Native Base canonical scope changed; review required')
    fit=deepcopy(b['one_page_fitting_result']);fit['docx_path']=str(fp);fit['pdf_path']='';state=generation(b,fit)
    result=build_phase8_verification(baseline_report=sealed,generation_state=state,raw_jd_text=jd)
    actual=result.get('document_analysis') or {}; after=result['after_stable_analysis'];require(result.get('comparison_valid') is True,'Fresh Phase 8 comparison invalid')
    require(actual.get('final_document_sha256')==c['identity']['final_sha256'] and (actual.get('final') or {}).get('jd_text_sha256')==c['identity']['jd_sha256'],'Fresh verification did not bind exact bytes/JD')
    require(scope(after)==scope(base),'Native final canonical scope changed')
    lineage=result.get('claim_lineage') or {};require(type(lineage.get('claim_review_required_count')) is int,'Missing native claim review count')
    text=read_resume_docx(str(fp),preserve_complete_text=True); require(isinstance(text,str) and text.strip(),'Empty final DOCX readback')
    visible=represented_profile(build_final_resume_profile(sealed['resume_profile'],state),text)
    projects=fit['tailored_projects_used'];skills=fit['tailored_skills_used']; active=active_scope(after)
    actual_projects={}
    for row in visible.get('projects',[]):
        if not isinstance(row,dict):continue
        title=row.get('title');require(title and title not in actual_projects,'Missing/ambiguous visible project identity')
        bullets=row.get('bullets',[]);actual_projects[title]={'bullets':bullets,'facets':sorted(set().union(*(activity(t)&active for t in bullets)) if bullets else set())}
    actual_skills=sorted({norm(s) for vs in visible.get('skills',{}).values() for s in vs})
    # Compare metadata against actual document readback; do not award quality
    # for a project bullet that never reached the file.
    for row in projects['recommended_projects']:
        for bullet in row.get('draft_bullets',[]): require(norm(bullet) in norm(text),'Fitted bullet not visible in exact DOCX: '+str(full_title(row)))
    for row in skills['skill_lines']:
        for skill in row.get('items',[]): require(norm(skill) in actual_skills,'Fitted skill not visible in exact DOCX: '+str(skill))
    protected_missing=[s for s in c['protected_claims'] if norm(s) not in norm(text)]
    protected_skills_missing=[s for s in c['protected_skills'] if norm(s) not in actual_skills]
    refreshed=refresh_projects(deepcopy(projects),after)
    links=[{'project':full_title(row),'metadata':row.get('bullet_evidence_priorities',[])} for row in refreshed['recommended_projects']]
    out={'status':'verified_fixed_document','identity':c['identity'],'base':summarized(base),'final':summarized(after),'fresh_approval_ready':result.get('approval_ready'),
        'claim_review_required_count':lineage['claim_review_required_count'],'saved_page_count':fit['page_count'],'fresh_render':'NOT_RUN',
        'projects':actual_projects,'skills':actual_skills,'protected_claims_missing':protected_missing,'protected_skills_missing':protected_skills_missing,
        'quality':audit(projects,skills,after),'active_facets':sorted(active),'marginal_quality':list(marginal_quality(projects,active)),
        'refreshed_bullet_metadata':links,'saved_same_policy_mismatch':(c['identity']['saved_scoring_version']==after.get('scoring_version') and ((c['identity']['saved_final_score'] is not None and c['identity']['saved_final_score']!=scores(after)['deterministic_alignment_score']) or (c['identity']['saved_base_score'] is not None and c['identity']['saved_base_score']!=scores(base)['deterministic_alignment_score']))),'historical_api_cost':b.get('api_cost_summary',{}),
        'screening':{'status':'NOT_RUN'}}
    if with_screen:
        try:out['screening']=screening(b,bp,c['identity']['base_sha256'],fit,base,after)
        except Exception as e:out['screening']={'status':'BLOCKED','reason':f'{type(e).__name__}: {e}'}
    require(file_sha(bp)==c['identity']['base_sha256'] and file_sha(fp)==c['identity']['final_sha256'],'Temporary input bytes changed during analysis')
    return out

def run(packet,output,repo,with_screen):
    output=outside(output,repo);require(not output.exists(),'Output already exists');manifest,loaded=packet_cases(packet)
    require(not output.is_relative_to(Path(packet).resolve()),'Report must not modify frozen packet')
    identity=code_identity(repo); results={}
    sys.path.insert(0,str(repo));sys.dont_write_bytecode=True
    with tempfile.TemporaryDirectory(prefix='b247a-fixed-') as td:
        # Enforce ordinary Python write operations within the disposable worker
        # folder. A native subprocess or file SQLite is separately blocked.
        # This is a guard, not an OS sandbox; no app/DB manager is invoked.
        root=Path(td).resolve()
        def audit_hook(event,args):
            if event=='open' and len(args)>=3:
                path,mode,flags=args[:3]
                writing=(isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
                if writing and not isinstance(path,int):
                    require(Path(os.fsdecode(path)).resolve().is_relative_to(root),'Unexpected file write outside temporary work folder')
            if event in {'os.remove','os.rmdir','os.mkdir','os.rename','os.chmod','os.utime','os.link','os.symlink'}:
                # Python shutil uses dir_fd for cleanup; relative paths using
                # dir_fd cannot be safely resolved here. Guard only native run.
                paths=args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]
                for index,path in enumerate(paths):
                    if isinstance(path,(str,bytes,os.PathLike)):
                        p=Path(os.fsdecode(path))
                        if not p.is_absolute():
                            fd_index=({'os.remove':1,'os.rmdir':1,'os.mkdir':2,'os.rename':2+index,'os.link':2+index,'os.chmod':2,'os.utime':3}).get(event)
                            fd=args[fd_index] if fd_index is not None and len(args)>fd_index else None
                            if isinstance(fd,int) and fd>=0:
                                link=Path('/proc/self/fd')/str(fd)
                                require(link.exists(),'Cannot authenticate relative directory handle')
                                p=link.resolve()/p
                        require(p.resolve().is_relative_to(root),'Unexpected file mutation outside temporary work folder')
        active=[True]
        def guarded(event,args):
            if active[0]:audit_hook(event,args)
        sys.addaudithook(guarded)
        try:
            # Native baseline builder uses its own TemporaryDirectory: route
            # all Python temp files to this sandbox during scoring.
            with patch('tempfile.tempdir',str(root)),native_guard():
                for c,b,data in loaded:
                    w=root/c['case_id'];w.mkdir()
                    try:results[c['case_id']]=evaluate(c,b,data,w,with_screen)
                    except Exception as e:results[c['case_id']]={'status':'BLOCKED','reason':f'{type(e).__name__}: {e}','identity':c['identity']}
        finally:active[0]=False
    require(code_identity(repo)==identity,'Repository identity changed while benchmark ran')
    require(packet_cases(packet)[0]['digest']==manifest['digest'],'Frozen packet changed during benchmark')
    complete=manifest['complete'] and all(r.get('status')=='verified_fixed_document' and (not with_screen or r['screening']['status']=='screened_fixed_frontier') for r in results.values())
    out=seal({'version':VERSION,'packet_digest':manifest['digest'],'complete_packet':manifest['complete'],'code':identity,'screen_requested':with_screen,'status':'COMPLETE_FIXED_DOCUMENT_RUN' if complete else 'INCOMPLETE_OR_BLOCKED','cases':results,'native_render':'NOT_RUN','native_campaign_replay':'NOT_RUN','paid_calls':'network_blocked; no model runner invoked'})
    output.parent.mkdir(parents=True,exist_ok=True);emit(output,out)
    return {'status':out['status'],'output':str(output),'cases':{k:{'status':v['status'],'reason':v.get('reason'),'base':v.get('base',{}).get('metrics'),'final':v.get('final',{}).get('metrics'),'screening':v.get('screening',{}).get('status')} for k,v in results.items()},'same_policy_darren':{k:v.get('final',{}).get('metrics') for k,v in results.items() if k.startswith('darren')},'release_gate':'NOT_RUN_NATIVE_FITTING'}

def row_changes(before,after):
    if before['scope']!=after['scope']:return [{'kind':'canonical_scope_changed'}]
    changes=[]
    for rid,a in before['requirements'].items():
        b=after['requirements'][rid]; hard=before['scope'][rid]['importance'] in HARD and before['scope'][rid].get('score_eligible') is not False
        label_delta=RANK[b['match_label']]-RANK[a['match_label']]; strength_delta=b['evidence_strength']-a['evidence_strength']
        if label_delta or strength_delta or a['evidence']!=b['evidence']:
            changes.append({'kind':'requirement_change','requirement_id':rid,'text':before['scope'][rid]['text'],'hard':hard,'label_before':a['match_label'],'label_after':b['match_label'],'strength_before':a['evidence_strength'],'strength_after':b['evidence_strength'],'loss':label_delta<0 or strength_delta<0,'witness_changed':a['evidence']!=b['evidence'],'before_evidence':a['evidence'],'after_evidence':b['evidence']})
    return changes

def screen_index(screen):
    out={}
    for row in screen.get('bullets',[]):
        key=(str(row.get('current_project') or ''),str(row.get('text') or ''))
        for h in row.get('hits') or []:
            rid=h.get('requirement_id');out[(key,rid)]=max(out.get((key,rid),0),RANK.get(h.get('proposed_label'),0))
    return out

def compare(a,b):
    unseal(a);unseal(b);require(a.get('version')==b.get('version')==VERSION,'Incompatible report versions')
    require(a['packet_digest']==b['packet_digest'],'Reports use different frozen inputs')
    require(a['screen_requested']==b['screen_requested'],'Screening modes differ')
    issues=[];details={}
    if not (a['complete_packet'] and b['complete_packet'] and set(a['cases'])==set(b['cases'])==set(REQUIRED)): issues.append('incomplete_required_cohort')
    if a['code']['head']!=REFERENCE_HEAD or not a['code']['tracked_clean']:issues.append('reference_not_clean_c4ec2a45_checkpoint')
    if not a['screen_requested']:issues.append('level2_screening_not_requested')
    if a['code'].get('native_policy_env')!=b['code'].get('native_policy_env'):issues.append('runtime_policy_environment_changed')
    allowed={'tools/b247a_cross_profile_benchmark.py','tests/test_b247a_cross_profile_benchmark.py','docs/b247a_cross_profile_benchmark.md'}
    if set(a['code'].get('untracked_code_hashes',{}))-allowed:issues.append('reference_has_unreviewed_untracked_code')
    for key in sorted(set(a['cases'])|set(b['cases'])):
        x=a['cases'].get(key,{}); y=b['cases'].get(key,{})
        if x.get('status')!='verified_fixed_document' or y.get('status')!='verified_fixed_document':issues.append(key+':missing_verified_case');continue
        require(x['identity']==y['identity'],'Case changed: '+key)
        d={'base_changes':row_changes(x['base'],y['base']),'final_changes':row_changes(x['final'],y['final']),
           'base_metrics_delta':{k:y['base']['metrics'][k]-x['base']['metrics'][k] for k in METRICS},'final_metrics_delta':{k:y['final']['metrics'][k]-x['final']['metrics'][k] for k in METRICS},'review':[]}
        for stage in ('base','final'):
            if any(c['kind']=='canonical_scope_changed' or c.get('loss') for c in d[stage+'_changes']):d['review'].append(stage+'_native_requirement_loss_or_scope_change')
            if any(d[stage+'_metrics_delta'][k]<0 for k in METRICS):d['review'].append(stage+'_metric_decrease')
        if x.get('saved_same_policy_mismatch'):d['review'].append('reference_does_not_reproduce_saved_same_policy_score')
        if y['claim_review_required_count']!=0 or (x['fresh_approval_ready'] and not y['fresh_approval_ready']):d['review'].append('claim_or_approval_regression')
        if y['protected_claims_missing'] or y['protected_skills_missing']:d['review'].append('explicit_protection_missing')
        if set(x['skills'])-set(y['skills']) or set(x['projects'])-set(y['projects']):d['review'].append('document_readback_breadth_regression')
        facets={p:sorted(set(v['facets'])-set(y['projects'].get(p,{}).get('facets',[]))) for p,v in x['projects'].items()};d['lost_recognized_facets']={p:v for p,v in facets.items() if v}
        if d['lost_recognized_facets']:d['review'].append('previously_recognized_facets_lost')
        if a['screen_requested']:
            if x['screening']['status']!='screened_fixed_frontier' or y['screening']['status']!='screened_fixed_frontier':d['review'].append('screening_unavailable')
            else:
                l,r=screen_index(x['screening']),screen_index(y['screening']);d['lost_screening_signals']=[{'project':k[0][0],'bullet':k[0][1],'requirement_id':k[1],'before_rank':v,'after_rank':r.get(k,0)} for k,v in l.items() if r.get(k,0)<v]
                if d['lost_screening_signals']:d['review'].append('screening_signal_loss_requires_review_not_automatic_regression')
                d['candidate_families_before']=x['screening']['candidate_families'];d['candidate_families_after']=y['screening']['candidate_families']
        if d['review']:issues.extend(key+':'+s for s in d['review'])
        details[key]=d
    return seal({'version':VERSION,'status':'REVIEW_REQUIRED' if issues else 'PASS_FIXED_DOCUMENT_AND_SCREENING_ONLY','issues':issues,'details':details,'reference_code':a['code'],'candidate_code':b['code'],'packet_digest':a['packet_digest'],'release_gate':'NOT_RUN_NATIVE_FIT_AND_CAMPAIGN_REPLAY'})

def inventory(db,app):
    p=Path(db).resolve();require(p.is_file(),'Database not found')
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
        rows=con.execute('SELECT id,generation_id,docx_path,fit_result_json FROM application_tailoring_versions WHERE application_id=? ORDER BY id DESC',(app,)).fetchall()
        out=[]
        for row in rows:
            fit=json.loads(row['fit_result_json'] or '{}'); d=(fit.get('b228_base_preservation') or {}).get('fitted_candidate_vs_selected_base') or {}
            out.append({'row_id':row['id'],'generation_id':row['generation_id'],'docx_path':row['docx_path'],'saved_page_count':fit.get('page_count'),'historical_score':d.get('after_score'),'final_sha256':d.get('candidate_docx_sha256'),'base_sha256':d.get('base_docx_sha256'),'scoring_version':(d.get('native_identity') or {}).get('scoring_version')})
    return {'database':str(p),'application_id':app,'generations':out,'note':'Inventory only. Export exact matching debug bundle and receipt; do not substitute latest application report for historical generation.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path,default=Path.cwd()); sub=p.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('init-spec');s.add_argument('--output',type=Path,required=True);s.add_argument('--downloads',type=Path,default=Path.home()/'Downloads');s.add_argument('--darren-available',action='store_true',help='Template for the two already-exported App 162 drafts only')
    s=sub.add_parser('freeze');s.add_argument('--spec',type=Path,required=True);s.add_argument('--packet',type=Path,required=True);s.add_argument('--partial',action='store_true')
    s=sub.add_parser('verify');s.add_argument('--packet',type=Path,required=True)
    s=sub.add_parser('run');s.add_argument('--packet',type=Path,required=True);s.add_argument('--output',type=Path,required=True);s.add_argument('--screen',action='store_true')
    s=sub.add_parser('compare');s.add_argument('--reference',type=Path,required=True);s.add_argument('--candidate',type=Path,required=True);s.add_argument('--output',type=Path,required=True)
    s=sub.add_parser('inventory');s.add_argument('--database',type=Path,required=True);s.add_argument('--app-id',type=int,required=True)
    a=p.parse_args(); repo=a.repo.resolve()
    try:
        if a.cmd=='init-spec':
            out=outside(a.output,repo);spec=template(a.downloads)
            if a.darren_available:spec['cases']=[c for c in spec['cases'] if c['case_id'] in {'darren162_old','darren162_new'}]
            emit(out,spec);r={'status':'SPEC_CREATED','path':str(out),'note':'Fill exact generation IDs and paths. Keith profile identity must be reviewed by operator.'}
        elif a.cmd=='freeze':r=freeze(a.spec,a.packet,repo,a.partial)
        elif a.cmd=='verify':m,_=packet_cases(a.packet);r={'status':'VERIFIED_PACKET' if m['complete'] else 'VERIFIED_PARTIAL_PACKET','digest':m['digest'],'cases':[c['case_id'] for c in m['cases']]}
        elif a.cmd=='run':r=run(a.packet,a.output,repo,a.screen)
        elif a.cmd=='compare':out=outside(a.output,repo);r=compare(load(a.reference),load(a.candidate));emit(out,r);r={'status':r['status'],'issues':r['issues'],'output':str(out),'release_gate':r['release_gate']}
        else:r=inventory(a.database,a.app_id)
        print(json.dumps(r,indent=2,ensure_ascii=False));return 2 if r.get('status') in {'REVIEW_REQUIRED','INCOMPLETE_OR_BLOCKED'} else 0
    except (Blocked,ValueError,KeyError,OSError,TypeError,subprocess.SubprocessError,sqlite3.Error) as e:
        print('BLOCKED: '+str(e),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
