import unittest
from unittest.mock import patch
from database.phase9f_tailoring_execution_manager import _canonical_fit_settings, build_phase9f_normal_fit_input_fingerprint
from tailoring import b228h_candidate_search, b228_live_joint


class SearchIdentityTests(unittest.TestCase):
    def test_complete_search_version_changes_fit_identity(self):
        settings = {'joint_optimization_effort': 'extended', 'joint_screening_mode': 'complete'}
        current = _canonical_fit_settings(settings)
        self.assertEqual(current['joint_optimization_policy'], b228_live_joint.VERSION + '+' + b228h_candidate_search.VERSION)
        with patch.object(b228h_candidate_search, 'VERSION', 'historical-incompatible'):
            historical = _canonical_fit_settings(settings)
        self.assertNotEqual(current, historical)
        def fingerprint(canonical):
            return build_phase9f_normal_fit_input_fingerprint(
                lifecycle={'generation_input_fingerprint': 'same'}, projects={}, skills={},
                canonical_fit_settings=canonical, source_artifact={'sha256': 'same'},
                section_scope_fingerprint='same')
        self.assertNotEqual(fingerprint(current), fingerprint(historical))
        self.assertEqual(fingerprint(current), fingerprint(_canonical_fit_settings(settings)))
