"""Focused B2.21 candidate and B2.24b counterfactual controls."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from analysis_stability.qualification_first_v1 import build_scope, project_rows
from analysis_stability.stable_evidence_scoring import MATCH_VALUES, SCORING_VERSION, canonicalise_requirements
from tailoring.qualification_first_candidate import (
    _compare_bound_candidates, build_candidate_analysis, project_verified_phase8,
)
from tailoring.stable_tailoring_ranking import _coverage_points, build_bullet_evidence_priorities
from tailoring.portfolio_quality_v311 import _evidence
from tests.test_b221_qualification_replay import requirement


def exact_rows(raw, matches=None):
    matches = matches or {}
    source = canonicalise_requirements(jd_profile={}, raw_jd_text=raw)['requirements']
    for row in source:
        label, strength = matches.get(row['text'], ('none', 0))
        row.update(match_label=label, match_value=MATCH_VALUES[label], evidence_strength=strength,
                   evidence=[{'text': 'Concrete performed evidence'}] if strength else [])
    return source


def candidate(rows, raw, *, facts=None):
    return build_candidate_analysis({'scoring_version': SCORING_VERSION, 'canonical_requirements': rows},
                                    raw, facts=facts)


class QualificationFirstControls(unittest.TestCase):
    def test_required_under_duties_and_familiarity_under_qualifications(self):
        jd = ('Responsibilities\n- Must have production Python experience\n- Deploy internal tools\n'
              'Qualifications\n- Familiarity with Rust\n- Proficiency in SQL\n'
              '- Experience with Redis is an added advantage')
        rows = exact_rows(jd)
        scope = build_scope(rows, jd)
        by_text = {row['text']: scope['decisions'][row['requirement_id']]['lane'] for row in rows}
        self.assertEqual(by_text, {
            'Must have production Python experience': 'required', 'Deploy internal tools': 'supporting',
            'Familiarity with Rust': 'supporting', 'Proficiency in SQL': 'core',
            'Experience with Redis is an added advantage': 'preferred',
        })
        with self.assertRaises(ValueError):
            project_rows(rows, jd + '\nChanged', scope)
        modified = deepcopy(scope)
        modified['decisions'][rows[0]['requirement_id']]['applied'] = 'supporting'
        with self.assertRaises(ValueError):
            project_rows(rows, jd, modified)

    def test_verified_facets_keep_original_parent_mass_and_requirements(self):
        parent = 'Proficiency in SQL; you will build reports'
        rows = [requirement('Proficiency in SQL', rid='a', group='shared', parent=parent,
                            score='direct', strength=5),
                requirement('you will build reports', rid='b', group='shared', parent=parent,
                            score='direct', strength=5)]
        for row in rows:
            row['source_provenance'][0]['parent_occurrence_id'] = 'same-exact-parent'
        source = deepcopy(rows)
        result = candidate(rows, parent)
        effective = result['downstream_analysis']['canonical_requirements']
        self.assertEqual([(r['requirement_id'], r['atomic_group_id'], r['group_weight_fraction'])
                          for r in effective], [('a','shared',.5), ('b','shared',.5)])
        self.assertEqual([r['importance'] for r in effective], ['core','supporting'])
        score = result['measurements']
        self.assertEqual(score['lanes']['qualifications']['available'], 1.5)
        self.assertEqual(score['lanes']['supporting']['available'], 1)
        self.assertEqual(rows, source)

    def test_unsplit_mandatory_and_duty_withholds_candidate_headline(self):
        parent = 'Must have professional Python experience; you will lead production releases'
        row = requirement(parent)
        result = candidate([row], parent)
        self.assertIsNone(result['measurements']['qualification_match'])
        self.assertEqual(result['measurements']['qualification_blockers'], ['r1'])

    def test_role_evidence_counterfactual_changes_bonus_only(self):
        jd = ('Responsibilities\n- Execute unit testing\nQualifications\n'
              '- Proficiency in Python\n- Experience with PostgreSQL is an added advantage')
        no_role = {'Proficiency in Python': ('direct', 5)}
        with_role = {**no_role, 'Execute unit testing': ('direct', 5)}
        base, final = (candidate(exact_rows(jd, matches), jd) for matches in (no_role,with_role))
        self.assertEqual([v['measurements']['qualification_match'] for v in (base,final)],[100,100])
        comparison = _compare_bound_candidates(base, final, raw_jd=jd)
        self.assertEqual(comparison['bonus_lanes']['supporting']['delta_units'], 2)
        self.assertEqual(comparison['decision']['decision'], 'bonus_improvement')

    def test_b224b_exact_docx_wording_counterfactual(self):
        from io import BytesIO

        from docx import Document
        from parse import read_resume_docx
        from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd

        jd = 'Responsibilities\n- Execute unit testing\nQualifications\n- Proficiency in Python'
        scores = []
        for claim in ('', 'Planning to write automated unit tests covering Python data validation.',
                      'Wrote and ran automated unit tests covering Python data validation.'):
            doc = Document()
            for line in ('Candidate', 'SUMMARY',
                         'Organized handover records for a volunteer group, prepared weekly written updates, '
                         'and kept contact and schedule information consistent for several coordinators.',
                         'SKILLS', 'Python', 'PROJECTS', 'Automation tooling',
                         '• Built Python tools to monitor system data.'):
                doc.add_paragraph(line)
            if claim:
                doc.add_paragraph('• ' + claim)
            data = BytesIO()
            doc.save(data)
            data.seek(0)
            analysis = analyze_actual_resume_against_jd(
                resume_text=read_resume_docx(data, preserve_complete_text=True),
                jd_text=jd, jd_profile={}, resume_profile={})['stable_analysis']
            scores.append(build_candidate_analysis(analysis, jd)['measurements'])
        self.assertEqual(len({score['qualification_match'] for score in scores}), 1)
        self.assertEqual([score['lanes']['supporting']['earned'] for score in scores], [0, 0, 2])

    def test_preferred_gain_cannot_mask_mandatory_loss_or_other_bonus_loss(self):
        duty = 'Execute unit testing'
        mandatory = 'Must have professional Python experience'
        optional = 'Experience with PostgreSQL is an added advantage'
        jd = f'Responsibilities\n- {duty}\nRequirements\n- {mandatory}\n- {optional}'
        start = {duty:('direct',5),mandatory:('direct',5)}
        before = candidate(exact_rows(jd,start), jd)
        lost_hard = candidate(exact_rows(jd,{duty:('direct',5),optional:('direct',5)}), jd)
        lost_bonus = candidate(exact_rows(jd,{mandatory:('direct',5),optional:('direct',5)}), jd)
        weaker = candidate(exact_rows(jd,{**start,mandatory:('direct',4),optional:('direct',5)}), jd)
        self.assertEqual(_compare_bound_candidates(before, lost_hard, raw_jd=jd)['decision']['decision'], 'hard_regression')
        self.assertEqual(_compare_bound_candidates(before, weaker, raw_jd=jd)['decision']['decision'], 'hard_regression')
        self.assertEqual(_compare_bound_candidates(before, lost_bonus, raw_jd=jd)['decision']['decision'], 'retain_incumbent')

    def test_eligibility_requires_jd_scoped_documented_fact_and_does_not_change_score(self):
        jd = ('Qualifications\n- Recent graduates with up to 2 years of working experience\n'
              '- Proficiency in Python')
        rows = exact_rows(jd, {'Proficiency in Python': ('direct',5)})
        baseline = candidate(rows, jd)
        scope = baseline['scope']
        self.assertEqual(baseline['measurements']['eligibility']['status'], 'insufficient_information')
        criterion = next(iter(scope['eligibility_criteria']))
        fact = {'jd_sha256': scope['jd_sha256'], 'source': 'applicant_declaration', 'reference': 'Application field',
                'meets': False}
        self.assertEqual(candidate(rows,jd,facts={criterion:fact})['measurements']['eligibility']['status'],
                         'insufficient_information')
        fact['reference_date'] = '2026-11-29'
        failed = candidate(rows,jd,facts={criterion:fact})['measurements']
        self.assertEqual(failed['eligibility']['status'], 'does_not_meet')
        self.assertEqual(failed['qualification_match'], baseline['measurements']['qualification_match'])
        passed = candidate(rows,jd,facts={criterion:{**fact,'meets':True}})['measurements']
        self.assertEqual(passed['eligibility']['status'], 'meets')

    def test_rank_allocation_fit_and_portfolio_distinguish_supporting(self):
        bullet = 'Built reporting tools with Python'
        rows = {key: {'importance':lane,'group_weight_fraction':1} for key, lane in
                [('must','required'), ('duty','supporting'), ('other','eligibility'), ('foreign','unrecognized')]}
        matches = [{'requirement_id':rid,'match_label':'direct','importance':r['importance'],
                    'evidence_text':bullet} for rid,r in rows.items()]
        total, points = _coverage_points(matches, rows)
        self.assertEqual((total, points), (34, {'must':30,'duty':4,'other':0,'foreign':0}))
        raw = {'requirement_matches': [{**m,'coverage_points':points[m['requirement_id']]} for m in matches[:2]],
               'qualification_first_scope_sha256': 's'}
        with patch('tailoring.stable_tailoring_ranking._bullet_supports_requirement_match',return_value=True):
            priorities = build_bullet_evidence_priorities(bullets=[bullet],ranking_row=raw)
        self.assertEqual(priorities[0]['protected_requirement_ids'], ['must'])
        self.assertEqual(priorities[0]['evidence_value'], 39)
        self.assertEqual(_evidence({'requirement_matches': matches})[0], {'must':'required','duty':'supporting'})
        self.assertEqual(_evidence({'requirement_matches': [{**matches[0],'importance':'deal_breaker'}]})[0],
                         {'must':'deal_breaker'})

    def test_phase8_requires_exact_current_generation_before_candidate_projection(self):
        receipt = {'application_id': 158, 'generation_id': 'id','verification_id':'v',
                   'verification_fingerprint':'f','verified_generation_snapshot_fingerprint':'g'}
        with patch('tailoring.qualification_first_candidate.phase8_verification_is_current',
                   return_value=False):
            with self.assertRaisesRegex(ValueError, 'Current exact fitted generation'):
                project_verified_phase8(receipt, {'application_id':158,'generation_id':'id'},
                                        raw_jd='A JD', frozen_base_bytes=b'base', final_path=None)
