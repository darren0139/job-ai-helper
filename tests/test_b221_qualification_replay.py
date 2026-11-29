"""Predeclared classification and scoring controls for the offline B2.21 replay."""
import copy
import unittest

from tools.b221_qualification_replay import (
    eligibility_outcome, classify, metrics, priority_changes, propose_lane, shadow_rows,
)


def requirement(text, *, rid='r1', lane='core', section='responsibilities',
                score='none', strength=0, group=None, line=0,
                parent=None, eligibility=True):
    parent = parent or text
    match = {'none': 0, 'weak': .2, 'transferable': .55, 'direct': 1}
    return {
        'requirement_id': rid, 'importance': lane, 'text': text,
        'atomic_group_id': group or rid, 'group_weight_fraction': .5 if group else 1,
        'score_eligible': eligibility, 'match_label': score,
        'match_value': match[score], 'evidence_strength': strength,
        'source_provenance': [{
            'parent_occurrence_id': 'source-'+rid,
            'raw_parent_text': parent,
            'source': 'raw_jd.'+section, 'contributes_scoring_allocation': True,
            'grounding': {'line_index': line + 1, 'section': section, 'section_detection': 'exact'},
        }],
    }


class B221ClassificationControls(unittest.TestCase):
    def test_binds_native_one_based_grounding_lines(self):
        from analysis_stability.stable_evidence_scoring import canonicalise_requirements

        jd = 'Responsibilities\n- Develop Python applications\n\nRequirements\n- Proficiency in SQL'
        native = canonicalise_requirements(jd_profile={}, raw_jd_text=jd)['requirements']
        by_text = {row['text']: row for row in native}
        self.assertEqual(propose_lane(by_text['Develop Python applications'], jd)[0], 'supporting')
        self.assertEqual(propose_lane(by_text['Proficiency in SQL'], jd)[0], 'core')

    def test_mandatory_experience_under_duties_and_future_task_under_requirements(self):
        examples = [
            ('Must have production incident response experience', 'responsibilities', 'required'),
            ('The candidate must hold a cloud certification', 'responsibilities', 'required'),
            ('At least 3 years of commercial Python experience', 'responsibilities', 'required'),
            ('Experience with distributed systems', 'responsibilities', 'core'),
            ('You will review deployment plans', 'requirements', 'supporting'),
            ('Develop internal tools', 'responsibilities', 'supporting'),
            ('Maintain deployment manifests', 'requirements', 'ambiguous'),
            ('Production Kubernetes experience is an added advantage', 'responsibilities', 'preferred'),
            ('Degree in Computer Science or equivalent experience', 'requirements', 'core'),
            ('Employer-sponsored training in secure coding', 'requirements', 'non_assessable'),
        ]
        for text, section, expected in examples:
            row = requirement(text, section=section, eligibility=expected != 'non_assessable')
            with self.subTest(text=text):
                self.assertEqual(propose_lane(row, text)[0], expected)

    def test_exact_source_and_mixed_parent_hold(self):
        text = 'Experience with Rust; maintain existing build tools'
        row = requirement(text)
        self.assertEqual(propose_lane(row, text), ('ambiguous', 'mixed_qualification_and_duty'))
        duty = 'Maintain build tools'
        older = requirement(duty)
        self.assertEqual(propose_lane(older, 'Another JD'), ('ambiguous', 'raw_source_unbound'))
        sibling = requirement('Experience with Rust', rid='r2', group='shared', line=0)
        whole = requirement(duty, group='shared', line=1)
        decisions = classify([sibling, whole], 'Experience with Rust\n'+duty)
        self.assertEqual(decisions['r1'], {'applied': 'core', 'proposed': 'supporting',
                                           'reason': 'shared_atomic_group_held_for_review'})
        self.assertEqual(shadow_rows([sibling, whole], decisions), [sibling, whole])

    def test_all_qualifications_met_without_duty_coverage(self):
        texts = ['Proficiency in Python', 'Deploy applications to customer environments']
        rows = [requirement(texts[0], section='requirements', score='direct', strength=5),
                requirement(texts[1], rid='r2', line=1)]
        original = copy.deepcopy(rows)
        trial = shadow_rows(rows, classify(rows, '\n'.join(texts)))
        self.assertEqual(metrics(rows)['qualifications']['coverage_pct'], 50)
        self.assertEqual(metrics(trial)['qualifications']['coverage_pct'], 100)
        self.assertEqual(metrics(trial)['supporting']['coverage_pct'], 0)
        self.assertEqual(metrics(trial)['formula_options']['qualification_only'], 100)
        self.assertEqual(rows, original)

    def test_optional_credit_cannot_displace_missing_mandatory_qualification(self):
        rows = [requirement('Must have commercial Python experience', lane='required'),
                requirement('Proficiency in Git', rid='r2', score='direct', strength=5),
                requirement('Proficiency in Rust is an added advantage', rid='r3',
                            lane='preferred', score='direct', strength=5)]
        options = metrics(rows)['formula_options']
        self.assertFalse(options['mandatory_complete_for_uplift'])
        for formula in ('uplift_5', 'uplift_10'):
            self.assertEqual(options[formula], options['qualification_only'])
        self.assertGreater(options['convex_90_10'], options['qualification_only'])

    def test_missing_eligibility_is_independent_of_technical_evidence(self):
        gate = 'Recent graduates with up to 2 years of working experience'
        qualification = 'Proficiency in software development'
        raw = gate+'\n'+qualification
        rows = [requirement(gate, section='requirements'),
                requirement(qualification, rid='r2', line=1, section='requirements',
                            score='direct', strength=5)]
        decisions = classify(rows, raw)
        self.assertEqual(decisions['r1']['applied'], 'eligibility')
        self.assertEqual(metrics(shadow_rows(rows, decisions))['qualifications']['coverage_pct'], 100)
        self.assertEqual(eligibility_outcome(['r1'], {}), 'insufficient_information')
        self.assertEqual(eligibility_outcome(['r1'], {'r1': 'eligible'}), 'insufficient_information')
        self.assertEqual(eligibility_outcome(['r1'], {'r1': False}), 'does_not_meet')
        self.assertEqual(eligibility_outcome(['r1'], {'r1': True}), 'meets')
        self.assertEqual(eligibility_outcome([], {}), 'not_applicable')

    def test_partial_duty_relevance_preserves_native_credit_and_priority(self):
        duty = 'Execute unit, integration, system and user acceptance testing'
        before = [requirement(duty)]
        after = [requirement(duty, score='weak', strength=2)]
        decisions = classify(before, duty)
        self.assertEqual(priority_changes(before, after)['hard_gain'], ['r1'])
        before, after = (shadow_rows(rows, decisions) for rows in (before, after))
        self.assertEqual(metrics(after)['supporting']['coverage_pct'], 20)
        self.assertEqual(priority_changes(before, after)['supporting_gain'], ['r1'])
        self.assertEqual(priority_changes(before, after)['hard_gain'], [])

    def test_hard_strength_loss_is_visible_even_with_match_label_gain(self):
        before = [requirement('Demonstrated Python proficiency', score='weak', strength=3)]
        after = [requirement('Demonstrated Python proficiency', score='transferable', strength=2)]
        self.assertEqual(priority_changes(before, after)['hard_loss'], ['r1'])


if __name__ == '__main__':
    unittest.main()
