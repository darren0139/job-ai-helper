import unittest
from tailoring.b35_optimization_health import optimization_health


class HealthTests(unittest.TestCase):
    def test_missing_is_not_zero(self):
        health = optimization_health({})
        self.assertIsNone(health['search']['actual_renders'])
        self.assertIsNone(health['layout']['reinvested_space_pt'])
        self.assertEqual(health['attempts'], [])

    def test_observed_reuse_and_capacity_warning(self):
        fit = {'b228_live_joint': {'campaign': {'actual_renders': 0,
               'b35_optimization_health': {'attempts': [{'evidence_profile_reuse': {
                   'counts': {'requests': 10, 'cache_hits': 9}, 'warnings': ['capacity_evictions']},
                   'technology_registry_preparation': {'requests': 10, 'hits': 9}}]}}}}
        health = optimization_health(fit)
        self.assertEqual(health['attempts'][0]['status'], 'Degraded')
        self.assertEqual(health['attempts'][1]['hit_rate'], .9)
        self.assertEqual(health['search']['actual_renders'], 0)

    def test_probe_deltas_are_independent_and_unknown_is_not_zero(self):
        probes = [{'status': 'verified_feasible', 'unused_bottom_body_pt': 19.08,
                   'space_consumed_vs_round_incumbent_pt': -13.2},
                  {'status': 'verified_intermediate', 'unused_bottom_body_pt': 7.53,
                   'space_consumed_vs_round_incumbent_pt': 11.55},
                  {'status': 'held', 'unused_bottom_body_pt': 4,
                   'space_consumed_vs_round_incumbent_pt': 2},
                  {'status': 'verified_feasible', 'unused_bottom_body_pt': 4,
                   'space_consumed_vs_round_incumbent_pt': float('nan')}]
        health = optimization_health({'b228_live_joint': {'campaign': {'probes': probes}}})
        report = health['probe_space']
        self.assertEqual(report['measured_count'], 2)
        self.assertEqual(report['probes'][0]['net_recovered_pt'], 13.2)
        self.assertEqual(report['probes'][1]['net_consumed_pt'], 11.55)
        self.assertIsNone(report['probes'][2]['net_consumed_pt'])
        self.assertIsNone(report['probes'][3]['net_consumed_pt'])
        self.assertIsNone(health['layout']['reinvested_space_pt'])
        self.assertIsNone(optimization_health({})['probe_space'])

    def test_packing_requires_matching_verified_probe(self):
        from tailoring.b35_optimization_health import packing_readback
        observation = {'scope': 'independent_verified_probe', 'child': {'docx_sha256': 'a', 'pdf_sha256': 'b'}}
        probe = {'status': 'verified_feasible', 'docx_sha256': 'a', 'pdf_sha256': 'b', 'b35_packing_observation': observation}
        self.assertEqual(packing_readback(probe), observation)
        self.assertIsNone(packing_readback(dict(probe, status='held')))
        self.assertIsNone(packing_readback(dict(probe, pdf_sha256='changed')))

    def test_selected_readback_requires_saved_receipt_and_exact_binding(self):
        from unittest.mock import patch
        from tailoring.b35_optimization_health import selected_space_readback
        receipt = {'net_recovered_pt': 11, 'net_consumed_pt': 11}
        with patch('tailoring.b35_space_ledger.bind_selected_campaign_path', return_value=receipt) as bind:
            self.assertIsNone(selected_space_readback({}))
            bind.assert_not_called()
            self.assertEqual(selected_space_readback({'b35_selected_space_path': receipt}), receipt)
            self.assertIsNone(selected_space_readback({'b35_selected_space_path': dict(receipt, net_recovered_pt=99)}))
            bind.return_value = None
            self.assertIsNone(selected_space_readback({'b35_selected_space_path': receipt}))
