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
            self.assertEqual(m.freeze(spec,packet,repo)['status'],'FROZEN');self.assertTrue(m.packet_cases(packet)[0]['complete'])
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
    def test_guard_report_tampering(self):
        a=m.seal(make_report());a['cases']['keith25']['skills']=[]
        with self.assertRaises(m.Blocked):m.compare(a,a)

if __name__=='__main__':unittest.main()
