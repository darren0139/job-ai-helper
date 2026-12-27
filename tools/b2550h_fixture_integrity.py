"""Conservative fixture preflight and clone-only artifact relocation."""
from pathlib import Path
from hashlib import sha256
import json
import shutil
import sqlite3
from contextlib import closing

class FixtureBlocked(ValueError): pass

FIELDS = ('execution_fingerprint','confirmation_fingerprint','phase9e_decision_fingerprint','exact_jd_identity_fingerprint','evidence_snapshot_fingerprint','section_scope_fingerprint')
EXPECTED = set(FIELDS)-{'evidence_snapshot_fingerprint'}

def validate_context(current, rows):
    if not current or not rows: raise FixtureBlocked('No execution or generation in fixture')
    candidates=[]
    for row in rows:
        settings=json.loads(row['generation_settings_json'] or '{}')
        p=(settings.get('phase9f_f_normal_lifecycle') or {}).get('provenance') or {}
        if not all(current.get(k) and p.get(k) for k in FIELDS): continue
        differences={k for k in FIELDS if current[k]!=p[k]}
        if not differences: raise FixtureBlocked('Fixture already contains a current-context generation: '+row['generation_id'])
        if differences==EXPECTED: candidates.append(row['generation_id'])
    if not candidates: raise FixtureBlocked('No generation with the expected five stale fingerprints')
    return candidates

def preflight(database, app):
    from database.phase9f_session_revision import active_execution_row
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        con.execute('PRAGMA query_only=ON'); con.execute('BEGIN')
        current=active_execution_row(con,app)
        rows=con.execute('SELECT generation_id,generation_settings_json FROM application_tailoring_versions WHERE application_id=?',(app,)).fetchall()
        return validate_context(dict(current) if current else {},rows)

def digest(path):
    with path.open('rb') as f: return sha256(f.read()).hexdigest()

def relocate(value, source_root, workspace, expected=None):
    source_root=Path(source_root).resolve(); workspace=Path(workspace).resolve()
    p=(source_root/Path(value)).resolve()
    if not p.is_relative_to(source_root): raise FixtureBlocked('External artifact reference: '+str(p))
    rel=p.relative_to(source_root)
    if not rel.parts or rel.parts[0] not in ('outputs','data') or p.suffix.lower() not in ('.docx','.pdf'):
        raise FixtureBlocked('Unsupported artifact location: '+str(p))
    dest=(workspace/rel).resolve()
    if not dest.is_relative_to(workspace): raise FixtureBlocked('Destination escaped clone')
    if not p.is_file():
        if Path(value).is_absolute(): raise FixtureBlocked('Missing absolute artifact: '+str(p))
        return value, {'state':'missing_relative'}
    observed=digest(p)
    if expected and expected!=observed: raise FixtureBlocked('Artifact hash mismatch: '+str(p))
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists(): shutil.copyfile(p,dest)
    if digest(dest)!=observed or digest(p)!=observed: raise FixtureBlocked('Copy hash mismatch: '+str(p))
    return str(rel), {'state':'copied','sha256':observed,'receipt_hash_matched':bool(expected)}

def relocate_rows(database, source_root, workspace, app):
    report=[]
    with closing(sqlite3.connect(database)) as con, con:
        con.row_factory=sqlite3.Row
        rows=con.execute('SELECT generation_id,docx_path,pdf_path,fit_result_json FROM application_tailoring_versions WHERE application_id=?',(app,)).fetchall()
        for row in rows:
            fit=json.loads(row['fit_result_json'] or '{}'); changes={}; entry={'generation_id':row['generation_id']}
            for kind in ('docx','pdf'):
                key=kind+'_path'; value=row[key]; nested=fit.get(key)
                if not value and not nested: continue
                if value and nested and (Path(source_root)/value).resolve()!=(Path(source_root)/nested).resolve(): raise FixtureBlocked('Conflicting artifact paths: '+key)
                expected=fit.get(kind+'_sha256') or (fit.get('portfolio_quality_b1_final_audit') or {}).get(kind+'_sha256')
                relocated, evidence=relocate(value or nested,source_root,workspace,expected)
                entry[key]=evidence
                if value: changes[key]=relocated
                if nested: fit[key]=relocated
            if changes:
                con.execute('UPDATE application_tailoring_versions SET docx_path=?,pdf_path=?,fit_result_json=? WHERE application_id=? AND generation_id=?',(changes.get('docx_path',row['docx_path']),changes.get('pdf_path',row['pdf_path']),json.dumps(fit),app,row['generation_id']))
            report.append(entry)
    return report
