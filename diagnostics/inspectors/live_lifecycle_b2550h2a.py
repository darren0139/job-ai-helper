"""Read-only persisted lifecycle inspection. Never authorizes migration or fitting."""
import hashlib
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from database.phase9f_session_revision import active_execution_row, exists

FIELDS = ('execution_fingerprint','confirmation_fingerprint','phase9e_decision_fingerprint','exact_jd_identity_fingerprint','evidence_snapshot_fingerprint','section_scope_fingerprint')


def obj(value):
    result = json.loads(value or '{}')
    if not isinstance(result, dict):
        raise ValueError('Expected JSON object')
    return result


def compare(a, b):
    return {'state': 'unknown' if a is None or b is None or a == '' or b == '' else 'equal' if a == b else 'different', 'current': a, 'historical': b}


def artifact(value, root):
    if not value:
        return {'state': 'not_recorded'}
    root = Path(root).resolve()
    path = Path(value)
    path = (path if path.is_absolute() else root / path).resolve()
    result = {'path': str(path), 'authentication': 'not_performed'}
    if not path.is_relative_to(root):
        return {**result, 'state': 'outside_workspace'}
    try:
        if not path.is_file():
            return {**result, 'state': 'missing'}
        with path.open('rb') as f:
            data = f.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
            return {**result, 'state': 'oversized'}
        return {**result, 'state': 'present', 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    except OSError as exc:
        return {**result, 'state': 'unreadable', 'error': str(exc)}


def inspect_generation(con, app, current, row, root):
    gid = row['generation_id']
    result = {'generation_id': gid, 'recovery_authorized': False}
    try:
        settings = obj(row['generation_settings_json'])
        lifecycle = settings.get('phase9f_f_normal_lifecycle') or {}
        p = lifecycle.get('provenance') or {}
        fields = {k: compare(current.get(k), p.get(k)) for k in FIELDS}
        result.update(fingerprints=fields, context_matches=all(v['state']=='equal' for v in fields.values()), generation_status=lifecycle.get('generation_status'))
        historical = None
        try:
            historical = active_execution_row(con, app, generation_id=gid)
            result['historical_owner'] = 'resolved' if historical is not None else 'unavailable'
        except (ValueError, sqlite3.Error, KeyError, IndexError) as exc:
            result['historical_owner'] = 'unresolved'
            result['ownership_error'] = str(exc)
        identity = obj(current.get('semantic_identity_json'))
        jd = identity.get('exact_jd') or {}
        old = p.get('exact_jd') or {}
        result['jd'] = {k: compare(jd.get(k), old.get(k)) for k in ('raw_jd_sha256','canonical_jd_id','source_version_id','canonical_requirement_fingerprint')}
        a,b = jd.get('canonical_requirement_ids'), old.get('canonical_requirement_ids')
        result['requirement_ids'] = {'state':'unknown'}
        if isinstance(a,list) and isinstance(b,list) and a and b and all(isinstance(x,str) for x in a+b):
            result['requirement_ids'] = {'state':'equal' if a==b else 'different','added':sorted(set(a)-set(b)), 'removed':sorted(set(b)-set(a)), 'order_equal':a==b,'authority':'stored_ids_only'}
        result['source'] = {k: compare(current.get(k), p.get(k)) for k in ('starting_snapshot_fingerprint','confirmed_intensity')}
        result['scope'] = {'enabled_sections':compare(obj(current.get('section_scope_json')).get('enabled_sections'), p.get('enabled_sections'))}
        if historical is not None:
            now, then = obj(current.get('section_scope_json')), obj(historical['section_scope_json'])
            for k in ('policy_version','phase9a_version','projects_addressable','skills_addressable','addressability_mode','selected_evidence_ids','selected_evidence_fingerprint'):
                result['scope'][k] = compare(now.get(k),then.get(k))
        result['assessment'] = 'current_context_match_not_fit_authorization' if result['context_matches'] and historical is not None else 'manual_compatibility_review_required'
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error) as exc:
        result.update(assessment='ownership_or_payload_unresolved', error=str(exc))
    result['artifacts'] = {k:artifact(row[k],root) for k in ('docx_path','pdf_path')}
    result['receipts'] = []
    if exists(con,'application_tailoring_verifications'):
        result['receipts'] = [dict(r) for r in con.execute('SELECT verification_id, verification_fingerprint, created_at FROM application_tailoring_verifications WHERE application_id=? AND generation_id=? ORDER BY created_at DESC',(app,gid))]
    result['receipt_authentication'] = 'not_performed'
    return result


def inspect_live(db_path, app_id, workspace_root, generation_id=None):
    db = Path(db_path).resolve(strict=True)
    root = Path(workspace_root).resolve(strict=True)
    if not db.is_file() or not root.is_dir() or not db.is_relative_to(root):
        raise ValueError('Database must be a file inside explicit workspace root')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN')
        row = active_execution_row(con, int(app_id))
        current = dict(row) if row is not None else {}
        sql = 'SELECT * FROM application_tailoring_versions WHERE application_id=?'
        args = [int(app_id)]
        if generation_id is not None:
            sql += ' AND generation_id=?'; args.append(generation_id)
        rows = con.execute(sql+' ORDER BY created_at DESC',args).fetchall()
        if generation_id is not None and len(rows)!=1:
            raise ValueError('Requested generation missing or ambiguous in this application')
        from tailoring.phase9f_generation_recovery import inspect_recovery
        generations=[]
        for row in rows:
            result=inspect_generation(con,int(app_id),current,row,root)
            if result.get('historical_owner')=='resolved':
                result['semantic_compatibility']=inspect_recovery(con,int(app_id),row['generation_id'])
                semantic=result['semantic_compatibility'].get('requirements') or {}
                if semantic.get('state') in ('equal','different','authenticated_registered_migration'):
                    result['requirement_ids']={'state':'equal' if not semantic.get('added_ids') and not semantic.get('removed_ids') else 'different',
                        'added':semantic.get('added_ids',[]),'removed':semantic.get('removed_ids',[]),'authority':'authenticated_canonical_rows'}
            generations.append(result)
        return {'application_id':int(app_id),'database':str(db),'workspace':str(root),'execution':{k:current.get(k) for k in ('execution_id','status','current_stage','generation_id')},'generations':generations, 'limitations':['Persisted snapshot, not Streamlit selection.','Semantic compatibility uses immutable decisions and registered policy migration; explicit recovery separately revalidates current source and scope.','Artifact hashes and receipt inventory do not authenticate fitted content.','No recovery or fitting authorization.']}
