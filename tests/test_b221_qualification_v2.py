"""B2.21 V2 development controls, including B2.24 selection counterfactuals."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from analysis_stability.qualification_first_v1 import build_scope, project_rows, score_candidate
from analysis_stability.qualification_first_v2 import POLICY
from analysis_stability.stable_evidence_scoring import canonicalise_requirements
from tailoring.deterministic_bullet_allocation import build_deterministic_bullet_allocation
from tailoring.portfolio_quality_v311 import _evidence, optimize_portfolio_projects
from tailoring.stable_tailoring_ranking import (
    _coverage_points, _qualification_points, _skill_requirement_relevance, select_complementary_projects,
)
from tests.test_b221_qualification_replay import requirement
from tools.b221_v2_canary import _digest, validate_generated_case
from tools.b224a_qualification_holdout import _result_category


def scoped_input(jd, *, originals=None):
    rows = canonicalise_requirements(jd_profile={}, raw_jd_text=jd)['requirements']
    for row in rows:
        # Counterfactual legacy metadata change, with exact wording unchanged.
        if row['text'] in (originals or {}):
            row['importance'] = originals[row['text']]
    scope = build_scope(rows, jd, policy=POLICY)
    return rows, scope, {r['text']:scope['decisions'][r['requirement_id']] for r in rows}


class QualificationV2Tests(unittest.TestCase):
    def test_multiple_seniority_thresholds_withhold_and_do_not_retain_legacy_required(self):
        text = '3+ years of backend experience (5+ years for Senior role)'
        jd = f'Requirements\n- {text}'
        _, scope, by_text = scoped_input(jd, originals={text:'required'})
        self.assertEqual(by_text[text], {'lane':'ambiguous','applied':'unresolved',
                                         'reason':'unresolved_role_tier','blocking':True})
        self.assertEqual(next(iter(scope['decisions'].values()))['applied'], 'unresolved')

    def test_modal_source_means_explicit_minimum_and_does_not_leak_across_sentences(self):
        jd = ('Responsibilities\n- Communicate results to stakeholders. Experience with auditing is a plus.\n'
              'Minimum qualifications\n- Hands-on kernel debugging experience.')
        _, _, bound = scoped_input(jd, originals={'Communicate results to stakeholders':'required'})
        self.assertEqual(bound['Communicate results to stakeholders']['lane'],'supporting')
        self.assertEqual(bound['Experience with auditing is a plus']['lane'],'preferred')
        self.assertEqual(bound['Hands-on kernel debugging experience']['lane'],'required')

    def test_legacy_required_loses_designation_without_mandatory_modality(self):
        line = 'Ability to manage delivery while keeping systems reliable'
        jd = f'Requirements\n- {line}'
        _, _, bound = scoped_input(jd, originals={line:'required'})
        self.assertEqual(bound[line]['applied'], 'core')

    def test_explicit_optional_negation_and_unsplit_mandatory_clauses(self):
        line = 'Familiarity with database systems is an advantage but not required'
        _, _, bound = scoped_input('Requirements\n- '+line)
        self.assertEqual(bound[line]['lane'],'preferred')
        parent = 'Must have Python experience; familiarity with Rust is preferred'
        row = requirement(parent)
        scope = build_scope([row],parent,policy=POLICY)
        self.assertTrue(scope['decisions']['r1']['blocking'])
        self.assertEqual(scope['decisions']['r1']['lane'],'ambiguous')

    def test_mixed_verified_atoms_preserve_parent_weights_and_no_optional_leakage(self):
        parent = 'Must have Python experience; familiarity with Rust is preferred'
        r1 = requirement('Must have Python experience', rid='a', group='same', parent=parent,
                         score='direct', strength=5)
        r2 = requirement('familiarity with Rust is preferred', rid='b', group='same', parent=parent,
                         score='direct', strength=5)
        for row in (r1,r2):
            row['source_provenance'][0]['parent_occurrence_id'] = 'one-exact-parent'
        original = deepcopy([r1,r2])
        scope = build_scope([r1,r2],parent,policy=POLICY)
        rows = project_rows([r1,r2],parent,scope)
        result = score_candidate(rows,scope)
        self.assertEqual([row['importance'] for row in rows],['required','preferred'])
        self.assertEqual(sum(r['group_weight_fraction'] for r in rows),1.0)
        self.assertEqual(result['lanes']['qualifications']['available'],2)
        self.assertEqual(result['lanes']['preferred']['available'],.5)
        self.assertEqual([r1,r2],original)
        self.assertNotEqual(scope['scope_sha256'],build_scope([r1,r2],parent)['scope_sha256'])

    def test_no_primary_qualification_remains_not_applicable(self):
        raw = 'Responsibilities\n- Prepare reports and communicate findings'
        row = requirement('Prepare reports and communicate findings', line=1, score='direct', strength=5)
        scope = build_scope([row],raw,policy=POLICY)
        self.assertIsNone(score_candidate(project_rows([row],raw,scope),scope)['qualification_match'])
        empty_scope = build_scope([],raw,policy=POLICY)
        self.assertIsNone(score_candidate([],empty_scope)['qualification_match'])

    def test_familiarity_supporting_controls(self):
        for text in ('Familiarity with Cron jobs', 'Familiarity with DevOps workflow',
                     'Ability to learn new software and technologies quickly'):
            jd = 'Qualifications\n- '+text
            _, _, bound = scoped_input(jd)
            self.assertEqual(bound[text]['lane'],'supporting')

    def test_legacy_and_candidate_consumer_weights_are_isolated(self):
        requirements = {'s': {'importance':'supporting'}, 'x': {'importance':'unknown'}}
        observed = [{'requirement_id':rid,'match_label':'direct'} for rid in requirements]
        self.assertEqual(_coverage_points(observed,requirements,qualification_first=False)[1], {'s':30,'x':30})
        self.assertEqual(_coverage_points(observed,requirements,qualification_first=True)[1], {'s':4,'x':0})
        row = {'requirement_matches':[{'requirement_id':'x','match_label':'direct','importance':'unknown'}]}
        self.assertEqual(_evidence(row,qualification_first=False)[0],{'x':'unknown'})
        self.assertEqual(_evidence(row,qualification_first=True)[0],{})

    def test_duplicate_project_requirement_has_one_lane_and_one_allocation(self):
        match = {'requirement_id':'one','importance':'required','coverage_points':30}
        self.assertEqual(_qualification_points({'requirement_matches':[match,match]},set()),(30,0,0))
        with self.assertRaisesRegex(ValueError,'conflicting project coverage lanes'):
            _qualification_points({'requirement_matches':[match,{**match,'importance':'preferred'}]},set())

    def test_supporting_skill_does_not_enter_the_required_priority(self):
        requirements = {'r':{'importance':'supporting','text':'Support Python tooling'}}
        with patch('tailoring.stable_tailoring_ranking.match_requirement_to_candidate',
                   return_value={'label':'direct'}):
            old = _skill_requirement_relevance('Python',requirements,qualification_first=False)
            new = _skill_requirement_relevance('Python',requirements,qualification_first=True)
        self.assertEqual(old[:3],(4,False,False))
        self.assertEqual(new[:3],(2,False,False))

    def test_qualification_scope_changes_project_choice(self):
        def match(rid,lane,points):
            return {'requirement_id':rid,'importance':lane,'coverage_points':points,'match_label':'direct'}

        rows = [
            {'project_id':'hard','title':'Qualification witness','final_score':20,
             'requirement_matches':[match('q','required',30)]},
            {'project_id':'bonus','title':'Optional witnesses','final_score':90,
             'requirement_matches':[match(f'p{i}','preferred',12) for i in range(6)]},
        ]
        old, _ = select_complementary_projects(ranked_rows=rows, selected_count=1)
        scoped = [{**row,'qualification_first_scope_sha256':'bound'} for row in rows]
        new, _ = select_complementary_projects(ranked_rows=scoped, selected_count=1)
        self.assertEqual([old[0]['project_id'],new[0]['project_id']],['bonus','hard'])

    def test_qualification_scope_changes_single_bullet_allocation(self):
        first, second = 'Optional evidence across three tools', 'Verified prior Python experience'
        source = {'title':'Fixture','resume_evidence':{'bullets':[first,second]}}
        ranking = {'project_id':'p','title':'Fixture','requirement_matches':[
            {'requirement_id':rid,'match_label':label,'importance':lane,'coverage_points':points}
            for rid,label,lane,points in [(f'p{i}','direct','preferred',12) for i in range(3)]
                +[('hard','transferable','required',16.5)]]}
        metadata = [{'bullet_index':0,'supported_requirement_ids':['p0','p1','p2']},
                    {'bullet_index':1,'supported_requirement_ids':['hard']}]
        with patch('tailoring.deterministic_bullet_allocation.build_bullet_evidence_priorities',return_value=metadata):
            previous = build_deterministic_bullet_allocation(selected_pairs=[(source,ranking)],max_bullets_per_project=1)
            current = build_deterministic_bullet_allocation(selected_pairs=[
                (source,{**ranking,'qualification_first_scope_sha256':'bound'})],max_bullets_per_project=1)
        column = 'allocated_blueprint_bullets'
        self.assertEqual(previous['projects'][0][column],[first])
        self.assertEqual(current['projects'][0][column],[second])
        self.assertNotEqual(previous['allocation_version'],current['allocation_version'])

    def test_portfolio_scope_requires_dealbreaker_witness(self):
        def project(i, lane=None):
            matches = [{'requirement_id':str(i),'match_label':'direct','importance':lane}] if lane else []
            return {'project_id':i,'draft_bullets':['Recorded source evidence'],'requirement_matches':matches}
        projects = [project('hard','deal_breaker'),project('p1','preferred'),project('p2','preferred')]
        before = optimize_portfolio_projects({'recommended_projects':projects})
        after = optimize_portfolio_projects({'recommended_projects':projects,'qualification_first_scope_sha256':'bound'})
        self.assertNotIn('id:hard',before['portfolio_quality_selection']['selected_project_ids'])
        self.assertIn('id:hard',after['portfolio_quality_selection']['selected_project_ids'])

    def test_report_distinguishes_human_release_failures_and_blocks_canary(self):
        self.assertEqual(_result_category('required','ambiguous','unresolved'),'unresolved_mandatory')
        self.assertEqual(_result_category('required','supporting','supporting'),'unsafe_mandatory_demotion')
        self.assertEqual(_result_category('core','ambiguous','required'),'unjustified_required')
        self.assertEqual(_result_category('ambiguous','ambiguous','unresolved'),'correct_ambiguity')
        case = {'namespace':'test'}
        plan = {'verified_replays':[case],'blockers':['live_case_missing']}
        plan['plan_sha256'] = _digest(plan)
        with self.assertRaisesRegex(ValueError,'case gates'):
            validate_generated_case(plan,case,{}, {},raw_jd='',frozen_base_bytes=b'',final_path=None,bestof={})
