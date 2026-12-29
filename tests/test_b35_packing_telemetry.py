import unittest
from tailoring.b35_packing_telemetry import packing_observation, restoration_observation


class PackingTelemetryTests(unittest.TestCase):
    def test_packing_and_unknown(self):
        def fit(items, lines, utilization):
            return {'tailored_skills_used': {'skill_lines': [{'category': 'Tools', 'items': items}]},
                    'layout_geometry': {'pages': [{'skill_categories': {'Tools': {'line_count': lines}},
                        'line_count': 10, 'mean_horizontal_line_utilization': utilization}]}}
        a, b = fit(['Git'], 1, .4), fit(['Git', 'Docker'], 1, .5)
        parent = {'body_box_pt': [600, 800, 40, 40, 40, 40], 'free_pt': 14}
        child = {**parent, 'free_pt': 3}
        r = packing_observation(a, b, parent, child)
        self.assertEqual(r['consumed_pt'], 11)
        self.assertEqual(r['line_neutral_added_skills'], 1)
        self.assertEqual(r['horizontal_utilization_after'], .5)
        self.assertIsNone(packing_observation(a, b, parent, None))
        b['layout_geometry']['pages'][0]['skill_categories'] = {}
        self.assertIsNone(packing_observation(a, b, parent, child)['line_neutral_added_skills'])

    def test_restoration_budget_is_not_shared(self):
        r = restoration_observation({'elapsed_limit_seconds': 300, 'elapsed_seconds': 304,
            'stop_reason': 'elapsed_time_budget_exhausted'}, {'adopted': False, 'render_requests': 0}, True, 'maximize', 'none')
        self.assertEqual(r['campaign_remaining_at_return_seconds'], 0)
        self.assertEqual(r['outcome'], 'skipped')
        self.assertIsNone(r['shared_restoration_deadline_seconds'])
        self.assertIsNone(restoration_observation({}, None, False, None, None)['campaign_remaining_at_return_seconds'])
