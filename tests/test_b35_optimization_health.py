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
