"""Disposable real-Streamlit lifecycle browser acceptance using the B2.28 harness."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlparse
from urllib.request import url2pathname, urlopen

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def prepare_workspace(source, workspace, application_id):
    """Clone only a named fixture; never follow references into its origin."""
    source = Path(source).resolve(strict=True)
    workspace = Path(workspace).resolve()
    if not source.is_file() or not source.is_relative_to(REPO / '.validation-work'):
        raise ValueError('Expected a disposable source database under .validation-work')
    if workspace.exists() or not workspace.is_relative_to(REPO / '.validation-work'):
        raise ValueError('Expected a new disposable workspace under .validation-work')
    database = workspace / 'data/applications.db'
    database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as origin:
        with closing(sqlite3.connect(database)) as clone:
            origin.backup(clone)
    shutil.copytree(REPO / 'assets', workspace / 'assets')
    for folder in ('data/saved_resumes', 'outputs/tailored_resumes', 'outputs/resume_previews', 'tmp'):
        (workspace / folder).mkdir(parents=True)
    from tools.b2550h_fixture_integrity import relocate_rows, FixtureBlocked
    source_root=source.parent.parent
    if source.parent.name!='data' or not source_root.is_relative_to(REPO/'.validation-work'):
        raise FixtureBlocked('Artifact relocation requires a structured disposable workspace with data/applications.db')
    references=relocate_rows(database,source_root,workspace,application_id)
    return {'database':str(database),'workspace':str(workspace),'references':references}


def prepare_incompatible_fixture(workspace):
    """Construct different immutable Bases with real lifecycle constructors."""
    from database import user_profile_manager, phase9f_tailoring_execution_manager as manager
    from database.phase9f_application_confirmation_manager import confirm_phase9f_application_session
    from tests.phase9f_d_test_support import configure_database, build_scope
    from tests.phase9f_e_test_support import (create_d_reuse_session,phase9f_projects_for_document_verification,
                                              phase9f_skills_for_document_verification)
    from tests.test_phase9f_session_revision import register_b
    workspace=Path(workspace).resolve()
    if workspace.exists() or not workspace.is_relative_to(REPO/'.validation-work'):
        raise ValueError('Synthetic fixture requires a new disposable root')
    database=workspace/'data/applications.db'
    database.parent.mkdir(parents=True)
    source=workspace/'sources'; source.mkdir()
    shutil.copytree(REPO/'assets',workspace/'assets')
    for folder in ('data/saved_resumes','outputs/tailored_resumes','outputs/resume_previews','tmp'):
        (workspace/folder).mkdir(parents=True)
    os.chdir(workspace)
    def isolate_fixture(event,args):
        if event=='sqlite3.connect':
            value=os.fsdecode(args[0])
            if value==':memory:': return
            path=Path(url2pathname(urlparse(value).path)) if value.startswith('file:') else Path(value)
            if not path.resolve().is_relative_to(workspace):
                raise PermissionError('Synthetic fixture attempted external database access')
        if event=='socket.connect':
            raise PermissionError('Synthetic fixture attempted network access')
    sys.addaudithook(isolate_fixture)
    configure_database(database); user_profile_manager.DB_PATH=database
    state=create_d_reuse_session(database,source_type='global_blueprint',artifact_root=source,confirmed_intensity='full')
    app=state['application_id']
    old=manager.run_phase9f_normal_generation(application_id=app,generation_model='synthetic',
        projects_writer=lambda **kw:phase9f_projects_for_document_verification(kw['resume_profile']),
        skills_writer=lambda **kw:phase9f_skills_for_document_verification(kw['resume_profile']))['generation']
    register_b(workspace/'replacement')
    intake=state['confirmation']['confirmation_snapshot']['phase9f_a_snapshot']
    candidates,recommendation=build_scope(database,phase9f_a_snapshot=intake)
    candidate=next(row for row in candidates['ranked_candidates'] if row['source_type']=='base_resume')
    confirm_phase9f_application_session(phase9f_a_snapshot=intake,persisted_exact_jd_snapshot=state['persisted_jd'],
        ranking_result=candidates,phase9f_c_recommendation=recommendation,
        confirmed_normalized_source_fingerprint=candidate['normalized_source_fingerprint'],confirmed_intensity='full',
        application_intent_id='browser-incompatible-fixture',existing_application_id=app,
        reconfirm_confirmation_id=state['confirmation']['confirmation_id'])
    manager.prepare_or_reuse_phase9f_tailoring_execution(application_id=app)
    return {'application_id':app,'generation_id':old['generation_id'],'database':str(database),'workspace':str(workspace)}


def guarded_server(workspace, port):
    """Run the repository app with process-wide SQLite, artifact and network guards."""
    workspace = Path(workspace).resolve(strict=True)
    if Path.cwd().resolve() != workspace:
        raise ValueError('Unexpected server working directory')
    db = workspace / 'data/applications.db'
    def audit(event, args):
        if event == 'sqlite3.connect':
            raw = os.fsdecode(args[0])
            if raw == ':memory:':
                return
            path = Path(url2pathname(urlparse(raw).path)) if raw.startswith('file:') else Path(raw)
            if not path.resolve().is_relative_to(workspace):
                raise PermissionError('SQLite outside disposable workspace: ' + str(path))
        elif event == 'socket.connect':
            address = args[1]
            if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1', 'localhost'):
                raise PermissionError('Non-loopback socket refused by lifecycle acceptance')
        elif event == 'open' and isinstance(args[0], (str, bytes)):
            path = Path(os.fsdecode(args[0])).resolve()
            if path.suffix.casefold() in {'.docx', '.pdf', '.db', '.sqlite', '.sqlite3'} and not path.is_relative_to(workspace):
                raise PermissionError('Document/database outside disposable workspace: ' + str(path))
    sys.addaudithook(audit)
    from database import db_manager, tailoring_version_manager, user_profile_manager, jd_library_manager
    from resume_builder import docx_projects_skills_replacer as fitter
    mappings = {m.__name__: str(Path(m.DB_PATH).resolve()) for m in (db_manager, tailoring_version_manager, user_profile_manager, jd_library_manager)}
    if any(Path(path) != db for path in mappings.values()):
        raise ValueError('Effective database paths differ from clone')
    outputs = {k: str(Path(getattr(fitter,k)).resolve()) for k in ('SAVED_RESUME_DIR','TAILORED_RESUME_DIR','PREVIEW_DIR')}
    if not all(Path(path).is_relative_to(workspace) for path in outputs.values()):
        raise ValueError('Effective output roots escaped the clone')
    print('ISOLATION', json.dumps({'db': mappings, 'outputs': outputs}), flush=True)
    from streamlit.web import cli
    sys.argv = ['streamlit', 'run', str(REPO / 'app.py'), '--server.headless=true', '--server.address=127.0.0.1', f'--server.port={port}', '--browser.gatherUsageStats=false','--server.fileWatcherType=none']
    cli.main()


def persisted_history(database, application_id):
    """Capture exact historical rows before the browser can mutate the clone."""
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        generations={row['generation_id']:dict(row) for row in con.execute('SELECT * FROM application_tailoring_versions WHERE application_id=?',(application_id,))}
        exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='application_tailoring_verifications'").fetchone()
        receipts={row['verification_id']:dict(row) for row in con.execute('SELECT * FROM application_tailoring_verifications WHERE application_id=?',(application_id,))} if exists else {}
    return generations,receipts


def verify_persisted_recovery(workspace, application_id, history, *, require_fit):
    from contextlib import chdir
    from hashlib import sha256
    from database import tailoring_version_manager as versions, tailoring_generation_control as control
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from database.phase9f_session_revision import active_execution_row
    from tailoring.phase8_auto_verification import phase8_verification_is_current
    from resume_builder.docx_projects_skills_replacer import count_pdf_pages

    database=workspace/'data/applications.db'
    old_generations,old_receipts=history
    generations,receipts=persisted_history(database,application_id)
    assert all(generations.get(gid)==row for gid,row in old_generations.items()), 'Historical generation row changed'
    assert all(receipts.get(rid)==row for rid,row in old_receipts.items()), 'Historical verification row changed'
    recovered=[]
    with chdir(workspace), closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        active=active_execution_row(con,application_id)
        versions.DB_PATH=database
        for gid,row in generations.items():
            settings=json.loads(row['generation_settings_json'] or '{}'); lineage=settings.get('generation_recovery') or {}
            if not lineage: continue
            assert lineage['historical_generation_id'] in old_generations
            assert lineage['current_execution_fingerprint']==active['execution_fingerprint']
            saved=control._generation_from_row(con.execute(control._JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',(application_id,gid)).fetchone())
            fit=saved.get('fit_result') or {}
            info={'generation_id':gid,'historical_generation_id':lineage['historical_generation_id'],'fit_status':fit.get('fit_status')}
            if fit.get('fit_one_page'):
                docx,pdf=(Path(fit[k]).resolve() for k in ('docx_path','pdf_path'))
                assert docx.is_relative_to(workspace) and pdf.is_relative_to(workspace)
                receipt=get_latest_tailoring_verification(application_id,gid,read_only=True)
                info.update(docx_sha256=sha256(docx.read_bytes()).hexdigest(),pdf_sha256=sha256(pdf.read_bytes()).hexdigest(),
                            page_count=count_pdf_pages(pdf),phase8_current=phase8_verification_is_current(receipt,saved),approval_ready=(receipt or {}).get('approval_ready'))
                assert info['docx_sha256']==(receipt or {}).get('document_analysis',{}).get('final_document_sha256')
            recovered.append(info)
    assert recovered, 'No current recovered generation persisted'
    if require_fit:
        assert any(row.get('page_count')==1 and row.get('phase8_current') for row in recovered), 'No exact one-page current receipt persisted'
    return {'historical_rows_preserved':True,'recovered_generations':recovered}


def recovered_candidate(current, rows):
    from tools.b2550h_fixture_integrity import FIELDS, FixtureBlocked
    candidates=[]
    ids={r['generation_id'] for r in rows}
    for row in rows:
        settings=json.loads(row['generation_settings_json'] or '{}')
        lineage=settings.get('generation_recovery') or {}
        provenance=(settings.get('phase9f_f_normal_lifecycle') or {}).get('provenance') or {}
        if not all(current.get(k) and current[k]==provenance.get(k) for k in FIELDS): continue
        parent=lineage.get('historical_generation_id')
        if not parent or parent==row['generation_id'] or parent not in ids or lineage.get('current_execution_fingerprint')!=current['execution_fingerprint']:
            raise FixtureBlocked('Current generation lacks authenticated recovery lineage')
        fit=json.loads(row['fit_result_json'] or '{}')
        if fit.get('fit_one_page') or row['docx_path'] or row['pdf_path']:
            raise FixtureBlocked('Recovered fixture already has fitted artifacts')
        candidates.append(row['generation_id'])
    if len(candidates)!=1: raise FixtureBlocked('Expected exactly one unfitted current recovered generation')
    return candidates[0]


def recovered_preflight(database, app):
    from database.phase9f_session_revision import active_execution_row
    from tools.b2550h_fixture_integrity import FixtureBlocked
    database=Path(database).resolve(strict=True)
    if not database.is_relative_to(REPO/'.validation-work') or database.name!='applications.db' or database.parent.name!='data':
        raise FixtureBlocked('Expected structured disposable database')
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        con.execute('PRAGMA query_only=ON'); con.execute('BEGIN')
        current=active_execution_row(con,app)
        rows=con.execute('SELECT * FROM application_tailoring_versions WHERE application_id=?',(app,)).fetchall()
        return recovered_candidate(dict(current) if current else {},rows)


def run(args):
    from tools.b2550h_browser_result import (terminal_caption, fresh_snapshot,
        completed_generation, phase8_pattern, verify_existing)
    from playwright.sync_api import sync_playwright
    from tools.b228_browser_replay import open_application_from_sidebar
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    work = args.workspace.resolve(strict=True) if args.workspace else root / 'isolated-app'
    report = {'application': args.app_id, 'scenario': args.scenario, 'status':'FAIL', 'assertions': []}
    started = monotonic()
    def progress(stage):
        print(f'[{args.scenario} · App {args.app_id} · {monotonic()-started:.1f}s] {stage}', flush=True)
    from tools.b2550h_fixture_integrity import FixtureBlocked, preflight
    server = None
    try:
        if args.scenario in ('original-stale','recovery','recover-only'):
            progress('Validate stale fixture before browser startup')
            source_db=work/'data/applications.db' if args.workspace else args.database.resolve(strict=True)
            if not source_db.resolve().is_relative_to(REPO/'.validation-work'):
                raise FixtureBlocked('Source database outside disposable root')
            report['fixture_candidates']=preflight(source_db,args.app_id)
        if args.scenario=='recovered-native':
            if args.workspace: raise FixtureBlocked('Recovered native requires a fresh clone')
            report['expected_generation']=recovered_preflight(args.database,args.app_id)
        progress('Clone and inspect artifact references')
        if args.workspace:
            if not work.is_relative_to(REPO / '.validation-work') or not (work/'data/applications.db').is_file():
                raise ValueError('Existing retry workspace must be a disposable clone')
            report['isolation']={'database':str(work/'data/applications.db'),'workspace':str(work),'reused_retry_clone':True}
        else:
            report['isolation'] = prepare_workspace(args.database, work, args.app_id)
        initial_history=persisted_history(work/'data/applications.db',args.app_id)
        if args.scenario=='recovered-native':
            if recovered_preflight(work/'data/applications.db',args.app_id)!=report['expected_generation']:
                raise FixtureBlocked('Recovered generation changed during cloning')
        if args.scenario in ('fit-retry','recovered-native'):
            historical,receipts=initial_history
            initial_history=({gid:row for gid,row in historical.items() if not json.loads(row['generation_settings_json'] or '{}').get('generation_recovery')},receipts)
        (root/'isolation.json').write_text(json.dumps(report['isolation'], indent=2),encoding='utf8')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHON_DOTENV_DISABLED='1', LITELLM_LOCAL_MODEL_COST_MAP='True', PYTHONPATH=str(REPO), TEMP=str(work/'tmp'), TMP=str(work/'tmp'))
        url = f'http://127.0.0.1:{args.port}'
        with (root/'streamlit.log').open('w',encoding='utf8') as log:
            server = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), 'server', str(work), str(args.port)], cwd=work, env=env, stdout=log,stderr=subprocess.STDOUT)
            progress('Start real Streamlit')
            for _ in range(120):
                try:
                    with urlopen(url+'/_stcore/health',timeout=2) as health:
                        if health.status==200: break
                except OSError:
                    if server.poll() is not None: raise RuntimeError('Streamlit exited; see streamlit.log')
                    sleep(.5)
            else: raise RuntimeError('Streamlit health timed out')
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(executable_path=str(args.browser),headless=True)
                context=browser.new_context(viewport={'width':1600,'height':1000})
                context.route('**/*',lambda route: route.continue_() if route.request.url.startswith(url+'/') else route.abort())
                context.tracing.start(screenshots=True,snapshots=args.scenario!='recover-only',sources=False)
                page=context.new_page()
                try:
                    def open_session():
                        page.goto(url,wait_until='domcontentloaded')
                        page.get_by_text('Application Sessions',exact=True).first.click(timeout=180000)
                        open_application_from_sidebar(page,args.app_id)
                    progress('Open Application Session')
                    open_session()
                    button=page.get_by_role('button',name='Generate and Fit Tailored Resume DOCX')
                    if args.scenario in ('fit-retry','recovered-native'):
                        button.wait_for(timeout=240000)
                        assert button.is_enabled(), 'Recovered draft is not current after reload'
                        if args.scenario=='recovered-native':
                            page.get_by_text(report['expected_generation'][:8],exact=False).first.wait_for(timeout=180000)
                        else:
                            page.get_by_role('button',name='Stop',exact=True).wait_for(state='hidden',timeout=360000)
                        report['assertions'].append('Recovered draft loaded and fitting retry eligible')
                        progress('Retry native fitting of the recovered draft')
                        baseline=terminal_caption(page.locator('body').inner_text(timeout=60000))
                        button.click(timeout=60000)
                        from tools.b228_browser_replay import wait_for_generate_fit_completion, _read_generate_fit_snapshot
                        def resilient_snapshot():
                            try:
                                snapshot=_read_generate_fit_snapshot(page)
                            except Exception:
                                snapshot={'terminal':None,'progress':'','text':''}
                            # A temporarily unresponsive DOM cannot prove that
                            # the running Streamlit fit failed. Preserve the
                            # native progress and wait for its terminal UI.
                            lines=(root/'streamlit.log').read_text(encoding='utf8',errors='replace').splitlines()
                            native='\n'.join(line for line in lines[-15:] if '[FIT]' in line or 'Joint optimization:' in line or 'Phase 8' in line)
                            snapshot['progress']='\n'.join(v for v in (snapshot.get('progress'),native) if v)
                            return fresh_snapshot(snapshot,baseline)
                        waited=wait_for_generate_fit_completion(resilient_snapshot,timeout_seconds=1800,inactivity_timeout_seconds=600,progress=progress)
                        report['fit_wait']={'status':waited.status,'elapsed_seconds':waited.elapsed_seconds,'reason':waited.reason}
                        assert waited.status=='completed',waited.reason
                        gid=completed_generation(waited.final_text)
                        if args.scenario=='recovered-native' and gid!=report['expected_generation']:
                            raise RuntimeError('Native completion generation differs from authenticated fixture')
                        page.get_by_text(phase8_pattern(gid)).first.wait_for(timeout=300000)
                        report['exact_publication']=verify_existing(work,args.app_id,gid)
                        assert report['exact_publication']['status'] in ('PASS_PUBLISHED','PASS_REVIEW_REQUIRED','PARTIAL'), report['exact_publication']
                        page.screenshot(path=root/'native-phase8.png')
                        report['assertions'].append('Native Generate & Fit and automatic current Phase 8')
                        (root/'visible-ui.txt').write_text(page.locator('body').inner_text(timeout=60000),encoding='utf8')
                        report['persisted']=verify_persisted_recovery(work,args.app_id,initial_history,require_fit=True)
                        report['assertions'].append('Historical rows preserved and current recovered generation authenticated')
                        report['status']='PARTIAL' if report['exact_publication']['status']=='PARTIAL' else 'PASS'
                        return 2 if report['status']=='PARTIAL' else 0
                    progress('Verify stale generation and fit blocking')
                    if args.scenario=='incompatible':
                        page.get_by_role('button',name='Inspect generation compatibility').first.wait_for(timeout=180000)
                        assert not button.count() or button.is_disabled()
                    else:
                        deadline=monotonic()+180
                        while not button.is_visible():
                            error_box=page.locator('[data-testid="stException"]')
                            if error_box.count() and error_box.first.is_visible():
                                raise RuntimeError('Streamlit exception: '+error_box.first.inner_text(timeout=5000))
                            if monotonic()>=deadline: raise RuntimeError('Generate & Fit button not visible after 180 seconds')
                            page.wait_for_timeout(500)
                        assert button.is_disabled()
                        warning=page.get_by_text('Generate & Fit unavailable:',exact=False).first
                        warning.wait_for(timeout=30000)
                        text=warning.inner_text()
                    if args.scenario!='incompatible':
                        for name in ('execution_fingerprint','confirmation_fingerprint','phase9e_decision_fingerprint','exact_jd_identity_fingerprint','section_scope_fingerprint'):
                            assert name in text, name
                        assert 'evidence_snapshot_fingerprint' not in text
                        report['assertions'].append('Five mismatch reasons and disabled fitting')
                    else:
                        report['assertions'].append('Historical draft disabled under a different Base')
                    if button.count(): button.scroll_into_view_if_needed()
                    page.screenshot(path=root/'stale-fit.png')
                    if args.scenario=='incompatible':
                        progress('Inspect incompatible Base')
                        page.get_by_role('button',name='Inspect generation compatibility').click(timeout=60000)
                        blocked=page.get_by_text('Recovery unavailable.',exact=False).first
                        blocked.wait_for(timeout=240000)
                        assert page.get_by_role('button',name='Recover compatible draft').is_disabled()
                        assert not button.count() or button.is_disabled()
                        blocked.scroll_into_view_if_needed(); page.screenshot(path=root/'incompatible.png')
                        report['assertions'].append('Incompatible recovery disabled')
                    if args.scenario in ('original-stale','recovery','recover-only'):
                        progress('Inspect semantic compatibility')
                        page.get_by_role('button',name='Stop',exact=True).wait_for(state='hidden',timeout=300000)
                        page.get_by_role('button',name='Inspect generation compatibility').click(timeout=60000)
                        compatible=page.get_by_text('Compatible historical draft.',exact=False).first
                        compatible.wait_for(timeout=360000)
                        page.get_by_text('Canonical requirements: 10 historical',exact=False).first.wait_for(timeout=60000)
                        page.get_by_text('Selected evidence: []',exact=False).first.wait_for(timeout=60000)
                        compatible.scroll_into_view_if_needed(); page.screenshot(path=root/'compatibility.png')
                        with page.expect_download(timeout=60000) as pending:
                            page.get_by_role('button',name='Download compatibility report').click()
                        pending.value.save_as(root/'compatibility.json')
                        report['assertions'].append('Registered migration and authenticated draft review')
                        if args.scenario=='recovery':
                            progress('Run source and generated-draft redundancy audit')
                            audit=page.get_by_role('button',name='Run / refresh project redundancy audit')
                            audit.click(timeout=60000)
                            missing=page.get_by_text('fitted content unavailable',exact=False).first
                            missing.wait_for(timeout=240000)
                            page.get_by_text('Generated draft redundancy available',exact=False).first.wait_for(timeout=60000)
                            missing.scroll_into_view_if_needed(); page.screenshot(path=root/'redundancy.png')
                            report['assertions'].append('Source/draft audit available despite missing fitted artifacts')
                        progress('Explicitly recover the current draft')
                        confirm=page.get_by_role('checkbox',name='I explicitly confirm recovery of the compatible historical draft')
                        recover=page.get_by_role('button',name='Recover compatible draft')
                        assert recover.is_disabled()
                        confirm.focus(timeout=60000)
                        confirm.press('Space')
                        assert confirm.is_checked()
                        recover.click(timeout=120000)
                        page.get_by_text('Authenticated draft recovered.',exact=False).first.wait_for(timeout=300000)
                        button.wait_for(timeout=60000)
                        assert button.is_enabled(), 'Recovered draft still blocks Generate & Fit'
                        button.scroll_into_view_if_needed(); page.screenshot(path=root/'recovered-fit.png')
                        report['assertions'].append('Recovery explicitly confirmed and fitting enabled')
                        progress('Reload recovered workspace')
                        open_session(); button.wait_for(timeout=180000)
                        assert button.is_enabled(), 'Recovered generation lost after reload'
                        button.scroll_into_view_if_needed(); page.screenshot(path=root/'recovered-reload.png')
                        report['assertions'].append('Recovery persists across reload')
                        if args.fit:
                            from tools.b228_browser_replay import wait_for_generate_fit_completion, _read_generate_fit_snapshot
                            progress('Execute actual Generate & Fit')
                            baseline=terminal_caption(page.locator('body').inner_text(timeout=60000))
                            button.click(timeout=60000)
                            def resilient_snapshot():
                                try:
                                    snapshot=_read_generate_fit_snapshot(page)
                                except Exception:
                                    snapshot={'terminal':None,'progress':'','text':''}
                                lines=(root/'streamlit.log').read_text(encoding='utf8',errors='replace').splitlines()
                                native='\n'.join(line for line in lines[-15:] if '[FIT]' in line or 'Joint optimization:' in line or 'Phase 8' in line)
                                snapshot['progress']='\n'.join(v for v in (snapshot.get('progress'),native) if v)
                                return fresh_snapshot(snapshot,baseline)
                            waited=wait_for_generate_fit_completion(resilient_snapshot,timeout_seconds=1800,inactivity_timeout_seconds=600,progress=progress)
                            report['fit_wait']={'status':waited.status,'elapsed_seconds':waited.elapsed_seconds,'reason':waited.reason}
                            assert waited.status=='completed',waited.reason
                            gid=completed_generation(waited.final_text)
                            page.get_by_text(phase8_pattern(gid)).first.wait_for(timeout=300000)
                            report['exact_publication']=verify_existing(work,args.app_id,gid)
                            assert report['exact_publication']['status'] in ('PASS_PUBLISHED','PASS_REVIEW_REQUIRED','PARTIAL'), report['exact_publication']
                            page.screenshot(path=root/'native-phase8.png')
                            report['assertions'].append('Native Generate & Fit and automatic current Phase 8')
                    (root/'visible-ui.txt').write_text(page.locator('body').inner_text(),encoding='utf8')
                    report['status']='PASS'
                except Exception:
                    page.screenshot(path=root/'failure.png'); (root/'visible-ui.txt').write_text(page.locator('body').inner_text(),encoding='utf8'); raise
                finally:
                    context.tracing.stop(path=root/'trace.zip'); browser.close()
            if args.scenario in ('original-stale','recovery','recover-only'):
                report['persisted']=verify_persisted_recovery(work,args.app_id,initial_history,require_fit=args.fit)
                report['assertions'].append('Historical rows preserved and current recovered generation authenticated')
            elif args.scenario=='incompatible':
                assert persisted_history(work/'data/applications.db',args.app_id)==initial_history
                report['assertions'].append('No unauthorized generation or verification persisted')
        if report.get('exact_publication',{}).get('status')=='PARTIAL':
            report['status']='PARTIAL'
    except FixtureBlocked as error:
        report['status']='BLOCKED'
        report['error']=str(error)
    except Exception as error:
        report['status']='FAIL'
        report['error']=f'{type(error).__name__}: {error}'
    finally:
        if server is not None:
            server.terminate()
            try: server.wait(timeout=20)
            except subprocess.TimeoutExpired: server.kill(); server.wait()
        log_path=root/'streamlit.log'
        if log_path.is_file():
            log_text=log_path.read_text(encoding='utf8',errors='replace')
            report['websocket_keepalive_failure']='keepalive ping failed' in log_text.lower()
        report['elapsed_seconds']=round(monotonic()-started,3)
        report['exit_code']={'PASS':0,'PARTIAL':2,'BLOCKED':3}.get(report['status'],1)
        (root/'browser.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        if report.get('error'): print(report['error'],flush=True)
        progress(f"{report['status']} exit {report['exit_code']} assertions={report['assertions']} artifacts={root}")
    return report['exit_code']


if __name__=='__main__':
    if sys.argv[1:2]==['server']:
        guarded_server(sys.argv[2],int(sys.argv[3]))
    elif sys.argv[1:2]==['--verify-existing']:
        parser=argparse.ArgumentParser(description='Read-only existing result verification')
        parser.add_argument('--verify-existing',type=Path,required=True)
        parser.add_argument('--app-id',type=int,default=163)
        parser.add_argument('--generation-id'); parser.add_argument('--receipt-id')
        args=parser.parse_args()
        try:
            work=args.verify_existing.resolve(strict=True)
            if not work.is_relative_to(REPO/'.validation-work') or work==REPO/'.validation-work':
                raise ValueError('Expected disposable workspace')
            os.chdir(work)
            def readonly_guard(event, values):
                if event=='socket.connect' or event=='subprocess.Popen':
                    raise PermissionError('Network and subprocess forbidden during verification')
                if event=='sqlite3.connect':
                    raw=os.fsdecode(values[0])
                    if raw != (work/'data/applications.db').as_uri()+'?mode=ro':
                        raise PermissionError('Only exact read-only disposable DB permitted')
                if event=='open' and isinstance(values[0],(str,bytes)):
                    path=Path(os.fsdecode(values[0])).resolve()
                    if path.suffix.lower() in ('.docx','.pdf','.db','.sqlite','.sqlite3') and not path.is_relative_to(work):
                        raise PermissionError('External artifact access forbidden')
                    if values[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
                        raise PermissionError('File writes forbidden during verification')
            sys.dont_write_bytecode=True
            sys.addaudithook(readonly_guard)
            from tools.b2550h_browser_result import verify_existing
            result=verify_existing(work,args.app_id,args.generation_id,args.receipt_id)
            print(json.dumps(result,indent=2)); raise SystemExit(0 if result['status'] in ('PASS_PUBLISHED','PASS_REVIEW_REQUIRED') else 2)
        except Exception as exc:
            print(json.dumps({'status':'FAIL','error':str(exc)},indent=2)); raise SystemExit(1)
    elif sys.argv[1:2]==['incompatible-fixture']:
        print(json.dumps(prepare_incompatible_fixture(Path(sys.argv[2]))),flush=True)
    else:
        parser=argparse.ArgumentParser(__doc__)
        parser.add_argument('--database',type=Path,required=True); parser.add_argument('--output',type=Path,required=True)
        parser.add_argument('--browser',type=Path,required=True); parser.add_argument('--app-id',type=int,default=163)
        parser.add_argument('--port',type=int,default=8593); parser.add_argument('--scenario',default='original-stale')
        parser.add_argument('--fit',action='store_true')
        parser.add_argument('--workspace',type=Path,help='Retry an existing disposable clone; source database is never used by the server')
        raise SystemExit(run(parser.parse_args()))
