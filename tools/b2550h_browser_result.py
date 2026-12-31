"""H-3b: generation-specific browser and read-only persisted acceptance."""
import re
import json
import sqlite3
from pathlib import Path
from contextlib import closing, chdir
from hashlib import sha256

CAPTION = re.compile(r"Last Generate & Fit:\s*(completed|failed)\s*\|\s*normal Phase 9F\s*\|[^\n]*", re.I)
GENERATION = re.compile(r"restored generation=([0-9a-f]{32})\b", re.I)

def terminal_caption(text):
    matches = CAPTION.findall(text or '')
    rows = [m.group(0).strip() for m in CAPTION.finditer(text or '')]
    return rows[-1] if rows else ''

def fresh_snapshot(snapshot, baseline):
    result = dict(snapshot)
    caption = terminal_caption(result.get('text',''))
    if not result.get('production_error'):
        result['terminal'] = None
        if caption and caption != baseline:
            if CAPTION.match(caption).group(1).lower() == 'failed':
                result['terminal'] = 'failed'
            elif GENERATION.search(caption):
                result['terminal'] = 'completed'
    return result

def completed_generation(text):
    caption = terminal_caption(text)
    match = GENERATION.search(caption)
    if not match or not CAPTION.match(caption) or CAPTION.match(caption).group(1).lower() != 'completed':
        raise ValueError('No generation-specific normal completion caption')
    return match.group(1)

def phase8_pattern(gid):
    if not re.fullmatch('[0-9a-f]{32}',gid): raise ValueError('Invalid generation ID')
    return re.compile(r'Phase 8 loaded for '+re.escape(gid[:8])+r'\s*[—–-]\s*current exact fitted snapshot\.')

def require(ok, message):
    if not ok: raise ValueError(message)

def confined(workspace, value):
    require(bool(value), 'Missing artifact path')
    path=(workspace/Path(value)).resolve(strict=True)
    require(path.is_relative_to(workspace) and path.is_file(), 'Artifact outside workspace or absent')
    return path

SUCCESS = frozenset({'PASS_PUBLISHED', 'PASS_REVIEW_REQUIRED'})
REVIEW_ISSUES = frozenset({'verification_approval_readiness_failed', 'verification_verdict_invalid'})

def publication_outcome(execution, phase8, receipt, issues, rejection_events):
    require(bool(receipt.get('verification_fingerprint')) and bool(receipt.get('verified_generation_snapshot_fingerprint')), 'Missing receipt fingerprints')
    if phase8:
        require(not issues, 'Published receipt has validity issues: '+str(issues))
        require(execution['status'] in ('waiting_for_approval','completed'), 'Execution not at verified stage')
        for key in ('generation_id','verification_id','verification_fingerprint','verified_generation_snapshot_fingerprint'):
            require(phase8.get(key) and phase8[key]==receipt.get(key), 'Publication mismatch: '+key)
        require(execution.get('phase8_verification_id')==receipt['verification_id'] and execution.get('phase8_verification_fingerprint')==receipt['verification_fingerprint'], 'Execution receipt binding mismatch')
        return 'PASS_PUBLISHED'
    require(bool(issues) and set(issues)<=REVIEW_ISSUES, 'Missing publication without exclusively review-only issues: '+str(issues))
    require(execution['status']=='preparing' and not execution.get('phase8_verification_id') and not execution.get('phase8_verification_fingerprint'), 'Unexpected unpublished execution state')
    require(any(e.get('generation_id')==receipt['generation_id'] and e.get('verification_fingerprint')==receipt['verification_fingerprint'] and set(e.get('issues') or [])==set(issues) for e in rejection_events), 'No matching persisted review rejection event')
    return 'PASS_REVIEW_REQUIRED'

def verify_existing(workspace, application_id, generation_id=None, receipt_id=None):
    """No fitting, writes, server startup or receipt regeneration. Current policy is authoritative."""
    from database import tailoring_generation_control as control
    from database import phase9f_tailoring_execution_manager as manager
    from database.phase9f_session_revision import active_execution_row
    from database.tailoring_verification_manager import _row_to_result
    from tailoring.phase8_auto_verification import phase8_verification_is_current
    from pypdf import PdfReader
    workspace=Path(workspace).resolve(strict=True)
    database=confined(workspace,'data/applications.db')
    with chdir(workspace), closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN')
        current=active_execution_row(con,application_id)
        require(current is not None,'No current execution')
        execution=manager._row_to_execution(current)
        phase8=execution['stage_outputs'].get('normal_phase8') or {}
        gid=generation_id or phase8.get('generation_id')
        require(gid,'Explicit generation ID required for unpublished result')
        owner=active_execution_row(con,application_id,generation_id=gid)
        require(owner is not None and owner['execution_id']==current['execution_id'],'Generation owner is not current execution')
        require(manager.is_phase9f_normal_lifecycle_execution(execution),'Not a normal lifecycle execution')
        row=con.execute(control._JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',(application_id,gid)).fetchone()
        require(row is not None,'Published generation absent')
        rawfit=json.loads(row['fit_result_json'] or '{}')
        paths={k:confined(workspace,rawfit.get(k+'_path')) for k in ('docx','pdf')}
        for k,path in paths.items():
            require(confined(workspace,row[k+'_path'])==path,'Stored artifact path differs: '+k)
        saved=control._generation_from_row(row)
        fit=saved.get('fit_result') or {}
        settings=saved.get('generation_settings') or {}
        lineage=settings.get('generation_recovery') or {}
        lifecycle=settings.get('phase9f_f_normal_lifecycle') or {}
        require(lineage.get('current_execution_fingerprint')==execution['execution_fingerprint'],'Recovery execution mismatch')
        require((lifecycle.get('fit') or {}).get('status')=='completed' and fit.get('fit_one_page') is True,'Fit not complete')
        require(manager._normal_generation_matches_context(execution=execution,generation=saved),'Frozen generation context mismatch')
        require(manager._normal_generation_is_approvable(saved) and saved.get('status') in ('draft','approved'),'Generation not eligible for Phase 8')
        parent=lineage.get('historical_generation_id')
        require(parent and parent!=gid and con.execute('SELECT 1 FROM application_tailoring_versions WHERE application_id=? AND generation_id=?',(application_id,parent)).fetchone(),'Historical parent absent')
        receiptrow=con.execute('SELECT * FROM application_tailoring_verifications WHERE application_id=? AND generation_id=? ORDER BY created_at DESC,id DESC LIMIT 1',(application_id,gid)).fetchone()
        require(receiptrow is not None,'No exact receipt')
        rid=receiptrow['verification_id']
        require(not receipt_id or rid==receipt_id,'Expected receipt is not latest exact receipt')
        receipt=_row_to_result(receiptrow)
        require(receipt.get('verification_id')==rid and receipt.get('generation_id')==gid,'Receipt identity mismatch')
        require(phase8_verification_is_current(receipt,saved),'Production Phase 8 currentness check failed')
        issues=manager._phase8_validity_issues(verification=receipt,expected=receipt,execution={**execution,'generation_id':gid},require_approved=saved.get('status')=='approved')
        events=[json.loads(r['event_json'] or '{}') for r in con.execute('SELECT event_json FROM phase9f_tailoring_execution_events WHERE application_id=? AND execution_id=? AND event_type=?',(application_id,execution['execution_id'],'normal_phase8_verification_rejected'))]
        outcome=publication_outcome(execution,phase8,receipt,issues,events)
        require(outcome!='PASS_REVIEW_REQUIRED' or saved.get('status')=='draft','Review-only result must be a draft')
        digests={k:sha256(p.read_bytes()).hexdigest() for k,p in paths.items()}
        require(digests['docx']==(receipt.get('document_analysis') or {}).get('final_document_sha256'),'DOCX receipt hash mismatch')
        pages=len(PdfReader(str(paths['pdf'])).pages)
        require(pages==1,'PDF not one page')
        joint=fit.get('b228_live_joint') or {}
        expected=fit.get('pdf_sha256') or (fit.get('portfolio_quality_b1_final_audit') or {}).get('pdf_sha256')
        if not expected and joint.get('adopted_docx_sha256')==digests['docx']:
            expected=joint.get('adopted_pdf_sha256')
        require(not expected or expected==digests['pdf'],'PDF recorded hash mismatch')
        return {'status':outcome if expected else 'PARTIAL','publication_outcome':outcome,'approval_issues':issues,'publication_present':bool(phase8),'application_id':application_id,'generation_id':gid,'verification_id':rid,'execution_status':execution['status'],'phase8_current':True,'approval_ready':receipt.get('approval_ready'),'historical_parent_present':parent,'historical_unchanged':'not established without pre-run baseline','page_count':pages,'paths':{k:str(p) for k,p in paths.items()},'sha256':digests,'pdf_hash_authenticated':bool(expected),'limitations':[] if expected else ['No matching persisted PDF hash authority; observed hash and page count only']}
