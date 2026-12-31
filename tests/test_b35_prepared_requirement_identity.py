import unittest
from unittest.mock import patch
from tailoring import b35_evidence_profile_reuse as reuse


class PreparedIdentityTests(unittest.TestCase):
    def test_snapshot_and_shared_keys(self):
        identity = (object(), object(), (1,))
        calls = []
        @reuse.reuse_skill_relevance
        def compute(skill, requirements, **kw):
            calls.append(skill)
            return [requirements['r'][-1], kw['qualification_first']]
        req = {'r': 'x' * 148613}
        with patch.object(reuse, '_identity', return_value=identity):
            with reuse.evidence_profile_scope(), reuse.evidence_profile_diagnostics() as report:
                prepared = reuse.prepare_skill_relevance(compute, req)
                self.assertEqual(prepared('C#'), ['x', True])
                self.assertEqual(compute('C#', req), ['x', True])
                req['r'] += 'y'
                self.assertEqual(prepared('C#'), ['x', True])
                self.assertEqual(reuse.prepare_skill_relevance(compute, req)('C#'), ['y', True])
                self.assertEqual(prepared('C#', qualification_first=False), ['x', False])
        self.assertEqual(len(calls), 3)
        self.assertEqual(report['counts']['prepared_requirements'], 2)
        self.assertEqual(report['counts']['prepared_identity_lookups'], 4)
        self.assertEqual(report['counts']['cache_hits'], 2)

    def test_policy_and_noncanonical_fallback(self):
        identity = (object(), object(), (1,))
        calls = []
        @reuse.reuse_skill_relevance
        def compute(skill, requirements, **kw):
            calls.append(skill)
            return requirements['r']
        with patch.object(reuse, '_identity', return_value=identity) as policy:
            with reuse.evidence_profile_scope(), reuse.evidence_profile_diagnostics() as report:
                prepared = reuse.prepare_skill_relevance(compute, {'r': 'x'})
                prepared('C#')
                policy.return_value = (object(), identity[1], (1,))
                prepared('C#')
                fallback = reuse.prepare_skill_relevance(compute, {'r': ('x',)})
                self.assertEqual(fallback('C#'), ('x',))
        self.assertEqual(len(calls), 3)
        self.assertEqual(report['counts']['identity_invalidations'], 1)
        self.assertEqual(report['counts']['preparation_roundtrip_bypasses'], 1)
