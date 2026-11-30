import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
from tailoring.b228_live_joint import run_live_joint

class LiveJoint(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.base=self.fit('base');self.challenger=self.fit('trial');self.calls=[]
        self.settings={'allow_skills_compaction':True}
    def fit(self,name):
        d=self.root/(name+'.docx');p=self.root/(name+'.pdf');d.write_bytes(name.encode());p.write_bytes((name+'pdf').encode())
        return {'docx_path':str(d),'pdf_path':str(p),'fit_one_page':True,'page_count':1,
                'fitting_input_fingerprint':name,'fitting_input_snapshot':{'fitting_input_fingerprint':name}}
    def render(self,*args):self.calls.append(args);return deepcopy(self.challenger)
    def campaign(self,**kw):
        self.assertEqual(kw['limit'],9);f=kw['render']({}, {}, 'stacked')
        return {'status':'review_available','incumbent_rank':[37], 'best_feasible':{'status':'verified_feasible','rank':[40],
            'normal_fit_comparison': {'status':'improved'}, 'selected_base_comparison': {'status':'improved'},
            'final_approval_floor': {'ready':True},
            **{k:f[k] for k in ('docx_path','pdf_path')},'docx_sha256':sha256(Path(f['docx_path']).read_bytes()).hexdigest(),
            'pdf_sha256':sha256(Path(f['pdf_path']).read_bytes()).hexdigest()}}
    def run_joint(self,campaign=None,**kwargs):
        return run_live_joint(source_projects={},incumbent_fit=self.base,render=self.render,verify=None,bonus=None,
                              settings=kwargs.pop('settings',self.settings),effort=kwargs.pop('effort','balanced'),
                              campaign=campaign or self.campaign,**kwargs)
    def test_adopt_exact_artifact_and_snapshot(self):
        fit,r=self.run_joint();self.assertEqual(fit,self.challenger);self.assertTrue(r['adopted']);self.assertEqual(self.base['fitting_input_fingerprint'],'base')
    def test_fast_and_locked_never_render(self):
        for kw in ({'effort':'fast'},{'settings':{'allow_skills_compaction':True,'lock_skills':True}}):
            f,r=self.run_joint(**kw);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
        self.assertEqual(self.calls,[])
    def test_hold_without_verified_winner(self):
        f,r=self.run_joint(lambda **kw:{'status':'hold_incumbent','stop_reason':'no_candidates'});self.assertEqual(f,self.base);self.assertEqual(r['reason'],'no_candidates')
    def test_reject_fake_hash_and_snapshot(self):
        def wrong(**kw):
            r=self.campaign(**kw);r['best_feasible']['docx_sha256']='wrong';return r
        f,r=self.run_joint(wrong);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
        self.challenger['fitting_input_snapshot']={}
        f,r=self.run_joint();self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
    def test_challenger_better_than_fitted_draft_but_below_base_is_not_adopted(self):
        def below_base(**kw):
            result = self.campaign(**kw)
            result['best_feasible']['selected_base_comparison']['status'] = 'regressed'
            return result
        fit, receipt = self.run_joint(below_base)
        self.assertEqual(fit, self.base)
        self.assertFalse(receipt['adopted'])
        self.assertEqual(receipt['error'], 'winner_not_strictly_verified_improvement')

    def test_thorough_budget_and_progress(self):
        messages=[]
        def campaign(**kw):
            self.assertEqual(kw['limit'],15);kw['render']({}, {}, 'stacked');return {'status':'hold_incumbent'}
        f,r=self.run_joint(campaign,effort='thorough',progress=messages.append);self.assertEqual(f,self.base);self.assertTrue(any('1 of at most 15' in x for x in messages))
    def test_failure_falls_back(self):
        def bad(**kw):raise ValueError('native unavailable')
        f,r=self.run_joint(bad);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
    def test_incumbent_changed_is_not_safe_fallback(self):
        def bad(**kw):Path(self.base['docx_path']).write_bytes(b'changed');raise ValueError('bad renderer')
        with self.assertRaises(RuntimeError):self.run_joint(bad)
