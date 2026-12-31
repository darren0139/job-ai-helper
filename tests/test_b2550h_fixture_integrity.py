import json, tempfile, unittest
from pathlib import Path
from tools.b2550h_fixture_integrity import *
class FixtureTests(unittest.TestCase):
    def test_context(self):
        current=dict.fromkeys(FIELDS,'new'); p=dict.fromkeys(FIELDS,'old'); p['evidence_snapshot_fingerprint']='new'
        def row(p): return {'generation_id':'g','generation_settings_json':json.dumps({'phase9f_f_normal_lifecycle':{'provenance':p}})}
        self.assertEqual(validate_context(current,[row(p)]),['g'])
        with self.assertRaises(FixtureBlocked): validate_context(current,[row(p),row(current)])
        with self.assertRaises(FixtureBlocked): validate_context(current,[row({})])
    def test_relocate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); src=root/'src'; dst=root/'dst'; (src/'outputs').mkdir(parents=True); dst.mkdir()
            p=src/'outputs/a.docx'; p.write_bytes(b'abc')
            rel, info=relocate(str(p),src,dst,digest(p))
            self.assertEqual((dst/rel).read_bytes(),b'abc'); self.assertTrue(info['receipt_hash_matched'])
            with self.assertRaises(FixtureBlocked): relocate(str(p),src,dst,'wrong')
            with self.assertRaises(FixtureBlocked): relocate(str(root/'external.pdf'),src,dst)
            self.assertEqual(p.read_bytes(),b'abc')
