import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from diagnostics.inspectors.live_lifecycle_b2550h2a import inspect_live, artifact, compare, FIELDS

class LiveInspectorTests(unittest.TestCase):
    def test_read_only_stale_and_cross_app(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); db=root/'db.sqlite'
            with sqlite3.connect(db) as c:
                c.execute('CREATE TABLE phase9f_tailoring_executions (application_id, execution_id, status, current_stage, generation_id, semantic_identity_json, section_scope_json, '+','.join(FIELDS)+')')
                c.execute('INSERT INTO phase9f_tailoring_executions VALUES ('+','.join('?' for _ in range(13))+')',(163,'new','preparing','source_preparation',None,'{}','{}',*['new']*6))
                c.execute('CREATE TABLE application_tailoring_versions (application_id,generation_id,generation_settings_json,docx_path,pdf_path,created_at)')
                p={k:'old' for k in FIELDS}; p[FIELDS[4]]='new'
                settings=json.dumps({'phase9f_f_normal_lifecycle':{'provenance':p}})
                c.executemany('INSERT INTO application_tailoring_versions VALUES (?,?,?,?,?,?)',[(163,'old',settings,'missing.docx','','1'),(164,'other',settings,'','','1')])
            c.close(); before=db.read_bytes()
            r=inspect_live(db,163,root); g=r['generations'][0]
            self.assertEqual(len(r['generations']),1)
            self.assertEqual(sum(x['state']=='different' for x in g['fingerprints'].values()),5)
            self.assertFalse(g['recovery_authorized']); self.assertEqual(g['artifacts']['docx_path']['state'],'missing')
            with self.assertRaises(ValueError): inspect_live(db,163,root,'other')
            self.assertEqual(before,db.read_bytes())
    def test_missing_database_never_created(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'missing.db'
            with self.assertRaises(FileNotFoundError): inspect_live(p,1,Path(d))
            self.assertFalse(p.exists())
    def test_artifacts_and_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'x').write_bytes(b'abc')
            self.assertEqual(artifact('x',root)['state'],'present')
            self.assertEqual(artifact('../x',root)['state'],'outside_workspace')
            self.assertEqual(compare(None,None)['state'],'unknown')

    def test_artifact_normalizes_workspace_root(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            (root/'child').mkdir()
            (root/'x').write_bytes(b'abc')
            alias=root/'child'/'..'
            self.assertEqual(artifact('x',alias)['state'],'present')
            self.assertEqual(artifact('../x',alias)['state'],'outside_workspace')
