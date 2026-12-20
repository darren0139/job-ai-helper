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
import time
import uuid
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

@contextmanager
def scratch_directory(parent,prefix):
    """Create a unique disposable directory under an explicitly chosen parent."""
    root=Path(parent).resolve(); root.mkdir(parents=True,exist_ok=True)
    path=root/(str(prefix)+uuid.uuid4().hex); path.mkdir()
    try:
        yield str(path)
    finally:
        shutil.rmtree(path)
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

def _stored_final_document_sha(value):
    if not isinstance(value,dict):return None
    document=value.get('document_analysis') or {}
    final=document.get('final') or {}
    return document.get('final_document_sha256') or final.get('final_document_sha256')


def bind_readonly_generation(database, case, bundle, base, final, repo_root):
    """Derive an exact case binding from a saved SQLite row without copying the DB."""
    path=Path(database).expanduser().resolve()
    require(path.is_file(),'Read-only source database is missing')
    db_digest=file_sha(path)
    uri=path.as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as con:
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
        row=con.execute(
            'SELECT v.id,v.application_id,v.generation_id,v.docx_path,v.fit_result_json,a.report_json '
            'FROM application_tailoring_versions v JOIN applications a ON a.id=v.application_id '
            'WHERE v.application_id=? AND v.generation_id=? ORDER BY v.id DESC LIMIT 1',
            (case['application_id'],case['generation_id']),
        ).fetchone()
        require(row is not None,'Read-only database has no exact application generation row')
        fit=json.loads(row['fit_result_json'] or '{}')
        db_report=json.loads(row['report_json'] or '{}')
        saved_jd=db_report.get('raw_jd_text')
        packet_jd=(bundle.get('analysis_report') or {}).get('raw_jd_text')
        base_sha=sha(base);final_sha=sha(final)
        jd_sha=sha(str(packet_jd or '').encode('utf-8'))
        require(packet_jd and saved_jd and sha(saved_jd.encode('utf-8'))==jd_sha,
                'Database row JD does not match the exact frozen bundle')
        source=((fit.get('fitting_input_snapshot') or {}).get('source_artifact') or {})
        bundle_fit=bundle.get('one_page_fitting_result') or {}
        bundle_source=((bundle_fit.get('fitting_input_snapshot') or {}).get('source_artifact') or {})
        require(fit.get('generation_id')==case['generation_id']
                and bundle_fit.get('generation_id')==case['generation_id'],
                'Database and bundle generation identities differ')
        require(source.get('sha256')==base_sha and bundle_source.get('sha256')==base_sha,
                'Database and bundle Selected Base identities differ')
        require(fit.get('fit_one_page') is True and fit.get('page_count')==1
                and bundle_fit.get('fit_one_page') is True and bundle_fit.get('page_count')==1,
                'Database-bound generation has no saved one-page verification')
        authority=None
        saved_path=row['docx_path']
        if saved_path:
            final_path=Path(saved_path).expanduser()
            if not final_path.is_absolute():final_path=(Path(repo_root)/final_path).resolve()
            if final_path.is_file() and file_sha(final_path)==final_sha:
                authority='database_docx_path_bytes'
        decision=((fit.get('b228_base_preservation') or {}).get('fitted_candidate_vs_selected_base') or {})
        if decision.get('candidate_docx_sha256')==final_sha:
            authority='native_preservation_candidate_sha256'
        receipt_rows=[]
        try:
            receipt_rows=con.execute(
                'SELECT result_json FROM application_tailoring_verifications '
                'WHERE application_id=? AND generation_id=? ORDER BY id DESC',
                (case['application_id'],case['generation_id']),
            ).fetchall()
        except sqlite3.Error:
            receipt_rows=[]
        phase8=next((json.loads(r['result_json'] or '{}') for r in receipt_rows
                     if _stored_final_document_sha(json.loads(r['result_json'] or '{}'))==final_sha),None)
        if phase8 is not None:authority='phase8_final_document_sha256'
        require(authority is not None,'Database row has no matching final DOCX byte or exact Phase 8/native receipt')
        saved_score=decision.get('after_score')
        score_authority='native_preservation_receipt' if saved_score is not None else None
        if phase8 is not None:
            saved_score=((phase8.get('after_stable_analysis') or {}).get('deterministic_alignment_score'))
            score_authority='phase8_receipt'
        return {
            'version':'b250g1-readonly-generation-binding-v1','database_sha256':db_digest,
            'generation_row_id':int(row['id']),'application_id':case['application_id'],
            'generation_id':case['generation_id'],'selected_base_docx_sha256':base_sha,
            'final_docx_sha256':final_sha,'jd_sha256':jd_sha,'page_count':1,
            'final_artifact_authority':authority,'saved_final_score':saved_score,
            'saved_score_authority':score_authority or 'exact_final_score_not_saved',
        }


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

def requirement_deltas(base, final):
    before=indexed_rows(base);after=indexed_rows(final)
    require(set(before)==set(after),'Requirement scope changed during fixed-document re-evaluation')
    changed=[]
    for rid in before:
        a,b=before[rid],after[rid]
        if (a.get('match_label'),a.get('evidence_strength'))!=(b.get('match_label'),b.get('evidence_strength')):
            changed.append({'requirement_id':rid,'text':b.get('text') or a.get('text'),
                'importance':b.get('importance') or a.get('importance'),
                'before':{'match_label':a.get('match_label'),'evidence_strength':a.get('evidence_strength'),
                          'evidence':a.get('evidence',[])},
                'after':{'match_label':b.get('match_label'),'evidence_strength':b.get('evidence_strength'),
                         'evidence':b.get('evidence',[])}})
    return changed

def candidate_selection_diagnostics(fit, final_sha256):
    joint=fit.get('b228_live_joint') or {};campaign=joint.get('campaign') or {}
    best=campaign.get('best_feasible') if isinstance(campaign.get('best_feasible'),dict) else {}
    restoration=joint.get('final_restoration') or {};restore_campaign=restoration.get('campaign') or {}
    restore_best=restore_campaign.get('best_feasible') if isinstance(restore_campaign.get('best_feasible'),dict) else {}
    joint_best_sha=best.get('docx_sha256');restore_best_sha=restore_best.get('docx_sha256')
    final_matches_joint=bool(joint_best_sha and joint_best_sha==final_sha256)
    final_matches_restore=bool(restore_best_sha and restore_best_sha==final_sha256)
    if final_matches_joint or final_matches_restore:
        selection_status='final_matches_saved_best_verified_feasible_receipt'
    elif joint.get('adopted') is False and joint.get('status')=='hold_incumbent':
        selection_status='incumbent_held_no_verified_feasible_challenger_recorded'
    elif joint:
        selection_status='not_demonstrated_by_saved_best_feasible_hash'
    else:
        selection_status='no_joint_candidate_rank_receipt_in_saved_generation'
    return {'status':selection_status,'version':joint.get('version'),'joint_status':joint.get('status'),
        'joint_adopted':joint.get('adopted'),'joint_adopted_docx_sha256':joint.get('adopted_docx_sha256'),
        'joint_final_matches_adopted':joint.get('adopted_docx_sha256')==final_sha256 if joint else None,
        'joint_render_requests':joint.get('render_requests'),'joint_constructed_candidate_count':campaign.get('constructed_candidate_count'),
        'joint_actual_renders':campaign.get('actual_renders'),'joint_native_verifications':campaign.get('native_verifications'),
        'joint_best_feasible_status':best.get('status'),'joint_best_feasible_docx_sha256':joint_best_sha,
        'final_matches_joint_best_feasible':final_matches_joint,
        'restoration_status':restoration.get('status'),'restoration_adopted':restoration.get('adopted'),
        'restoration_render_requests':restoration.get('render_requests'),
        'restoration_best_feasible_status':restore_best.get('status'),'restoration_best_feasible_docx_sha256':restore_best_sha,
        'final_matches_restoration_best_feasible':final_matches_restore,
        'candidate_artifacts_replayed_independently':False,
        'limitation':'This fixed-document benchmark verifies saved receipt hashes; it does not recreate or globally rank candidate artifacts absent from the frozen generation.'}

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
    database_binding=case.get('database_binding')
    if database_binding is not None:
        require(isinstance(database_binding,dict)
                and database_binding.get('version')=='b250g1-readonly-generation-binding-v1',
                'Unsupported read-only database generation binding')
        require(type(database_binding.get('generation_row_id')) is int and database_binding['generation_row_id']>0,
                'Database generation row ID is missing')
        require(re.fullmatch(r'[a-f0-9]{64}',str(database_binding.get('database_sha256') or '')) is not None,
                'Database content fingerprint is invalid')
        expected_binding={
            'application_id':app,'generation_id':gid,'selected_base_docx_sha256':base_hash,
            'final_docx_sha256':final_hash,'jd_sha256':jd_hash,'page_count':fit['page_count'],
        }
        require(all(database_binding.get(k)==v for k,v in expected_binding.items()),
                'Read-only database generation binding does not match the frozen artifacts')
        require(database_binding.get('final_artifact_authority') in {
            'database_docx_path_bytes','phase8_final_document_sha256','native_preservation_candidate_sha256',
        },'Database binding lacks an exact final-document authority')
    require(bool(decision) or receipt is not None or database_binding is not None,
            'No exact final DOCX binding; supply matching Phase 8, native-preservation, or read-only database identity')
    require(isinstance(bundle.get('project_tailoring_inputs',{}).get('evidence_items'),list),'Missing saved evidence pool')
    for field in ('protected_claims','protected_skills'):
        require(isinstance(case.get(field,[]),list) and all(isinstance(s,str) and s.strip() for s in case.get(field,[])),f'Invalid {field}')
    report_stable=report['stable_analysis']
    saved_base_score=decision.get('before_score')
    saved_final_score=decision.get('after_score')
    score_authority='native_preservation_receipt' if decision else None
    if receipt is not None:
        before=(receipt.get('before_stable_analysis') or {}).get('deterministic_alignment_score')
        after=(receipt.get('after_stable_analysis') or {}).get('deterministic_alignment_score')
        if saved_base_score is None:saved_base_score=before
        if saved_final_score is None:saved_final_score=after
        score_authority='phase8_receipt' if not decision else 'native_preservation_and_phase8_receipts'
    if saved_base_score is None:
        saved_base_score=report_stable.get('deterministic_alignment_score')
    if score_authority is None and database_binding is not None:
        saved_final_score=database_binding.get('saved_final_score')
        score_authority=database_binding.get('saved_score_authority') or 'exact_score_not_saved'
    policy_fields=('job_match_contract','match_version','scoring_version','taxonomy_version','registry_version',
                   'taxonomy_fingerprint','registry_fingerprint')
    policy_identity={k:report_stable.get(k) for k in policy_fields}
    requirement_scope=scope(report_stable)
    evidence_items=bundle.get('project_tailoring_inputs',{}).get('evidence_items',[])
    return {'base_sha256':base_hash,'final_sha256':final_hash,'jd_sha256':jd_hash,
            'canonical_requirement_scope_sha256':sha(canonical(requirement_scope)),
            'canonical_jd_identity_sha256':sha(canonical({'jd_sha256':jd_hash,'requirement_scope_sha256':sha(canonical(requirement_scope))})),
            'evidence_pool_sha256':sha(canonical(evidence_items)),
            'selected_projects_sha256':sha(canonical(bundle.get('tailored_projects_result'))),
            'selected_skills_sha256':sha(canonical(bundle.get('tailored_skills_result'))),
            'scoring_policy_identity':policy_identity,
            'saved_scoring_version':report_stable.get('scoring_version'),
            'saved_base_score':saved_base_score,'saved_final_score':saved_final_score,
            'saved_score_authority':score_authority or 'saved_analysis_report_base_only',
            'saved_page_count':fit['page_count'],
            'receipt_source':('phase8_and_or_native_preservation' if receipt is not None else
                              'read_only_database_generation' if database_binding is not None else 'native_preservation')}

def freeze(spec_path,target,repo,partial=False,allow_additional=False):
    target=outside(target,repo); require(not target.exists(),'Packet target already exists')
    spec=load(spec_path);require(spec.get('version')==VERSION,'Wrong spec version')
    cases=spec.get('cases');require(isinstance(cases,list) and cases,'No cases')
    ids=[c['case_id'] for c in cases]
    require(len(ids)==len(set(ids)) and (allow_additional or set(ids)<=set(REQUIRED)),'Duplicate or unknown case')
    complete=set(REQUIRED)<=set(ids)
    require(partial or (complete and (allow_additional or set(ids)==set(REQUIRED))),
            'Full packet requires all five frozen anchors; use --partial for exploratory runs')
    root=Path(spec_path).resolve().parent; target.parent.mkdir(parents=True,exist_ok=True)
    stage=target.parent/('.b247a-'+uuid.uuid4().hex); stage.mkdir(); inventory=[]
    try:
        for c in cases:
            paths={k:source_path(c[k],root) for k in ('bundle','base_docx','final_docx')}
            if c.get('phase8'): paths['phase8']=source_path(c['phase8'],root)
            content={k:p.read_bytes() for k,p in paths.items()}
            bundle=json.loads(content['bundle'].decode('utf-8-sig'))
            case_record=dict(c)
            if c.get('database'):
                database_path=source_path(c['database'],root)
                case_record['database_binding']=bind_readonly_generation(
                    database_path,c,bundle,content['base_docx'],content['final_docx'],repo
                )
            evidence=validate(case_record,bundle,content['base_docx'],content['final_docx'],
                              json.loads(content['phase8'].decode('utf-8-sig')) if 'phase8' in content else None,
                              allow_additional=allow_additional)
            folder=stage/c['case_id'];folder.mkdir()
            files={}
            for k,data in content.items():
                name=k+('.docx' if k.endswith('docx') else '.json');(folder/name).write_bytes(data)
                files[k]={'path':c['case_id']+'/'+name,'sha256':sha(data),'size':len(data)}
            inventory.append({**{k:c[k] for k in ('case_id','profile','application_id','generation_id')},
                              'protected_claims':c.get('protected_claims',[]),'protected_skills':c.get('protected_skills',[]),
                              'screening_required':c.get('screening_required',True),
                              **({'database_binding':case_record['database_binding']} if case_record.get('database_binding') else {}),
                              'files':files,'identity':evidence})
        darren_anchor=[c['identity'] for c in inventory if c['case_id'] in {'darren162_old','darren162_best','darren162_new'}]
        require(len({(x['base_sha256'],x['jd_sha256']) for x in darren_anchor})<=1,
                'The original App 162 historical anchor generations do not share exact Base/JD')
        # Distinct profiles are never inferred from application ID alone. Reject
        # accidentally using Darren's same Base as Keith's reference.
        require(not ({c['identity']['base_sha256'] for c in inventory if c['profile']=='keith'} & {x['base_sha256'] for x in darren_anchor}),'Cross-profile App 162 anchor Base collision')
        manifest=seal({'version':VERSION,'cases':inventory,'complete':complete})
        emit(stage/'manifest.json',manifest);require(not target.exists(),'Packet target appeared during capture');stage.rename(target)
        return {'status':'FROZEN' if manifest['complete'] else 'FROZEN_PARTIAL','packet':str(target),'digest':manifest['digest'],'cases':ids,'missing_cases':sorted(set(REQUIRED)-set(ids))}
    finally:
        if stage.exists():shutil.rmtree(stage)

def packet_cases(packet, *, allow_additional=False):
    root=Path(packet).resolve(); manifest=load(root/'manifest.json'); unseal(manifest)
    require(manifest.get('version')==VERSION,'Wrong packet version')
    cases=manifest['cases'];ids=[c['case_id'] for c in cases]
    complete=set(REQUIRED)<=set(ids)
    require(len(ids)==len(set(ids)) and (allow_additional or set(ids)<=set(REQUIRED))
            and manifest['complete']==complete,'Invalid packet inventory')
    loaded=[]
    for c in cases:
        content={}
        for key,entry in c['files'].items():
            p=(root/entry['path']).resolve();require(p.is_relative_to(root),'Packet path escapes root')
            data=p.read_bytes();require(len(data)==entry['size'] and sha(data)==entry['sha256'],'Packet file tampered: '+entry['path']);content[key]=data
        b=json.loads(content['bundle'].decode('utf-8-sig'))
        actual=validate(c,b,content['base_docx'],content['final_docx'],json.loads(content['phase8'].decode('utf-8-sig')) if 'phase8' in content else None,
                        allow_additional=allow_additional)
        recorded_identity=c['identity']
        require(isinstance(recorded_identity,dict)
                and all(actual.get(k)==v for k,v in recorded_identity.items()),
                'Case identity changed')
        # Older frozen packets may lack additive diagnostic fingerprints. The
        # exact source files are sealed in the packet, so refresh the loaded
        # identity from those bytes while retaining the manifest's integrity check.
        c['identity']=actual
        loaded.append((c,b,content))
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

def evidence_quality_diagnostics(final, final_text, screening):
    requirements=final.get('requirements') or {}
    false_positive_suspicions=[];weak_witnesses=[];false_negative_suspicions=[]
    for rid,row in requirements.items():
        label=row.get('match_label');evidence=row.get('evidence') or []
        missing_excerpts=[e for e in evidence if e.get('text') and norm(e.get('text')) not in norm(final_text)]
        if label!='none' and missing_excerpts:
            false_positive_suspicions.append({'requirement_id':rid,'match_label':label,
                'reason':'saved witness excerpt was not found in exact DOCX readback',
                'evidence':missing_excerpts})
        if label in {'weak','transferable'}:
            weak_witnesses.append({'requirement_id':rid,'match_label':label,
                'evidence_strength':row.get('evidence_strength'),'evidence':evidence})
    if screening.get('status')=='screened_fixed_frontier':
        for bullet in screening.get('bullets') or []:
            if bullet.get('admission')!='eligible':continue
            for hit in bullet.get('hits') or []:
                rid=hit.get('requirement_id');current=requirements.get(rid) or {}
                if current.get('match_label') in {'none','weak'} and hit.get('proposed_label') in {'direct','transferable'}:
                    false_negative_suspicions.append({'requirement_id':rid,'candidate_text':bullet.get('text'),
                        'candidate_project':bullet.get('current_project'),'candidate_label':hit.get('proposed_label'),
                        'reason':'eligible fixed-frontier source candidate maps to an uncovered/weak final row'})
    return {'false_positive_suspicions':false_positive_suspicions,
            'false_negative_suspicions':false_negative_suspicions,'weak_witnesses':weak_witnesses,
            'manual_confirmation':'none; all flags are automated suspicions requiring source review'}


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
    base_text=read_resume_docx(str(bp),preserve_complete_text=True)
    base_visible=represented_profile(build_final_resume_profile(sealed['resume_profile'],state),base_text)
    base_skills=sorted({norm(s) for vs in (base_visible.get('skills') or {}).values() for s in vs})
    from tailoring.final_uniqueness_b249d import audit_fit
    uniqueness=audit_fit(fit)
    out={'status':'verified_fixed_document','identity':c['identity'],'database_binding':c.get('database_binding'),
        'base':summarized(base),'final':summarized(after),'fresh_approval_ready':result.get('approval_ready'),
        'claim_review_required_count':lineage['claim_review_required_count'],'claim_lineage':lineage,
        'requirement_deltas_base_to_final':requirement_deltas(base,after),
        'historical_protection':{'historical_best_guard_replayed':False,
            'saved_selected_base_floor_ready':((fit.get('b228_base_preservation') or {}).get('fitted_candidate_vs_selected_base') or {}).get('approval_floor_ready'),
            'saved_selected_base_floor_reason':((fit.get('b228_base_preservation') or {}).get('fitted_candidate_vs_selected_base') or {}).get('approval_floor_reason'),
            'saved_generation_id':fit.get('generation_id'),
            'status':'saved receipt and exact historical documents reported; live historical best-draft decision not replayed by fixed-document adapter'},
        'candidate_selection_diagnostics':candidate_selection_diagnostics(fit,c['identity']['final_sha256']),
        'saved_page_count':fit['page_count'],'fresh_render':'NOT_RUN',
        'layout_diagnostics':{'saved_page_count':fit.get('page_count'),'saved_page_fill_ratio':fit.get('page_fill_ratio'),
            'saved_layout_geometry':fit.get('layout_geometry'),'saved_pdf_binding':(fit.get('b228_live_joint') or {}).get('adopted_pdf_sha256'),
            'fresh_native_render':'NOT_RUN'},
        'achievement_uniqueness':uniqueness,
        'skill_diagnostics':{'base_visible':base_skills,'final_visible':actual_skills,
            'selected_skill_lines':skills.get('skill_lines',[]),
            'saved_optimizer_skill_diagnostics':fit.get('optimizer_skill_diagnostics'),
            'saved_skill_selection':(b.get('tailored_skills_result') or {}).get('adaptive_fit_selection')},
        'projects':actual_projects,'skills':actual_skills,'protected_claims_missing':protected_missing,'protected_skills_missing':protected_skills_missing,
        'quality':audit(projects,skills,after),'active_facets':sorted(active),'marginal_quality':list(marginal_quality(projects,active)),
        'refreshed_bullet_metadata':links,'saved_same_policy_mismatch':(c['identity']['saved_scoring_version']==after.get('scoring_version') and ((c['identity']['saved_final_score'] is not None and c['identity']['saved_final_score']!=scores(after)['deterministic_alignment_score']) or (c['identity']['saved_base_score'] is not None and c['identity']['saved_base_score']!=scores(base)['deterministic_alignment_score']))),'historical_api_cost':b.get('api_cost_summary',{}),
        'screening':{'status':'NOT_RUN'}}
    if with_screen:
        try:out['screening']=screening(b,bp,c['identity']['base_sha256'],fit,base,after)
        except Exception as e:out['screening']={'status':'BLOCKED','reason':f'{type(e).__name__}: {e}'}
    out['evidence_quality_diagnostics']=evidence_quality_diagnostics(out['final'],text,out.get('screening') or {})
    require(file_sha(bp)==c['identity']['base_sha256'] and file_sha(fp)==c['identity']['final_sha256'],'Temporary input bytes changed during analysis')
    return out

def run(packet,output,repo,with_screen,allow_additional=False,case_ids=(),application_ids=(),profiles=(),execution_contexts=()):
    output=outside(output,repo);require(not output.exists(),'Output already exists');manifest,loaded=select_packet_cases(packet,case_ids=case_ids,application_ids=application_ids,profiles=profiles,execution_contexts=execution_contexts,allow_additional=allow_additional)
    require(not output.is_relative_to(Path(packet).resolve()),'Report must not modify frozen packet')
    identity=code_identity(repo); results={}
    sys.path.insert(0,str(repo));sys.dont_write_bytecode=True
    with scratch_directory(Path(repo)/'.private-replay'/'b250g2'/'fixed-run','b247a-') as td:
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
                    try:
                        screen=with_screen and c.get('screening_required',True)
                        result=evaluate(c,b,data,w,screen)
                        if with_screen and not screen:
                            result['screening']={'status':'NOT_AVAILABLE','reason':'Exact saved screening inputs were not present in this generation fixture.'}
                        results[c['case_id']]=result
                    except Exception as e:results[c['case_id']]={'status':'BLOCKED','reason':f'{type(e).__name__}: {e}','identity':c['identity']}
        finally:active[0]=False
    require(code_identity(repo)==identity,'Repository identity changed while benchmark ran')
    require(packet_cases(packet,allow_additional=allow_additional)[0]['digest']==manifest['digest'],'Frozen packet changed during benchmark')
    selected_results_complete=all(
        r.get('status')=='verified_fixed_document'
        and (not with_screen or not c.get('screening_required',True)
             or r.get('screening',{}).get('status')=='screened_fixed_frontier')
        for c,_,_ in loaded for r in [results.get(c['case_id'],{})]
    )
    filtered_selection=bool(case_ids or application_ids or profiles or execution_contexts)
    complete=selected_results_complete and (manifest['complete'] or filtered_selection)
    run_status=('COMPLETE_SELECTED_FIXED_DOCUMENT_RUN' if complete and filtered_selection and not manifest['complete']
                else 'COMPLETE_FIXED_DOCUMENT_RUN' if complete else 'INCOMPLETE_OR_BLOCKED')
    screened=sum(r.get('screening',{}).get('status')=='screened_fixed_frontier' for r in results.values())
    policy_versions=sorted({row.get('final',{}).get('scoring_version') for row in results.values()
                            if row.get('final',{}).get('scoring_version')})
    out=seal({'version':VERSION,'packet_digest':manifest['digest'],'complete_packet':manifest['complete'],'code':identity,
              'current_scoring_policy_versions':policy_versions,'screen_requested':with_screen,
              'selected_case_ids':[c['case_id'] for c,_,_ in loaded],'selected_case_count':len(loaded),
              'screened_case_count':screened,'status':run_status,
              'cases':results,'native_render':'NOT_RUN','native_campaign_replay':'NOT_RUN',
              'execution_constraints':{'network_access':'blocked','application_model_runner':'not_invoked'},
              'provider_call_telemetry':'not_measured'})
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
    if not (a['complete_packet'] and b['complete_packet'] and set(REQUIRED)<=set(a['cases'])
            and set(REQUIRED)<=set(b['cases']) and set(a['cases'])==set(b['cases'])):
        issues.append('incomplete_required_cohort')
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

def _score_native_replay(bundle, source, fit, document_sha):
    from tailoring.phase8_verification import build_phase8_verification
    from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report

    report = bundle["analysis_report"]
    jd = report["raw_jd_text"]
    sealed, _ = build_frozen_selected_base_document_report(baseline_report=report, jd_text=jd, source_artifact=source)
    fit = {**fit, "docx_path": str(fit["docx_path"]), "pdf_path": str(fit.get("pdf_path") or "")}
    result = build_phase8_verification(baseline_report=sealed, generation_state=generation(bundle, fit), raw_jd_text=jd)
    after = result["after_stable_analysis"]
    actual = result.get("document_analysis") or {}
    require(result.get("comparison_valid") is True
            and actual.get("final_document_sha256") == document_sha
            and (actual.get("final") or {}).get("jd_text_sha256") == sha(jd.encode("utf-8"))
            and scope(after) == scope(sealed["stable_analysis"]), "Fresh Phase 8 identity or scope mismatch")
    return {"status": "verified", "authority": "fresh_read_only_phase8", "version": after.get("scoring_version"),
            "metrics": scores(after)}


def replay_native_fitter(packet, *, repo, output, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), scratch=None, allow_additional=False):
    """Replay the production fitter against frozen saved Projects/Skills, offline."""
    output=outside(output,repo); require(not output.exists(),'Output already exists')
    manifest,loaded=select_packet_cases(packet,case_ids=case_ids,application_ids=application_ids,profiles=profiles,execution_contexts=execution_contexts,allow_additional=allow_additional)
    root=Path(repo).resolve(); work=Path(scratch).resolve() if scratch else root/'.private-replay'/'b250g2'/'native-fit'
    require(work.is_relative_to(root/'.private-replay'/'b250g2'),'Fitter scratch must be in ignored .private-replay\\\\b250g2')
    work.mkdir(parents=True,exist_ok=True); sys.path.insert(0,str(root)); sys.dont_write_bytecode=True
    import inspect,socket
    from resume_builder.native_render_cache_b230 import active_render_cache, environment_identity
    from contextlib import ExitStack
    from copy import deepcopy
    from taxonomy_discovery.offline_execution import offline_execution
    from resume_builder import docx_projects_skills_replacer as writer
    from unittest.mock import patch
    records=[]; started=time.perf_counter()
    for case,bundle,content in loaded:
        saved=deepcopy(bundle['one_page_fitting_result']); snap=saved.get('fitting_input_snapshot') or {}; invocation=snap.get('fitter_invocation') or {}
        require(bool(invocation),'Exact saved fitter invocation missing: '+case['case_id'])
        casework=work/case['case_id']; casework.mkdir(parents=True,exist_ok=True)
        base=casework/'base.docx'; base.write_bytes(content['base_docx']); source=deepcopy(snap.get('source_artifact') or {})
        require(source.get('sha256')==sha(content['base_docx']),'Base hash does not match saved fitter identity: '+case['case_id'])
        source['artifact_bytes']=content['base_docx']; accepted=inspect.signature(writer.generate_tailored_resume_copy_fit_one_page).parameters
        options={k:deepcopy(v) for k,v in invocation.items() if k in accepted}
        options.update(saved_resume_docx_path=base,application_id=case['application_id'],generation_id=case['generation_id'],source_artifact_identity=source,tailored_projects=deepcopy(bundle['tailored_projects_result']),tailored_skills=deepcopy(bundle['tailored_skills_result']))
        lock=saved.get('section_locks') or {}; options['lock_projects']=bool(lock.get('lock_projects',invocation.get('lock_projects',False))); options['lock_skills']=bool(lock.get('lock_skills',invocation.get('lock_skills',False)))
        def denied(*args,**kwargs): raise RuntimeError('offline native fitter attempted SQLite/network access')
        seq=iter(range(81000,90000))
        def safe_profile(suffix=None, prefix=None, dir=None):
            path = casework / f"{prefix or 'jai-lo-'}{next(seq)}{suffix or ''}"
            path.mkdir()
            return str(path)
        renderer = writer._find_libreoffice_executable()
        renderer_info = {"executable": renderer}
        if renderer:
            try:
                renderer_info["environment_fingerprint"] = environment_identity(renderer)
                renderer_info["executable_sha256"] = file_sha(Path(renderer))
                if sys.platform == "win32":
                    launcher = Path(renderer).with_suffix(".exe")
                    escaped = str(launcher).replace("'", "''")
                    command = f"(Get-Item -LiteralPath '{escaped}').VersionInfo.ProductVersion"
                    version = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                             capture_output=True, text=True, timeout=10, check=False)
                else:
                    version = subprocess.run([renderer, "--version"], capture_output=True, text=True, timeout=10, check=False)
                renderer_info["version"] = version.stdout.strip() if version.returncode == 0 else None
            except (OSError, subprocess.SubprocessError) as exc:
                renderer_info["identity_error"] = type(exc).__name__
        row = {"case_id": case["case_id"], "profile": case.get("profile"), "application_id": case["application_id"],
               "generation_id": case["generation_id"], "identity": {key: case["identity"][key] for key in
               ("base_sha256", "jd_sha256", "evidence_pool_sha256")}, "renderer": renderer_info,
               "saved_fitting_input_fingerprint": snap.get("fitting_input_fingerprint"),
               "cache": {"persistent_available": active_render_cache() is not None}}
        fit = {}
        begin = time.perf_counter()
        try:
            with ExitStack() as stack:
                stack.enter_context(offline_execution('B2.52 frozen native fitter replay'))
                stack.enter_context(patch.object(tempfile,'mkdtemp',safe_profile))
                for name in ('TAILORED_RESUME_DIR','PREVIEW_DIR','SAVED_RESUME_DIR'):
                    stack.enter_context(patch.object(writer,name,casework/name.lower()))
                for mod in (sqlite3,sqlite3.dbapi2):
                    stack.enter_context(patch.object(mod,'connect',denied))
                for method in ('connect','connect_ex'):
                    stack.enter_context(patch.object(socket.socket,method,denied))
                parameters = inspect.signature(writer.prepare_fitting_input_snapshot).parameters
                prepared = writer.prepare_fitting_input_snapshot(**{k: v for k, v in options.items() if k in parameters})
                actual = prepared.fitting_input_snapshot
                row["fitting_input_fingerprint"] = actual["fitting_input_fingerprint"]
                row["settings_fingerprint"] = sha(canonical(actual["fitter_invocation"]))
                row["fitter_settings"] = actual["fitter_invocation"]
                fit = writer.generate_tailored_resume_copy_fit_one_page(**options, prepared_fitting_input=prepared)
                docx = Path(fit.get("docx_path") or "")
                pdf = Path(fit.get("pdf_path") or "")
                pages = writer.count_pdf_pages(pdf) if pdf.is_file() else None
                row.update(docx_sha256=file_sha(docx) if docx.is_file() else None,
                           pdf_sha256=file_sha(pdf) if pdf.is_file() else None,
                           page_count=pages, fit_one_page=fit.get("fit_one_page") is True and pages == 1)
                if row["fit_one_page"]:
                    row["status"] = "completed"
                    try:
                        row["scoring"] = _score_native_replay(bundle, source, fit, row["docx_sha256"])
                    except Exception as exc:
                        row["scoring"] = {"status": "verification_unavailable", "error_type": type(exc).__name__}
                elif pages and pages > 1:
                    row["status"] = "multi_page"
                elif pages is None and fit.get("render_verification_failed"):
                    row["status"] = "renderer_timeout" if fit.get("libreoffice_timeout_count") else "renderer_failure"
                else:
                    row["status"] = "fit_verification_failed"
        except Exception as exc:
            row.update(status="execution_failed", error_type=type(exc).__name__)
        row.update(elapsed_seconds=round(time.perf_counter()-begin,3), fit_status=fit.get("fit_status"),
                   render_count=fit.get("candidate_states_rendered"),
                   reduction_render_count=fit.get("reduction_candidates_rendered"),
                   restoration_render_count=fit.get("restoration_candidates_rendered"),
                   stop_reason=fit.get("fitting_stop_reason") or fit.get("note"),
                   uniqueness=fit.get("achievement_uniqueness"),
                   measurements=[{key: attempt[key] for key in ("attempt_type", "page_count",
                       "page_fill_ratio", "quality_loss", "restoration_candidate", "render_cache_hit")
                       if key in attempt} for attempt in fit.get("attempts", [])])
        for key in ("render_cache_hits", "render_cache_misses", "libreoffice_elapsed_seconds",
                    "libreoffice_timeout_count", "libreoffice_last_batch_return_code", "libreoffice_process_count", "restored_change_count",
                    "permanently_rejected_restoration_count"):
            row[key] = fit.get(key)
        remaining = fit.get("remaining_active_reductions")
        if isinstance(remaining, list):
            row["remaining_reductions_by_type"] = dict(Counter(change.get("change_type") or "unknown"
                                                               for change in remaining))
        records.append(row)
    result={'version':'b250g2-native-fit-v1','status': 'COMPLETE' if all(r["status"] == "completed" for r in records) else 'INCOMPLETE_OR_BLOCKED',
            'packet_digest':manifest['digest'],'cases':records,'elapsed_seconds':round(time.perf_counter()-started,3),
            'execution_constraints':{'network_access':'blocked','database_access':'blocked'},'provider_call_telemetry':'not_measured',
            'replay_scope':'saved generated Projects/Skills plus exact fitter invocation; initial generation/source ranking and manager joint optimization are not replayed'}
    emit(output,result); return result

def _safe_manager_summary(value):
    """Keep numeric/status/identity diagnostics while dropping evidence and paths."""
    if not isinstance(value,dict): return None
    allowed={'status','error_type','scoring_version','scoring_policy_version','page_count','fit_one_page',
             'fitting_stop_reason','stop_reason','source_db_sha256','clone_db_sha256_before',
             'clone_db_sha256_after','source_database_integrity_verified','network_guard_enforced',
             'provider_call_telemetry','unchanged'}
    nested={'final','policy_transition','metrics','scores','verification','fitting','uniqueness',
            'native_fit','manager_path','source_database_integrity','offline_execution',
            'before','after','sidecars'}
    result={}
    for key,item in value.items():
        name=str(key).casefold()
        keep=(name in allowed or name.endswith(('_count','_seconds','_score','_sha256')))
        if (keep or name in {'-wal','-shm','-journal'}) and (isinstance(item,(str,int,float,bool)) or item is None):
            result[key]=item
        elif name in nested and isinstance(item,dict):
            child=_safe_manager_summary(item)
            if child: result[key]=child
        elif name in {'metrics','scores'} and isinstance(item,(list,tuple)):
            numeric=[x for x in item if isinstance(x,(int,float))]
            if numeric: result[key]=numeric
    return result or None

def replay_private_manager(packet=None, *, repo, output, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), manager_spec=None, manager_scratch=None, allow_additional=False):
    """Dispatch selected cases to the repository-managed isolated manager runner."""
    output=outside(output,repo); require(not output.exists(),'Output already exists')
    root=Path(repo).resolve(); runner=(root/'tools'/'manager_replay_v2.py').resolve()
    require(runner.is_file(),'Repository manager replay runner is missing')
    scratch=Path(manager_scratch).expanduser().resolve() if manager_scratch is not None else None
    require(scratch is not None,'Manager replay requires an explicit private --manager-scratch location')
    require(not scratch.is_relative_to(root),'Manager scratch must be outside the repository')
    require(packet is not None and manager_spec is not None,'Manager replay requires both --packet and --manager-spec')
    require(not Path(packet).expanduser().resolve().is_relative_to(root),'Manager packet must remain outside the repository')
    spec_path=Path(manager_spec).expanduser().resolve()
    require(spec_path.is_file() and not spec_path.is_relative_to(root),'Manager spec must be an explicitly supplied private file outside the repository')
    spec=load(spec_path); rows=spec.get('cases')
    require(isinstance(rows,list) and rows,'Private manager spec has no case list')
    manifest,packet_loaded=packet_cases(packet,allow_additional=allow_additional)
    require(spec.get('packet_digest')==manifest.get('digest'),'Private manager spec and packet digest differ')
    packet_cases_by_id={c['case_id']: c for c,_,_ in packet_loaded}
    keys=[]
    ids=set(case_ids); apps={int(x) for x in application_ids}; profs={str(x).casefold() for x in profiles}; contexts={str(x) for x in execution_contexts}
    for case in rows:
        key=str(case.get('case_id') or '')
        context=case.get('execution_context') or case.get('execution_fingerprint') or case.get('generation_id')
        if not key or (ids and key not in ids): continue
        if apps and int(case.get('application_id',-1)) not in apps: continue
        if profs and str(case.get('profile','')).casefold() not in profs: continue
        if contexts and str(context) not in contexts: continue
        require(key in packet_cases_by_id,'Private manager spec case is absent from its frozen packet')
        keys.append(key)
    require(bool(keys),'Manager spec selection matched no cases')
    require(len(keys)==len(set(keys)),'Duplicate case IDs in private manager spec selection')
    packet_digest=manifest['digest']; selection_source='private_manager_fixture_spec'; manager_spec_sha256=file_sha(spec_path)
    details_dir=output.parent/(output.stem+'.details')
    require(not details_dir.exists(),'Manager detail output directory already exists')
    output.parent.mkdir(parents=True,exist_ok=True)
    results=[]
    for key in keys:
        begin=time.perf_counter()
        detail_output=details_dir/(key+'.json')
        argv=[sys.executable,str(runner),'--repo',str(root),'--packet',str(Path(packet).resolve()),
              '--case-id',key,'--scratch-root',str(scratch),'--output',str(detail_output)]
        argv.extend(['--spec',str(spec_path)])
        proc=subprocess.run(argv,cwd=root,capture_output=True,text=True,timeout=3600,env={**os.environ,'LITELLM_LOCAL_MODEL_COST_MAP':'True','JOB_AI_HELPER_OFFLINE_REPLAY':'1'})
        row={'case_id':key,'status':'completed' if proc.returncode==0 else 'failed','return_code':proc.returncode,'elapsed_seconds':round(time.perf_counter()-begin,3),'stdout_sha256':sha(proc.stdout.encode()),'stderr_sha256':sha(proc.stderr.encode())}
        try: runner_payload=json.loads(proc.stdout)
        except (json.JSONDecodeError,TypeError):
            try: runner_payload=json.loads(proc.stderr)
            except (json.JSONDecodeError,TypeError): runner_payload=None
        row["source_generation_id"] = packet_cases_by_id[key].get("generation_id")
        safe_summary=_safe_manager_summary(runner_payload)
        if safe_summary: row['runner_summary']=safe_summary
        row['details_file']=detail_output.name
        results.append(row)
        if proc.returncode: break
    all_completed=all(x['status']=='completed' for x in results)
    result={'version':'b250g2-manager-dispatch-v2','status':'COMPLETE_MANAGER_REPLAY' if all_completed else 'INCOMPLETE_OR_BLOCKED','packet_digest':packet_digest,'manager_spec_sha256':manager_spec_sha256,'case_selection_source':selection_source,'case_count':len(results),'cases':results,'runner':'repository tools/manager_replay_v2.py','details_directory':details_dir.name,'offline_contract_requested':True,'provider_call_telemetry':'not_measured','production_database_isolation':'runner creates and routes to a disposable clone; source database integrity is recorded per case','manager_replay_isolated_by_runner':all_completed}
    emit(output,result); require(all(x['status']=='completed' for x in results),'Private manager replay failed; inspect the private runner result for the failing case')
    return result

def render_historical_documents(packet, *, repo, output, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), scratch=None, allow_additional=False):
    """Render selected frozen DOCX bytes with the production batch renderer."""
    output=outside(output,repo); require(not output.exists(),'Output already exists')
    manifest,loaded=select_packet_cases(packet,case_ids=case_ids,application_ids=application_ids,profiles=profiles,execution_contexts=execution_contexts,allow_additional=allow_additional)
    root=Path(repo).resolve(); work=Path(scratch).resolve() if scratch else root/'.private-replay'/'b250g2'/'native-render'
    require(work.is_relative_to(root/'.private-replay'/'b250g2'),'Native scratch must be in ignored .private-replay\\\\b250g2')
    work.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(root)); sys.dont_write_bytecode=True
    from resume_builder import docx_projects_skills_replacer as writer
    inputs=[]; records=[]
    for c,b,content in loaded:
        path=work/(c['case_id']+'-'+c['identity']['final_sha256'][:12]+'.docx')
        if path.exists(): require(file_sha(path)==c['identity']['final_sha256'],'Existing scratch DOCX differs from packet')
        else: path.write_bytes(content['final_docx'])
        inputs.append(path)
    cache_path=work/'native-render-cache.sqlite3'
    from resume_builder import native_render_cache_b230 as cache_module
    original=cache_module.begin_render_cache
    def isolated_cache(app_id,*,enabled=True,path=None,env_factory=None,cross_application=True):
        return original(app_id,enabled=enabled,path=cache_path,env_factory=env_factory,cross_application=cross_application)
    seq=iter(range(70000,80000))
    def safe_profile(prefix='jai-lo-'):
        path=work/(prefix+str(next(seq))); path.mkdir(exist_ok=True); return str(path)
    with patch.object(writer,'PREVIEW_DIR',work/'pdf'),patch.object(cache_module,'begin_render_cache',isolated_cache),patch.object(tempfile,'mkdtemp',safe_profile):
        rendered,diag=writer.convert_docx_batch_to_pdf_if_possible(inputs)
        for c,path in zip((x[0] for x in loaded),inputs):
            pdf=rendered.get(str(path.resolve())); row={'case_id':c['case_id'],'docx_sha256':file_sha(path),'expected_docx_sha256':c['identity']['final_sha256'],'status':'rendered' if pdf and Path(pdf).is_file() else 'native_render_unavailable'}
            if pdf and Path(pdf).is_file():
                row.update(pdf_sha256=file_sha(pdf),page_count=writer.count_pdf_pages(pdf))
            records.append(row)
    result={'version':'b250g2-native-render-v1','packet_digest':manifest['digest'],'renderer_diagnostics':diag,'cases':records,'execution_constraints':{'application_model_runner':'not_invoked'},'provider_call_telemetry':'not_measured','scratch':str(work)}
    emit(output,result); return result

def select_packet_cases(packet, *, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), allow_additional=False):
    manifest, loaded = packet_cases(packet, allow_additional=allow_additional)
    ids=set(case_ids); apps={int(x) for x in application_ids}; profs={str(x).casefold() for x in profiles}; contexts={str(x) for x in execution_contexts}
    selected=[]
    for case,bundle,content in loaded:
        context=case.get('execution_context') or case.get('execution_fingerprint') or case.get('generation_id')
        if ids and case['case_id'] not in ids: continue
        if apps and int(case['application_id']) not in apps: continue
        if profs and str(case.get('profile','')).casefold() not in profs: continue
        if contexts and str(context) not in contexts: continue
        selected.append((case,bundle,content))
    require(bool(selected),'Selection matched no frozen cases')
    return manifest,selected


def preflight(packet, *, repo, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), modes=('fixed',), scratch=None, allow_additional=False):
    manifest,loaded=select_packet_cases(packet,case_ids=case_ids,application_ids=application_ids,profiles=profiles,execution_contexts=execution_contexts,allow_additional=allow_additional)
    root=Path(repo).resolve(); work=Path(scratch).expanduser().resolve() if scratch else root/'.private-replay'/'b250g2'
    require(work.is_relative_to(root) and work!=root and work.name.startswith('b250g2'),'Replay scratch must use an ignored in-repository .private-replay\\b250g2 directory')
    supported={'fixed','native-render','native-fit','manager'}
    require(bool(set(modes)) and set(modes)<=supported,'Unknown execution mode')
    plans=[{'case_id':c['case_id'],'profile':c.get('profile'),'application_id':c.get('application_id'),'generation_id':c.get('generation_id'),'execution_context':c.get('execution_context') or c.get('execution_fingerprint') or c.get('generation_id'),'base_sha256':c['identity']['base_sha256'],'jd_sha256':c['identity']['jd_sha256'],'historical_final_sha256':c['identity']['final_sha256'],'modes':list(modes),'database_clone_required':'manager' in modes,'native_render_required':bool(set(modes)&{'native-render','native-fit','manager'})} for c,_,_ in loaded]
    return {'status':'PREFLIGHT_ONLY','packet_digest':manifest['digest'],'packet_complete':manifest['complete'],'planned_case_count':len(plans),'planned_cases':plans,'isolation_plan':{'repo':str(root),'scratch':str(work),'database_clones':'one disposable clone per manager case','render_cache':'per-case disposable cache under scratch','network_guard':'used by native-fit and manager replay; fixed-document scoring does not call a model runner'},'telemetry':'No execution or provider-call telemetry is collected by preflight.'}


def compare_reports(reference,candidate):
    if reference.get('version')==VERSION and candidate.get('version')==VERSION: return compare(reference,candidate)
    for obj in (reference,candidate):
        if obj.get('digest') is not None: unseal(obj)
    def rows(obj):
        value=obj.get('cases') or {}
        return value if isinstance(value,dict) else {x.get('case_id'):x for x in value if isinstance(x,dict)}
    before,after=rows(reference),rows(candidate); require(before and after,'No comparable per-case results')
    details={}; separated=[]
    for key in sorted(set(before)|set(after)):
        a,b=before.get(key),after.get(key)
        if a is None or b is None: separated.append({'case_id':key,'status':'unavailable_in_one_report'}); continue
        ai=a.get('artifact_identity') or a.get('identity') or {}; bi=b.get('artifact_identity') or b.get('identity') or {}
        def val(x,*names):
            for n in names:
                if x.get(n) is not None: return x[n]
        ids={'base':(val(ai,'base_docx_sha256','base_sha256'),val(bi,'base_docx_sha256','base_sha256')),'jd':(val(ai,'jd_text_sha256','jd_sha256'),val(bi,'jd_text_sha256','jd_sha256')),'evidence':(val(ai,'evidence_pool_sha256','evidence_sha256'),val(bi,'evidence_pool_sha256','evidence_sha256'))}
        # A manager replay's saved generation is an output; compare its input generation.
        ids["source_generation"] = tuple(row.get("source_generation_id") or row.get("generation_id")
                                         for row in (a, b))
        incompatible=[name for name,pair in ids.items() if all(pair) and pair[0]!=pair[1]]
        if incompatible: separated.append({'case_id':key,'status':'incompatible_context','different_identities':incompatible}); continue
        def score(c):
            scoring = c.get("scoring") or {}
            value = scoring.get("current_policy_historical_final") or scoring.get("metrics") or c.get("final") or {}
            return value.get('metrics') or value or ((c.get('final') or {}).get('native_metrics') or {}).get('metrics')
        av,bv=score(a),score(b); delta={k:bv[k]-av[k] for k in METRICS} if isinstance(av,dict) and isinstance(bv,dict) and all(isinstance(av.get(k),(int,float)) and isinstance(bv.get(k),(int,float)) for k in METRICS) else None
        pa, pb = ((row.get("scoring") or {}).get("version") or (row.get("scoring") or {}).get("saved_policy_version")
                  for row in (a, b))
        details[key]={'status':'compared','policy_relation':'same' if pa and pa==pb else 'different_or_unavailable','reference_policy':pa,'candidate_policy':pb,'score_delta':delta,'reference_uniqueness':a.get('achievement_uniqueness') or (a.get('fit_and_quality') or {}).get('achievement_uniqueness'),'candidate_uniqueness':b.get('achievement_uniqueness') or (b.get('fit_and_quality') or {}).get('achievement_uniqueness'),'reference_pages':a.get('page_count') or (a.get('fit_and_quality') or {}).get('native_page_count'),'candidate_pages':b.get('page_count') or (b.get('fit_and_quality') or {}).get('native_page_count')}
    return {'version':'b250g2-report-comparison-v1','status':'COMPARED_WITH_SEPARATIONS' if separated else 'COMPARED','reference_version':reference.get('version') or reference.get('schema_version'),'candidate_version':candidate.get('version') or candidate.get('schema_version'),'cases':details,'separated':separated,'note':'Unavailable legacy fields are not inferred.'}

def execute_replay(mode, *, packet=None, repo, output, case_ids=(), application_ids=(), profiles=(), execution_contexts=(), scratch=None, manager_spec=None, manager_scratch=None, allow_additional=False):
    """Dispatch one selected replay mode to its production-backed runner."""
    common={'packet':packet,'repo':repo,'output':output,'case_ids':case_ids,
            'application_ids':application_ids,'profiles':profiles,
            'execution_contexts':execution_contexts,'allow_additional':allow_additional}
    if mode=='native-render':
        require(packet is not None,'Native rendering requires --packet')
        return render_historical_documents(**common,scratch=scratch)
    if mode=='native-fit':
        require(packet is not None,'Native fitting requires --packet')
        return replay_native_fitter(**common,scratch=scratch)
    if mode=='manager':
        require(packet is not None and manager_spec is not None,'Manager replay requires both --packet and --manager-spec')
        return replay_private_manager(**common,manager_spec=manager_spec,manager_scratch=manager_scratch)
    raise Blocked('Unknown replay mode: '+str(mode))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path,default=Path.cwd()); sub=p.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('init-spec');s.add_argument('--output',type=Path,required=True);s.add_argument('--downloads',type=Path,default=Path.home()/'Downloads');s.add_argument('--darren-available',action='store_true',help='Template for the two already-exported App 162 drafts only')
    s=sub.add_parser('freeze');s.add_argument('--spec',type=Path,required=True);s.add_argument('--packet',type=Path,required=True);s.add_argument('--partial',action='store_true');s.add_argument('--allow-additional',action='store_true')
    s=sub.add_parser('verify');s.add_argument('--packet',type=Path,required=True);s.add_argument('--allow-additional',action='store_true')
    s=sub.add_parser('run');s.add_argument('--packet',type=Path,required=True);s.add_argument('--output',type=Path,required=True);s.add_argument('--screen',action='store_true');s.add_argument('--case-id',action='append',default=[]);s.add_argument('--app-id',action='append',type=int,default=[]);s.add_argument('--profile',action='append',default=[]);s.add_argument('--execution-context',action='append',default=[]);s.add_argument('--allow-additional',action='store_true')
    s=sub.add_parser('compare');s.add_argument('--reference',type=Path,required=True);s.add_argument('--candidate',type=Path,required=True);s.add_argument('--output',type=Path,required=True)
    s=sub.add_parser('preflight',help='Validate and print a read-only replay plan')
    s.add_argument('--packet',type=Path,required=True);s.add_argument('--case-id',action='append',default=[]);s.add_argument('--app-id',action='append',type=int,default=[]);s.add_argument('--profile',action='append',default=[]);s.add_argument('--execution-context',action='append',default=[]);s.add_argument('--mode',action='append',choices=['fixed','native-render','native-fit','manager'],default=[]);s.add_argument('--scratch',type=Path);s.add_argument('--allow-additional',action='store_true')
    s=sub.add_parser('replay',help='Execute selected native replay stages on frozen packet cases')
    s.add_argument('--packet',type=Path);s.add_argument('--mode',choices=['native-render','native-fit','manager'],required=True);s.add_argument('--output',type=Path,required=True);s.add_argument('--case-id',action='append',default=[]);s.add_argument('--manager-spec',type=Path);s.add_argument('--manager-scratch',type=Path);s.add_argument('--app-id',action='append',type=int,default=[]);s.add_argument('--profile',action='append',default=[]);s.add_argument('--execution-context',action='append',default=[]);s.add_argument('--scratch',type=Path);s.add_argument('--allow-additional',action='store_true')
    s=sub.add_parser('compare-any',help='Compare compatible B2.47a/B2.50g JSON reports')
    s.add_argument('--reference',type=Path,required=True);s.add_argument('--candidate',type=Path,required=True);s.add_argument('--output',type=Path,required=True)
    s=sub.add_parser('inventory');s.add_argument('--database',type=Path,required=True);s.add_argument('--app-id',type=int,required=True)
    a=p.parse_args(); repo=a.repo.resolve()
    try:
        if a.cmd=='init-spec':
            out=outside(a.output,repo);spec=template(a.downloads)
            if a.darren_available:spec['cases']=[c for c in spec['cases'] if c['case_id'] in {'darren162_old','darren162_new'}]
            emit(out,spec);r={'status':'SPEC_CREATED','path':str(out),'note':'Fill exact generation IDs and paths. Keith profile identity must be reviewed by operator.'}
        elif a.cmd=='freeze':r=freeze(a.spec,a.packet,repo,a.partial,a.allow_additional)
        elif a.cmd=='verify':m,_=packet_cases(a.packet,allow_additional=a.allow_additional);r={'status':'VERIFIED_PACKET' if m['complete'] else 'VERIFIED_PARTIAL_PACKET','digest':m['digest'],'cases':[c['case_id'] for c in m['cases']]}
        elif a.cmd=='run':r=run(a.packet,a.output,repo,a.screen,a.allow_additional,a.case_id,a.app_id,a.profile,a.execution_context)
        elif a.cmd=='compare':out=outside(a.output,repo);r=compare(load(a.reference),load(a.candidate));emit(out,r);r={'status':r['status'],'issues':r['issues'],'output':str(out),'release_gate':r['release_gate']}
        elif a.cmd=='replay':
            r=execute_replay(a.mode,packet=a.packet,repo=repo,output=a.output,case_ids=a.case_id,application_ids=a.app_id,profiles=a.profile,execution_contexts=a.execution_context,scratch=a.scratch,manager_spec=a.manager_spec,manager_scratch=a.manager_scratch,allow_additional=a.allow_additional)
        elif a.cmd=='compare-any':
            out=outside(a.output,repo); result=compare_reports(load(a.reference),load(a.candidate)); emit(out,result); r={'status':result['status'],'compared_case_count':len(result.get('cases',{})),'separated':result.get('separated',[]),'output':str(out)}
        elif a.cmd=='preflight':
            r=preflight(a.packet,repo=repo,case_ids=a.case_id,application_ids=a.app_id,profiles=a.profile,execution_contexts=a.execution_context,modes=a.mode or ['fixed'],scratch=a.scratch,allow_additional=a.allow_additional)
        else:r=inventory(a.database,a.app_id)
        print(json.dumps(r,indent=2,ensure_ascii=False));return 2 if r.get('status') in {'REVIEW_REQUIRED','INCOMPLETE_OR_BLOCKED'} else 0
    except (Blocked,ValueError,KeyError,OSError,TypeError,subprocess.SubprocessError,sqlite3.Error) as e:
        print('BLOCKED: '+str(e),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
