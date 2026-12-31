import copy
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from tailoring.b35_space_ledger import extend, summarize, snapshot
from tailoring.b35_packing_telemetry import restoration_observation
from tools.b35_native_space_acceptance import accept, checkpoint_prefix_valid, ledger_valid, shared_deadline_valid, PASS, FAIL, NOT_EXERCISED


class NativeSpaceAcceptanceTests(unittest.TestCase):
    def test_historical_geometry_projection_requires_every_saved_field(self):
        from copy import deepcopy
        from tools.b35_native_space_acceptance import native_geometry_matches
        old = {'version': 'b228-native-layout-geometry-v4-glyph-advances', 'status': 'measured',
               'pages': [{'unused_bottom_body_pt': 12, 'project_line_measurements': [{'width_pt': 100}]}]}
        new = deepcopy(old)
        new['version'] = 'b228-native-layout-geometry-v6-project-vertical-opportunities'
        new['pages'][0]['project_wrap_opportunities'] = []
        new['pages'][0]['project_line_measurements'][0].update(left_pt=10, right_pt=110, text_sha256='a'*64)
        self.assertTrue(native_geometry_matches(old, new))
        changed = deepcopy(new); changed['pages'][0]['project_line_measurements'][0]['width_pt'] = 99
        self.assertFalse(native_geometry_matches(old, changed))
        missing = deepcopy(old); missing['pages'][0].pop('unused_bottom_body_pt')
        self.assertFalse(native_geometry_matches(missing, new))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.docx = Path(temp.name) / 'a.docx'
        self.pdf = Path(temp.name) / 'a.pdf'
        self.docx.write_bytes(b'docx')
        self.pdf.write_bytes(b'pdf')
        self.geometry = {'status': 'measured', 'pages': [{'page_size_pt': [600, 800],
                         'margins_pt': dict.fromkeys(('left', 'top', 'right', 'bottom'), 40),
                         'unused_bottom_body_pt': 20}]}
        self.fit = {'docx_path': str(self.docx), 'pdf_path': str(self.pdf), 'fit_one_page': True,
                    'page_count': 1, 'generation_id': 'g', 'layout_geometry': self.geometry}
        self.child = snapshot(self.fit, sha256(b'docx').hexdigest())
        self.parent = dict(self.child, docx_sha256='a'*64, pdf_sha256='b'*64, free_pt=10)
        self.path = summarize(extend([], self.parent, self.child, 'merge', 'best_feasible'), self.parent, self.child)
        self.campaign = {'best_feasible_space_path': self.path,
                         'best_feasible': dict(self.child, status='verified_feasible'),
                         'elapsed_limit_seconds': 300, 'elapsed_seconds': 305, 'stop_reason': 'elapsed_time_budget_exhausted'}
        self.joint = {'adopted': True, 'incumbent_docx_sha256': self.parent['docx_sha256'],
                      'adopted_docx_sha256': self.child['docx_sha256'], 'adopted_pdf_sha256': self.child['pdf_sha256'],
                      'campaign': self.campaign, 'final_restoration': {'reason': 'elapsed_time_budget_exhausted'}}
        self.fit['b228_live_joint'] = self.joint
        self.fit['b35_selected_space_path'] = dict(self.path, scope='selected_fit_current_campaign_segment', generation_id='g')
        self.joint['b35_restoration_observation'] = restoration_observation(self.campaign, self.joint['final_restoration'], True, 'maximize', 'none')
        self.state = {'application_id': 27, 'generation_id': 'g', 'fit_result': self.fit}
        self.receipt = {'application_id': 27, 'generation_id': 'g', 'document_analysis': {'final_document_sha256': self.child['docx_sha256']}}

    def report(self, historical=False):
        with patch('tools.b35_native_space_acceptance.measure_resume_layout', return_value=self.geometry):
            return accept(self.state, self.receipt, self.docx, self.pdf, historical=historical)['contracts']

    def assert_status(self, contract, status, historical=False):
        self.assertEqual(self.report(historical)[contract]['status'], status)


    def test_literal_fusion_readback_keeps_alternatives_separate(self):
        from tools.b35_native_space_acceptance import literal_fusion_readback
        probe = dict(b239b_method='literal_shared_clause_fusion', status='verified_feasible',
                     b239b_exact_document_quality_verified=True, docx_sha256='d', pdf_sha256='p',
                     space_consumed_vs_round_incumbent_pt=-12)
        joint = {'campaign': {'probes': [probe, dict(probe, status='rejected'),
                                         dict(probe, pdf_sha256='other')]}}
        segment, = literal_fusion_readback(joint, 'd', 'p')
        self.assertIsNone(segment['screenings'])
        first, rejected, alternative = segment['probes']
        self.assertTrue(first['selected_artifact_match'])
        self.assertEqual(first['net_recovered_pt'], 12)
        self.assertIsNone(rejected['net_recovered_pt'])
        self.assertFalse(alternative['selected_artifact_match'])
        self.assertEqual(alternative['net_recovered_pt'], 12)

    def test_exact_selected_readback_and_artifact_changes(self):
        for contract in ('docx_identity', 'pdf_identity', 'phase8_binding', 'native_geometry', 'selected_artifact_binding', 'transition_continuity_and_totals'):
            self.assert_status(contract, PASS)
        self.docx.write_bytes(b'changed')
        self.assert_status('docx_identity', FAIL)
        self.docx.write_bytes(b'docx')
        self.pdf.write_bytes(b'changed')
        self.assert_status('pdf_identity', FAIL)

    def test_broken_and_repeated_ledger(self):
        changed = copy.deepcopy(self.path)
        changed['transitions'][0]['parent'] = self.child
        self.assertFalse(ledger_valid(changed))
        cycle = extend(extend([], self.parent, self.child, 'merge', 'best_feasible'), self.child, self.parent, 'retry', 'best_feasible')
        self.assertFalse(ledger_valid(summarize(cycle, self.parent, self.parent)))

    def test_shared_deadline_rejects_nested_reset(self):
        scheduling = {'envelope_seconds': 300, 'elapsed_seconds': 275, 'remaining_seconds': 25,
                      'overrun_seconds': 0}
        joint = {'joint_scheduling': scheduling, 'campaign': {'elapsed_limit_seconds': 300,
                 'elapsed_seconds': 190, 'joint_scheduling': {'envelope_seconds': 300}},
                 'final_restoration': {'campaign': {'elapsed_limit_seconds': 300, 'elapsed_seconds': 80,
                                     'joint_scheduling': {'envelope_seconds': 300, 'elapsed_seconds': 273}}}}
        self.assertTrue(shared_deadline_valid(joint))
        joint['final_restoration']['campaign']['elapsed_limit_seconds'] = 360
        self.assertFalse(shared_deadline_valid(joint))
        joint['final_restoration']['campaign']['elapsed_limit_seconds'] = 300
        scheduling['remaining_seconds'] = 80
        self.assertFalse(shared_deadline_valid(joint))

    def test_checkpoint_prefix_is_counted_once(self):
        third = dict(self.child, docx_sha256='c'*64, pdf_sha256='d'*64, free_pt=8)
        continued = summarize(extend(self.path['transitions'], self.child, third, 'restore', 'best_feasible'), self.parent, third)
        self.assertTrue(checkpoint_prefix_valid(continued, self.path))
        wrong = copy.deepcopy(self.path)
        wrong['terminal'] = third
        self.assertFalse(checkpoint_prefix_valid(continued, wrong))

    def test_historical_missing_and_retained(self):
        self.fit.pop('b35_selected_space_path')
        self.assert_status('selected_artifact_binding', NOT_EXERCISED, historical=True)
        self.assert_status('selected_artifact_binding', FAIL)
        self.joint['adopted'] = False
        self.assert_status('retained_incumbent', PASS)
        self.fit['b35_selected_space_path'] = self.path
        self.assert_status('retained_incumbent', FAIL)

    def test_independent_probes_and_unknown(self):
        self.campaign['probes'] = [{'status': 'verified_feasible', 'unused_bottom_body_pt': 15, 'space_consumed_vs_round_incumbent_pt': -5},
                                   {'status': 'verified_intermediate', 'unused_bottom_body_pt': 4, 'space_consumed_vs_round_incumbent_pt': 6},
                                   {'status': 'rejected'}]
        self.assert_status('independent_probe_isolation', PASS)
        self.assert_status('unknown_measurements', PASS)
        self.assert_status('packing_identity', FAIL)

    def test_provisional_held_packing_is_withheld(self):
        self.campaign['probes'] = [{'status': 'held', 'b35_packing_observation': {
            'scope': 'independent_verified_probe', 'child': self.child}}]
        with patch('tools.b35_native_space_acceptance.measure_resume_layout', return_value=self.geometry):
            report = accept(self.state, self.receipt, self.docx, self.pdf)
        self.assertEqual(report['provisional_packing_receipts_withheld'], 1)
        self.assertIsNone(report['health']['probe_space']['probes'][0]['packing'])
        self.assertIsNone(report['health']['probe_space']['probes'][0]['remaining_pt'])

    def test_invalid_packing_and_restoration(self):
        self.campaign['probes'] = [dict(self.child, status='verified_feasible', b35_packing_observation={
            'scope': 'independent_verified_probe', 'child': self.parent})]
        self.assert_status('packing_identity', FAIL)
        self.assert_status('restoration_and_deadline', PASS)
        self.joint['b35_restoration_observation']['shared_restoration_deadline_seconds'] = 300
        self.assert_status('restoration_and_deadline', FAIL)


if __name__ == '__main__':
    unittest.main()
