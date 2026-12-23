import unittest
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tailoring.evidence_redundancy_audit_b239a import audit_projects, relation, library_project_rows, read_fitted_projects, terms


def row(title,*bullets,**kw): return {'title':title,'bullets':list(bullets),**kw}


class AuditTests(unittest.TestCase):
    def test_inventory_and_no_mutation(self):
        base=[row('Example App','Built a web application using React.','Added database migrations.')]
        frozen=[row('Example App','Added database migrations.',library_id=1)]
        live=[row('Example App','Added database migrations.','Implemented schema validation.',library_id=1)]
        fitted=[row('Example App','Built a web application using React.')]
        inputs=dict(base=base,frozen=frozen,live=live,fitted=fitted); before=deepcopy(inputs)
        a=audit_projects(**inputs); self.assertEqual(inputs,before); self.assertFalse(a['automatic_removal'])
        self.assertEqual(a['inventory']['live_library']['bullets'],2)
        self.assertEqual(a['pair_comparisons'],15)
        self.assertEqual(len(a['projects'][0]['live_only_wording_ids']),1)
        self.assertTrue(any(p['scope']=='cross_library_snapshot' and p['kind']=='exact_wording' for p in a['projects'][0]['pair_findings']))
        self.assertFalse(a['projects'][0]['fitted_findings'])
    def test_ambiguity_and_cross_project_isolation(self):
        a=audit_projects(base=[row('Example App','Built a web app.')],frozen=[row('Example App','Built a web app.'),row('Example App','Built a web app.')],live=None,fitted=[row('Other App','Built a web app.')])
        self.assertEqual(len(a['projects']),4); self.assertEqual(a['pair_comparisons'],0);self.assertTrue(a['identity_notes'])
    def test_exact_and_directed_canonical(self):
        self.assertEqual(relation('Added tests.','Added tests.')['kind'],'exact_wording')
        a="Integrated team members' code into a working Android application, supporting collaboration across a 5-person project, and implemented image-attachment support using Coil."
        b='Implemented image attachment support using Coil.'
        self.assertEqual(relation(a,b)['direction'],'left_covers_right')
        self.assertEqual(relation(b,a)['direction'],'right_covers_left')
    def test_shared_technology_is_not_equivalence(self):
        self.assertIsNone(relation('Built a Python parser.','Wrote Python network retries.'))
        self.assertNotEqual(terms('Used C++ and C#.'),terms('Used C.'))
        a=relation('Implemented backend data access through PostgREST and applied Row-Level Security policies to secure database operations.', 'Built full-stack help-desk workflows using React and Supabase/PostgreSQL, connecting frontend features with a secure database-backed service.')
        self.assertTrue(a is None or (a['review_only'] and a['kind'].startswith('possible_')))
    def test_narrative_and_unprinted_specificity(self):
        intro='Led frontend implementation for a GPS-based Android application using Kotlin and Jetpack Compose.'
        detail='Integrated team code and implemented image attachment support using Coil.'
        base=[row('Mobile Project',intro,detail),row('Engine Project','Built a C++ asset manager that centralised engine asset loading, improving consistency across the custom-engine content pipeline.')]
        fitted=[row('Mobile Project',detail,intro),row('Engine Project','Collaborated with a custom-engine team to integrate systems across asset loading, audio, and gameplay workflows.','Contributed to engine-level systems and gameplay feature support in an 8-person team project.')]
        a=audit_projects(base=base,frozen=[],live=None,fitted=fitted)
        self.assertIn('possible_introduction_out_of_order',[x['kind'] for x in a['projects'][0]['fitted_findings']])
        self.assertIn('possible_related_work',[x['kind'] for x in a['projects'][1]['fitted_findings']])
        self.assertEqual(len(a['projects'][1]['unprinted_source_review']),1)
    def test_repeated_verb_is_not_duplicate(self):
        a=audit_projects(base=[],frozen=[],live=None,fitted=[row('Example App','Built a Python parser.','Built an SQL database migration tool.')])
        self.assertEqual([f['kind'] for f in a['projects'][0]['fitted_findings']],['repeated_opening_verb'])
    def test_library_parse_all_project_rows(self):
        rows=[{'id':1,'category':'Project'},{'id':2,'category':'Skill'},{'id':3,'category':'Project'}]
        def convert(r):return {'title':'Example '+str(r['id']),'evidence_library_evidence':{'bullets':['Built a parser.']}}
        self.assertEqual([p['library_id'] for p in library_project_rows(rows,convert)],[1,3])
        with self.assertRaises(ValueError): library_project_rows(rows,lambda r:None)
    def test_readback_hash_and_order(self):
        from docx import Document
        d=Document();d.add_paragraph('PROJECTS');d.add_paragraph('Example App');d.add_paragraph('Python');d.add_paragraph('• Built a parser.');d.add_paragraph('• Added tests.');d.add_paragraph('SKILLS')
        b=BytesIO();d.save(b);data=b.getvalue()
        fit={'portfolio_quality_b1_final_audit':{'docx_sha256':sha256(data).hexdigest()},'tailored_projects_used':{'recommended_projects':[{'title':'Example App','draft_bullets':['Built a parser.','Added tests.']}]}}
        self.assertEqual(read_fitted_projects(fit,data)[0][0]['bullets'],['Built a parser.','Added tests.'])
        with self.assertRaisesRegex(ValueError,'hash'):read_fitted_projects(fit,data+b'x')
        changed=deepcopy(fit);changed['tailored_projects_used']['recommended_projects'][0]['draft_bullets'].reverse()
        with self.assertRaisesRegex(ValueError,'order'):read_fitted_projects(changed,data)
    def test_no_silent_partial_inventory(self):
        with self.assertRaises(ValueError):audit_projects(base=[{'title':'Missing'}],frozen=[],live=None,fitted=[])
        with self.assertRaises(ValueError):audit_projects(base=[row('Many',*(['x']*1201))],frozen=[],live=None,fitted=[])
    def test_ui_single_location_and_read_only_contract(self):
        root=Path(__file__).resolve().parents[1]
        app=(root/'app.py').read_text(encoding='utf-8')
        self.assertEqual(app.count('render_redundancy_audit(st,'),1)
        self.assertLess(app.index('render_redundancy_audit(st,'),app.index('# V3.9: report PRE-FIT duplicate removals'))
        ui=(root/'tailoring/evidence_redundancy_audit_ui_b239a.py').read_text(encoding='utf-8')
        self.assertIn('manager._connect_read_only()',ui);self.assertIn('get_all_evidence_items_for_snapshot(read_only=True)',ui)
        self.assertNotIn('control.get_tailoring_generation(',ui)
        self.assertIn('expanded=True',ui)

if __name__=='__main__': unittest.main()
