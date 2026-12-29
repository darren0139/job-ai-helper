import unittest
from unittest.mock import Mock, MagicMock
from tailoring.b35_health_dashboard import meter, render_health
from tailoring.b35_optimization_health import optimization_health


class DashboardTests(unittest.TestCase):
    def test_missing_and_overflow(self):
        st = Mock()
        meter(st, 'Missing', None, 512)
        st.progress.assert_not_called()
        meter(st, 'Budget', 357, 300)
        st.progress.assert_called_once_with(1.0)
        st.warning.assert_called_once()

    def test_historical_and_new_receipts(self):
        for fit in ({}, {'b228_live_joint': {'campaign': {'elapsed_seconds': 357, 'elapsed_limit_seconds': 300,
                     'b35_optimization_health': {'attempts': [{'evidence_profile_reuse': {'counts': {'requests': 10, 'cache_hits': 9},
                     'peak_entries': 1, 'limits': {'entries': 512, 'payload_bytes': 1048576}, 'max_key_chars': 148613}}]}}}}):
            st = Mock()
            st.columns.side_effect = lambda n: [Mock() for _ in range(n)]
            st.expander.return_value.__enter__ = Mock()
            st.expander.return_value.__exit__ = Mock()
            health = optimization_health(fit)
            render_health(st, health)
            st.json.assert_called_once_with(health)

    def test_empty_receipt_avoids_placeholder_metrics(self):
        st = MagicMock()
        health = optimization_health({})
        render_health(st, health)
        st.columns.assert_not_called()
        st.progress.assert_not_called()
        st.caption.assert_any_call('No optimization measurements available for this execution.')
        st.json.assert_called_once_with(health)

    def test_streamlit_render(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest('Streamlit unavailable')
        app = AppTest.from_string('''import streamlit as st
from tailoring.b35_health_dashboard import render_health
from tailoring.b35_optimization_health import optimization_health
render_health(st, optimization_health({'b228_live_joint': {'campaign': {'elapsed_seconds': 357, 'elapsed_limit_seconds': 300}}}))
''').run()
        self.assertFalse(app.exception)
        self.assertTrue(any('exceeded limit' in w.value for w in app.warning))

    def test_restoration_without_other_measurements(self):
        st = MagicMock()
        health = optimization_health({'b228_live_joint': {'b35_restoration_observation': {'outcome': 'skipped', 'reason': 'deadline'}}})
        render_health(st, health)
        st.caption.assert_any_call('skipped · deadline')
        st.caption.assert_any_call('Historical campaign observation; no shared restoration deadline established.')
