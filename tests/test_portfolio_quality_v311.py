from __future__ import annotations
import json, sqlite3, tempfile, unittest
from pathlib import Path
from tailoring.portfolio_quality_v311 import (
    SCORING_WEIGHTS, explain_candidate_portfolio, optimize_portfolio_projects,
)
from tailoring.portfolio_quality_corpus_v311 import audit_saved_corpus

def p(name, count, matches=None, score=25):
    return {'project_id':name,'title':name,'display_title':name,
            'draft_bullets':['Implemented '+name+' feature '+str(i) for i in range(count)],
            'project_fit_score':score,'requirement_matches':matches if matches is not None else []}

def m(r, importance='preferred', match='direct'):
    return {'requirement_id':r,'importance':importance,'match_label':match}

def wrap(rows): return {'recommended_projects':rows, 'unchanged_marker':{'x':1}}

class PortfolioTests(unittest.TestCase):
    def test_candidate_selection_uses_whole_resume_marginal_recency_and_depth(self):
        rows = [
            {**p('old', 1, [m('shared')]), 'period':'Jan 2018 - Feb 2018',
             'draft_bullets':['Contributed to a game project.']},
            {**p('recent', 2, [m('shared')]), 'period':'May 2026 - Dec 2026',
             'draft_bullets':['Built an AI assistant for document analysis using Python and Streamlit.',
                              'Created automated regression tests for application workflows.']},
            {**p('neutral', 1, [m('shared')]), 'period':'Jan 2024 - Feb 2024',
             'draft_bullets':['Implemented a separate inventory workflow.']},
        ]
        profile={'experience':[{'bullets':['Configured Docker deployment for data processing.']}],
                 'skills':{'Tools':['Docker']}}
        result=optimize_portfolio_projects(wrap(rows), resume_profile=profile,
                                           skills={'skill_lines':[]}, analysis={})
        candidates=result['portfolio_quality_selection']['top_candidates']
        def candidate(names):
            return next(row for row in candidates if set(row['selected_keys']) == {f'id:{x}' for x in names})
        old = candidate(('old','neutral'))
        recent = candidate(('recent','neutral'))
        self.assertGreater(recent['proxy_utility'], old['proxy_utility'])
        self.assertGreater(recent['project_contribution']['recency_preference'],
                           old['project_contribution']['recency_preference'])
        self.assertGreater(recent['project_contribution']['technical_depth'],
                           old['project_contribution']['technical_depth'])
        self.assertTrue(result['portfolio_quality_selection']['no_new_content_or_job_match_credit'])

    def test_darren_prefers_deeper_two_projects(self):
        rows=[p('job',7,[m('core1','core'),m('db')],100),p('query',3,[m('db')],62),
              p('workout',1,[],0),p('migration',1,[m('core2','core','weak')],38),p('cyber',1,[],0)]
        src=wrap(rows)
        out=optimize_portfolio_projects(src)
        self.assertEqual([r['title'] for r in out['recommended_projects']],['job','query'])
        self.assertEqual(src,wrap(rows))
        self.assertEqual(out['portfolio_quality_selection']['candidate_count'],26)
        self.assertEqual(out['portfolio_quality_selection']['status'],'proxy_selected_not_native_verified')

    def test_required_one_bullet_project_retained(self):
        rows=[p('backend',4,[m('r1','required')],90),p('cloud',1,[m('aws','required')],10),p('game',3,[],0)]
        selected=optimize_portfolio_projects(wrap(rows))['recommended_projects']
        self.assertIn('cloud',[r['title'] for r in selected])

    def test_weak_is_not_credit(self):
        rows=[p('a',3,[m('core','required')],95),p('b',3,[m('not_credit','required','weak')],70),p('c',1,[],0)]
        rec=optimize_portfolio_projects(wrap(rows))['portfolio_quality_selection']
        self.assertEqual(rec['baseline']['hard_required_core_covered'],1)

    def test_no_evidence_holds(self):
        with self.assertRaisesRegex(ValueError,'no independently linked'):
            optimize_portfolio_projects(wrap([p('a',1),p('b',3)]))

    def test_one_project_exception(self):
        out=optimize_portfolio_projects(wrap([p('a',1,[m('core','required')])]))
        self.assertEqual(out['portfolio_quality_selection']['minimum_rule'],'one_project_exception_only_saved_project')

    def test_duplicate_id_refused(self):
        with self.assertRaisesRegex(ValueError,'duplicated'):
            optimize_portfolio_projects(wrap([p('a',2),p('a',1)]))

    def test_invalid_bullets_refused(self):
        x=p('a',2,[m('r')]);x['draft_bullets']=['']
        with self.assertRaisesRegex(ValueError,'bullets'):
            optimize_portfolio_projects(wrap([x,p('b',2)]))

    def test_stable_order_and_no_cross_project_mutation(self):
        src=wrap([p('a',3,[m('r1','required')]),p('b',1,[m('r2','preferred')]),p('c',1,[])])
        first=optimize_portfolio_projects(src)
        second=optimize_portfolio_projects(src)
        self.assertEqual(first,second)
        self.assertEqual(src['recommended_projects'][1]['draft_bullets'], ['Implemented b feature 0'])

    def test_no_unmeasured_full_native_score(self):
        out=optimize_portfolio_projects(wrap([p('a',3,[m('r1','required')]),p('b',2,[m('r2')])]))
        data=out['portfolio_quality_selection']
        self.assertNotIn('native_job_match',data)
        self.assertTrue(data['no_candidate_generations_persisted'])

    def test_weighted_breakdown_is_explainable_and_separate_from_native_scores(self):
        rows = [
            {**p('recent-api', 3, [m('req-api', 'required')], 82),
             'period':'Jan 2025 - Dec 2025'},
            {**p('older-game', 2, [m('req-game', 'core')], 74),
             'period':'Jan 2018 - Feb 2018'},
        ]
        analysis = {'canonical_requirements':[
            {'requirement_id':'req-api','importance':'required','text':'Build and test APIs'},
            {'requirement_id':'req-game','importance':'core','text':'Develop gameplay systems'},
        ]}
        result = optimize_portfolio_projects(wrap(rows), analysis=analysis)
        receipt = result['portfolio_quality_selection']
        breakdown = receipt['selection_score_breakdown']
        self.assertEqual(receipt['score_weights'], SCORING_WEIGHTS)
        self.assertEqual(sum(SCORING_WEIGHTS.values()), 1.0)
        self.assertIn('provisional', receipt['weight_calibration'])
        self.assertIn('jd_relevance', breakdown['factor_scores'])
        self.assertIn('complementary_evidence', breakdown['factor_scores'])
        self.assertIn('recency', breakdown['factor_scores'])
        self.assertFalse(breakdown['native_job_match_changed'])
        self.assertFalse(breakdown['native_core_or_evidence_score_changed'])
        self.assertTrue(breakdown['project_breakdown'])

    def test_stale_relevance_scope_is_withheld_across_competing_slates(self):
        rows = [p('recent', 3, [m('shared', 'core')], 0),
                p('old', 2, [m('shared', 'core')], 100),
                p('other', 2, [m('shared', 'core')], 100)]
        for row in rows:
            row['project_relevance'] = {'requirement_relationships': [{'requirement_id': 'shared'}]}
        current = {'canonical_requirements': [
            {'requirement_id': 'shared', 'importance': 'core', 'text': 'Build software'},
            {'requirement_id': 'new', 'importance': 'core', 'text': 'Test software'},
        ]}
        result = optimize_portfolio_projects(wrap(rows), analysis=current)['portfolio_quality_selection']
        for candidate in result['top_candidates']:
            breakdown = candidate['score_breakdown']
            self.assertIsNone(breakdown['factor_scores']['jd_relevance'])
            self.assertNotIn('jd_relevance', breakdown['weighted_contributions'])
            self.assertEqual(len(breakdown['relevance_scope_mismatches']), 3)
            self.assertTrue(breakdown['available_weight_not_redistributed'])
            self.assertEqual(candidate['hard_required_core_lost'], 0)
        self.assertEqual(result['baseline']['score_breakdown']['saved_mean_jd_relevance'], 66.667)
        self.assertEqual(rows[0]['project_fit_score'], 0)
        current['canonical_requirements'].pop()
        current_result = explain_candidate_portfolio(wrap(rows), analysis=current)
        self.assertEqual(current_result['factor_scores']['jd_relevance'], 66.667)
        self.assertEqual(current_result['relevance_scope_mismatches'], [])

    def test_requirement_marginal_uses_retained_experience_and_rewards_stronger_project_evidence(self):
        rows = [p('api-project', 2, [m('api-core','core')], 70)]
        analysis = {'canonical_requirements':[{
            'requirement_id':'api-core', 'importance':'core', 'text':'Build reliable APIs',
            'evidence':[{'section':'experience','match_label':'transferable',
                         'source':'resume_profile.experience[0].bullets[0]'}],
        }]}
        result = explain_candidate_portfolio(wrap(rows), analysis=analysis)
        req = result['requirement_breakdown'][0]
        self.assertAlmostEqual(req['baseline_strength'], .65)
        self.assertAlmostEqual(req['selected_strength'], 1.0)
        self.assertAlmostEqual(req['marginal_strength'], .35)
        project = result['project_breakdown'][0]
        self.assertTrue(any('stronger evidence than retained professional experience' in reason
                            for reason in project['reasons']))

    def test_required_requirement_gets_more_marginal_credit_than_core(self):
        analysis = {'canonical_requirements':[
            {'requirement_id':'required','importance':'required','text':'Required API delivery'},
            {'requirement_id':'core','importance':'core','text':'Core API development'},
        ]}
        required = explain_candidate_portfolio(
            wrap([p('required-project', 2, [m('required','required')])]), analysis=analysis)
        core = explain_candidate_portfolio(
            wrap([p('core-project', 2, [m('core','core')])]), analysis=analysis)
        self.assertGreater(required['factor_scores']['complementary_evidence'],
                           core['factor_scores']['complementary_evidence'])

    def test_ineligible_canonical_requirement_receives_no_selection_credit(self):
        result = explain_candidate_portfolio(
            wrap([p('project', 2, [m('noise','required')])]),
            analysis={'canonical_requirements':[{'requirement_id':'noise','importance':'required',
                                                 'text':'Non-scoring noise','score_eligible':False}]},
        )
        self.assertEqual(result['factor_scores']['complementary_evidence'], 0.0)
        self.assertTrue(any('ineligible under frozen policy' in reason
                            for reason in result['project_breakdown'][0]['reasons']))

    def test_overlapping_projects_recompute_marginal_coverage_for_each_portfolio(self):
        rows = [p('first', 2, [m('shared','required'), m('unique-a','core')], 70),
                p('second', 2, [m('shared','required')], 70),
                p('third', 2, [m('unique-b','core')], 70)]
        analysis = {'canonical_requirements':[
            {'requirement_id':'shared','importance':'required'},
            {'requirement_id':'unique-a','importance':'core'},
            {'requirement_id':'unique-b','importance':'core'},
        ]}
        pair = explain_candidate_portfolio(wrap(rows[:2]), analysis=analysis)
        complementary_pair = explain_candidate_portfolio(wrap([rows[0], rows[2]]), analysis=analysis)
        self.assertEqual(pair['requirement_breakdown'][0]['marginal_strength'], 1.0)
        self.assertEqual(pair['requirement_breakdown'][0]['corroborating_project_count'], 2)
        self.assertGreater(complementary_pair['factor_scores']['complementary_evidence'],
                           pair['factor_scores']['complementary_evidence'])
        second = next(row for row in pair['project_breakdown'] if row['project_id'] == 'id:second')
        self.assertTrue(any('repeated requirement evidence with reduced marginal value' in reason
                            for reason in second['reasons']))

    def test_native_geometry_replaces_pre_fit_space_estimate(self):
        rows = [p('api', 2, [m('r1','required')], 70)]
        fit = {'fit_one_page':True,'page_count':1,'layout_geometry':{'pages':[{
            'mean_horizontal_line_utilization':0.8,
            'vertical_text_extent_pt':500,
            'unused_bottom_body_pt':100,
            'usable_width_pt':500,
            'line_count':10,
        }]}}
        result = explain_candidate_portfolio(wrap(rows), native_fit=fit)
        self.assertEqual(result['space_efficiency']['source'], 'measured_native_geometry')
        self.assertAlmostEqual(result['factor_scores']['space_efficiency'], 0.55*80 + 0.45*(500/600)*100)

    def test_repeated_registered_technology_keeps_independent_project_value(self):
        rows = [
            {'project_id':'api','title':'API','draft_bullets':['Implemented database-backed API access controls.'],
             'resume_header_tools':['Python']},
            {'project_id':'audit','title':'Audit','draft_bullets':['Developed automated regression and audit workflows.'],
             'resume_header_tools':['Python']},
        ]
        result = explain_candidate_portfolio(wrap(rows))
        by_title = {row['title']:row for row in result['project_breakdown']}
        self.assertIn('Python', by_title['API']['registered_technologies'])
        self.assertIn('Python', by_title['Audit']['registered_technologies'])
        self.assertTrue(all('repeated requirement evidence' not in reason
                            for row in by_title.values() for reason in row['reasons']))

    def test_app163_cybersphere_and_job_ai_are_compared_without_forcing_a_winner(self):
        rows = [
            {'project_id':'cyber','title':'CyberSphere','date':'Jan 2018 - Feb 2018',
             'draft_bullets':['Scripted power-ups, environmental hazards, and high-score tracking for a mobile game.',
                              'Implemented sliders and level-locking screens for player progression.'],
             'resume_header_tools':['C#','Unity Engine'], 'resume_header_context':['Published on Google Play','Team of 2']},
            {'project_id':'job-ai','title':'Job AI Helper','date':'May 2026 - Dec 2026',
             'draft_bullets':['Built an AI-assisted Streamlit platform for resume/JD parsing and evidence-grounded tailoring.',
                              'Developed automated regression and audit tooling with GitHub Actions across Windows and Ubuntu.'],
             'resume_header_tools':['Python','Streamlit','GitHub Actions'], 'resume_header_context':['Team of 2']},
        ]
        analysis = {'canonical_requirements':[{'requirement_id':'r1','importance':'core','text':'Build software'}]}
        result = explain_candidate_portfolio(wrap(rows),
            resume_profile={'experience':[{'bullets':['Built software systems with Python and SQL.']}],
                            'skills':{'Languages':['Python']}}, analysis=analysis)
        cyber_only = explain_candidate_portfolio(
            {'recommended_projects':[rows[0]],'adaptive_fit_original_projects':rows}, analysis=analysis)
        job_ai_only = explain_candidate_portfolio(
            {'recommended_projects':[rows[1]],'adaptive_fit_original_projects':rows}, analysis=analysis)
        self.assertIsNone(result['factor_scores']['jd_relevance'])
        self.assertIn('jd_relevance', result['unavailable_factors'])
        self.assertLess(cyber_only['factor_scores']['recency'], job_ai_only['factor_scores']['recency'])
        by_title = {row['title']:row for row in result['project_breakdown']}
        self.assertIn('CyberSphere', by_title)
        self.assertIn('Job AI Helper', by_title)
        self.assertTrue(by_title['CyberSphere']['header_supported_technologies'])
        self.assertNotIn('winner', result)
        self.assertEqual(result['space_efficiency']['source'], 'pre-fit text and contribution estimate')
        self.assertLessEqual(result['weighted_score'], 40.0)
        self.assertTrue(result['available_weight_not_redistributed'])
        self.assertTrue(any('missing' in reason.lower() or 'absent' in reason.lower()
                            for reason in result['reasons']))

    def test_corpus_readonly_and_does_not_change_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'test.db'
            c=sqlite3.connect(db)
            c.executescript('CREATE TABLE applications (id INTEGER);'
                'INSERT INTO applications(id) VALUES (1);'
                'CREATE TABLE application_tailoring_versions (application_id INTEGER,generation_id TEXT, projects_json TEXT);'
                'CREATE TABLE application_tailoring_generation_meta (application_id INTEGER,generation_id TEXT,status TEXT);')
            c.execute('INSERT INTO application_tailoring_versions VALUES (?,?,?)',
                 (1,'gen',json.dumps(wrap([p('a',2,[m('core','core')]),p('b',2,[m('pref')])]))))
            c.execute('INSERT INTO application_tailoring_generation_meta VALUES (?,?,?)',(1,'gen','approved'))
            c.commit();c.close()
            before=db.read_bytes();report=audit_saved_corpus(db,run_dedupe=False)
            self.assertEqual(db.read_bytes(),before)
            self.assertEqual(report['generations_checked'],1)
            self.assertEqual(report['generations'][0]['historical_status'],'approved')
            self.assertTrue(report['generations'][0]['top_candidate_comparisons'])
            self.assertIn('space_efficiency', report['generations'][0]['baseline_factor_scores'])
            self.assertEqual(report['held'],0)

    def test_corpus_benchmark_can_be_bounded_to_representative_applications(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'test.db'
            c=sqlite3.connect(db)
            c.executescript('CREATE TABLE applications (id INTEGER);'
                'INSERT INTO applications(id) VALUES (1),(2);'
                'CREATE TABLE application_tailoring_versions (application_id INTEGER,generation_id TEXT, projects_json TEXT);'
                'CREATE TABLE application_tailoring_generation_meta (application_id INTEGER,generation_id TEXT,status TEXT);')
            projects=json.dumps(wrap([p('a',2,[m('core','core')]),p('b',2,[m('pref')])]))
            for app_id, gen in [(1,'old-1'),(1,'old-2'),(2,'recent-1')]:
                c.execute('INSERT INTO application_tailoring_versions VALUES (?,?,?)',(app_id,gen,projects))
                c.execute('INSERT INTO application_tailoring_generation_meta VALUES (?,?,?)',(app_id,gen,'saved'))
            c.commit();c.close()
            before=db.read_bytes()
            report=audit_saved_corpus(db,run_dedupe=False,application_ids=[1,2],
                                      max_generations_per_application=1)
            self.assertEqual(report['generations_checked'],2)
            self.assertEqual(report['application_ids_filter'],[1,2])
            self.assertEqual(report['max_generations_per_application'],1)
            self.assertEqual(db.read_bytes(),before)

if __name__=='__main__': unittest.main()
