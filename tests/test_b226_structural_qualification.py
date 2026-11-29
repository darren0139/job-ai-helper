"""Controlled structural qualification cases, independent of the development labels."""
from fractions import Fraction
import unittest

from analysis_stability import qualification_first_v4 as v4


class StructuralQualificationTests(unittest.TestCase):
    def test_html_heading_and_entity_spans(self):
        raw = ('<h1>Qualifications</h1><h2>Minimum Qualifications</h2>'
               '<ul><li>Experience in R&amp;D</li></ul><h2>Preferred skills</h2>'
               '<p>Strong knowledge of C++</p><script>Must have Node.js</script>')
        rows = v4.structured_source(raw)
        minimum, preferred = rows[2], rows[4]
        self.assertEqual(minimum[0].text, 'Experience in R&D')
        self.assertEqual(raw[minimum[0].raw_start:minimum[0].raw_end], 'Experience in R&amp;D')
        self.assertEqual([entry[1] for entry in minimum[1]], ['core', 'required'])
        self.assertEqual([entry[1] for entry in preferred[1]], ['core', 'preferred'])
        self.assertEqual(len(rows), 5)

    def test_section_role_does_not_override_explicit_requirements(self):
        controls = [
            ('You will maintain service dashboards', 'required', 'supporting'),
            ('Must have prior experience building dashboards', 'supporting', 'required'),
            ('Ability to communicate in French is a MUST', 'supporting', 'required'),
            ('Strong knowledge of TypeScript', 'core', 'core'),
            ('Basic knowledge of TypeScript', 'core', 'core'),
            ('Legally authorized to work in the country', 'required', 'eligibility'),
            ('Able to start immediately is an advantage', 'core', 'non_assessable'),
            ('Fresh graduates and applicants changing careers are welcome to apply', 'core', 'non_assessable'),
            ('Candidates with 1 to 5 years of experience are encouraged to apply', 'core', 'ambiguous'),
            ('Must have 3 years of experience or 5 years depending on grade', 'core', 'ambiguous'),
            ('Must have experience with radio telemetry; SQL is a plus', 'core', 'ambiguous'),
        ]
        for wording, section, expected in controls:
            with self.subTest(wording=wording):
                self.assertEqual(v4.classify_source(wording, section)['lane'], expected)

    def test_umbrella_child_and_next_heading_do_not_share_modality(self):
        raw = ('Responsibilities\nStrong hands-on experience in the following areas is required:\n'
               '- Working knowledge of Python\nPreferred skills\n- Strong knowledge of SQL\n')
        rows = v4.structured_source(raw)
        parent, child, preferred = rows[1], rows[2], rows[4]
        self.assertEqual(v4.classify_source(parent[0].text, 'supporting')['lane'], 'non_assessable')
        self.assertEqual(v4.classify_source(child[0].text, 'supporting', umbrella=child[3])['lane'], 'required')
        self.assertIsNone(preferred[3])
        self.assertEqual(v4.classify_source(preferred[0].text, 'preferred')['lane'], 'preferred')

    def test_clause_facets_conserve_exact_parent_fraction(self):
        wording = 'Must have either C or Rust; Experience with Python is a plus'
        plan = v4.clause_relationship(wording, Fraction(2, 3))
        self.assertEqual(plan['relationship'], 'alternative')
        self.assertEqual(sum(Fraction(*part['fraction']) for part in plan['facets']), Fraction(2, 3))
        for part in plan['facets']:
            self.assertEqual(wording[part['start']:part['end']], part['text'])

    def test_no_primary_qualification_is_distinct_from_an_ambiguous_threshold(self):
        for source in ('About us\nWe offer a hybrid working environment\nResponsibilities\nYou will produce weekly reports',
                       'Responsibilities\nYou will deploy services\nFresh graduates are welcome to apply'):
            lanes = [v4.classify_source(block.text, headings[-1][1], is_heading=is_heading,
                                        umbrella=umbrella)['lane']
                     for block, headings, is_heading, umbrella in v4.structured_source(source)]
            self.assertNotIn('required', lanes)
            self.assertNotIn('core', lanes)
        blocked = v4.classify_source('Must have 5 years for senior or 2 years for junior', 'required')
        self.assertEqual(blocked['lane'], 'ambiguous')
        self.assertEqual(len(blocked['thresholds']), 2)
