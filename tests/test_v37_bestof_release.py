"""Disposable integration tests for the Best-of master boundary."""
from contextlib import nullcontext
from functools import partial
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from docx import Document
from pypdf import PdfWriter

from parse import read_resume_docx
from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd
from tailoring.phase9f_automatic_bestof_v30 import evaluate_auto, native_document_score
from tailoring.phase9f_automatic_bestof_v30_ui import render_automatic_bestof
from tailoring.phase9f_certified_selection_v36 import build_certified_optimization
from tailoring.phase9f_final_evidence_comparison_v2_4 import build_final_evidence_audit
from tailoring.phase9f_joint_resume_optimizer_v2_6 import materialize_verified_candidate
from tests.test_phase9f_final_evidence_v2_4 import fixture


def _selected_option(_label, options, *, index=0, **_kwargs):
    """Mirror selectbox's option-value contract, rather than returning a mock."""
    values = list(options)
    return values[index] if values and index is not None else None


class BestOfRelease(unittest.TestCase):
    def setUp(self):
        # These release tests use a synthetic Application 156/gen156. The real
        # display-receipt SQLite database must never be read or mutated by them.
        # A fresh DB per test also prevents one mock optimizer result from
        # suppressing another test's explicit comparison/review action.
        temp = TemporaryDirectory(prefix='v37_bestof_release_receipts_')
        self.addCleanup(temp.cleanup)
        db_path = Path(temp.name) / 'bestof_review.sqlite3'

        def connect_display_receipts():
            connection = sqlite3.connect(db_path)
            connection.row_factory = sqlite3.Row
            return connection

        isolated = patch('database.phase9f_bestof_review_state._connect',
                         side_effect=connect_display_receipts)
        isolated.start()
        self.addCleanup(isolated.stop)

    def test_selectbox_stub_preserves_project_values_and_bullet_indices(self):
        st = MagicMock()
        st.selectbox.side_effect = _selected_option
        projects = ['First project', 'Selected project']
        chosen = st.selectbox('Comparison project', projects, index=1)
        self.assertEqual(chosen, projects[1])
        self.assertIs(type(chosen), str)
        self.assertEqual(sha256(chosen.encode()).hexdigest(),
                         sha256(projects[1].encode()).hexdigest())
        bullet_index = st.selectbox('Base Resume wording', range(3), index=2)
        self.assertIs(type(bullet_index), int)
        self.assertEqual(bullet_index, 2)

    def test_certified_selection_reaches_exact_writer_through_master_audit(self):
        with TemporaryDirectory() as temporary:
            root, projects, candidates, fit, source = fixture(temporary)
            incumbent = 'Built a Python reporting utility'
            challenger = 'Built a Python reporting utility with automated unit tests'
            document = Document(source)
            document.paragraphs[2].text = '• ' + incumbent
            document.save(source)
            source_bytes = source.read_bytes()
            project = projects['recommended_projects'][0]
            project['draft_bullets'] = [incumbent]
            project['selected_blueprint_bullets'] = [incumbent]
            candidates[0]['resume_evidence']['bullets'] = [incumbent]
            candidates[0]['evidence_library_evidence']['bullets'] = [incumbent, challenger]
            fit['fitting_input_snapshot']['prepared_initial_state']['projects']['recommended_projects'][0]['draft_bullets'] = [incumbent]
            fit['tailored_projects_used'] = {'recommended_projects': [project]}
            projects['candidate_project_ranking'][0]['requirement_matches'] = [
                {'requirement_id': 'python', 'requirement_text': 'Python', 'importance': 'core',
                 'match_label': 'direct', 'coverage_points': 5},
                {'requirement_id': 'testing', 'requirement_text': 'Automated unit tests', 'importance': 'preferred',
                 'match_label': 'weak', 'coverage_points': 3},
            ]
            audit = build_final_evidence_audit(projects, fit, candidates, repo_root=root,
                                               application_id=156, expected_generation_id='gen156')
            self.assertTrue(audit['verified'], audit)

            def support(*, bullets, ranking_row):
                return [
                    {'bullet_index': index, 'bullet_text': text, 'supported_requirement_ids': (
                        ['python', 'testing'] if 'unit tests' in text else ['python'])}
                    for index, text in enumerate(bullets)
                ]

            proposal = build_certified_optimization(
                audit, projects, evaluator=support, max_trials=1,
            )
            self.assertEqual(proposal['status'], 'candidate', proposal)
            self.assertEqual(proposal['mathematical_certificate']['status'], 'optimal_proxy', proposal)

            def convert(docx, work):
                pdf = work / 'fixture.pdf'
                writer = PdfWriter()
                writer.add_blank_page(width=612, height=792)
                with pdf.open('wb') as handle:
                    writer.write(handle)
                return pdf

            def score(*, docx_path, expected_sha256, **_kwargs):
                paragraphs = [p.text for p in Document(docx_path).paragraphs]
                alternative = any(challenger in line for line in paragraphs)
                return {
                    'docx_sha256': expected_sha256, 'actual_docx_evidence': True,
                    'scoring_version': 'fixture', 'claim_review_required_count': 0,
                    'deterministic_alignment_score': 50 if alternative else 40,
                    'canonical_requirements': [
                        {'requirement_id': 'python', 'importance': 'core', 'match_label': 'direct'},
                        {'requirement_id': 'testing', 'importance': 'preferred',
                         'match_label': 'weak' if alternative else 'none'},
                    ],
                }

            args = dict(
                audit=audit, projects=projects, fit=fit,
                generation={'generation_id': 'gen156', 'fit_result': fit},
                baseline_report={'raw_jd_text': 'Python and unit testing', 'stable_analysis': {
                    'canonical_requirements': [{'requirement_id': 'python'}, {'requirement_id': 'testing'}],
                }},
                raw_jd_text='Python and unit testing', source_docx=source,
                repo_root=root, application_id=156, scorer=score,
            )
            blocked = MagicMock()
            pending_review = {**proposal, 'candidate_variants': [
                {**proposal['candidate_variants'][0], 'requires_base_review': True},
            ]}
            result = evaluate_auto(**args, optimizer=lambda *_: pending_review, generator=blocked)
            self.assertEqual(result['status'], 'needs_review', result)
            self.assertEqual(result['proposal'], pending_review)
            blocked.assert_not_called()

            outcome = evaluate_auto(
                **args, optimizer=lambda *_: proposal,
                generator=partial(materialize_verified_candidate, converter=convert),
            )
            self.assertEqual(outcome['winner'], 'optimized_candidate', outcome)
            self.assertFalse(outcome['candidate_approved'])
            self.assertEqual(outcome['v35_verified_candidates'], 1)
            self.assertEqual(source.read_bytes(), source_bytes)

    def test_qualification_bestof_selects_primary_gain_over_larger_legacy_gain(self):
        from analysis_stability.qualification_first_v2 import POLICY
        from tailoring.qualification_first_candidate import build_candidate_analysis

        with TemporaryDirectory() as temporary:
            root, projects, candidates, fit, source = fixture(temporary)
            incumbent = ('Built a reporting utility to clean inventory data and produce readable monthly '
                         'summaries for reusable inventory reporting workflows')
            optional = ('Built a reporting utility, ran automated unit tests, maintained PostgreSQL '
                        'databases, and built frontend applications with React')
            primary = ('Built a Python reporting utility for inventory data and implemented a Python '
                       'automate-and-export workflow')
            document = Document(source)
            document.paragraphs[2].text = '• ' + incumbent
            document.add_paragraph('Used Git to track changes in scripts and prepare repeatable examples for inventory reporting.')
            document.save(source)
            source_bytes = source.read_bytes()
            project = projects['recommended_projects'][0]
            project['draft_bullets'] = [incumbent]
            project['selected_blueprint_bullets'] = [incumbent]
            candidates[0]['resume_evidence']['bullets'] = [incumbent]
            candidates[0]['evidence_library_evidence']['bullets'] = [incumbent, optional, primary]
            candidates[0]['evidence_records'] = [{'text': text} for text in (incumbent, optional, primary)]
            prepared = fit['fitting_input_snapshot']['prepared_initial_state']
            prepared['projects']['recommended_projects'][0]['draft_bullets'] = [incumbent]
            fit['tailored_projects_used'] = {'recommended_projects': [project]}
            jd = ('Qualifications\n- Experience with Python.\n- Experience with Git.\nResponsibilities\n'
                  '- Run automated unit tests.\n- Maintain PostgreSQL databases.\n'
                  '- Build frontend applications with React.\n')
            baseline = analyze_actual_resume_against_jd(
                resume_text=read_resume_docx(str(source), preserve_complete_text=True),
                jd_text=jd, jd_profile={}, resume_profile={},
            )
            scope = build_candidate_analysis(baseline['stable_analysis'], jd, policy=POLICY)['scope']
            binding = {'policy': POLICY, 'namespace': 'a' * 64, 'jd_sha256': scope['jd_sha256'],
                       'scope_sha256': scope['scope_sha256']}
            native_rows = baseline['stable_analysis']['canonical_requirements']
            primary_id = next(row['requirement_id'] for row in native_rows if 'Python' in row['text'])
            shared_id = next(row['requirement_id'] for row in native_rows if 'Git' in row['text'])
            optional_ids = [rid for rid, decision in scope['decisions'].items() if decision['applied'] == 'supporting']
            projects['candidate_project_ranking'][0]['requirement_matches'] = [
                {'requirement_id': row['requirement_id'], 'requirement_text': row['text'],
                 'importance': row['importance'], 'match_label': 'direct', 'coverage_points': 5}
                for row in native_rows
            ]
            audit = build_final_evidence_audit(projects, fit, candidates, repo_root=root,
                                               application_id=156, expected_generation_id='gen156')
            self.assertTrue(audit['verified'], audit)

            def support(*, bullets, ranking_row):
                ids_by_wording = {incumbent: [shared_id], optional: [shared_id, *optional_ids], primary: [shared_id, primary_id]}
                return [
                    {'bullet_index': index, 'bullet_text': text,
                     'supported_requirement_ids': ids_by_wording.get(text, [])}
                    for index, text in enumerate(bullets)
                ]

            # Restrict to one change at a time so the shortlist contains two
            # independently verified document alternatives, each with one kind of gain.
            from copy import deepcopy
            from tailoring.phase9f_jd_relevance_optimizer_v35 import VERSION
            variants = []
            for wording in (optional, primary):
                pool = deepcopy(candidates)
                pool[0]['evidence_library_evidence']['bullets'] = [incumbent, wording]
                variant_audit = build_final_evidence_audit(projects, fit, pool, repo_root=root,
                                                           application_id=156, expected_generation_id='gen156')
                packet = build_certified_optimization(variant_audit, projects, evaluator=support, max_trials=1)
                self.assertEqual(packet['status'], 'candidate', packet.get('reason'))
                variants.append(packet['candidate_variants'][0])
            proposal = {'version': VERSION, 'status': 'candidate', 'candidate_variants': variants}

            def convert(_docx, work):
                pdf = work / 'fixture.pdf'
                writer = PdfWriter()
                writer.add_blank_page(width=612, height=792)
                with pdf.open('wb') as handle:
                    writer.write(handle)
                return pdf

            optimizer = MagicMock(return_value=proposal)
            args = dict(
                audit=audit, projects=projects, fit=fit,
                generation={'generation_id': 'gen156', 'fit_result': fit, 'candidate_pool': candidates,
                            'generation_settings': {'qualification_canary_binding': binding}},
                baseline_report=baseline, raw_jd_text=jd, source_docx=source,
                repo_root=root, application_id=156, optimizer=optimizer,
                generator=partial(materialize_verified_candidate, converter=convert),
                rank_native_bonus=True, native_bonus_policy=True,
            )
            refused = evaluate_auto(**args, qualification_canary={**binding, 'namespace': 'b' * 64})
            self.assertIn('exact isolated canary generation', refused['reason'])
            optimizer.assert_not_called()

            legacy = evaluate_auto(**args)
            v2 = evaluate_auto(**args, qualification_canary=binding)
            for result in (legacy, v2):
                self.assertEqual(result['status'], 'verified', [
                    (trial['verification_stage'], trial['reason']) for trial in result.get('v35_trial_receipts', [])
                ] or result['reason'])
                self.assertEqual(result['v35_verified_candidates'], 2)
                self.assertEqual(result['winner'], 'optimized_candidate')
                self.assertFalse(result['candidate_approved'])
            self.assertGreater(legacy['b_score'], v2['b_score'])
            self.assertIn(optional, read_resume_docx(legacy['candidate_file'], preserve_complete_text=True))
            self.assertIn(primary, read_resume_docx(v2['candidate_file'], preserve_complete_text=True))
            self.assertNotEqual(legacy['b_docx_sha256'], v2['b_docx_sha256'])
            self.assertEqual(v2['qualification_candidate']['scope_sha256'], scope['scope_sha256'])
            self.assertEqual(v2['qualification_candidate']['recommended_winner'], v2['winner'])
            self.assertEqual(v2['qualification_candidate']['decision']['decision'], 'hard_improvement')
            self.assertEqual({f['requirement_id']: f['status'] for f in v2['qualification_candidate']['decision']['hard_floors']},
                             {primary_id: 'improved', shared_id: 'maintained'})
            self.assertEqual(v2['v35_trial_receipts'][0]['qualification_candidate']['decision']['decision'],
                             'bonus_improvement')

            pending = {**variants[1], 'requires_base_review': True}
            blocked_generator = MagicMock()
            needs_review = evaluate_auto(**{**args, 'optimizer': lambda *_a, **_kw: pending,
                                            'generator': blocked_generator}, qualification_canary=binding)
            self.assertEqual(needs_review['status'], 'needs_review')
            blocked_generator.assert_not_called()
            self.assertEqual(source.read_bytes(), source_bytes)

    def test_qualification_recommendation_protects_required_and_both_bonus_lanes(self):
        from tailoring.phase9f_automatic_bestof_v30 import _qualification_recommendation

        for decision, preferred, supporting in (
            ('hard_regression', 1, 1),
            ('hard_improvement', -1, 1),
            ('hard_improvement', 1, -1),
            ('bonus_improvement', 1, -1),
        ):
            with self.subTest(decision=decision, preferred=preferred, supporting=supporting):
                comparison = {
                    'decision': {'decision': decision},
                    'bonus_lanes': {
                        'preferred': {'status': 'applicable', 'delta_units': preferred},
                        'supporting': {'status': 'applicable', 'delta_units': supporting},
                    },
                }
                self.assertFalse(_qualification_recommendation(comparison)[0])
        comparison['decision']['decision'] = 'hard_improvement'
        comparison['bonus_lanes']['supporting'] = {'status': 'unavailable'}
        self.assertFalse(_qualification_recommendation(comparison)[0])

    def test_qualification_vetoes_bonus_loss_that_legacy_allows(self):
        from tailoring.phase9f_automatic_bestof_v30 import _qualification_recommendation
        from tailoring.phase9f_native_bonus_v312b220 import native_selection

        row = {'requirement_id': 'required', 'text': 'Experience with Python', 'importance': 'required',
               'group_weight_fraction': 1.0, 'match_label': 'none', 'match_value': 0,
               'evidence_strength': 0, 'evidence': []}
        improved = {**row, 'match_label': 'direct', 'match_value': 1.0, 'evidence_strength': 5,
                    'evidence': [{'text': 'Built Python tooling'}]}
        for lost in ('preferred', 'supporting'):
            with self.subTest(lost=lost):
                lanes = {lane: {'status': 'applicable', 'delta_units': -1 if lane == lost else 1}
                         for lane in ('preferred', 'supporting')}
                legacy = native_selection({'canonical_requirements': [row]}, {'canonical_requirements': [improved]},
                                          {'status': 'verified', 'lanes': lanes}, native_delta=10)
                self.assertEqual(legacy['decision'], 'hard_improvement')
                recommended, reason = _qualification_recommendation({'decision': legacy, 'bonus_lanes': lanes})
                self.assertFalse(recommended)
                self.assertIn('coverage regressed', reason)

    def test_native_adapter_calls_unchanged_master_scorer_on_actual_docx(self):
        with TemporaryDirectory() as temporary:
            _, _, _, fit, source = fixture(temporary)
            document = Document(source)
            document.paragraphs[2].text = '• Built a Python command-line tool.'
            document.add_paragraph(
                'Wrote Python scripts for cleaning CSV input, validating reporting fields, '
                'and producing readable monthly summaries for a sample inventory dataset. '
                'Documented each command with an example invocation and output.'
            )
            document.save(source)
            jd = 'Required qualifications:\n- Experience building software with Python.'
            profile = {'required_skills': ['Python']}
            baseline = analyze_actual_resume_against_jd(
                resume_text=read_resume_docx(str(source), preserve_complete_text=True),
                jd_text=jd, jd_profile=profile, resume_profile={},
            )
            actual = native_document_score(
                docx_path=source, generation_state={'fit_result': fit},
                baseline_report=baseline, raw_jd_text=jd,
                expected_sha256=sha256(source.read_bytes()).hexdigest(),
            )
            self.assertTrue(actual['actual_docx_evidence'])
            self.assertEqual(actual['claim_review_required_count'], 0)
            self.assertEqual(actual['scoring_version'], baseline['stable_analysis']['scoring_version'])
            self.assertEqual(
                [row['requirement_id'] for row in actual['canonical_requirements']],
                [row['requirement_id'] for row in baseline['stable_analysis']['canonical_requirements']],
            )

    def test_existing_fit_panel_waits_for_explicit_comparison(self):
        with TemporaryDirectory() as temporary:
            root, projects, candidates, fit, source = fixture(temporary)
            st = MagicMock()
            # The manual existing-fit trial is V3.5-only; Main now defaults to V3.7.
            st.session_state = {'phase9f_bestof_next_mode_156': 'v35-relevance'}
            st.button.return_value = False
            st.checkbox.return_value = True
            st.selectbox.side_effect = _selected_option
            st.radio.side_effect = _selected_option
            st.columns.side_effect = lambda spec, **_: [
                MagicMock() for _ in range(spec if isinstance(spec, int) else len(spec))
            ]
            st.expander.return_value = MagicMock()
            st.spinner.return_value = nullcontext()
            generation = {'generation_id': 'gen156', 'fit_result': fit}
            with (
                patch('tailoring.phase9f_project_bullet_sources_v2_3._bound_candidate_sources',
                      return_value=(candidates, '')),
                patch('database.tailoring_generation_control.get_tailoring_generation',
                      return_value=generation) as get_generation,
                patch('tailoring.phase9f_automatic_bestof_v30.evaluate_auto',
                      return_value={'status': 'no_challenger'}) as evaluate,
                patch('tailoring.phase9f_automatic_bestof_v30.verify_fitted_a_against_baselines',
                      return_value={'status': 'unavailable'}),
            ):
                args = dict(application_id=156, generation_id='gen156', projects=projects, fit=fit,
                            baseline_report={}, raw_jd_text='Python', execution={}, decision={}, repo_root=root)
                # No optimizer result is needed to show a verified current fitted comparison.
                base_sha = 'a' * 64
                fit['fitting_input_snapshot']['source_artifact'] = {'sha256': base_sha}
                args.update(execution={'source_artifact': {'sha256': base_sha}},
                            decision={'decision_fingerprint': 'owner'}, native_score={
                    'application_id': 156, 'generation_id': 'gen156', 'decision_fingerprint': 'owner',
                    'generation_status': 'draft',
                    'jd_sha256': sha256(b'Python').hexdigest(), 'base_docx_sha256': base_sha,
                    'final_docx_sha256': sha256(source.read_bytes()).hexdigest(),
                    'base': {'deterministic_alignment_score': 37}, 'final': {'deterministic_alignment_score': 45},
                    'delta': 8,
                })
                render_automatic_bestof(st, **args)
                st.metric.assert_any_call('Selected Base Job Match', 37)
                st.metric.assert_any_call('Fitted résumé Job Match', 45)
                st.caption.assert_any_call('Current Phase 8 actual-document comparison.')
                evaluate.assert_not_called()
                get_generation.assert_not_called()
                st.metric.reset_mock()
                args['native_score']['final_docx_sha256'] = 'b' * 64
                render_automatic_bestof(st, **args)
                st.metric.assert_not_called()
                st.button.side_effect = lambda label, **_: label.startswith('Compare the existing')
                render_automatic_bestof(st, **args)
                evaluate.assert_called_once()
                self.assertTrue(Path(evaluate.call_args.kwargs['source_docx']).samefile(source))
                self.assertEqual(evaluate.call_args.kwargs['optimizer'], build_certified_optimization)
                self.assertNotIn('guarded_floor_binding', evaluate.call_args.kwargs)
                get_generation.assert_called_once_with(156, 'gen156')

    def test_factual_review_reuses_displayed_slate_and_still_applies_selected_base_floor(self):
        with TemporaryDirectory() as temporary:
            root, projects, candidates, fit, source = fixture(temporary)
            base_bullet = 'Original Base bullet'
            proposal = {'requires_base_review': True, 'projects': [{
                'project': 'Example Project', 'after': [base_bullet], 'sources': [['Selected Base']],
            }]}
            result = {'status': 'needs_review', 'proposal': proposal, 'winner': 'existing_final'}
            generation = {'generation_id': 'gen156', 'fit_result': fit}
            st = MagicMock()
            # The manual existing-fit trial is V3.5-only; Main now defaults to V3.7.
            st.session_state = {'phase9f_bestof_next_mode_156': 'v35-relevance'}
            st.checkbox.return_value = True
            # B4 selects string project names and integer bullet indices.
            # An unconstrained MagicMock is neither kind of selected option.
            st.selectbox.side_effect = _selected_option
            st.radio.side_effect = _selected_option
            # Streamlit returns one container per requested column.
            st.columns.side_effect = lambda spec, **_: [MagicMock() for _ in range(spec if isinstance(spec,int) else len(spec))]
            st.expander.return_value = MagicMock()
            st.spinner.return_value = nullcontext()
            with (
                patch('tailoring.phase9f_project_bullet_sources_v2_3._bound_candidate_sources',
                      return_value=(candidates, '')),
                patch('database.tailoring_generation_control.get_tailoring_generation',
                      return_value=generation),
                patch('tailoring.phase9f_automatic_bestof_v30.evaluate_auto') as evaluate,
                patch('tailoring.phase9f_automatic_bestof_v30.verify_fitted_a_against_baselines',
                      return_value={'status': 'unavailable'}),
            ):
                args = dict(application_id=156, generation_id='gen156', projects=projects, fit=fit,
                            baseline_report={}, raw_jd_text='Python', execution={}, decision={}, repo_root=root)
                evaluate.return_value = result
                st.button.side_effect = lambda label, **_: label.startswith('Compare the existing')
                render_automatic_bestof(st, **args)
                evaluate.reset_mock()
                evaluate.return_value = {'status': 'verified', 'winner': 'optimized_candidate', 'proposal': proposal}
                st.button.side_effect = lambda label, **_: label.startswith('Re-run reviewed')
                render_automatic_bestof(st, **args)
                st.text.assert_any_call(f'Example Project · {base_bullet}')
                evaluate.assert_called_once()
                self.assertTrue(evaluate.call_args.kwargs['base_reviewed'])
                self.assertEqual(evaluate.call_args.kwargs['optimizer']({}, {}), proposal)
                receipt = next(value for key, value in st.session_state.items()
                               if key.startswith('phase9f_auto_bestof_receipt_'))
                self.assertEqual(receipt['winner'], 'existing_final')
                self.assertEqual(receipt['base_floor_verdict'], 'not_proven')
