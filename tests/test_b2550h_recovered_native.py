import unittest, json
from tools.b2550h_browser_acceptance import recovered_candidate
from tools.b2550h_fixture_integrity import FIELDS, FixtureBlocked
class RecoveredTests(unittest.TestCase):
    def setUp(self):
        self.current={k:k for k in FIELDS}
        self.parent=dict(generation_id='old',generation_settings_json='{}',fit_result_json='{}',docx_path=None,pdf_path=None)
        self.row=dict(self.parent,generation_id='new',generation_settings_json=json.dumps({'generation_recovery':{'historical_generation_id':'old','current_execution_fingerprint':self.current['execution_fingerprint']},'phase9f_f_normal_lifecycle':{'provenance':self.current}}))
    def test_valid(self): self.assertEqual(recovered_candidate(self.current,[self.parent,self.row]),'new')
    def test_missing_parent(self):
        with self.assertRaises(FixtureBlocked): recovered_candidate(self.current,[self.row])
    def test_stale(self):
        with self.assertRaises(FixtureBlocked): recovered_candidate(dict(self.current,execution_fingerprint='changed'),[self.parent,self.row])
    def test_fitted(self):
        self.row['docx_path']='existing.docx'
        with self.assertRaises(FixtureBlocked): recovered_candidate(self.current,[self.parent,self.row])
