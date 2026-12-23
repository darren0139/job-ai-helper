import json
from contextlib import contextmanager
from copy import deepcopy
import os
from pathlib import Path
import shutil
import unittest
import uuid

try:
    from tools import b247a_cross_profile_benchmark as m
except ImportError:
    import b247a_cross_profile_benchmark as m



@contextmanager
def isolated_test_directory():
    """Create disposable test files under the ignored, writable workspace scratch root."""
    root=Path(__file__).resolve().parents[1]/'.private-replay'/'benchmark-unit-tests'
    root.mkdir(parents=True,exist_ok=True)
    path=root/('b247a-'+uuid.uuid4().hex)
    path.mkdir()
    try:
        yield str(path)
    finally:
        # Do not suppress cleanup errors: leaked fixture files must fail the test.
        shutil.rmtree(path)


def fixture(key='darren162_old'):
    profile,app,gid=m.REQUIRED[key];gid=gid or 'a'*32
    case={'case_id':key,'profile':profile,'application_id':app,'generation_id':gid,'protected_claims':[],'protected_skills':[]}
    base=b'base-'+profile.encode();final=b'final-'+key.encode();jd='Exact JD '+str(app)
    scope={'requirement_id':'r','text':'Automated testing','importance':'core','match_label':'direct','evidence_strength':5,'score_eligible':True,'evidence_eligible':True,'evidence':[{'text':'Wrote tests'}]}
    report={'raw_jd_text':jd,'stable_analysis':{'scoring_version':'fixture-v1','canonical_requirements':[scope],**{k:50 for k in m.METRICS}}}
    decision={'application_id':app,'generation_id':gid,'candidate_docx_sha256':m.sha(final),'base_docx_sha256':m.sha(base),'jd_sha256':m.sha(jd.encode()),'before_score':30,'after_score':50}
    fit={'generation_id':gid,'fit_one_page':True,'page_count':1,'tailored_projects_used':{'recommended_projects':[]},'tailored_skills_used':{'skill_lines':[]},'fitting_input_snapshot':{'source_artifact':{'artifact_type':'docx','sha256':m.sha(base),'byte_size':len(base)}},'b228_base_preservation':{'fitted_candidate_vs_selected_base':decision}}
    b={'debug_meta':{'application_id':app},'analysis_report':report,'one_page_fitting_result':fit,'tailored_projects_result':{'recommended_projects':[]},'tailored_skills_result':{'skill_lines':[]},'project_tailoring_inputs':{'evidence_items':[]}}
    receipt={'application_id':app,'generation_id':gid,'comparison_valid':True,'fit_one_page':True,'page_count':1,'document_analysis':{'final_document_sha256':m.sha(final),'final':{'jd_text_sha256':m.sha(jd.encode())}}}
    return case,b,base,final,receipt


def make_report():
    cases={}
    for key in m.REQUIRED:
        c,b,base,final,r=fixture(key);stable=m.summarized(b['analysis_report']['stable_analysis'])
        cases[key]={'status':'verified_fixed_document','identity':m.validate(c,b,base,final,r),'base':deepcopy(stable),'final':deepcopy(stable),'claim_review_required_count':0,'fresh_approval_ready':True,'protected_claims_missing':[],'protected_skills_missing':[],'projects':{'Project':{'facets':['test_authorship']}},'skills':['python'],'screening':{'status':'screened_fixed_frontier','bullets':[],'candidate_families':{}}}
    return {'version':m.VERSION,'packet_digest':'fixture','complete_packet':True,'code':{'head':m.REFERENCE_HEAD,'tracked_clean':True,'native_policy_env':'<default>'},'screen_requested':True,'cases':cases}


class BenchmarkTests(unittest.TestCase):
    def test_native_fit_uses_production_discovery_and_reports_unmeasured_render(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from resume_builder import docx_projects_skills_replacer as writer

        case, bundle, base, final, receipt = fixture()
        case["identity"] = m.validate(case, bundle, base, final, receipt)
        snap = bundle["one_page_fitting_result"]["fitting_input_snapshot"]
        snap.update(fitter_invocation={"page_density_mode": "maximize"}, fitting_input_fingerprint="saved")

        for fit_status, page_count, expected in (
            ("verification_failed", None, "renderer_failure"),
            ("overflow", 2, "multi_page"),
        ):
            with self.subTest(expected=expected), isolated_test_directory() as scratch:
                repo = Path(scratch)
                work = repo / ".private-replay" / "b250g2"
                output = repo.parent / "unused-native-result.json"

                def fit(**kwargs):
                    self.assertEqual(writer._find_libreoffice_executable(), "production-launcher")
                    docx = kwargs["saved_resume_docx_path"]
                    pdf = docx.with_suffix(".pdf") if page_count else None
                    if pdf is not None:
                        pdf.write_bytes(b"synthetic PDF")
                    return {"fit_status": fit_status, "docx_path": docx, "pdf_path": pdf,
                            "render_verification_failed": int(page_count is None)}

                with patch.object(m, "select_packet_cases", return_value=({"digest": "synthetic"},
                        [(case, bundle, {"base_docx": base})])), patch.object(m, "emit"), \
                     patch.object(writer, "_find_libreoffice_executable", return_value="production-launcher"), \
                     patch("resume_builder.native_render_cache_b230.environment_identity", return_value="fonts-and-renderer"), \
                     patch.object(m, "file_sha", side_effect=lambda p: m.sha(p.read_bytes()) if p.exists() else "launcher"), \
                     patch.object(m.subprocess, "run", return_value=SimpleNamespace(stdout="1.0", returncode=0)), \
                     patch.object(writer, "prepare_fitting_input_snapshot", return_value=SimpleNamespace(fitting_input_snapshot=snap)), \
                     patch.object(writer, "generate_tailored_resume_copy_fit_one_page", side_effect=fit), \
                     patch.object(writer, "count_pdf_pages", return_value=page_count):
                    result = m.replay_native_fitter(Path("packet"), repo=repo, output=output, scratch=work)
                row = result["cases"][0]
                self.assertEqual(row["status"], expected)
                self.assertEqual(row["page_count"], page_count)
                self.assertEqual(row["renderer"]["executable"], "production-launcher")
                self.assertEqual(row["fitting_input_fingerprint"], "saved")
                self.assertEqual(result["status"], "INCOMPLETE_OR_BLOCKED")

    def test_compare_any_separates_manager_with_misattributed_generation(self):
        baseline = {"cases": [{"case_id": "same_label", "source_generation_id": "older"}]}
        candidate = {"cases": [{"case_id": "same_label", "generation_id": "latest"}]}
        result = m.compare_reports(baseline, candidate)
        self.assertEqual(result["separated"][0]["different_identities"], ["source_generation"])
        self.assertFalse(result["cases"])

    def test_policy_identity_and_canonical_scope_are_frozen(self):
        c,b,base,final,r=fixture();identity=m.validate(c,b,base,final,r)
        self.assertEqual(identity['canonical_requirement_scope_sha256'],m.sha(m.canonical(m.scope(b['analysis_report']['stable_analysis']))))
        self.assertEqual(identity['scoring_policy_identity']['scoring_version'],'fixture-v1')
        self.assertTrue(identity['evidence_pool_sha256'])
        self.assertTrue(identity['selected_projects_sha256'])
        self.assertTrue(identity['selected_skills_sha256'])

    def test_requirement_deltas_include_identity_importance_and_witnesses(self):
        c,b,base,final,r=fixture();before=b['analysis_report']['stable_analysis'];after=deepcopy(before)
        row=after['canonical_requirements'][0];row['match_label']='transferable';row['evidence_strength']=3
        row['evidence']=[{'text':'Different witness'}]
        delta=m.requirement_deltas(before,after)
        self.assertEqual(len(delta),1);self.assertEqual(delta[0]['requirement_id'],'r')
        self.assertEqual(delta[0]['importance'],'core');self.assertEqual(delta[0]['after']['match_label'],'transferable')

    def test_candidate_selection_requires_exact_best_receipt_hash(self):
        final='a'*64
        fit={'b228_live_joint':{'version':'joint-v1','status':'adopted_verified_challenger','adopted':True,
            'adopted_docx_sha256':final,'campaign':{'best_feasible':{'status':'verified_feasible','docx_sha256':'b'*64}},
            'final_restoration':{'status':'adopted_verified_challenger','adopted':True,
                'campaign':{'best_feasible':{'status':'verified_feasible','docx_sha256':final}}}}}
        result=m.candidate_selection_diagnostics(fit,final)
        self.assertEqual(result['status'],'final_matches_saved_best_verified_feasible_receipt')
        self.assertTrue(result['final_matches_restoration_best_feasible'])
        self.assertFalse(result['candidate_artifacts_replayed_independently'])
        fit['b228_live_joint']['final_restoration']['campaign']['best_feasible']['docx_sha256']='c'*64
        self.assertEqual(m.candidate_selection_diagnostics(fit,final)['status'],'not_demonstrated_by_saved_best_feasible_hash')

    def test_exact_binding_and_wrong_receipt(self):
        c,b,base,final,r=fixture();self.assertEqual(m.validate(c,b,base,final,r)['saved_final_score'],50)
        with self.assertRaises(m.Blocked):m.validate(c,b,base,final+b'changed',r)
        with self.assertRaises(m.Blocked):m.validate(c,b,base+b'changed',final,r)
        with self.assertRaises(m.Blocked):m.validate(c,b,base,final,{**r,'application_id':161})
        with self.assertRaises(m.Blocked):m.validate(c,b,base,final,{**r,'generation_id':'0'*32})
    def test_frozen_packet_and_tamper(self):
        with isolated_test_directory() as td:
            root=Path(td);repo=root/'repo';repo.mkdir();cases=[]
            for key in m.REQUIRED:
                c,b,base,final,r=fixture(key);d=root/key;d.mkdir()
                paths={'bundle':d/'bundle.json','base_docx':d/'base.docx','final_docx':d/'final.docx','phase8':d/'phase8.json'}
                paths['bundle'].write_text(json.dumps(b));paths['base_docx'].write_bytes(base);paths['final_docx'].write_bytes(final);paths['phase8'].write_text(json.dumps(r));cases.append({**c,**{k:str(v) for k,v in paths.items()}})
            spec=root/'spec.json';spec.write_text(json.dumps({'version':m.VERSION,'cases':cases}));packet=root/'packet'
            self.assertEqual(m.freeze(spec,packet,repo)['status'],'FROZEN')
            manifest,loaded=m.packet_cases(packet)
            self.assertTrue(manifest['complete'])
            self.assertTrue(loaded[0][0]['identity']['canonical_jd_identity_sha256'])
            (packet/'keith25/final_docx.docx').write_bytes(b'changed')
            with self.assertRaises(m.Blocked):m.packet_cases(packet)
    def test_missing_cases_block_full_freeze(self):
        with isolated_test_directory() as td:
            root=Path(td);repo=root/'repo';repo.mkdir();spec=root/'s.json';c,*_=fixture();spec.write_text(json.dumps({'version':m.VERSION,'cases':[c]}))
            with self.assertRaisesRegex(m.Blocked,'all five'):m.freeze(spec,root/'packet',repo)
    def test_complete_comparison_is_not_release_pass(self):
        report=make_report();result=m.compare(m.seal(report),m.seal(deepcopy(report)))
        self.assertEqual(result['status'],'PASS_FIXED_DOCUMENT_AND_SCREENING_ONLY');self.assertIn('NOT_RUN',result['release_gate'])
    def test_keith_hard_loss_held_even_with_score_gain(self):
        a=make_report();b=deepcopy(a);row=b['cases']['keith25']['final'];row['requirements']['r']['match_label']='transferable';row['requirements']['r']['evidence_strength']=3;row['metrics']['deterministic_alignment_score']=60
        result=m.compare(m.seal(a),m.seal(b));self.assertEqual(result['status'],'REVIEW_REQUIRED');self.assertIn('keith25:final_native_requirement_loss_or_scope_change',result['issues'])
    def test_keith_content_and_screening_loss(self):
        a=make_report();b=deepcopy(a);x=a['cases']['keith26'];y=b['cases']['keith26'];x['screening']['bullets']=[{'current_project':'Project','text':'Wrote tests','hits':[{'requirement_id':'r','proposed_label':'direct'}]}];y['skills']=[];y['projects']['Project']['facets']=[]
        r=m.compare(m.seal(a),m.seal(b));self.assertIn('keith26:previously_recognized_facets_lost',r['issues']);self.assertIn('keith26:screening_signal_loss_requires_review_not_automatic_regression',r['issues'])
    def test_scope_and_packet_mismatch(self):
        a=make_report();b=deepcopy(a);b['cases']['keith25']['final']['scope']['r']['importance']='preferred'
        self.assertIn('keith25:final_native_requirement_loss_or_scope_change',m.compare(m.seal(a),m.seal(b))['issues']);b['packet_digest']='other'
        with self.assertRaises(m.Blocked):m.compare(m.seal(a),m.seal(b))
    def test_partial_report_no_false_pass(self):
        a=make_report();del a['cases']['keith26'];a['complete_packet']=False
        self.assertIn('incomplete_required_cohort',m.compare(m.seal(a),m.seal(a))['issues'])
    def test_reference_checkpoint_and_same_policy_mismatch(self):
        a=make_report();a['code']['head']='other';a['cases']['darren162_new']['saved_same_policy_mismatch']=True
        r=m.compare(m.seal(a),m.seal(a));self.assertIn('reference_not_clean_c4ec2a45_checkpoint',r['issues']);self.assertIn('darren162_new:reference_does_not_reproduce_saved_same_policy_score',r['issues'])
    def test_additional_cases_can_extend_the_complete_anchor_comparison(self):
        before=make_report();after=make_report()
        before['cases']['darren156_ai_software']=deepcopy(before['cases']['darren162_old'])
        after['cases']['darren156_ai_software']=deepcopy(after['cases']['darren162_old'])
        result=m.compare(m.seal(before),m.seal(after))
        self.assertEqual(result['status'],'PASS_FIXED_DOCUMENT_AND_SCREENING_ONLY')
        self.assertIn('darren156_ai_software',result['details'])

    def test_additional_case_requires_matching_database_identity(self):
        case,bundle,base,final,receipt=fixture()
        case.update(case_id='darren156_ai_software',profile='darren',application_id=156,
                    generation_id='a'*32)
        bundle['debug_meta']['application_id']=156
        fit=bundle['one_page_fitting_result'];fit['generation_id']='a'*32
        fit.pop('b228_base_preservation',None)
        jd_sha=m.sha(bundle['analysis_report']['raw_jd_text'].encode())
        binding={'version':'b250g1-readonly-generation-binding-v1','database_sha256':m.sha(b'db'),
                 'generation_row_id':4,'application_id':156,'generation_id':'a'*32,
                 'selected_base_docx_sha256':m.sha(base),'final_docx_sha256':m.sha(final),
                 'jd_sha256':jd_sha,'page_count':1,'final_artifact_authority':'database_docx_path_bytes',
                 'saved_final_score':None,'saved_score_authority':'exact_final_score_not_saved'}
        case['database_binding']=binding
        identity=m.validate(case,bundle,base,final,allow_additional=True)
        self.assertEqual(identity['receipt_source'],'read_only_database_generation')
        self.assertIsNone(identity['saved_final_score'])
        broken=deepcopy(case);broken['database_binding']['final_docx_sha256']=m.sha(b'other')
        with self.assertRaisesRegex(m.Blocked,'does not match'):
            m.validate(broken,bundle,base,final,allow_additional=True)

    def test_database_binding_freezes_an_exact_extra_case_read_only(self):
        import sqlite3
        with isolated_test_directory() as td:
            root=Path(td);repo=root/'repo';repo.mkdir();case_dir=root/'source';case_dir.mkdir()
            case,bundle,base,final,_=fixture()
            case.update(case_id='darren156_ai_software',profile='darren',application_id=156,
                        generation_id='b'*32,protected_claims=[],protected_skills=[],screening_required=False)
            bundle['debug_meta']['application_id']=156
            fit=bundle['one_page_fitting_result'];fit['generation_id']='b'*32
            fit.pop('b228_base_preservation',None)
            paths={name:case_dir/name for name in ('bundle.json','base.docx','final.docx')}
            paths['bundle.json'].write_text(json.dumps(bundle),encoding='utf-8')
            paths['base.docx'].write_bytes(base);paths['final.docx'].write_bytes(final)
            db=case_dir/'source.db';saved_fit=json.loads(json.dumps(fit))
            saved_fit['fitting_input_snapshot']['source_artifact']['sha256']=m.sha(base)
            saved_fit['fitting_input_snapshot']['source_artifact']['byte_size']=len(base)
            con=sqlite3.connect(db)
            try:
                con.execute('CREATE TABLE applications(id INTEGER PRIMARY KEY, report_json TEXT NOT NULL)')
                con.execute('CREATE TABLE application_tailoring_versions(id INTEGER PRIMARY KEY, application_id INTEGER, generation_id TEXT, docx_path TEXT, fit_result_json TEXT)')
                con.execute('CREATE TABLE application_tailoring_verifications(id INTEGER, application_id INTEGER, generation_id TEXT, result_json TEXT)')
                con.execute('INSERT INTO applications VALUES(?,?)',(156,json.dumps(bundle['analysis_report'])))
                con.execute('INSERT INTO application_tailoring_versions VALUES(?,?,?,?,?)',
                    (4,156,'b'*32,str(paths['final.docx']),json.dumps(saved_fit)))
                con.commit()
            finally:
                con.close()
            db_before=m.file_sha(db)
            spec=case_dir/'spec.json'
            spec_case={**case,'database':str(db),'bundle':str(paths['bundle.json']),
                       'base_docx':str(paths['base.docx']),'final_docx':str(paths['final.docx'])}
            spec.write_text(json.dumps({'version':m.VERSION,'cases':[spec_case]}),encoding='utf-8')
            packet=root/'packet'
            frozen=m.freeze(spec,packet,repo,partial=True,allow_additional=True)
            self.assertEqual(frozen['status'],'FROZEN_PARTIAL')
            manifest,loaded=m.packet_cases(packet,allow_additional=True)
            self.assertFalse(manifest['complete'])
            self.assertEqual(len(loaded),1)
            self.assertTrue(manifest['cases'][0]['database_binding']['database_sha256'])
            self.assertFalse(list(packet.rglob('*.db')))
            self.assertEqual(db_before,m.file_sha(db))

    def test_preflight_filters_selected_cases_without_executing_replay(self):
        loaded=[]
        for alias in ('synthetic_a','synthetic_b'):
            case,bundle,base,final,receipt=fixture()
            case['case_id']=alias
            case['identity']={'base_sha256':m.sha(base),'jd_sha256':m.sha(bundle['analysis_report']['raw_jd_text'].encode()),'final_sha256':m.sha(final)}
            loaded.append((case,bundle,{'base_docx':base,'final_docx':final}))
        with unittest.mock.patch.object(m,'packet_cases',return_value=({'digest':'fixture','complete':True},loaded)):
            result=m.preflight(Path('unused'),repo=Path.cwd(),case_ids=['synthetic_b'],modes=['native-fit'])
        self.assertEqual(result['status'],'PREFLIGHT_ONLY')
        self.assertEqual([x['case_id'] for x in result['planned_cases']],['synthetic_b'])
        self.assertEqual(result['planned_cases'][0]['modes'],['native-fit'])

    def test_fixed_run_executes_only_the_selected_packet_case(self):
        loaded=[]
        for alias in ('synthetic_a','synthetic_b'):
            case,bundle,base,final,receipt=fixture()
            case['case_id']=alias
            loaded.append((case,bundle,{'base_docx':base,'final_docx':final}))
        manifest={'digest':'fixed-run-packet','complete':True}
        measured={'status':'verified_fixed_document','base':{'metrics':{}},'final':{'metrics':{}},'screening':{'status':'screened_fixed_frontier'}}
        output=Path.home()/('b250g2-fixed-test-'+uuid.uuid4().hex+'.json')
        with unittest.mock.patch.object(m,'packet_cases',return_value=(manifest,loaded)), \
             unittest.mock.patch.object(m,'evaluate',return_value=measured) as evaluate, \
             unittest.mock.patch.object(m,'emit') as emit:
            clean_git_environment = {
                key: value for key, value in os.environ.items()
                if not key.upper().startswith('GIT_CONFIG_')
            }
            with unittest.mock.patch.dict(os.environ,clean_git_environment,clear=True):
                result=m.run(Path('unused'),output,Path.cwd(),True,case_ids=['synthetic_b'])
        self.assertEqual(set(result['cases']),{'synthetic_b'})
        self.assertEqual(evaluate.call_count,1)
        self.assertEqual(evaluate.call_args.args[0]['case_id'],'synthetic_b')
        report=emit.call_args.args[1]
        self.assertEqual(report['selected_case_ids'],['synthetic_b'])
        self.assertEqual(report['execution_constraints']['network_access'],'blocked')
        self.assertEqual(report['provider_call_telemetry'],'not_measured')

    def test_fixed_runner_guard_blocks_database_and_network_access(self):
        import sqlite3
        import socket
        with self.assertRaisesRegex(m.Blocked,'SQLite file'):
            with m.native_guard():
                sqlite3.connect('should-not-open-production.db')
        with self.assertRaisesRegex(RuntimeError,'forbids network access'):
            with m.native_guard():
                with socket.socket() as client:
                    client.connect(('127.0.0.1',9))

    def test_compare_reports_keeps_cross_policy_comparison_labelled(self):
        before={'schema_version':'b247a-cross-profile-benchmark-v1','cases':{'x':{'identity':{'base_sha256':'a','jd_sha256':'b'},'final':{'metrics':{k:10 for k in m.METRICS}}}}}
        after={'schema_version':'b250g2-current-policy-native-replay-v1','cases':[{'case_id':'x','artifact_identity':{'base_docx_sha256':'a','jd_text_sha256':'b'},'scoring':{'saved_policy_version':'new','current_policy_historical_final':{'deterministic_alignment_score':12,'required_core_coverage_score':10,'preferred_coverage_score':10,'evidence_strength_score':10}}}]}
        result=m.compare_reports(before,after)
        self.assertEqual(result['cases']['x']['policy_relation'],'different_or_unavailable')
        self.assertEqual(result['cases']['x']['score_delta']['deterministic_alignment_score'],2)

    def test_compare_reports_separates_incompatible_base(self):
        before={'cases':{'x':{'identity':{'base_sha256':'a','jd_sha256':'b'},'final':{'metrics':{k:10 for k in m.METRICS}}}}}
        after={'cases':{'x':{'artifact_identity':{'base_docx_sha256':'different','jd_text_sha256':'b'},'scoring':{'current_policy_historical_final':{'metrics':{k:11 for k in m.METRICS}}}}}}
        result=m.compare_reports(before,after)
        self.assertEqual(result['status'],'COMPARED_WITH_SEPARATIONS')
        self.assertEqual(result['separated'][0]['status'],'incompatible_context')
    def test_case_filter_and_manager_requires_explicit_private_scratch(self):
        loaded=[]
        for alias in ('synthetic_a','synthetic_b'):
            case,bundle,base,final,receipt=fixture()
            case['case_id']=alias
            loaded.append((case,bundle,{'base_docx':base,'final_docx':final}))
        manifest={'digest':'d','complete':True}
        with unittest.mock.patch.object(m,'packet_cases',return_value=(manifest,loaded)):
            _,selected=m.select_packet_cases(Path('unused'),case_ids=['synthetic_b'])
        self.assertEqual([x[0]['case_id'] for x in selected],['synthetic_b'])
        with self.assertRaisesRegex(m.Blocked,'explicit private --manager-scratch'):
            m.replay_private_manager(Path('unused'),repo=Path.cwd(),output=Path.home()/'b250g2-never-created.json',case_ids=['synthetic_a'])

    def test_replay_dispatch_routes_each_mode_and_rejects_unconfigured_manager(self):
        common={'packet':Path('packet'),'repo':Path.cwd(),'output':Path.home()/'report.json','case_ids':['synthetic_a']}
        with unittest.mock.patch.object(m,'render_historical_documents',return_value={'mode':'render'}) as render, \
             unittest.mock.patch.object(m,'replay_native_fitter',return_value={'mode':'fit'}) as fitter, \
             unittest.mock.patch.object(m,'replay_private_manager',return_value={'mode':'manager'}) as manager:
            self.assertEqual(m.execute_replay('native-render',**common)['mode'],'render')
            self.assertEqual(m.execute_replay('native-fit',**common)['mode'],'fit')
            spec=Path.home()/'private-spec.json'; manager_scratch=Path.home()/'manager-scratch'
            self.assertEqual(m.execute_replay('manager',**common,manager_spec=spec,manager_scratch=manager_scratch)['mode'],'manager')
            with self.assertRaisesRegex(m.Blocked,'requires both --packet and --manager-spec'):
                m.execute_replay('manager',**common)
        self.assertEqual(render.call_args.kwargs['case_ids'],['synthetic_a'])
        self.assertEqual(fitter.call_args.kwargs['case_ids'],['synthetic_a'])
        self.assertEqual(manager.call_args.kwargs['manager_spec'],spec)
        self.assertEqual(manager.call_args.kwargs['manager_scratch'],manager_scratch)

    def test_private_manager_replay_filters_execution_and_sets_offline_contract(self):
        import subprocess
        loaded=[]
        for alias in ('synthetic_a','synthetic_b'):
            case,bundle,base,final,receipt=fixture()
            case['case_id']=alias
            loaded.append((case,bundle,{'base_docx':base,'final_docx':final}))
        spec=Path.home()/'private-manager-spec.json'; output=Path.home()/'private-manager-report.json'; scratch=Path.home()/'private-manager-scratch'
        spec_data={'packet_digest':'packet','cases':[{'case_id':'synthetic_a','application_id':1,'profile':'synthetic'}]}
        completed=subprocess.CompletedProcess(['runner'],0,'private output','')
        with unittest.mock.patch.object(m,'packet_cases',return_value=({'digest':'packet','complete':True},loaded)), \
             unittest.mock.patch.object(m,'load',return_value=spec_data), \
             unittest.mock.patch.object(m,'file_sha',return_value='spec-sha'), \
             unittest.mock.patch.object(Path,'is_file',return_value=True), \
             unittest.mock.patch.object(m,'emit') as emit, \
             unittest.mock.patch.object(m.subprocess,'run',return_value=completed) as run:
            result=m.replay_private_manager(Path.home()/'unused-packet',repo=Path.cwd(),output=output,case_ids=['synthetic_a'],manager_spec=spec,manager_scratch=scratch)
        self.assertEqual([x['case_id'] for x in result['cases']],['synthetic_a'])
        self.assertEqual(run.call_count,1)
        argv=run.call_args.args[0]
        self.assertEqual(argv[argv.index('--case-id')+1],'synthetic_a')
        self.assertEqual(argv[argv.index('--scratch-root')+1],str(scratch.resolve()))
        self.assertEqual(argv[argv.index('--packet')+1],str((Path.home()/'unused-packet').resolve()))
        self.assertEqual(argv[argv.index('--spec')+1],str(spec.resolve()))
        self.assertEqual(run.call_args.kwargs['env']['JOB_AI_HELPER_OFFLINE_REPLAY'],'1')
        self.assertEqual(run.call_args.kwargs['env']['LITELLM_LOCAL_MODEL_COST_MAP'],'True')
        report=emit.call_args.args[1]
        self.assertTrue(report['offline_contract_requested'])
        self.assertIn('disposable clone',report['production_database_isolation'])
        self.assertEqual(report['provider_call_telemetry'],'not_measured')

    def test_private_manager_spec_filters_actual_execution_with_frozen_packet(self):
        import subprocess
        spec=Path.home()/'private-manager-spec.json'; output=Path.home()/'private-manager-direct-report.json'; scratch=Path.home()/'private-manager-scratch'
        completed=subprocess.CompletedProcess(['runner'],0,json.dumps({'status':'completed','final':{'page_count':1,'candidate_count':6,'native_render_count':2,'fitting_stop_reason':'one_page_feasible','evidence_text':'private text','artifact_path':'C:/private/doc.docx'}}),'')
        spec_data={'packet_digest':'packet','cases':[{'case_id':'synthetic_app_a','application_id':11,'profile':'synthetic'},
                            {'case_id':'synthetic_app_b','application_id':22,'profile':'synthetic'}]}
        loaded=[]
        for alias,app in [('synthetic_app_a',11),('synthetic_app_b',22)]:
            case,bundle,base,final,receipt=fixture(); case['case_id']=alias; case['application_id']=app
            loaded.append((case,bundle,{'base_docx':base,'final_docx':final}))
        with unittest.mock.patch.object(m,'packet_cases',return_value=({'digest':'packet','complete':True},loaded)), \
             unittest.mock.patch.object(Path,'is_file',return_value=True), \
             unittest.mock.patch.object(m,'load',return_value=spec_data), \
             unittest.mock.patch.object(m,'file_sha',return_value='fixture-spec-sha256'), \
             unittest.mock.patch.object(m,'emit') as emit, \
             unittest.mock.patch.object(m.subprocess,'run',return_value=completed) as run:
            result=m.execute_replay('manager',packet=Path.home()/'unused-packet',repo=Path.cwd(),manager_spec=spec,manager_scratch=scratch,output=output,application_ids=[22])
        self.assertEqual([x['case_id'] for x in result['cases']],['synthetic_app_b'])
        self.assertEqual(result['packet_digest'],'packet')
        self.assertEqual(result['case_selection_source'],'private_manager_fixture_spec')
        self.assertEqual(run.call_count,1)
        argv=run.call_args.args[0]
        self.assertEqual(argv[argv.index('--case-id')+1],'synthetic_app_b')
        self.assertEqual(argv[argv.index('--spec')+1],str(spec.resolve()))
        report=emit.call_args.args[1]
        self.assertEqual(report['status'],'COMPLETE_MANAGER_REPLAY')
        self.assertEqual(report['cases'][0]['case_id'],'synthetic_app_b')
        summary=report['cases'][0]['runner_summary']['final']
        self.assertEqual(summary['candidate_count'],6)
        self.assertEqual(summary['native_render_count'],2)
        self.assertEqual(summary['fitting_stop_reason'],'one_page_feasible')
        self.assertNotIn('evidence_text',summary)
        self.assertNotIn('artifact_path',summary)
        self.assertTrue(report['manager_spec_sha256'])

    def test_private_manager_empty_spec_blocks_before_runner_execution(self):
        spec=Path.home()/'empty-private-manager-spec.json'; output=Path.home()/'empty-private-manager-report.json'; scratch=Path.home()/'empty-private-manager-scratch'
        with unittest.mock.patch.object(Path,'is_file',return_value=True), \
             unittest.mock.patch.object(m,'load',return_value={'cases':[]}), \
             unittest.mock.patch.object(m.subprocess,'run') as run:
            with self.assertRaisesRegex(m.Blocked,'no case list'):
                m.replay_private_manager(packet=Path.home()/'unused-packet',repo=Path.cwd(),manager_spec=spec,manager_scratch=scratch,output=output)
        run.assert_not_called()

    def test_private_manager_failure_is_reported_and_blocks_success(self):
        import subprocess
        case,bundle,base,final,receipt=fixture()
        case['case_id']='synthetic_a'
        loaded=[(case,bundle,{'base_docx':base,'final_docx':final})]
        output=Path.home()/'private-manager-failure-report.json'; scratch=Path.home()/'private-manager-scratch'
        failed=subprocess.CompletedProcess(['runner'],7,'','runner failed')
        spec=Path.home()/'manager-failure-spec.json'
        with unittest.mock.patch.object(m,'packet_cases',return_value=({'digest':'packet','complete':True},loaded)), \
             unittest.mock.patch.object(m,'load',return_value={'packet_digest':'packet','cases':[{'case_id':'synthetic_a'}]}), \
             unittest.mock.patch.object(m,'file_sha',return_value='spec-sha'), \
             unittest.mock.patch.object(Path,'is_file',return_value=True), \
             unittest.mock.patch.object(m,'emit') as emit, \
             unittest.mock.patch.object(m.subprocess,'run',return_value=failed):
            with self.assertRaisesRegex(m.Blocked,'Private manager replay failed'):
                m.replay_private_manager(Path.home()/'unused-packet',repo=Path.cwd(),output=output,case_ids=['synthetic_a'],manager_spec=spec,manager_scratch=scratch)
        self.assertEqual(emit.call_args.args[1]['status'],'INCOMPLETE_OR_BLOCKED')
        self.assertEqual(emit.call_args.args[1]['cases'][0]['status'],'failed')
        self.assertEqual(emit.call_args.args[1]['cases'][0]['return_code'],7)
    def test_guard_report_tampering(self):
        a=m.seal(make_report());a['cases']['keith25']['skills']=[]
        with self.assertRaises(m.Blocked):m.compare(a,a)

if __name__=='__main__':unittest.main()
