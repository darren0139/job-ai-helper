"""Read-only discovery; candidates are not browser acceptance."""
import json
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from tools.b2550h_fixture_integrity import validate_context, FixtureBlocked


def inspect_fixture(db, app, resolver=None):
    result = {'path': str(db), 'status': 'UNSUPPORTED_LAYOUT'}
    if db.name != 'applications.db' or db.parent.name != 'data':
        return result
    try:
        if resolver is None:
            from database.phase9f_session_revision import active_execution_row
            resolver = active_execution_row
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=2)) as con:
            con.row_factory=sqlite3.Row
            con.execute('PRAGMA query_only=ON'); con.execute('BEGIN')
            rows=con.execute('SELECT generation_id,generation_settings_json,docx_path,pdf_path,fit_result_json FROM application_tailoring_versions WHERE application_id=?',(app,)).fetchall()
            current=resolver(con,app)
            if not rows and not current:
                result['status']='APP_NOT_FOUND'; return result
            try:
                result['candidates']=validate_context(dict(current) if current else {},rows)
            except FixtureBlocked as exc:
                result.update(status='CURRENT_CONTEXT' if str(exc).startswith('Fixture already contains') else 'CONTEXT_NOT_ELIGIBLE', reason=str(exc)); return result
            root=db.parent.parent.resolve(); problems=[]
            for row in rows:
                fit=json.loads(row['fit_result_json'] or '{}')
                for kind in ('docx','pdf'):
                    key=kind+'_path'; a=row[key]; b=fit.get(key)
                    if a and b and (root/a).resolve() != (root/b).resolve():
                        problems.append({'generation':row['generation_id'],'field':key,'reason':'conflicting paths'}); continue
                    if not (a or b): continue
                    p=(root/(a or b)).resolve()
                    if not p.is_relative_to(root) or p.relative_to(root).parts[0] not in ('outputs','data') or p.suffix.lower() not in ('.docx','.pdf') or not p.is_file():
                        problems.append({'generation':row['generation_id'],'field':key,'reason':'missing or unsupported artifact'})
            result.update(status='ARTIFACTS_UNAVAILABLE' if problems else 'STALE_CANDIDATE', problems=problems)
    except (OSError, sqlite3.Error, ValueError, TypeError, ImportError, KeyError, AttributeError, IndexError) as exc:
        result.update(status='SCAN_ERROR',reason=str(exc))
    return result


def scan(repo, app, resolver=None):
    base=repo.resolve()/'.validation-work'
    if base.resolve()!=base or not base.is_dir(): raise ValueError('Missing or redirected validation root')
    results=[]
    for folder, dirs, files in os.walk(base, followlinks=False):
        dirs[:]=sorted(d for d in dirs if (Path(folder)/d).resolve()==Path(folder)/d)
        for name in sorted(files):
            if not name.lower().endswith('.db'): continue
            p=Path(folder)/name
            if p.resolve()!=p or not p.is_file(): continue
            results.append(inspect_fixture(p,app,resolver))
    return results


def choose_fixture(repo, app, output):
    results=scan(repo,app)
    report=output/'fixture_scan.json'
    report.write_text(json.dumps({'application_id':app,'fixtures':results},indent=2),encoding='utf8')
    candidates=[]
    for item in results:
        if item['status']=='STALE_CANDIDATE':
            candidates.append(item['path']); prefix=str(len(candidates))
        else: prefix='-'
        print(prefix, item['status'], item['path'])
    print('Scan report:',report)
    if not candidates: print('BLOCKED: no eligible stale candidates'); return None
    choice=input('Select candidate [Enter to cancel]: ').strip()
    if not choice: return None
    if not choice.isdigit() or not 1<=int(choice)<=len(candidates): raise ValueError('Invalid candidate')
    return candidates[int(choice)-1]
