from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from docx import Document
from streamlit.testing.v1 import AppTest

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from tailoring.phase9f_base_final_aggregate import build_comparison, coverage_summary, saved_rank_calculations
from tailoring.phase9f_base_final_aggregate_ui import read_fitted_projects
from tailoring.stable_tailoring_ranking import (
    EVIDENCE_MAPPING_VERSION, PROJECT_RANKING_VERSION,
)

JD = 'Build APIs, implement relational databases, and monitor services.'
JD_HASH = sha256(JD.encode()).hexdigest()
GID = 'saved-generation'


def documents():
    base = [
        {'project': 'Tracker', 'project_id': 'tracker', 'bullets': ['API and database', 'Shared API', 'Unlinked']},
        {'project': 'Legacy Tool', 'bullets': ['Other API']},
    ]
    final = [
        {'project': 'Tracker — Service Desk', 'project_id': 'tracker',
         'bullets': ['Shared API', 'Fused monitoring'], 'lineage': {'Fused monitoring': ('Old source one', 'Old source two')}},
        {'project': 'Status Monitor', 'bullets': ['Quiet log']},
    ]
    return base, final


def ranking():
    canonical = [
        {'requirement_id': rid, 'text': name, 'importance': kind}
        for rid, name, kind in [('r1', 'Build APIs', 'core'), ('r2', 'Relational databases', 'required'),
                                ('r3', 'Monitor services', 'supporting')]
    ]

    def row(title, weights, project_id=None):
        return {'title': title, 'project_id': project_id, 'candidate_profile_fingerprint': 'profile',
                'ranking_version': PROJECT_RANKING_VERSION, 'requirement_matches': [
                    {**req, 'match_label': 'direct', 'coverage_points': weights[req['requirement_id']]}
                    for req in canonical if req['requirement_id'] in weights
                ]}

    projects = {
        'selection_debug': {'ranking_version': PROJECT_RANKING_VERSION,
                            'candidate_profile_fingerprint': 'profile',
                            'evidence_mapping_version': EVIDENCE_MAPPING_VERSION},
        'deterministic_rule_debug': {'project_selection_competition': {
            'schema': 'phase9f-project-selection-competition-v1', 'jd_sha256': JD_HASH,
            'candidate_profile_fingerprint': 'profile', 'ranking_version': PROJECT_RANKING_VERSION,
            'scoring_version': SCORING_VERSION}},
        'candidate_project_ranking': [
            row('Tracker', {'r1': 10, 'r2': 9, 'r3': 5}, 'tracker'),
            row('Legacy Tool', {'r1': 14}),
            row('Status Monitor', {}),
        ],
    }
    report = {'raw_jd_text': JD, 'stable_analysis': {'scoring_version': SCORING_VERSION,
                                                     'canonical_requirements': canonical}}
    return projects, report


def link_evaluator(*, bullets, ranking_row):
    links = {'API and database': ['r1', 'r1', 'r2'], 'Shared API': ['r1'],
             'Fused monitoring': ['r3'], 'Other API': ['r1']}
    return [{'bullet_index': i, 'bullet_text': text,
             'supported_requirement_ids': links.get(text, []), 'evidence_value': 500}
            for i, text in enumerate(bullets)]


def comparison():
    return build_comparison(*documents(), *ranking(), JD, SCORING_VERSION,
                            saved_jd_hash=JD_HASH, evaluator=link_evaluator)


def streamlit_harness():
    import streamlit as st

    from tailoring.phase9f_base_final_aggregate_ui import render_comparison
    from tailoring.phase9f_current_score_v312b216c import METRICS
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from tests.test_b227a1_base_final_aggregate_cards import comparison, JD_HASH

    scope = st.selectbox('Generation to replay', ['App 23 first', 'App 23 next', 'App 158 first'])
    shown = st.checkbox('Open evidence', value=True)
    if shown:
        current = {'application_id': 23, 'generation_id': 'saved-generation',
                   'verification_id': 'saved-receipt', 'scoring_version': SCORING_VERSION,
                   'final_docx_sha256': '0' * 64,
                   'jd_sha256': JD_HASH,
                   'base': {METRICS[0]: 51}, 'final': {METRICS[0]: 51}, 'delta': 0}
        render_comparison(st, comparison(), current, key=scope)


def saved_panel_harness():
    import streamlit as st

    from tailoring.phase9f_base_final_aggregate_ui import render_saved_comparison

    render_saved_comparison(st, application_id=158, generation_id=None, generation={},
                            execution=None, decision=None, baseline_report=None, raw_jd='',
                            native_score=None, repo_root='.')


class AggregateTests(TestCase):
    def test_primary_saved_panel_opens_with_unavailable_feedback(self):
        at = AppTest.from_function(saved_panel_harness).run()
        self.assertFalse(at.exception)
        panel = at.expander[0]
        self.assertTrue(panel.proto.expanded)
        self.assertEqual(at.info[0].value, 'The selected application has no matching saved fitting generation.')

    def test_saved_requirement_calculation_reconciles_and_identifies_overlapping_evidence(self):
        rank = {
            'ranking_version': PROJECT_RANKING_VERSION,
            'qualification_first': True,
            'requirement_matches': [
                {'requirement_id': 'team', 'requirement_text': 'Team delivery', 'importance': 'core',
                 'match_label': 'direct', 'group_weight_fraction': 1.0, 'coverage_points': 36.0,
                 'evidence_ids': ['ev-shared'], 'evidence_snippets': ['Collaborated with the team.'],
                 'source': 'python_b229_single_project_witness', 'mapping_similarity': 1.0,
                 'evidence_mapping_version': EVIDENCE_MAPPING_VERSION},
                {'requirement_id': 'team_player', 'requirement_text': 'Team player', 'importance': 'core',
                 'match_label': 'transferable', 'group_weight_fraction': 1.0, 'coverage_points': 19.8,
                 'evidence_ids': ['ev-shared'], 'evidence_snippets': ['Collaborated with the team.'],
                 'source': 'python_b229_single_project_witness', 'mapping_similarity': 1.0,
                 'evidence_mapping_version': EVIDENCE_MAPPING_VERSION},
            ],
        }
        rows = saved_rank_calculations(
            {'The Great Migration': (rank, {'team': 36.0, 'team_player': 19.8})},
            policy_status='validated_current',
        )
        first = rows['The Great Migration']['team']
        second = rows['The Great Migration']['team_player']
        self.assertEqual(first['policy_replay_points'], 36.0)
        self.assertTrue(first['policy_replay_reconciles_saved'])
        self.assertEqual(second['policy_match_multiplier'], 0.55)
        self.assertEqual(second['saved_coverage_points'], 19.8)
        self.assertEqual(first['overlapping_requirement_ids_on_same_evidence'], ['team_player'])

    def test_historical_panel_reuses_only_the_saved_fit_for_the_same_decision(self):
        from tailoring.phase9f_base_final_aggregate_ui import render_historical_comparison

        valid = {'application_id': 158, 'generation_id': GID, 'phase9e_decision_fingerprint': 'owner',
                 'fit_result': {'fit_one_page': True}}
        workspace = {'browsable_versions': [
            {**valid, 'application_id': 23},
            {**valid, 'phase9e_decision_fingerprint': 'prior-base'},
            {**valid, 'fit_result': {'fit_one_page': False}},
            valid,
        ]}
        args = {'application_id': 158, 'decision': {'decision_fingerprint': 'owner'},
                'workspace': workspace, 'baseline_report': {}, 'raw_jd': JD, 'repo_root': Path('.')}
        with (patch('database.phase9f_tailoring_execution_manager.get_phase9f_tailoring_execution',
                    return_value={'execution_fingerprint': 'exact'}) as owner,
              patch('tailoring.phase9f_base_final_aggregate_ui.render_saved_comparison') as render):
            st = Mock()
            render_historical_comparison(st, **args)
            owner.assert_not_called()
            self.assertIs(render.call_args.kwargs['generation'], valid)
            self.assertEqual(render.call_args.kwargs['generation_id'], GID)
            self.assertTrue(render.call_args.kwargs['load_execution'])
            self.assertIsNone(render.call_args.kwargs['native_score'])
            render.reset_mock()
            render_historical_comparison(st, **{**args, 'decision': {'decision_fingerprint': 'other'}})
            render.assert_not_called()

    def test_unique_scopes_use_shared_max_weight_and_keep_all_actual_wording(self):
        base, final = documents()
        projects, report = ranking()
        before = deepcopy((base, final, projects, report))
        evaluator = Mock(side_effect=link_evaluator)
        model = build_comparison(base, final, projects, report, JD, SCORING_VERSION,
                                 saved_jd_hash=JD_HASH, evaluator=evaluator)
        self.assertEqual((base, final, projects, report), before)
        self.assertEqual(evaluator.call_count, 2)
        self.assertEqual(model['weights'], {'r1': 14, 'r2': 9, 'r3': 5})
        tracker, legacy, new = model['projects']
        self.assertEqual([tracker['status'], legacy['status'], new['status']], ['Retained', 'Removed', 'Added'])
        self.assertEqual([b['text'] for b in tracker['base']['bullets']], base[0]['bullets'])
        self.assertEqual([b['text'] for b in tracker['final']['bullets']], final[0]['bullets'])
        self.assertEqual([(b['status'], b['points']) for b in tracker['base']['bullets']],
                         [('Removed', 23), ('Retained', 14), ('Removed', 0)])
        self.assertEqual([(b['status'], b['points']) for b in tracker['final']['bullets']],
                         [('Retained', 14), ('Added', 5)])
        self.assertEqual(tracker['final']['bullets'][1]['lineage'], ('Old source one', 'Old source two'))
        self.assertEqual((tracker['base']['points'], tracker['final']['points']), (23, 19))
        self.assertEqual((legacy['final']['present'], legacy['final']['points']), (False, 0))
        self.assertEqual((new['base']['present'], new['final']['bullets'][0]['points']), (False, 0))
        expected = {'base_points': 23, 'final_points': 19, 'delta': -4, 'gained': ('r3',), 'lost': ('r2',)}
        for checked in ([tracker], [tracker, legacy, new], [new, legacy, tracker]):
            self.assertEqual(coverage_summary(checked, model['weights']), expected)
        self.assertIsNone(coverage_summary([], model['weights']))
        self.assertEqual(tracker['base']['bullets'][1]['points'], 14)

    def test_missing_or_invalid_rank_preserves_wording_withholds_shared_weights(self):
        for damage in ('missing', 'malformed', 'conflicting', 'unknown id', 'stale JD', 'stale policy'):
            with self.subTest(damage=damage):
                projects, report = ranking()
                raw, policy = JD, SCORING_VERSION
                ranks = projects['candidate_project_ranking']
                if damage == 'missing':
                    ranks.pop(1)
                elif damage == 'malformed':
                    ranks[1]['requirement_matches'] = {}
                elif damage == 'conflicting':
                    ranks.append(deepcopy(ranks[1]))
                elif damage == 'unknown id':
                    ranks[1]['requirement_matches'][0]['requirement_id'] = 'invalid'
                elif damage == 'stale JD':
                    raw = report['raw_jd_text'] = 'A different JD.'
                else:
                    policy = 'incompatible-version'
                model = build_comparison(*documents(), projects, report, raw, policy,
                                         saved_jd_hash=JD_HASH, evaluator=link_evaluator)
                tracker, legacy, _ = model['projects']
                self.assertIsNone(tracker['base']['points'])
                self.assertEqual(tracker['base']['bullets'][0]['text'], 'API and database')
                self.assertTrue(tracker['base']['reason'])
                self.assertEqual(legacy['final']['points'], 0)
                self.assertIsNone(coverage_summary([tracker], model['weights'])['delta'])

    def test_evaluator_unknown_id_or_changed_wording_withholds_affected_project(self):
        for damage in ('id', 'text'):
            def invalid(**kwargs):
                result = link_evaluator(**kwargs)
                if kwargs['ranking_row']['project_id']:
                    if damage == 'id':
                        result[0]['supported_requirement_ids'].append('unknown')
                    else:
                        result[0]['bullet_text'] = result[0]['bullet_text'].lower()
                return result

            model = build_comparison(*documents(), *ranking(), JD, SCORING_VERSION,
                                     saved_jd_hash=JD_HASH, evaluator=invalid)
            self.assertIsNone(model['projects'][0]['base']['points'])
            self.assertEqual(model['projects'][1]['base']['points'], 14)

    def test_identity_and_unknown_side(self):
        base, final = documents()
        final[0]['project_id'] = 'conflicts'
        with self.assertRaisesRegex(ValueError, 'identities conflict'):
            build_comparison(base, final, *ranking(), JD, SCORING_VERSION, saved_jd_hash=JD_HASH)
        model = build_comparison(base, None, *ranking(), JD, SCORING_VERSION,
                                 saved_jd_hash=JD_HASH, final_error='DOCX missing')
        tracker = model['projects'][0]
        self.assertIsNone(tracker['final']['present'])
        self.assertIsNone(tracker['final']['points'])
        self.assertEqual(tracker['final']['reason'], 'DOCX missing')
        self.assertEqual(tracker['base']['bullets'][1]['status'], 'Comparison unavailable')

    def test_read_only_receipt_lookup_does_not_initialize_schema(self):
        import sqlite3

        from database import tailoring_verification_manager as verification

        with TemporaryDirectory() as path:
            store = Path(path) / 'receipts.sqlite'
            with sqlite3.connect(store) as conn:
                conn.execute('CREATE TABLE unrelated (id INTEGER)')
            conn.close()
            before = store.read_bytes()
            with (patch.object(verification.base_manager, 'DB_PATH', store),
                  patch.object(verification, 'init_tailoring_verifications') as initialize):
                self.assertIsNone(verification.get_latest_tailoring_verification(158, GID, read_only=True))
                initialize.assert_not_called()
            self.assertEqual(store.read_bytes(), before)

    def test_final_docx_validates_saved_wording_hash_generation_and_removal(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            out = root / 'outputs' / 'tailored_resumes'
            out.mkdir(parents=True)
            file = out / 'app_158_fitted.docx'
            doc = Document()
            doc.add_paragraph('PROJECTS')
            doc.add_paragraph('Status Monitor')
            doc.add_paragraph('Added monitoring.', style='List Bullet')
            doc.add_paragraph('Tracker')
            doc.add_paragraph('Fused exact wording.', style='List Bullet')
            doc.add_paragraph('SKILLS')
            doc.save(file)
            prepared = [{'title': 'Tracker', 'draft_bullets': ['One', 'Two']},
                        {'title': 'Legacy Tool', 'draft_bullets': ['Removed']},
                        {'title': 'Status Monitor', 'draft_bullets': ['Added monitoring.']}]
            fit = {'generation_id': GID, 'docx_path': str(file), 'fit_one_page': True, 'page_count': 1,
                   'fit_status': 'verified_one_page',
                   'fitting_input_snapshot': {'prepared_initial_state': {'projects': {'recommended_projects': prepared}}},
                   'tailored_projects_used': {'recommended_projects': [
                       {'title': 'Tracker', 'draft_bullets': ['Fused exact wording.']}, prepared[2]]},
                   'remaining_active_reductions': [
                       {'change_type': 'remove_project', 'project': 'Legacy Tool'},
                       {'change_type': 'bullet_fusion', 'section': 'projects', 'project': 'Tracker',
                        'source_bullet_indexes': [0, 1], 'merged_bullet_index': 0,
                        'source_bullet_count': 2, 'merged_bullet_count': 1,
                        'source_bullets': ['One', 'Two'], 'merged_bullet': 'Fused exact wording.'}]}
            scope = {'repo_root': root, 'application_id': 158, 'generation_id': GID}
            rows, digest = read_fitted_projects(fit, **scope)
            self.assertEqual([row['project'] for row in rows], ['Status Monitor', 'Tracker'])
            self.assertEqual(rows[1]['lineage'], {'Fused exact wording.': ('One', 'Two')})
            self.assertEqual(digest, sha256(file.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, 'hash differs'):
                read_fitted_projects(fit, **scope, pinned_sha256='a' * 64)
            with self.assertRaisesRegex(ValueError, 'fitting receipt'):
                read_fitted_projects(fit, **{**scope, 'generation_id': 'different'})
            doc.paragraphs[2].text = 'Unrecorded wording with the same bullet count.'
            doc.save(file)
            with self.assertRaisesRegex(ValueError, 'differ from the saved final wording'):
                read_fitted_projects(fit, **scope)

    def test_checkbox_first_click_and_native_stability(self):
        at = AppTest.from_function(streamlit_harness).run(timeout=10)
        self.assertFalse(at.exception)

        def metrics(label):
            return [metric.value for metric in at.metric if metric.label == label]

        def use(label, kind='checkbox'):
            return next(element for element in getattr(at, kind) if element.label == label)

        def native():
            return [metrics(label) for label in ('Selected Base Job Match', 'Fitted résumé Job Match', 'Job Match change')]

        expected_native = native()
        self.assertEqual(expected_native, [['51'], ['51'], ['+0']])
        self.assertEqual(metrics('Project total points'), ['23.000', '19.000'])
        self.assertIn('**14.000 pts**', [node.value for node in at.markdown])
        removed = 'Legacy Tool — Removed from Final Tailored'
        added = 'Status Monitor — Added in Final Tailored'
        self.assertFalse(use(removed).value)
        self.assertFalse(use(added).value)
        use(removed).check().run()
        self.assertEqual(metrics('Selected Base points'), ['23.000'])
        self.assertIn('Not in Final Tailored', [node.value for node in at.caption])
        self.assertIn('Removed from Final Tailored · Project point change -14.000',
                      [node.value for node in at.caption])
        self.assertEqual(native(), expected_native)
        use('Clear all', 'button').click().run()
        self.assertEqual(metrics('Selected Base points'), [])
        self.assertEqual(native(), expected_native)
        use('Select all', 'button').click().run()
        self.assertEqual(metrics('Project total points'), ['23.000', '19.000', '14.000', '0.000', '0.000', '0.000'])
        self.assertIn('Not in Selected Base', [node.value for node in at.caption])
        at.selectbox[0].select('App 23 next').run()
        self.assertFalse(use(removed).value)
        at.selectbox[0].select('App 158 first').run()
        self.assertFalse(use(removed).value)
        at.selectbox[0].select('App 23 first').run()
        self.assertTrue(use(removed).value)
        use('Open evidence').uncheck().run()
        use('Open evidence').check().run()
        self.assertTrue(use(removed).value)
        self.assertFalse(at.exception)

    def test_equal_total_keeps_required_loss_visible(self):
        from tailoring.phase9f_base_final_aggregate_ui import render_comparison

        projects, report = ranking()
        projects['candidate_project_ranking'][0]['requirement_matches'][2]['coverage_points'] = 9
        model = build_comparison(*documents(), projects, report, JD, SCORING_VERSION,
                                 saved_jd_hash=JD_HASH, evaluator=link_evaluator)
        summary = coverage_summary(model['projects'][:1], model['weights'])
        self.assertEqual((summary['delta'], summary['lost']), (0, ('r2',)))
        self.assertIn('r2', [r['requirement_id'] for r in model['catalog'].values()])
        st = Mock()
        st.container.return_value = st.popover.return_value = nullcontext()
        st.expander.return_value = nullcontext()
        st.columns.return_value = (nullcontext(), nullcontext())
        with patch(
                'tailoring.phase9f_base_final_aggregate_ui.project_checkboxes',
                return_value=['Tracker — Service Desk']):
            render_comparison(st, model, None, key='test')
        st.warning.assert_called_with('Required/Core evidence lost. Check the lost requirements even when the total is unchanged.')
        st.caption.assert_any_call('Current native verification unavailable.')

