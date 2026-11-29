"""Separate geometry controls without changing frozen qualification policies."""
from copy import deepcopy
import unittest

from analysis_stability.mixed_qualification_geometry import mixed_clause_geometry, validate_geometry
from analysis_stability.qualification_first_v3 import build_scope
from analysis_stability.stable_evidence_scoring import canonicalise_requirements


class MixedQualificationGeometryTests(unittest.TestCase):
    def test_reusable_compound_keeps_one_parent_allocation_and_no_evidence(self):
        jd = ('Requirements\n- Skilled in Linux and Python; '
              'knowledge of JavaScript or other scripting languages is a plus.')
        rows = canonicalise_requirements({}, jd)['requirements']
        before = deepcopy(rows)
        original = build_scope(rows, jd)
        result = mixed_clause_geometry(rows, jd)
        split, = validate_geometry(rows, jd, result)
        self.assertEqual([f['importance'] for f in split['facets']], ['core', 'preferred'])
        self.assertEqual(sum(f['group_weight_fraction'] for f in split['facets']), 1.0)
        self.assertEqual(sum(f['group_weight_fraction'] for f in split['facets']
                             if f['importance'] == 'core'), .5)
        self.assertNotIn('match_label', split['facets'][0])
        self.assertEqual(rows, before)
        self.assertEqual(build_scope(rows, jd), original)
        for facet in split['facets']:
            self.assertEqual(jd[facet['raw_start']:facet['raw_end']].casefold(), facet['normalized'])
        result['proposed_splits'][0]['facets'][1]['group_weight_fraction'] = 1
        with self.assertRaisesRegex(ValueError, 'Geometry differs'):
            validate_geometry(rows, jd, result)

    def test_unbound_mixed_scope_and_invalid_allocation_remain_unresolved(self):
        jd = 'Requirements\n- Must have Python experience; familiarity with Rust is preferred.'
        source = canonicalise_requirements({}, jd)['requirements']
        if any(';' in r['text'] for r in source):
            source[0]['group_weight_fraction'] = .75
        self.assertFalse(mixed_clause_geometry(source, jd)['proposed_splits'])
        equivalent = 'Requirements\n- Experience with Python or familiarity with Rust would be useful.'
        rows = canonicalise_requirements({}, equivalent)['requirements']
        self.assertFalse(mixed_clause_geometry(rows, equivalent)['proposed_splits'])
