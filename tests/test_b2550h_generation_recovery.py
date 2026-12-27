"""H-2b recovery using real confirmation, execution and generation stores."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from analysis_stability import stable_evidence_scoring as scorer
from database import phase9f_tailoring_execution_manager as manager
from database.application_blueprint_manager import get_current_application_blueprint_decision
from database.jd_library_manager import get_exact_job_description_for_application
from database.phase9f_application_confirmation_manager import reconfirm_existing_tailoring_base
from database.tailoring_generation_control import get_tailoring_generation, list_tailoring_generations
from database.tailoring_verification_manager import get_latest_tailoring_verification
from tailoring import phase9f_starting_source_ranking as ranking
from tailoring.phase9f_generation_recovery import _canonical_comparison, review_recovery, recover_generation
from tailoring.phase9f_policy_transition_v312b215c import classify_transition
from tailoring.phase9f_scoring_policy_registry_v312b2190 import B229C
from tailoring.phase9f_tailoring_execution import fingerprint_value
from tests.phase9f_e_test_support import phase9f_projects_for_document_verification, phase9f_skills_for_document_verification
import tests.test_phase9f_tailoring_execution as support


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=support.Phase9FTailoringExecutionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def migrated(self):
        with patch.object(scorer,'SCORING_VERSION',B229C),patch.object(ranking,'SCORING_VERSION',B229C):
            state=self.fixture._session('full',source_type='global_blueprint')
            app=state['application_id']
            old=manager.run_phase9f_normal_generation(application_id=app,generation_model='synthetic',
                projects_writer=lambda **kw:phase9f_projects_for_document_verification(kw['resume_profile']),
                skills_writer=lambda **kw:phase9f_skills_for_document_verification(kw['resume_profile']))['generation']
        decision=get_current_application_blueprint_decision(app)
        transition=classify_transition(decision=decision,current_jd=get_exact_job_description_for_application(app),active_scorer=scorer.SCORING_VERSION)
        reconfirm_existing_tailoring_base(app,decision_fingerprint=decision['decision_fingerprint'],transition=transition,explicitly_confirmed=True)
        manager.prepare_or_reuse_phase9f_tailoring_execution(application_id=app)
        return app,old

    def test_missing_canonical_metadata_is_not_empty_scope(self):
        empty={'canonical_requirements':[],'canonical_requirement_ids':[],'canonical_requirement_fingerprint':fingerprint_value([])}
        self.assertEqual(_canonical_comparison(empty,empty)['state'],'equal')
        self.assertEqual(_canonical_comparison({},empty)['state'],'unknown')
        self.assertEqual(_canonical_comparison({**empty,'canonical_requirement_fingerprint':'missing'},empty)['state'],'unknown')
        self.assertEqual(_canonical_comparison({**empty,'canonical_requirement_ids':None},empty)['state'],'unknown')

    def test_registered_recovery_is_explicit_idempotent_and_preserves_history(self):
        app,old=self.migrated(); gid=old['generation_id']
        report=review_recovery(app,gid)
        self.assertTrue(report['eligible'],report)
        self.assertEqual(report['requirements']['state'],'authenticated_registered_migration')
        self.assertEqual(report['payload_authority'],'completed_stage_fingerprints')
        self.assertIsNone(get_latest_tailoring_verification(app,gid,read_only=True))
        args=dict(reviewed_fingerprint=report['review_fingerprint'],explicitly_confirmed=True)
        with self.assertRaisesRegex(ValueError,'Explicit'):
            recover_generation(app,gid,**{**args,'explicitly_confirmed':False})
        first=recover_generation(app,gid,**args)
        second=recover_generation(app,gid,**args)
        self.assertEqual(first,second)
        self.assertNotEqual(first['generation_id'],gid)
        self.assertEqual(first['parent_generation_id'],gid)
        self.assertTrue(manager.normal_fit_preflight(execution=manager.get_phase9f_tailoring_execution(app),generation=first)['ready'])
        self.assertFalse(first['fit_result'])
        self.assertIsNone(get_latest_tailoring_verification(app,first['generation_id'],read_only=True))
        self.assertEqual(get_tailoring_generation(app,gid),old)
        self.assertEqual(len(list_tailoring_generations(app)),2)
        self.assertFalse(review_recovery(app+500,gid)['eligible'])

    def test_missing_or_changed_generation_payload_fails_closed(self):
        app,old=self.migrated(); gid=old['generation_id']
        def alter():
            from database import tailoring_version_manager as versions
            projects=deepcopy(old['projects']); projects['recommended_projects'][0]['draft_bullets'].append('Invented unsupported success')
            versions.save_application_tailoring_generation(application_id=app,generation_id=gid,projects=projects)
        alter()
        report=review_recovery(app,gid)
        self.assertFalse(report['eligible'])
        self.assertIn('fingerprint',' '.join(report['reasons']))
        self.assertEqual(len(list_tailoring_generations(app)),1)

    def test_stale_execution_cannot_publish_as_current(self):
        app,old=self.migrated()
        frozen=manager.get_phase9f_tailoring_execution(app,generation_id=old['generation_id'])
        with self.assertRaisesRegex(ValueError,'changed while fitting'):
            manager.require_current_normal_execution(frozen)
        # Simulate native work returning after a real confirmation revision.
        completed={**old,'fit_result':{'fit_one_page':True,'page_count':1}}
        with patch.object(manager,'_run_phase9f_normal_fit',return_value={'execution':frozen,'generation':completed}), \
             patch.object(manager,'run_or_reuse_phase9f_normal_generation_phase8') as verify:
            with self.assertRaisesRegex(ValueError,'changed while fitting'):
                manager.run_phase9f_normal_fit(application_id=app,generation_id=old['generation_id'])
            verify.assert_not_called()
        self.assertEqual(get_tailoring_generation(app,old['generation_id']),old)

    def test_genuinely_changed_base_is_incompatible(self):
        from tests.test_phase9f_session_revision import register_b
        from tests.phase9f_d_test_support import build_scope
        from database.phase9f_application_confirmation_manager import confirm_phase9f_application_session
        state=self.fixture._session('full')
        app=state['application_id']
        old=manager.run_phase9f_normal_generation(application_id=app,generation_model='synthetic',
            projects_writer=lambda **kw:phase9f_projects_for_document_verification(kw['resume_profile']),
            skills_writer=lambda **kw:phase9f_skills_for_document_verification(kw['resume_profile']))['generation']
        register_b(self.fixture.root/'base-b')
        intake=state['confirmation']['confirmation_snapshot']['phase9f_a_snapshot']
        candidates,recommendation=build_scope(self.fixture.database_path,phase9f_a_snapshot=intake)
        candidate=next(row for row in candidates['ranked_candidates'] if row['source_type']=='base_resume')
        confirm_phase9f_application_session(phase9f_a_snapshot=intake,persisted_exact_jd_snapshot=state['persisted_jd'],
            ranking_result=candidates,phase9f_c_recommendation=recommendation,
            confirmed_normalized_source_fingerprint=candidate['normalized_source_fingerprint'],confirmed_intensity='full',
            application_intent_id='recovery-incompatible-test',existing_application_id=app,
            reconfirm_confirmation_id=state['confirmation']['confirmation_id'])
        manager.prepare_or_reuse_phase9f_tailoring_execution(application_id=app)
        report=review_recovery(app,old['generation_id'])
        self.assertFalse(report['eligible'])
        self.assertIn('Base', ' '.join(report['reasons']))
        self.assertEqual(len(list_tailoring_generations(app)),1)

    def test_streamlit_recovery_controls_require_confirmation(self):
        from streamlit.testing.v1 import AppTest
        app,old=self.migrated(); gid=old['generation_id']
        ui=AppTest.from_string('import streamlit as st\nfrom tailoring.phase9f_generation_recovery_ui import render_recovery\n'
                               f'render_recovery(st,{app},{gid!r})',default_timeout=90).run()
        self.assertEqual(list(ui.exception),[])
        next(item for item in ui.button if item.label=='Inspect generation compatibility').click()
        ui=ui.run(timeout=90)
        recovery=next(item for item in ui.button if item.label=='Recover compatible draft')
        self.assertTrue(recovery.disabled)
        next(item for item in ui.checkbox if item.label.startswith('I explicitly confirm')).set_value(True)
        ui=ui.run(timeout=90)
        recovery=next(item for item in ui.button if item.label=='Recover compatible draft')
        self.assertFalse(recovery.disabled)
        recovery.click(); ui=ui.run(timeout=90)
        self.assertEqual(list(ui.exception),[])
        recovered_id=ui.session_state[f'tailored_generation_id_{app}']
        self.assertNotEqual(gid,recovered_id)
        self.assertEqual(get_tailoring_generation(app,recovered_id)['parent_generation_id'],gid)
