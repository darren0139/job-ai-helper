import unittest
from unittest.mock import patch
from tailoring import b35_evidence_profile_reuse as reuse
from tailoring.stable_tailoring_ranking import _skill_requirement_relevance


class EvidenceProfileReuseTests(unittest.TestCase):
    def test_exact_relevance_parity_and_mutation_isolation(self):
        req = {'r': {'text': 'Experience with C#', 'importance': 'required'}}
        expected = _skill_requirement_relevance('C#', req)
        with reuse.evidence_profile_scope():
            first = _skill_requirement_relevance('C#', req)
            self.assertEqual(first, expected)
            first[3].append('forged')
            self.assertEqual(_skill_requirement_relevance('C#', req), expected)
            self.assertEqual(len(reuse._state.get()[1]), 1)
            changed = {'r': {'text': 'Experience with Python', 'importance': 'required'}}
            actual = _skill_requirement_relevance('C#', changed)
        self.assertEqual(actual, _skill_requirement_relevance('C#', changed))
        self.assertIsNone(reuse._state.get())

    def test_policy_change_and_scope_cleanup(self):
        a, b, c = object(), object(), object()
        calls = []
        @reuse.reuse_skill_relevance
        def compute(skill, requirements, *, qualification_first=True):
            calls.append(skill)
            return [skill]
        with patch.object(reuse, '_identity', return_value=(a, b, (1,))) as identity:
            with reuse.evidence_profile_scope():
                compute('C#', {})
                compute('C#', {})
                self.assertEqual(len(calls), 1)
                identity.return_value = (a, c, (1,))
                compute('C#', {})
                identity.return_value = None
                compute('C#', {})
                compute('C#', {})
                self.assertEqual(len(calls), 4)
            compute('C#', {})
            self.assertEqual(len(calls), 5)

    def test_bounded_and_exception_cleanup(self):
        identity = (object(), object(), (1,))
        @reuse.reuse_skill_relevance
        def compute(skill, requirements, *, qualification_first=True):
            return skill
        with patch.object(reuse, '_identity', return_value=identity), patch.object(reuse, '_LIMIT', 2):
            with self.assertRaises(RuntimeError):
                with reuse.evidence_profile_scope():
                    for skill in ('A', 'B', 'C'):
                        compute(skill, {})
                    self.assertLessEqual(len(reuse._state.get()[1]), 2)
                    raise RuntimeError('interrupted')
        self.assertIsNone(reuse._state.get())
