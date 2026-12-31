import tempfile, unittest, sqlite3, json
from pathlib import Path
from tools.b2550h_fixture_finder import scan
from tools.b2550h_fixture_integrity import FIELDS
class FinderTests(unittest.TestCase):
    def test_scan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); base=root/'.validation-work'; base.mkdir()
            current=dict.fromkeys(FIELDS,'new'); stale=dict.fromkeys(FIELDS,'old'); stale['evidence_snapshot_fingerprint']='new'
            for name,p,artifact in [('stale',stale,None),('current',current,None),('missing',stale,'outputs/missing.docx')]:
                db=base/name/'data/applications.db'; db.parent.mkdir(parents=True)
                with sqlite3.connect(db) as c:
                    c.execute('CREATE TABLE application_tailoring_versions(application_id,generation_id,generation_settings_json,docx_path,pdf_path,fit_result_json)')
                    c.execute('INSERT INTO application_tailoring_versions VALUES(?,?,?,?,?,?)',(163,'g',json.dumps({'phase9f_f_normal_lifecycle':{'provenance':p}}),artifact,None,'{}'))
                c.close()
            (base/'flat.db').touch()
            before={p:p.read_bytes() for p in base.rglob('*.db')}
            results=scan(root,163,lambda c,a:current)
            self.assertEqual({r['status'] for r in results},{'STALE_CANDIDATE','CURRENT_CONTEXT','ARTIFACTS_UNAVAILABLE','UNSUPPORTED_LAYOUT'})
            self.assertEqual(before,{p:p.read_bytes() for p in before})
