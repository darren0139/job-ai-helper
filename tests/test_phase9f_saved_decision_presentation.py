"""Focused rendering checks for the saved document and bullet ranking UI."""
from copy import deepcopy
import unittest

from streamlit.testing.v1 import AppTest

from tailoring.phase9f_decision_explorer_ui import rank_bullets


def current_score():
    return {
        'generation_status': 'draft',
        'base': {'deterministic_alignment_score': 37},
        'final': {'deterministic_alignment_score': 45}, 'delta': 8,
        'starting_document_contract': {'mode': 'selected_base_docx_only',
                                       'initial_status': 'not_a_separately_uploaded_initial_document'},
        'native_bonus': {'status': 'verified', 'lanes': {
            'preferred': {'status': 'applicable', 'before_units': 1.55, 'after_units': 2,
                          'available_units': 2, 'delta_units': .45},
            'supporting': {'status': 'not_applicable'},
        }},
    }


class SavedDecisionPresentationTests(unittest.TestCase):
    def test_cards_use_current_a_and_only_verified_b(self):
        app = AppTest.from_string("""
import streamlit as st
from tailoring.phase9f_automatic_bestof_v30_ui import _render_comparison_cards, _render_starting_comparison
_render_comparison_cards(st, st.session_state.receipt, st.session_state.current)
_render_starting_comparison(st, st.session_state.receipt, st.session_state.current)
""")
        app.session_state.current = current_score()
        trial_bonus = current_score()['native_bonus']
        trial_bonus['lanes']['preferred'].update(before_units=2, after_units=1.8, delta_units=-.2)
        for status, score, label in (
            ('needs_review', '—', 'Needs factual review'),
            ('withheld', '—', 'Verification withheld'),
            ('not_run', '—', 'Comparison not run'),
            ('no_challenger', '—', 'No challenger found'),
            ('verified', '46/100', 'Independently verified'),
        ):
            with self.subTest(status=status):
                app.session_state.receipt = {'status': status, 'a_score': 45, 'b_score': 46,
                                             'winner': 'optimized_candidate', 'native_bonus': trial_bonus}
                app.run()
                self.assertFalse(list(app.exception))
                self.assertEqual([value.value for value in app.metric if value.label == 'Job Match'],
                                 ['45/100', score])
                captions = ' '.join(item.value for item in app.caption)
                for text in (label, 'Preferred Bonus 2/2', 'Supporting Bonus N/A',
                             'Separate Initial résumé comparison: not applicable'):
                    self.assertIn(text, captions)
                self.assertEqual('Preferred Bonus 1.8/2' in captions, status == 'verified')
                self.assertEqual(any('approval is separate' in item.value for item in app.caption),
                                 status == 'verified')
                self.assertEqual(any('Verified A/B Job Match change' in item.value for item in app.info),
                                 status == 'verified')
        app.session_state.receipt = {**app.session_state.receipt, 'winner': 'existing_final'}
        app.run()
        self.assertTrue(any('existing résumé preferred' in item.value for item in app.caption))
        existing = app.session_state.current
        existing['starting_document_contract'] = {'mode': 'initial_and_selected_base'}
        app.session_state.current = existing
        app.session_state.receipt = {'status': 'verified', 'a_score': 45, 'b_score': 45, 'a_vs_starting': {
            'status': 'verified', 'a_score': 45, 'initial_comparison_status': 'unavailable',
            'initial_comparison_reason': 'Saved Initial bytes differ.',
        }}
        app.run()
        self.assertTrue(any('Saved Initial bytes differ.' in item.value for item in app.caption))
        app.session_state.receipt = {**app.session_state.receipt, 'a_vs_starting': {
            'status': 'verified', 'a_score': 45, 'initial_comparison_status': 'improved',
            'initial_baseline_score': 36, 'initial_delta': 9,
        }}
        app.run()
        self.assertTrue(any('36 → 45' in item.value for item in app.caption))

    def test_rank_competition_order_and_invalid_values(self):
        items = [{'score': score} for score in (None, 8, -2, 8, 0, '9', float('inf'), True)]
        original = deepcopy(items)
        ranked, low, high = rank_bullets(items, 'score')
        self.assertEqual((low, high), (-2, 8))
        self.assertEqual([(score, rank) for _, score, rank in ranked],
                         [(8, 1), (8, 1), (0, 3), (-2, 4)] + [(None, None)] * 4)
        self.assertEqual(items, original)
        filtered, _, _ = rank_bullets(items, 'score', show_zero=False, show_unavailable=False)
        self.assertEqual([rank for _, _, rank in filtered], [1, 1, 3])

    def test_rank_pages_share_scale_and_escape_wording(self):
        items = [{
            'Wording': f'Wording {i} <img src="x" onerror="alert(1)">', 'Project': 'Demo',
            'Allocation order': i + 1, 'Independent saved-link points': score,
            'Allocation evidence': i + 10, 'Decision': 'Allocated', 'Source': 'Base',
            'Final DOCX': 'Present', 'Weak allocation evidence': None, 'Pre-fit deduplication points': None,
            'Optimizer marginal proxy': None, 'Words': 5, 'Prepared': 'Present',
            'Optimizer proposal': None, 'Reason': None,
        } for i, score in enumerate((9, 9, 4, 2, 1, 0, -3, None))]
        app = AppTest.from_string("""
import streamlit as st
from tailoring.phase9f_decision_explorer_ui import render_bullet_ranking
render_bullet_ranking(st, st.session_state.explorer, {}, key='bullets')
""")
        app.session_state.explorer = {'bullets': items, 'fit_risk': None, 'fit_geometry': {},
                                      'optimizer_status': None, 'allocation': {}}
        app.run()
        self.assertFalse(list(app.exception))
        markup = lambda: app.get('html')[0].proto.body
        self.assertEqual(markup().count('Rank 1 ·'), 2)
        self.assertIn('&lt;img', markup())
        self.assertNotIn('<img', markup())
        self.assertIn('left:25.000%', markup())
        next(widget for widget in app.selectbox if widget.label == 'Page').select(2).run()
        self.assertFalse(list(app.exception))
        for expected in ('Rank 6', 'Rank 7', 'Unranked', 'Allocation order 7', 'width:25.000%'):
            self.assertIn(expected, markup())
        app.checkbox(key='bullets_zero').uncheck().run()
        self.assertNotIn('Wording 5', markup())
        app.selectbox(key='bullets_score').select('Allocation evidence').run()
        self.assertIn('Allocation evidence', markup())
