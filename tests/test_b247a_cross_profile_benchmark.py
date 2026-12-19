import json
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

try:
    from tools import b247a_cross_profile_benchmark as m
except ImportError:
    import b247a_cross_profile_benchmark as m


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
        with tempfile.TemporaryDirectory() as td:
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
        with tempfile.TemporaryDirectory() as td:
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
        with tempfile.TemporaryDirectory() as td:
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

    def test_guard_report_tampering(self):
        a=m.seal(make_report());a['cases']['keith25']['skills']=[]
        with self.assertRaises(m.Blocked):m.compare(a,a)

if __name__=='__main__':unittest.main()
