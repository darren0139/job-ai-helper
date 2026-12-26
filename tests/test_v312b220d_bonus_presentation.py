"""Display-only native Bonus regressions. Native authority is tested separately."""
from copy import deepcopy
from pathlib import Path
import unittest
from tailoring.phase9f_v37_bonus_view import render_native_bonus, render_native_bonus_summary


class RecordingUI:
    def __init__(self):
        self.events = []

    def markdown(self, value):
        self.events.append(('markdown', value))

    def caption(self, value):
        self.events.append(('caption', value))

    def columns(self, count):
        return [self] * count

    def metric(self, label, value, delta=None):
        self.events.append(('metric', label, value, delta))

    def expander(self, label, **kwargs):
        self.events.append(('expander', label))
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def table(self, value):
        self.events.append(('table', value))

    def download_button(self, *args, **kwargs):
        self.events.append(('download', kwargs['key']))


def receipt():
    return {'status': 'verified', 'lanes': {
        'preferred': {'status': 'applicable', 'available_units': 2.0,
                      'before_units': 1.55, 'after_units': 2.0, 'delta_units': 0.45},
        'supporting': {'status': 'not_applicable'}}, 'requirements': []}


class NativeBonusPresentationTests(unittest.TestCase):
    def test_app158_summary_uses_saved_units_without_mutation(self):
        ui = RecordingUI()
        data = receipt()
        before = deepcopy(data)
        render_native_bonus_summary(ui, data, 'Selected Base', 'Final fitted résumé')
        self.assertIn(('metric', 'Preferred Bonus', '2/2', '+0.45 units'), ui.events)
        self.assertIn(('metric', 'Supporting Bonus', 'N/A', None), ui.events)
        self.assertIn(('caption', 'Selected Base: 1.55/2'), ui.events)
        self.assertEqual(data, before)

    def test_zero_negative_and_unavailable_are_distinct(self):
        ui = RecordingUI()
        data = receipt()
        data['lanes']['preferred'].update(after_units=0, delta_units=-1.55)
        data['lanes']['supporting'] = {'status': 'unavailable'}
        render_native_bonus_summary(ui, data, 'A', 'B')
        self.assertIn(('metric', 'Preferred Bonus', '0/2', '-1.55 units'), ui.events)
        self.assertIn(('metric', 'Supporting Bonus', 'Unavailable', None), ui.events)

    def test_unverified_receipt_does_not_render_numbers(self):
        ui = RecordingUI()
        data = receipt()
        data.update(status='unavailable', reason='Stale document.')
        render_native_bonus_summary(ui, data, 'A', 'B')
        self.assertFalse(any(e[0] == 'metric' for e in ui.events))
        self.assertIn(('caption', 'Coverage unavailable. Stale document.'), ui.events)

    def test_bestof_summary_before_details_and_export_retained(self):
        ui = RecordingUI()
        render_native_bonus(ui, receipt(), 'Existing fitted résumé', 'Optimized alternative', key='trial')
        events = [e[0] for e in ui.events]
        self.assertLess(events.index('metric'), events.index('expander'))
        self.assertIn(('download', 'trial'), ui.events)

    def test_phase8_details_only_does_not_duplicate_headline(self):
        ui = RecordingUI()
        render_native_bonus(ui, receipt(), 'Selected Base', 'Final fitted résumé', key='phase8', show_summary=False)
        self.assertFalse(any(e[0] == 'metric' for e in ui.events))
        self.assertIn(('download', 'phase8'), ui.events)

    def test_phase8_source_preserves_currentness_and_single_receipt(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'tailoring/phase8_verification_ui.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('bonus = phase8_native_bonus('), 1)
        self.assertIn('if current:\n        # Approval rechecks', source)
        self.assertIn('timed_ui_call("phase8_results_render", _render_result, latest, native_bonus=bonus', source)
        self.assertEqual(source.count('render_native_bonus(st, bonus,'), 1)
        self.assertIn('show_summary=False', source)
        self.assertLess(source.index('render_native_bonus_summary(st, native_bonus'),
                        source.index('render_phase8_rows(st, _snapshot_rows(final))'))


if __name__ == '__main__':
    unittest.main()
