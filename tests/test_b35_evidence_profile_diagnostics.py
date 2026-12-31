import unittest
from unittest.mock import patch
from tailoring import b35_evidence_profile_reuse as reuse
from tailoring.b35_screening_profile import screening_profile


class EvidenceDiagnosticsTests(unittest.TestCase):
    def test_hit_and_rejections(self):
        identity = (object(), object(), (1,))
        compute = reuse.reuse_skill_relevance(lambda skill, requirements, **kw: [skill])
        with patch.object(reuse, '_identity', return_value=identity):
            with reuse.evidence_profile_diagnostics() as report, reuse.evidence_profile_scope():
                compute('C#', {'r': 'C#'})
                compute('C#', {'r': 'C#'})
                compute('C#', {'r': ('C#',)})
                compute('C#', {'r': 'x' * reuse._MAX_PAYLOAD_BYTES})
                compute('C#', {'r': object()})
        self.assertEqual(report['counts'], dict(requests=5, identity_initializations=1,
            cache_misses=1, computations=4, cache_stores=1, cache_hits=1,
            roundtrip_bypasses=1, oversize_bypasses=1, serialization_bypasses=1))
        self.assertIsNone(reuse._diagnostics.get())

    def test_production_sized_payload_reuses_and_mutation_invalidates(self):
        identity = (object(), object(), (1,))
        calls = []
        def original(skill, requirements, **kw):
            calls.append(skill)
            return [requirements['r'][-1], kw['qualification_first']]
        compute = reuse.reuse_skill_relevance(original)
        req = {'r': 'x' * 148613}
        with patch.object(reuse, '_identity', return_value=identity):
            with reuse.evidence_profile_diagnostics() as report, reuse.evidence_profile_scope():
                self.assertEqual(compute('C#', req), ['x', True])
                self.assertEqual(compute('C#', dict(req)), ['x', True])
                self.assertEqual(compute('C#', req, qualification_first=False), ['x', False])
                req['r'] += 'y'
                self.assertEqual(compute('C#', req), ['y', True])
                self.assertTrue(all(len(k) == 64 for k in reuse._state.get()[1]))
        self.assertEqual(len(calls), 3)
        self.assertEqual(report['counts']['cache_hits'], 1)
        self.assertEqual(report['hit_rate'], .25)
        self.assertEqual(report['warnings'], [])

    def test_limit_warning(self):
        identity = (object(), object(), (1,))
        compute = reuse.reuse_skill_relevance(lambda skill, requirements, **kw: skill)
        with patch.object(reuse, '_identity', return_value=identity):
            with reuse.evidence_profile_diagnostics() as report, reuse.evidence_profile_scope():
                compute('C#', {'r': 'x' * reuse._MAX_PAYLOAD_BYTES})
        self.assertEqual(report['hit_rate'], 0)
        self.assertIn('payload_limit_bypasses', report['warnings'])
        self.assertIn('no_effective_reuse', report['warnings'])
        self.assertEqual(report['limits']['payload_bytes'], 1048576)

    def test_interrupted_receipt(self):
        receipt = {}
        compute = reuse.reuse_skill_relevance(lambda skill, requirements, **kw: skill)
        with patch.dict('os.environ', {'JOB_AI_B35_SCREENING_PROFILE': '1'}):
            with self.assertRaises(RuntimeError):
                with screening_profile(receipt):
                    compute('C#', {})
                    raise RuntimeError('interrupted')
        attempt = receipt['b35_screening_profile']['attempts'][0]
        self.assertEqual(attempt['outcome'], 'RuntimeError')
        self.assertEqual(attempt['evidence_profile_reuse']['counts']['inactive_scope_bypasses'], 1)
        self.assertIsNone(reuse._diagnostics.get())
