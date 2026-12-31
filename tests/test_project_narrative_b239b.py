"""B2.39b deterministic candidate/guard tests; no DB or provider calls."""
import unittest
from copy import deepcopy
from tailoring.project_narrative_b239b import (
    role, quality, propose, literal_fusion, literal_credit, reintroduced,
    component_floors, PROOF,
)
from resume_builder.car_retention import evaluate_car_retention
from tailoring.optimizer_consolidation_b234 import consolidation_credit
from tests.test_optimizer_consolidation_b234 import row, fixture_merge, CI_A, CI_B

LEAD='Built an AI-assisted Streamlit platform for resume/JD parsing, application sessions, Job Match analysis, and evidence-grounded tailoring.'
ANDROID='Led frontend implementation for a GPS-based Android application using Kotlin and Jetpack Compose.'
INTEGRATION="Integrated team members' code into a working Android application, supporting collaboration across a 5-person project, and implemented image-attachment support using Coil."
BROAD='Collaborated with a custom-engine team to integrate systems across asset loading, audio, and gameplay workflows.'
BROAD2='Contributed to engine-level systems and gameplay feature support in an 8-person team project.'
ASSET='Built a C++ asset manager for a custom game engine, centralising asset loading and improving pipeline consistency.'
AUDIO='Integrated FMOD into gameplay systems, supporting proximity-based audio logic in an eight-person engine project.'
GAME='Built gameplay and UI features in a small team, contributing to a completed mobile game released on Google Play.'
DETAIL='Scripted power-ups, environmental hazards, and high-score tracking for a mobile game published on Google Play.'
LITERAL_A='Built a data ingestion service using Python and implemented schema validation.'
LITERAL_B='Built a data ingestion service using Python and added retry handling.'


def items(r, *extra):
    return [{'text':t,'sources':['base'],'admission':'already_visible','metadata':deepcopy(m),'hits':[]}
            for t,m in zip(r['draft_bullets'],r['bullet_evidence_priorities'])]+[
            {'text':t,'sources':['library'],'admission':'eligible','metadata':{'supported_requirement_ids':['extra']},'hits':[]} for t in extra]


def proposals(r, *extra, sources=None, car=True):
    return propose(r,items(r,*extra) if sources is None else sources,fuse=fixture_merge,car=lambda *a:{'preserves_minimum':car})


def project(r):return {'recommended_projects':[r]}


class GeneralNarrativeTests(unittest.TestCase):
    def test_role_distinguishes_components_from_intro(self):
        self.assertEqual(role(LEAD),'introduction')
        self.assertEqual(role(ANDROID),'introduction')
        self.assertEqual(role(ASSET),'detail')
        self.assertEqual(role('Implemented SQLite-backed saved application sessions with reports and persistent chat history.'),'detail')
        self.assertEqual(role('Built a data pipeline for a mobile application.'),'detail')
        self.assertEqual(role(BROAD),'broad')

    def test_reorder_existing_intro_and_metadata_without_changing_text(self):
        r=row(INTEGRATION,ANDROID);r['bullet_evidence_priorities'][0]['fusion_source_count']=2
        before=deepcopy(r)
        c=next(c for c,m,*_ in proposals(r) if m=='reorder_introduction')
        self.assertEqual(c['draft_bullets'],[ANDROID,INTEGRATION])
        self.assertEqual(c['bullet_evidence_priorities'][1]['fusion_source_count'],2)
        self.assertEqual(c['bullet_evidence_priorities'][0]['protected_requirement_ids'],['req_1'])
        self.assertEqual(c['protected_bullet_indexes'],[0,1]);self.assertEqual(r,before)
        self.assertGreater(quality(project(c)),quality(project(r)))
        self.assertFalse(proposals(c))

    def test_app161_unprinted_ci_fusion_with_zero_hits_and_style(self):
        r=row(LEAD,CI_A);r['bullet_evidence_priorities'][0]['lead_first_policy_version']='lead-v310'
        result=proposals(r,CI_B)
        c,_,added,proof=next(t for t in result if t[1]=='consolidate_unprinted_source_and_vary_verb')
        self.assertEqual(len(c['draft_bullets']),2)
        self.assertEqual(c['draft_bullets'][0],LEAD)
        self.assertTrue(c['draft_bullets'][1].startswith('Developed '))
        self.assertIn('automated unit tests',c['draft_bullets'][1])
        self.assertIn('Streamlit startup health check',c['draft_bullets'][1])
        self.assertEqual(added[0]['hits'],[])
        self.assertEqual(consolidation_credit(project(c)),1)
        self.assertEqual(set(c['bullet_evidence_priorities'][1]['supported_requirement_ids']),{'req_1','extra'})
        self.assertEqual(set(proof['sources']),{CI_A,CI_B})

    def test_app161_specific_asset_without_dropping_fmod(self):
        r=row(BROAD,BROAD2,AUDIO)
        candidates=[c for c,m,*_ in proposals(r,ASSET) if m=='replace_broad_with_specific']
        self.assertEqual(len(candidates),2)
        self.assertTrue(all(ASSET in c['draft_bullets'] and AUDIO in c['draft_bullets'] for c in candidates))
        self.assertTrue(all(len(c['draft_bullets'])==3 for c in candidates))

    def test_app162_specific_fmod_alternative(self):
        r=row(ASSET,BROAD)
        c=next(c for c,m,*_ in proposals(r,AUDIO) if m=='replace_broad_with_specific')
        self.assertEqual(c['draft_bullets'],[ASSET,AUDIO])
        self.assertGreater(quality(project(c)),quality(project(r)))

    def test_great_migration_group_compaction_keeps_asset_witness_and_passes_car(self):
        r=row(ASSET,BROAD2,AUDIO)
        for meta in r['bullet_evidence_priorities']:
            meta.update(supported_requirement_ids=[],protected_requirement_ids=[],
                        protect_during_fitting=False,unique_required_core_count=0)
        saved=[{'text':text,'sources':['saved-selected-evidence'],'admission':'already_visible',
                'metadata':deepcopy(meta)}
               for text,meta in zip(r['draft_bullets'],r['bullet_evidence_priorities'])]
        candidates=propose(r,saved,fuse=fixture_merge,car=evaluate_car_retention)
        compact,= [candidate for candidate in candidates if candidate[1]=='compact_engine_team_context']
        fitted=compact[0]
        self.assertIn(ASSET,fitted['draft_bullets'])
        self.assertEqual(len(fitted['draft_bullets']),2)
        self.assertTrue(compact[0]['b239b_narrative_trials'][-1]['car_retention']['preserves_minimum'])
        self.assertEqual(r['draft_bullets'],[ASSET,BROAD2,AUDIO])

    def test_normal_intro_detail_shared_context_not_duplicate(self):
        r=row('Built a software platform for document analysis.', 'Implemented document analysis using a Rust parsing library.')
        self.assertEqual(quality(project(r))[0],0)
        self.assertFalse(proposals(r))

    def test_general_verb_variety_requires_source_and_retention(self):
        r=row(LEAD,CI_A)
        c=next(c for c,m,*_ in proposals(r) if m=='vary_source_opening_verb')
        self.assertEqual(c['draft_bullets'][1],'Developed '+CI_A[6:])
        self.assertFalse(proposals(r,sources=items(r)[:1]))
        self.assertFalse(proposals(r,car=False))
        self.assertTrue(c[PROOF][0]['car_retention']['preserves_minimum'])

    def test_publication_context_trim_requires_same_channel_witness(self):
        r=row(GAME,DETAIL)
        c=next(c for c,m,*_ in proposals(r) if m=='trim_repeated_publication_context')
        self.assertEqual(c['draft_bullets'],[GAME,'Scripted power-ups, environmental hazards, and high-score tracking.'])
        self.assertFalse(reintroduced(project(c)))
        changed=deepcopy(c);changed['draft_bullets'].append(DETAIL)
        self.assertTrue(reintroduced(project(changed)))
        changed=deepcopy(c);changed['draft_bullets'].remove(GAME)
        self.assertTrue(reintroduced(project(changed)))
        self.assertFalse(proposals(row(GAME,DETAIL.replace('Google Play','Steam'))))
        self.assertFalse(proposals(r,car=False))

    def test_literal_general_fusion_proof_and_metadata(self):
        r=row(LITERAL_A,LITERAL_B);before=deepcopy(r)
        c=next(c for c,m,*_ in proposals(r) if m=='literal_shared_clause_fusion')
        self.assertEqual(c['draft_bullets'],[literal_fusion(LITERAL_A,LITERAL_B)])
        self.assertEqual(set(c['bullet_evidence_priorities'][0]['protected_requirement_ids']),{'req_0','req_1'})
        self.assertEqual(literal_credit(project(c)),1)
        self.assertEqual(r,before)
        c['draft_bullets'].append(LITERAL_A);self.assertTrue(reintroduced(project(c)));self.assertEqual(literal_credit(project(c)),0)

    def test_parallel_action_compaction_preserves_authenticated_objects(self):
        old = 'Implemented PostgreSQL database schema validation and implemented REST API request authentication.'
        original = row(old)
        candidate = next(c for c, method, _, _ in propose(original, items(original))
                         if method == 'compact_parallel_action')
        new = 'Implemented PostgreSQL database schema validation and REST API request authentication.'
        self.assertEqual(candidate['draft_bullets'], [new])
        self.assertEqual(candidate['bullet_evidence_priorities'][0]['protected_requirement_ids'], ['req_0'])
        self.assertIn(old, [record['text'] for record in candidate['evidence_records']])
        self.assertTrue(candidate[PROOF][-1]['car_retention']['preserves_minimum'])
        for text in (old.replace('REST API', 'only REST API'),
                     old.replace('schema validation', 'schema validation using SQL'),
                     old.replace('and implemented', 'and configured')):
            negative = row(text)
            self.assertFalse(any(method == 'compact_parallel_action'
                                 for _, method, _, _ in propose(negative, items(negative))))
        self.assertFalse(any(method == 'compact_parallel_action'
                             for _, method, _, _ in propose(original, [])))

    def test_equivalent_prefix_fusion_preserves_both_actions(self):
        for a,b in (
            (LITERAL_A, LITERAL_B.replace('Built', 'Developed', 1)),
            ('Developed REST APIs for request management and implemented schema validation.',
             'Implemented REST endpoints for request management and added retry handling.'),
        ):
            with self.subTest(a=a):
                r=row(a,b); before=deepcopy(r)
                merged=literal_fusion(a,b)
                self.assertIsNotNone(merged)
                self.assertIn('implemented schema validation',merged)
                self.assertIn('added retry handling',merged)
                self.assertLess(len(merged),len(a)+len(b))
                candidates=propose(r,items(r),fuse=fixture_merge,car=evaluate_car_retention)
                c=next(c for c,m,*_ in candidates if m=='literal_shared_clause_fusion')
                self.assertEqual(c['draft_bullets'],[merged])
                self.assertEqual(set(c['bullet_evidence_priorities'][0]['protected_requirement_ids']),{'req_0','req_1'})
                self.assertEqual(literal_credit(project(c)),1)
                self.assertEqual(r,before)
                self.assertFalse(any(m=='literal_shared_clause_fusion' for _,m,*_ in proposals(r,sources=items(r)[:1])))

    def test_equivalent_prefix_fusion_abstains_on_distinct_claims(self):
        a='Developed REST APIs for request management and implemented schema validation.'
        for b in (
            'Tested REST endpoints for request management and added retry handling.',
            'Implemented REST endpoints for user management and added retry handling.',
            'Implemented REST endpoints for request management using FastAPI and added retry handling.',
            'Implemented REST endpoints for request management and added retry handling only.',
        ):
            self.assertIsNone(literal_fusion(a,b))
        self.assertIsNone(literal_fusion(LITERAL_A,LITERAL_B.replace('Built','Designed',1)))

    def test_literal_fusion_different_context_or_objects_held(self):
        self.assertIsNone(literal_fusion(LITERAL_A,LITERAL_B.replace('Python','Go')))
        self.assertIsNone(literal_fusion(LITERAL_A,LITERAL_B.replace('retry handling','schema validation')))
        self.assertIsNone(literal_fusion(LITERAL_A,LITERAL_B.replace('retry handling','retry handling only')))
        r=row(LITERAL_A);self.assertFalse(proposals(r,LITERAL_B,car=False))

    def test_live_only_and_ineligible_sources_not_used(self):
        r=row(BROAD,AUDIO)
        s=items(r,ASSET);s[-1]['admission']='live_only'
        self.assertFalse(proposals(r,sources=s))
        s[-1]['admission']='eligible';s[-1]['sources']=[]
        self.assertFalse(proposals(r,sources=s))

    def test_protected_prior_fusion_and_invalid_metadata_not_rewritten(self):
        r=row(LEAD,CI_A);r['bullet_evidence_priorities'][1]['fusion_source_count']=2
        self.assertFalse(proposals(r,CI_B))
        r['bullet_evidence_priorities'][1]['bullet_text']='wrong'
        self.assertFalse(proposals(r,CI_B))

    def test_native_component_floor(self):
        a={'deterministic_alignment_score':36,'required_core_coverage_score':30,'preferred_coverage_score':55,'evidence_strength_score':69}
        self.assertIsNone(component_floors(a,a,a))
        self.assertEqual(component_floors(a,{**a,'evidence_strength_score':70},a),'evidence_strength_score')
        self.assertEqual(component_floors(a,a,{**a,'preferred_coverage_score':54}),'preferred_coverage_score')
        self.assertEqual(component_floors(a,a,{}),'deterministic_alignment_score')

    def test_search_shortlists_zero_hit_quality_and_respects_locks(self):
        from unittest.mock import patch
        from types import ModuleType
        from tailoring.b228h_candidate_search import propose_complete
        r=row(INTEGRATION,ANDROID);r['bullet_evidence_priorities'][0]['fusion_source_count']=2
        p=project(r)
        admission={'skills':[],'bullets':[{**i,'current_project':r['title'],'project':r['title']} for i in items(r)],'projects':[]}
        fit={'tailored_projects_used':p,'tailored_skills_used':{'skill_lines':[]},'project_header_layout_used':'stacked'}
        settings={'allow_bullet_fusion':True,'adaptive_skills_mode':'full_pool_optimized','max_bullets_per_project':4}
        fake=ModuleType('tailoring.b228h_evidence_pool')
        fake.screen_pool=lambda *a, control=None:(deepcopy(admission),{})
        with patch.dict('sys.modules',{'tailoring.b228h_evidence_pool':fake}):
            def run(settings):return propose_complete({'projects':[]},p,fit,{'canonical_requirements':[]},{},settings)
            candidates,diag=run(settings)
            self.assertEqual(candidates[0]['b239b_method'],'reorder_introduction')
            self.assertEqual(candidates[0]['gap_hits'],[])
            self.assertEqual(diag['b239b_narrative_shortlisted'],1)
            self.assertEqual(run({**settings,'lock_projects':True})[0],[])
            self.assertFalse(any(c.get('b239b_method') for c in run({**settings,'allow_bullet_fusion':False})[0]))

    def test_real_car_and_merger_integration(self):
        # Full local checkout must exercise actual CAR and Phase 6C; test
        # doubles above only validate construction and the protection union.
        r=row(LEAD,CI_A)
        result=propose(r,items(r,CI_B))
        c=next(c for c,m,*_ in result if m=='consolidate_unprinted_source')
        self.assertEqual(consolidation_credit(project(c)),1)
        self.assertIn('automated unit tests',c['draft_bullets'][1])
        self.assertIn('extra',c['bullet_evidence_priorities'][1]['supported_requirement_ids'])
