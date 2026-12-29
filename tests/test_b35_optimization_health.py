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
