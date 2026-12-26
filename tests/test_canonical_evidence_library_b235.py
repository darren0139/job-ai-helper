import unittest
import tempfile
import sqlite3
from pathlib import Path
from copy import deepcopy
from contextlib import closing
from tailoring.canonical_achievement_b235 import canonical_covers, conflict_set, introduced_conflicts
from tailoring.optimizer_consolidation_b234 import candidate_wording, PROOF, VERSION
from database.canonical_evidence_library_b235 import _plan_from_sources, _write_plans, list_promotions, revoke

A="Integrated team members' code into a working build and implemented image-attachment support using Coil."
B="Integrated team members’ code into a working Android application, supporting collaboration across a 5-person project."
C='Implemented image attachment support using Coil and contributed to user-facing mobile app workflows.'
D='Implemented image attachment support using Coil and added offline image caching.'
F=candidate_wording(A,B)[0]
CI1='Built 30-job corpus regression/audit tooling and GitHub Actions CI across Windows/Ubuntu to validate scoring, taxonomy resolution, sessions, and UI workflows.'
CI2='Added automated unit tests and GitHub Actions CI across Ubuntu and Windows, running dependency checks, compilation, the full test suite, and a Streamlit startup health check.'
CI=candidate_wording(CI1,CI2)[0]

def project(name,bullets): return {'title':name,'draft_bullets':bullets}
def projects(*rows): return {'recommended_projects':list(rows)}
def converter(row): return {'title':row['title'],'subtitle':row.get('subtitle',''),'evidence_library_evidence':{'bullets':row['description'].splitlines()}}

class CanonicalTests(unittest.TestCase):
    def test_coil_third_variant(self):
        self.assertTrue(all(canonical_covers(F,x) for x in (A,B,C)))
        self.assertFalse(canonical_covers(F,D))
        self.assertFalse(canonical_covers(A,B))
    def test_ci_retains_independent_details(self):
        self.assertTrue(canonical_covers(CI,CI1)); self.assertTrue(canonical_covers(CI,CI2))
        self.assertFalse(canonical_covers(CI,CI2.replace('compilation','security scanning')))
    def test_same_project_only_and_no_new_overlap(self):
        before=projects(project('Workout Buddy',[F]),project('Other Project',[C]))
        after=projects(project('Workout Buddy',[F,C]),project('Other Project',[C]))
        self.assertFalse(conflict_set(before)); self.assertEqual(len(introduced_conflicts(before,after)),1)
        self.assertFalse(introduced_conflicts(after,before)); self.assertFalse(introduced_conflicts(after,after))
    def test_two_originals_not_automatically_exclusive(self):
        self.assertFalse(conflict_set(projects(project('Workout Buddy',[A,B]))))

class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.db=Path(self.temp.name)/'library.db'
        self.row={'id':1,'title':'Workout Buddy','subtitle':'','category':'Project','description':B+'\n'+C}
        self.fit=project('Workout Buddy',[F,C]); self.fit[PROOF]=[{'version':VERSION,'method':'shared_clause_fusion','sources':[A,B],'retained':F}]
        self.verification={'application_id':162,'generation_id':'fixture','verification_fingerprint':'fixture_receipt','document_analysis':{'final_document_sha256':'fixture_final'},'b228_base_preservation':{'base_docx_sha256':'fixture_base'},'claim_lineage':{'verified_project_bullets':[{'project':'Workout Buddy','bullet':F,'supported':True,'numbers_supported':True}]}}
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('CREATE TABLE user_evidence(id INTEGER PRIMARY KEY,category TEXT,title TEXT,subtitle TEXT,description TEXT,updated_at TEXT)')
            conn.execute('INSERT INTO user_evidence VALUES(?,?,?,?,?,?)',(1,'Project','Workout Buddy','',self.row['description'],'original'))
            conn.execute('CREATE TABLE applications(id INTEGER, score INTEGER)');conn.execute('INSERT INTO applications VALUES(162,41)')
    def plan(self, **kw):
        params=dict(projects=[self.fit],actual={'Workout Buddy':[F,C]},base_projects=[{'title':'Workout Buddy','bullets':[A]}],live_items=[self.row],frozen_items=[self.row],verification=self.verification,to_candidate=converter)
        params.update(kw); return _plan_from_sources(**params)
    def description(self):
        with closing(sqlite3.connect(self.db)) as c, c: return c.execute('SELECT description FROM user_evidence').fetchone()[0]
    def test_plan_authentication(self):
        plans,held=self.plan();self.assertFalse(held); self.assertEqual(plans[0]['canonical'],F); self.assertIn(C,plans[0]['related_alternatives'])
        self.assertEqual(plans[0]['source_witnesses'][0]['owners'],['base'])
        self.assertEqual(plans[0]['source_witnesses'][1]['owners'],['library'])
    def test_changed_library_or_missing_base_blocked(self):
        changed={**self.row,'description':C}
        self.assertFalse(self.plan(live_items=[changed])[0]); self.assertFalse(self.plan(base_projects=[])[0])
        self.assertFalse(self.plan(live_items=[self.row,{**self.row,'id':2}])[0])
    def test_missing_exact_lineage_or_document(self):
        self.assertFalse(self.plan(actual={'Workout Buddy':[C]})[0]);v=deepcopy(self.verification);v['claim_lineage']['verified_project_bullets'][0]['supported']=False
        self.assertFalse(self.plan(verification=v)[0])
    def test_promotion_revoke_preserves_sources_and_application(self):
        p,_=self.plan();_write_plans(self.db,p);self.assertEqual(self.description(),self.row['description']+'\n'+F)
        with closing(sqlite3.connect(self.db)) as c, c:self.assertEqual(c.execute('SELECT * FROM applications').fetchone(),(162,41))
        r=list_promotions(self.db)[0];self.assertEqual(r['status'],'active');revoke(self.db,r['id']);self.assertEqual(self.description(),self.row['description']);self.assertEqual(list_promotions(self.db)[0]['status'],'revoked')
    def test_stale_preview_blocks_transaction(self):
        p,_=self.plan();
        with closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE user_evidence SET description='later edit'")
        with self.assertRaises(ValueError):_write_plans(self.db,p)
        self.assertEqual(self.description(),'later edit');self.assertFalse(list_promotions(self.db))
    def test_idempotence_and_revoke_refuses_later_edit(self):
        p,_=self.plan();_write_plans(self.db,p);updated={**self.row,'description':self.description()};q,_=self.plan(live_items=[updated]);self.assertEqual(_write_plans(self.db,q)[0]['status'],'already_present')
        with closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE user_evidence SET description=description||' later edit'")
        with self.assertRaises(ValueError):revoke(self.db,p[0]['id'])
        self.assertTrue(self.description().endswith('later edit'))

class SearchConstructionTests(unittest.TestCase):
    def search(self, texts, *, locked=False, extra=False):
        # Test the real proposal builder while isolating the authenticated pool
        # screen, which needs the complete repository. No renderer is invoked.
        import sys
        from types import ModuleType
        from unittest.mock import patch
        from tailoring.b228h_candidate_search import propose_complete
        r=project('Workout Buddy',texts)
        r['bullet_evidence_priorities']=[{'bullet_index':i,'bullet_text':t} for i,t in enumerate(texts)]
        p=projects(r)
        admission={'skills':[],'bullets':[],'projects':[]}
        if extra:
            admission['bullets']=[{'text':C,'project':'Workout Buddy','current_project':'Workout Buddy','sources':['library'],'metadata':{},'admission':'eligible','hits':[{'requirement_id':'r','importance':'core','restores_base':False,'reason':'retrieval_signal'}]}]
        fake=ModuleType('tailoring.b228h_evidence_pool');fake.screen_pool=lambda *args, control=None:(admission,{})
        fit={'tailored_projects_used':p,'tailored_skills_used':{'skill_lines':[]},'project_header_layout_used':'stacked'}
        with patch.dict(sys.modules,{'tailoring.b228h_evidence_pool':fake}):
            return propose_complete({'projects':[]},p,fit,{'canonical_requirements':[]},{},{'adaptive_skills_mode':'full_pool_optimized','allow_bullet_fusion':True,'lock_projects':locked})[0]
    def test_actual_candidate_builder_trim(self):
        rows=self.search([F,C]);self.assertTrue(any(c['strategy']=='remove_canonical_redundancy' and c['projects']['recommended_projects'][0]['draft_bullets']==[F] for c in rows))
        self.assertFalse(self.search([F,C],locked=True))
    def test_actual_candidate_builder_blocks_restore(self):
        rows=self.search([F],extra=True)
        self.assertTrue(all(not conflict_set(c['projects']) for c in rows))
