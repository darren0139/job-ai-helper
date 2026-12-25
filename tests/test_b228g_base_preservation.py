"""P0 native selection, corrective search and immutable Base retention."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from docx import Document
from pypdf import PdfWriter

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from tailoring.b228_base_preservation import (
    VERSION, assess_normal_candidate, bind_normal_approval_policy, compare_native_evidence,
    prepare_retained_base_fit, publish_retained_base_fit, recorded_approval_matches,
    verified_duplicate_reduction,
)
from tailoring.joint_gap_campaign_b228d5 import review

GENERATION = 'new-exact-generation'
JD = 'Job Responsibilities:\nDevelop Python web applications.\nExecute automated software tests.\n'


def native(score, core=('direct', 5), preferred=('weak', 2)):
    return {'scoring_version': SCORING_VERSION, 'deterministic_alignment_score': score,
            'canonical_requirements': [
                {'requirement_id': rid, 'importance': imp, 'match_label': pair[0],
                 'evidence_strength': pair[1], 'text': text}
                for rid, imp, pair, text in (
                    ('py', 'core', core, 'Develop Python web applications'),
                    ('test', 'preferred', preferred, 'Execute automated software tests'),
                )
            ]}


class MeaningfulImprovement(TestCase):
    def test_equivalent_scores_and_rows_prefer_base(self):
        starting = native(51)
        self.assertEqual(compare_native_evidence(starting, deepcopy(starting))['status'], 'equivalent')

    def test_verified_same_score_gain_is_meaningful(self):
        outcome = compare_native_evidence(native(51), native(51, preferred=('transferable', 3)))
        self.assertEqual(outcome['status'], 'improved')
        self.assertEqual(outcome['reason'], 'verified_requirement_evidence_gain')
        self.assertEqual([row['requirement_id'] for row in outcome['gained']], ['test'])

    def test_equal_or_higher_total_cannot_exchange_core_loss_for_other_gain(self):
        before = native(51)
        for score, core in ((51, ('none', 0)), (55, ('direct', 4))):
            with self.subTest(score=score):
                outcome = compare_native_evidence(before, native(score, core=core, preferred=('direct', 5)))
                self.assertEqual(outcome['reason'], 'required_core_evidence_regressed')
                self.assertEqual([r['requirement_id'] for r in outcome['lost']], ['py'])

    def test_ineligible_required_row_does_not_become_a_preservation_floor(self):
        before = native(51)
        after = native(52, core=('none', 0))
        for analysis in (before, after):
            analysis['canonical_requirements'][0]['score_eligible'] = False
        self.assertEqual(compare_native_evidence(before, after)['status'], 'improved')


class CandidateAuthority(TestCase):
    def setUp(self):
        fixture = TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.base_path = self.root / 'base.docx'
        self.pdf_path = self.root / 'base.pdf'
        self.project = 'Payment Portal'
        self.wording = ('Developed and maintained a Python web application with service endpoints '
                        'and wrote automated software tests for account and payment workflows.')
        self.profile = {'projects': [{'title': self.project, 'bullets': [self.wording]}],
                        'skills': {'Programming': ['Python', 'SQL']}}
        self.decision = {'starting_snapshot': {'resume_profile_snapshot': self.profile}}
        self._doc(self.base_path, self.wording)
        pdf = PdfWriter()
        pdf.add_blank_page(width=612, height=792)
        pdf.write(self.pdf_path)
        self.base_artifact = self._artifact(self.base_path)
        self.bundle = {'artifacts': [self.base_artifact, self._artifact(self.pdf_path)], 'page_count': 1}
        self.sections = {
            'projects': {'recommended_projects': [{'display_title': self.project, 'title': self.project,
                                                   'draft_bullets': [self.wording]}]},
            'skills': {'skill_lines': [{'category': 'Programming', 'items': ['Python', 'SQL']}]},
        }

    def _doc(self, path, *bullets, skills='Programming: Python, SQL'):
        doc = Document()
        doc.add_paragraph('EMPLOYMENT')
        doc.add_paragraph('Maintained internal reporting tools for logistics teams and documented validated processes.')
        doc.add_paragraph('PROJECTS')
        doc.add_paragraph(self.project)
        for bullet in bullets:
            doc.add_paragraph(bullet, style='List Bullet')
        doc.add_paragraph('SKILLS')
        doc.add_paragraph(skills)
        doc.save(path)

    def _artifact(self, path):
        data = path.read_bytes()
        return {'artifact_type': path.suffix[1:], 'artifact_bytes': data, 'byte_size': len(data),
                'sha256': sha256(data).hexdigest()}

    def test_exact_duplicate_removal_is_distinct_from_other_content_changes(self):
        repeat = self.root / 'duplicate.docx'
        self._doc(repeat, self.wording, self.wording)
        self.assertTrue(verified_duplicate_reduction(repeat.read_bytes(), self.base_path))
        self.assertFalse(verified_duplicate_reduction(self.base_path.read_bytes(), repeat))
        changed = self.root / 'unrelated-edit.docx'
        self._doc(changed, self.wording, skills='Programming: Python')
        self.assertFalse(verified_duplicate_reduction(repeat.read_bytes(), changed))

    def test_equal_job_match_can_pass_only_with_current_nonregressing_content_quality(self):
        candidate_path = self.root / 'quality-improved.docx'
        self._doc(candidate_path, self.wording + ' Added a distinct authenticated feature.')
        candidate_sha = sha256(candidate_path.read_bytes()).hexdigest()
        quality = {
            'version': 'b243-test', 'status': 'improved',
            'base_docx_sha256': self.base_artifact['sha256'],
            'candidate_docx_sha256': candidate_sha,
            'exact_project_and_skill_readback': True, 'regression': False,
            'before_quality_vector': [1, 0], 'after_quality_vector': [2, 0],
        }
        verification = {
            'generation_id': GENERATION, 'application_id': 23,
            'verification_fingerprint': 'phase8-fingerprint',
            'verified_generation_snapshot_fingerprint': 'snapshot-fingerprint',
            'selected_base_analysis': {'stable_analysis': native(51)},
            'after_stable_analysis': native(51),
            'document_analysis': {'final_document_sha256': candidate_sha,
                                  'final': {'canonical_requirement_fingerprint': 'requirements-fingerprint'}},
            'b254e_content_quality': quality,
        }
        generation = {
            'application_id': 23, 'generation_id': GENERATION, 'status': 'draft',
            'fit_result': {'generation_id': GENERATION, 'fit_one_page': True,
                           'fit_status': 'verified_one_page', 'page_count': 1,
                           'docx_path': str(candidate_path)},
        }
        with (
            patch('tailoring.phase8_auto_verification.phase8_verification_is_current', return_value=True),
            patch('tailoring.phase9f_native_bonus_v312b220.phase8_native_bonus', return_value={
                'status': 'verified', 'after_docx_sha256': candidate_sha,
                'jd_sha256': 'jd-fingerprint', 'native_identity': {'identity': 'same-policy'},
            }),
            patch('tailoring.phase9f_v361_approval_floor.assess_phase9f_approval_floor',
                  return_value={'ready': True, 'reason': 'ok'}),
        ):
            accepted = assess_normal_candidate(
                verification, generation, raw_jd=JD,
                base_sha256=self.base_artifact['sha256'], base_docx=self.base_artifact['artifact_bytes'],
            )
            self.assertTrue(accepted['eligible'], accepted)
            self.assertEqual(accepted['status'], 'equivalent')
            self.assertTrue(accepted['content_quality_improved'])
            self.assertTrue(accepted['content_quality_safe'])
            self.assertEqual(accepted['decision_reason'], 'verified_content_quality_improvement_at_equivalent_job_match')
            verification['b254e_content_quality'] = {
                **quality, 'regression': True,
            }
            rejected = assess_normal_candidate(
                verification, generation, raw_jd=JD,
                base_sha256=self.base_artifact['sha256'], base_docx=self.base_artifact['artifact_bytes'],
            )
        self.assertFalse(rejected['eligible'], rejected)
        self.assertFalse(rejected['content_quality_safe'])

    def test_changed_document_without_current_whole_resume_quality_is_held(self):
        candidate_path = self.root / 'quality-unavailable.docx'
        self._doc(candidate_path, self.wording + ' Added a separate verified feature.')
        digest = sha256(candidate_path.read_bytes()).hexdigest()
        verification = {
            'generation_id': GENERATION, 'application_id': 23,
            'verification_fingerprint': 'phase8-fingerprint',
            'verified_generation_snapshot_fingerprint': 'snapshot-fingerprint',
            'selected_base_analysis': {'stable_analysis': native(51)},
            'after_stable_analysis': native(52),
            'document_analysis': {'final_document_sha256': digest,
                                  'final': {'canonical_requirement_fingerprint': 'requirements-fingerprint'}},
            'b254e_content_quality': {'status': 'unavailable'},
        }
        generation = {
            'application_id': 23, 'generation_id': GENERATION, 'status': 'draft',
            'fit_result': {'generation_id': GENERATION, 'fit_one_page': True,
                           'fit_status': 'verified_one_page', 'page_count': 1,
                           'docx_path': str(candidate_path)},
        }
        with (
            patch('tailoring.phase8_auto_verification.phase8_verification_is_current', return_value=True),
            patch('tailoring.phase9f_native_bonus_v312b220.phase8_native_bonus', return_value={
                'status': 'verified', 'after_docx_sha256': digest,
                'jd_sha256': 'jd-fingerprint', 'native_identity': {'identity': 'same-policy'},
            }),
            patch('tailoring.phase9f_v361_approval_floor.assess_phase9f_approval_floor',
                  return_value={'ready': True, 'reason': 'ok'}),
        ):
            decision = assess_normal_candidate(
                verification, generation, raw_jd=JD,
                base_sha256=self.base_artifact['sha256'], base_docx=self.base_artifact['artifact_bytes'],
            )
        self.assertFalse(decision['eligible'], decision)
        self.assertFalse(decision['content_quality_safe'])

    def _prepare(self, minimum=2):
        with patch('tailoring.phase9e_blueprint_selection.materialise_phase9e_starting_sections',
                   return_value=deepcopy(self.sections)):
            return prepare_retained_base_fit(
                source_bundle=self.bundle, source_path=self.base_path, source_artifact=self.base_artifact,
                decision=self.decision, generation_id=GENERATION, minimum_total_skills=minimum,
            )

    def _real_verify(self, fit):
        from database.phase9f_tailoring_execution_manager import _verify_fit_against_frozen_source
        from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report

        baseline, contract = build_frozen_selected_base_document_report(
            baseline_report={'raw_jd_text': JD, 'resume_profile': self.profile, 'jd_profile': {}},
            jd_text=JD, source_artifact=self.base_artifact,
        )
        candidate = {'generation_id': GENERATION, 'application_id': 23, 'status': 'draft',
                     'fit_result': fit, **self.sections}
        verification, _ = _verify_fit_against_frozen_source(
            baseline=baseline, contract=contract, artifact=self.base_artifact, generation=candidate,
        )
        return candidate, verification

    def test_retained_original_is_a_real_native_candidate_and_current_receipt(self):
        prepared = self._prepare()
        fit = publish_retained_base_fit(prepared, self.bundle, application_id=23, output_dir=self.root / 'outputs')
        self.assertEqual(Path(fit['docx_path']).read_bytes(), self.base_artifact['artifact_bytes'])
        self.assertEqual(Path(fit['pdf_path']).read_bytes(), self.pdf_path.read_bytes())
        fit['b228_base_preservation'] = {'version': VERSION, 'outcome': 'retained_original_base'}
        candidate, verification = self._real_verify(fit)
        bind_normal_approval_policy(verification, candidate, raw_jd=JD, base_sha256=self.base_artifact['sha256'])
        result = verification['b228_base_preservation']
        self.assertEqual(result['status'], 'equivalent')
        self.assertTrue(result['eligible'], result)
        self.assertTrue(verification['approval_ready'])
        self.assertTrue(recorded_approval_matches(verification, candidate))
        self.assertFalse(recorded_approval_matches(verification, {**candidate, 'generation_id': 'foreign'}))
        self.assertFalse(recorded_approval_matches(verification, {**candidate, 'application_id': 24}))
        self._doc(Path(fit['docx_path']), 'Different bytes, same generation.')
        self.assertFalse(recorded_approval_matches(verification, candidate))

    def test_unproven_page_constraints_or_minimum_skills_hold_original(self):
        with self.assertRaisesRegex(ValueError, 'minimum_skills'):
            self._prepare(minimum=3)
        self.bundle['page_count'] = 2
        with self.assertRaisesRegex(ValueError, 'one_page_proof'):
            self._prepare()

    def test_manual_projects_or_locked_skills_prevent_base_substitution(self):
        from database import phase9f_tailoring_execution_manager as manager

        fit = {'fit_one_page': True, 'page_count': 1}
        comparison = {'status': 'equivalent', 'eligible': False, 'reason': 'no_verified_meaningful_gain'}
        for locked, mode in ((False, 'manual'), (True, 'legacy')):
            with (
                self.subTest(locked=locked, mode=mode),
                patch('tailoring.b228_base_preservation.assess_normal_candidate', return_value=comparison),
                patch.object(manager, 'resolve_exact_phase9f_d_source') as resolve,
            ):
                final, decision = manager._select_normal_fit_output(
                    fit=fit, verify=lambda _: ({}, JD), target={}, projects={}, skills={},
                    artifact=self.base_artifact, source_path=self.base_path, prepared={},
                    settings={'adaptive_projects_mode': mode}, lock_projects=False, lock_skills=locked,
                )
                self.assertIs(final, fit)
                self.assertEqual(decision['outcome'], 'equivalent_draft_for_review')
                self.assertEqual(decision['base_fallback_reason'], 'explicit_section_lock_or_selection')
                resolve.assert_not_called()

    def test_first_regressed_fit_can_return_original_bytes_via_production_selector(self):
        from database import phase9f_tailoring_execution_manager as manager

        false_fit = {'fit_one_page': False, 'page_count': 2}
        with (patch.object(manager, 'resolve_exact_phase9f_d_source', return_value=self.bundle),
              patch('tailoring.phase9e_blueprint_selection.materialise_phase9e_starting_sections',
                    side_effect=lambda _: deepcopy(self.sections)),
              patch('resume_builder.docx_projects_skills_replacer.TAILORED_RESUME_DIR', self.root / 'outputs')):
            saved, decision = manager._select_normal_fit_output(
                fit=false_fit, verify=lambda fit: (self._real_verify(fit)[1], JD),
                target={'generation_id': GENERATION, 'application_id': 23, 'status': 'draft'},
                projects=self.sections['projects'], skills=self.sections['skills'],
                artifact=self.base_artifact, source_path=self.base_path,
                prepared={'decision': self.decision, 'confirmation': {}},
                settings={'minimum_total_skills': 2}, lock_projects=False, lock_skills=False,
            )
        self.assertEqual(decision['outcome'], 'retained_original_base', decision)
        self.assertEqual(Path(saved['docx_path']).read_bytes(), self.base_artifact['artifact_bytes'])

    def _probe_fit(self, name):
        path = self.root / (name + '.docx')
        self._doc(path, self.wording)
        return {'generation_id': GENERATION, 'docx_path': str(path), 'pdf_path': str(self.pdf_path),
                'fit_one_page': True, 'page_count': 1, 'fit_status': 'verified_one_page',
                'project_header_layout_used': 'stacked', 'tailored_projects_used': self.sections['projects'],
                'tailored_skills_used': self.sections['skills'],
                'portfolio_quality_b1_final_audit': {'is_actual_docx_readback': True,
                    'exact_saved_fitted_bullets_match_docx': True, 'docx_sha256': sha256(path.read_bytes()).hexdigest()},
                'layout_geometry': {'pages': [{'unused_bottom_body_pt': 30, 'text_above_body_pt': 0, 'text_below_body_pt': 0}]}}

    def test_regressed_incumbent_allows_search_but_candidate_cannot_stop_below_base(self):
        fitted, trial = self._probe_fit('fitted'), self._probe_fit('trial')
        render = Mock(return_value=trial)
        alternative = {'projects': self.sections['projects'], 'skills': self.sections['skills'],
                       'header_layout': 'stacked', 'signature': 'trial', 'strategy': 'restore_source_evidence'}
        def verify(fit):
            after = native(49, core=('weak', 2)) if fit is trial else native(44, core=('none', 0))
            return {'generation_id': GENERATION, 'comparison_valid': True, 'approval_ready': False,
                    'job_match_ab': {'comparable': True}, 'document_analysis': {
                        'final_document_sha256': sha256(Path(fit['docx_path']).read_bytes()).hexdigest()},
                    'claim_lineage': {'claim_review_required_count': 0}, 'after_stable_analysis': after,
                    'selected_base_analysis': {'stable_analysis': native(51)}}
        def bonus(v, _fit):
            return {'status': 'verified', 'after_docx_sha256': v['document_analysis']['final_document_sha256'],
                    'before_docx_sha256': self.base_artifact['sha256'], 'jd_sha256': 'test', 'lanes': {}}

        with patch('tailoring.joint_gap_campaign_b228d5.propose', return_value=([alternative], {})):
            receipt = review(source_projects={}, incumbent_fit=fitted, render=render, verify=verify,
                             bonus=bonus, settings={}, limit=1)
        self.assertTrue(receipt['incumbent_search_eligible'])
        render.assert_called_once()
        self.assertEqual(receipt['normal_fit_vs_selected_base']['status'], 'regressed')
        self.assertEqual(receipt['probes'][0]['status'], 'verified_intermediate')
        self.assertIsNone(receipt['best_feasible'])

        fitted['portfolio_quality_b1_final_audit']['docx_sha256'] = 'foreign'
        render.reset_mock()
        receipt = review(source_projects={}, incumbent_fit=fitted, render=render, verify=verify,
                         bonus=bonus, settings={}, limit=1)
        self.assertEqual(receipt['stop_reason'], 'incumbent_gate:native_document_authority_failed')
        render.assert_not_called()

