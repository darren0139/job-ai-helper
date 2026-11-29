"""Development-only V3 rules over frozen native JD atoms."""
from copy import deepcopy
import unittest

from analysis_stability import qualification_first_v1 as v1
from analysis_stability import qualification_first_v2 as v2
from analysis_stability import qualification_first_v3 as v3
from analysis_stability.stable_evidence_scoring import canonicalise_requirements
from tests.test_b221_qualification_replay import requirement


def scopes(raw):
    rows = canonicalise_requirements({}, raw)['requirements']
    scope = v3.build_scope(rows, raw)
    return rows, scope, {row['text']: scope['decisions'][row['requirement_id']] for row in rows}


def exact_ground(row, sentence, heading='Requirements and Skills'):
    row['source_provenance'][0]['grounding'].update(
        sentence_text=sentence, section_heading=heading, section='requirements', section_detection='exact',
    )


class QualificationV3Tests(unittest.TestCase):
    def test_competencies_and_prefixed_duty(self):
        jd = ('Responsibilities\n- Occasionally aid in application testing.\n'
              'Requirements and Skills\n- Good foundation in modern C/C++ programming.\n'
              '- Strong foundation in data structures.\n- Comfortable working on large code bases.\n'
              '- Able to communicate technical requirements.')
        rows, scope, decisions = scopes(jd)
        self.assertEqual(decisions['Occasionally aid in application testing']['lane'], 'supporting')
        for row in rows:
            if row['text'].startswith(('Good foundation', 'Strong foundation', 'Comfortable', 'Able to')):
                self.assertEqual(decisions[row['text']]['lane'], 'core')
        self.assertFalse(any(d['blocking'] for d in scope['decisions'].values()))

    def test_span_provenance_preserves_raw_offsets_and_rejects_altered_scope(self):
        jd = 'Requirements and Skills\r\n- Good foundation in modern C/C++programming.'
        row = requirement('Good foundation in modern C/C++ programming', line=1,
                          parent='Good foundation in modern C/C++programming')
        exact_ground(row, row['text'])
        scope = v3.build_scope([row], jd)
        self.assertEqual(scope['decisions']['r1']['lane'], 'core')
        proof = scope['source_span_provenance']['r1']['sentence']
        self.assertEqual(jd[proof['raw_start']:proof['raw_end']], 'Good foundation in modern C/C++programming')
        self.assertEqual(len(proof['inserted_spaces']), 1)
        self.assertEqual(jd[proof['inserted_spaces'][0]['raw_offset']], 'p')
        self.assertEqual(proof['normalized'][proof['inserted_spaces'][0]['normalized_offset']], ' ')
        changed = deepcopy(scope)
        changed['source_span_provenance']['r1']['sentence']['raw_start'] += 1
        with self.assertRaisesRegex(ValueError, 'exact JD'):
            v3.project_rows([row], jd, changed)
        exact_ground(row, 'Good foundation in modern C++ programming')
        self.assertTrue(v3.build_scope([row], jd)['decisions']['r1']['blocking'])

    def test_role_intro_does_not_cross_an_unrelated_heading(self):
        first = 'Example employer'
        sentence = 'Example employer is hiring engineers who will be building workflows for customers'
        second = 'You will be maintaining workflows alongside the team'
        jd = f'{first}\n{sentence}.{second}.'
        row = requirement('building workflows for customers', parent=f'{first} {sentence}.{second}.')
        row['source_provenance'][0]['grounding']['sentence_text'] = f'{first} {sentence}'
        self.assertEqual(v3.build_scope([row], jd)['decisions']['r1']['lane'], 'supporting')
        self.assertTrue(v3.build_scope([row], f'{first}\nUnrelated heading\n{sentence}.{second}.')
                        ['decisions']['r1']['blocking'])

    def test_parent_facet_binding_preserves_native_allocations(self):
        parent = 'Understand concepts in memory allocation, cache performance, data oriented programming'
        jd = 'Requirements and Skills\n- ' + parent
        rows = [requirement('Understand concepts in '+text, rid=str(i), group='native', line=1, parent=parent)
                for i, text in enumerate(('memory allocation', 'cache performance', 'data oriented programming'))]
        for row in rows:
            row['group_weight_fraction'] = 1 / 3
            row['source_provenance'][0]['parent_occurrence_id'] = 'one-parent'
            exact_ground(row, parent)
        original = deepcopy(rows)
        scope = v3.build_scope(rows, jd)
        self.assertEqual({row['importance'] for row in v3.project_rows(rows, jd, scope)}, {'core'})
        self.assertAlmostEqual(sum(row['group_weight_fraction'] for row in rows), 1)
        self.assertEqual(rows, original)
        rows[-1]['text'] = 'Understand concepts in database operations'
        scope = v3.build_scope(rows, jd)
        self.assertTrue(all(d['blocking'] for d in scope['decisions'].values()))
        self.assertNotIn('bound_existing_same_lane_facet', {d['reason'] for d in scope['decisions'].values()})

    def test_minimum_competency_optional_context_and_unresolved_mixed_clause(self):
        jd = ('Minimum Qualifications:\n- Advanced proficiency in at least one language. '
              'We use mostly Scala and C++ and familiarity is desirable.\n'
              '- The ability to work closely across teams and manage dependencies.')
        _, _, decisions = scopes(jd)
        self.assertEqual(decisions['Advanced proficiency in at least one language']['lane'], 'required')
        self.assertEqual(decisions['The ability to work closely across teams and manage dependencies']['lane'], 'required')
        context = next(d for text, d in decisions.items() if text.startswith('We use'))
        self.assertIn(context['lane'], ('non_assessable', 'preferred'))
        clause = 'Skilled in Linux and Python; knowledge of JavaScript or other scripting languages is a plus'
        _, _, decisions = scopes('Requirements\n- '+clause)
        self.assertTrue(next(iter(decisions.values()))['blocking'])

    def test_ambiguous_tier_and_explicit_modality_preserve_v2_decisions(self):
        jd = ('Qualifications\n- 3+ years of backend experience (5+ years for Senior role).\n'
              '- Strong foundation in C++ is an advantage.\n'
              'Responsibilities\n- Must have Linux experience.')
        rows, scope, decisions = scopes(jd)
        frozen = v1.build_scope(rows, jd, policy=v2.POLICY)
        self.assertEqual(scope['decisions'], frozen['decisions'])
        self.assertEqual(decisions['Must have Linux experience']['lane'], 'required')
        self.assertTrue(decisions['3+ years of backend experience (5+ years for Senior role)']['blocking'])
        self.assertNotEqual(frozen['scope_sha256'], scope['scope_sha256'])
