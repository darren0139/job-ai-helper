"""Quality regression fixtures based on App 161/162; no DB/provider access."""
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch
from hashlib import sha256
from tailoring.project_narrative_b239b import (quality, quality_priority, overlap_regression, propose,
    specific_integration_credit, authenticated_quality, prefer_historical_quality)
from tailoring.optimizer_consolidation_b234 import propose_project_consolidations, consolidation_credit
from tests.test_optimizer_consolidation_b234 import row, fixture_merge, TEAM_A, TEAM_B, CI_A, CI_B
from tests.test_project_narrative_b239b import items, project, ANDROID, INTEGRATION, LEAD, GAME, DETAIL, BROAD, ASSET, AUDIO

QLEAD='Built full-stack help-desk workflows in a 4-person team using React and Supabase/PostgreSQL, connecting frontend ticket-management features with a secure database-backed service.'
SETUP='Set up the React and Supabase project environment and connected the frontend to the PostgreSQL-backed service.'
FEATURE='Built help-desk workflows including login, note submission, and ticket editing, giving users working frontend access to ticket operations.'
SECURITY='Implemented backend data access through PostgREST and applied Row-Level Security policies to secure database operations.'

def car(*args): return {'preserves_minimum':True}
def run(r, *extra): return propose(r,items(r,*extra),fuse=fixture_merge,car=car)
def named(title,*texts):return {**row(*texts),'title':title}
def move(p,method,cost,**kw):return {'projects':p,'b239b_method':method,'layout_line_estimate_delta':cost,**kw}

class QualityPreservationTests(unittest.TestCase):
    def test_actual_app161_partial_overlaps_counted(self):
        old={'recommended_projects':[named('Q',QLEAD,SECURITY),named('W',ANDROID,INTEGRATION)]}
        new={'recommended_projects':[named('Q',QLEAD,SETUP,SECURITY),named('W',ANDROID,TEAM_A,TEAM_B)]}
        self.assertEqual(quality(old)[0],0);self.assertEqual(quality(new)[0],-2)
        self.assertTrue(overlap_regression(old,new));self.assertFalse(overlap_regression(new,old))

    def test_independent_technical_actions_are_not_duplicates(self):
        self.assertEqual(quality(project(row(QLEAD,SECURITY)))[0],0)
        self.assertEqual(quality(project(row(ASSET,AUDIO)))[0],0)
        self.assertEqual(quality(project(row(LEAD,'Implemented SQLite-backed saved application sessions with reports.')))[0],0)

    def test_repeated_team_integration_fusion_reduces_overlap_preserves_metadata(self):
        r=row(ANDROID,TEAM_A,TEAM_B)
        fused,proof=propose_project_consolidations(r,set(r['draft_bullets']),fuse=fixture_merge,car=car)[0]
        self.assertEqual(fused['draft_bullets'],[ANDROID,INTEGRATION]);self.assertEqual(quality(project(fused))[0],0)
        self.assertEqual(consolidation_credit(project(fused)),1)
        self.assertEqual(set(fused['bullet_evidence_priorities'][1]['protected_requirement_ids']),{'req_1','req_2'})

    def test_space_saving_consolidation_before_expansion_and_other_edits(self):
        p={'recommended_projects':[named('W',ANDROID,TEAM_A,TEAM_B),named('J',LEAD,CI_A)]}
        team={'recommended_projects':[named('W',ANDROID,INTEGRATION),p['recommended_projects'][1]]}
        expanded={'recommended_projects':[p['recommended_projects'][0],named('J',LEAD,'Developed '+CI_A[6:]+' '+CI_B)]}
        self.assertLess(quality_priority(p,move(team,'team',-1)),quality_priority(p,move(expanded,'ci',2)))

    def test_integration_trim_and_specific_restore_without_backend_loss(self):
        r=row(QLEAD,SETUP,SECURITY)
        candidates=run(r,FEATURE)
        trim=next(c for c,m,*_ in candidates if m=='trim_repeated_integration_context')
        rich=next(c for c,m,*_ in candidates if m=='restore_specific_integration_detail')
        self.assertEqual(trim['draft_bullets'],[QLEAD,'Set up the React and Supabase project environment.',SECURITY])
        self.assertEqual(quality(project(trim))[0],0);self.assertEqual(quality(project(rich))[0],0)
        self.assertIn('login, note submission, and ticket editing',rich['draft_bullets'][1]);self.assertEqual(rich['draft_bullets'][2],SECURITY)
        self.assertEqual(specific_integration_credit(project(rich)),1)
        self.assertEqual(r['draft_bullets'],[QLEAD,SETUP,SECURITY])
        # Use real eligible source set, NOT the derived trimmed text as an original.
        source_items=[i for i in items(r,FEATURE) if i['text']!=SETUP]
        source_items.append({'text':SETUP,'sources':['base'],'admission':'eligible','metadata':r['bullet_evidence_priorities'][1],'hits':[]})
        result=propose(trim,source_items,fuse=fixture_merge,car=car)
        second=next(c for c,m,*_ in result if m=='restore_specific_integration_detail')
        self.assertEqual(second['draft_bullets'],rich['draft_bullets'])
        self.assertEqual(specific_integration_credit(project(second)),1)
        self.assertFalse(any(m=='restore_specific_integration_detail' for c,m,*_ in propose(trim,[i for i in source_items if i['text']!=SETUP],fuse=fixture_merge,car=car)))

    def test_style_first_does_not_block_later_ci_consolidation(self):
        r=row(LEAD,CI_A)
        styled=next(c for c,m,*_ in run(r,CI_B) if m=='vary_source_opening_verb')
        src=items(r,CI_B);src[1]['admission']='eligible'
        upgrades=propose(styled,src,fuse=fixture_merge,car=car)
        upgraded=next(c for c,m,*_ in upgrades if m=='consolidate_unprinted_source_and_vary_verb')
        self.assertTrue(upgraded['draft_bullets'][1].startswith('Developed '))
        self.assertIn('automated unit tests',upgraded['draft_bullets'][1])
        self.assertEqual(consolidation_credit(project(upgraded)),1)
        self.assertFalse(any(m.startswith('consolidate_unprinted_source') for _,m,*_ in propose(styled,[src[0],src[2]],fuse=fixture_merge,car=car)))

    def test_integration_requires_authentication_and_car(self):
        r=row(QLEAD,SETUP,SECURITY)
        self.assertFalse(any(m.startswith('trim_repeated_integration') for c,m,*_ in propose(r,items(r)[1:],fuse=fixture_merge,car=car)))
        self.assertFalse(any(m in ('trim_repeated_integration_context','restore_specific_integration_detail') for c,m,*_ in propose(r,items(r,FEATURE),fuse=fixture_merge,car=lambda *a:{'preserves_minimum':False})))

    def test_combines_old_and_new_space_saving_moves_before_expansion(self):
        from tailoring.b228h_candidate_search import propose_complete
        r1=named('Workout',ANDROID,TEAM_A,TEAM_B);r2=named('Game',GAME,DETAIL);r3=named('Job',LEAD,CI_A)
        p={'recommended_projects':[r1,r2,r3]}
        admission={'skills':[],'bullets':[{**i,'current_project':r['title'],'project':r['title']} for r in (r1,r2,r3) for i in items(r,*([CI_B] if r is r3 else []))],'projects':[]}
        fit={'tailored_projects_used':p,'tailored_skills_used':{'skill_lines':[]},'project_header_layout_used':'stacked'}
        settings={'allow_bullet_fusion':True,'adaptive_skills_mode':'full_pool_optimized','max_bullets_per_project':4}
        fake=ModuleType('tailoring.b228h_evidence_pool');fake.screen_pool=lambda *a, control=None:(deepcopy(admission),{})
        carmod=ModuleType('resume_builder.car_retention');carmod.evaluate_car_retention=car
        merger=ModuleType('resume_builder.evidence_aware_fitting');merger.fuse_project_bullets=fixture_merge
        with patch.dict('sys.modules',{'tailoring.b228h_evidence_pool':fake,'resume_builder.car_retention':carmod,'resume_builder.evidence_aware_fitting':merger}):
            c,diag=propose_complete({'projects':[]},p,fit,{'canonical_requirements':[]},{},settings)
        self.assertTrue(c)
        self.assertEqual(quality(c[0]['projects'])[0],0)
        self.assertLessEqual(c[0]['layout_line_estimate_delta'],0)
        combo=next(x for x in c if x.get('b239b_method')=='combined_space_saving_edits')
        self.assertIn(INTEGRATION,combo['projects']['recommended_projects'][0]['draft_bullets'])
        self.assertIn('Scripted power-ups, environmental hazards, and high-score tracking.',combo['projects']['recommended_projects'][1]['draft_bullets'])

    def test_literal_fusion_reinvestment_in_production_proposals(self):
        from tailoring.b228h_candidate_search import propose_complete
        from tailoring.project_narrative_b239b import visible_literal_fusion_sources
        a = 'Developed REST APIs for request management and implemented schema validation.'
        b = 'Implemented REST endpoints for request management and added retry handling.'
        extra = 'Configured Prometheus monitoring for service availability.'
        r = named('Service', a, b)
        p = project(r)
        source = items(r, extra)
        source[-1]['metadata']['bullet_text'] = extra
        source[-1]['hits'] = [{'requirement_id': 'req_monitor', 'importance': 'core', 'proposed_label': 'direct', 'restores_base': False, 'reason': 'retrieval_signal'}]
        admission = {'skills': [], 'bullets': [{**i, 'current_project': r['title'], 'project': r['title']} for i in source], 'projects': []}
        fit = {'tailored_projects_used': p, 'tailored_skills_used': {'skill_lines': []}, 'project_header_layout_used': 'stacked'}
        settings = {'allow_bullet_fusion': True, 'adaptive_skills_mode': 'full_pool_optimized', 'max_bullets_per_project': 4}
        fake = ModuleType('tailoring.b228h_evidence_pool'); fake.screen_pool = lambda *a, control=None: (deepcopy(admission), {})
        carmod = ModuleType('resume_builder.car_retention'); carmod.evaluate_car_retention = car
        merger = ModuleType('resume_builder.evidence_aware_fitting'); merger.fuse_project_bullets = fixture_merge
        with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake, 'resume_builder.car_retention': carmod, 'resume_builder.evidence_aware_fitting': merger}):
            candidates, diagnostic = propose_complete({'projects': []}, p, fit, {'canonical_requirements': []}, {}, settings)
        single = next(c for c in candidates if c.get('b239b_method') == 'literal_shared_clause_fusion' and c['strategy'] == 'general_project_narrative')
        changed = single['projects']['recommended_projects'][0]
        self.assertEqual(visible_literal_fusion_sources(r, changed), (a, b))
        self.assertFalse(visible_literal_fusion_sources({**r, 'draft_bullets': [a]}, changed))
        self.assertFalse(visible_literal_fusion_sources(r, {**changed, 'draft_bullets': [*changed['draft_bullets'], b]}))
        combined = next(c for c in candidates if c['strategy'] == 'merge_and_reinvest' and c.get('b239b_method') == 'literal_shared_clause_fusion')
        self.assertEqual(combined['projects']['recommended_projects'][0]['draft_bullets'], [*changed['draft_bullets'], extra])
        self.assertNotIn('b234_consolidation', combined)
        counts = diagnostic['b35_literal_fusion_counts']
        for kind in ('standalone', 'reinvestment'):
            self.assertGreaterEqual(counts['shortlisted'][kind], 1)
            self.assertGreaterEqual(counts['constructed'][kind], counts['shortlisted'][kind])

    def test_historical_quality_requires_exact_docx_and_native_floors(self):
        from docx import Document
        with TemporaryDirectory() as tmp:
            def fit(name,texts):
                p=Path(tmp)/name;d=Document();d.add_paragraph('PROJECTS');d.add_paragraph('Example project')
                for text in texts:d.add_paragraph('• '+text)
                d.add_paragraph('SKILLS');d.add_paragraph('Tools: Kotlin');d.save(p)
                return {'docx_path':str(p),'page_count':1,'fit_one_page':True,'tailored_projects_used':project(row(*texts))},sha256(p.read_bytes()).hexdigest()
            old,h1=fit('old.docx',[ANDROID,INTEGRATION]);new,h2=fit('new.docx',[ANDROID,TEAM_A,TEAM_B])
            auth={'eligible':True,'base_docx_sha256':'base','jd_sha256':'jd','canonical_requirement_fingerprint':'scope','native_identity':{'scoring_version':'v'}}
            a={**auth,'candidate_docx_sha256':h1};b={**auth,'candidate_docx_sha256':h2}
            scores={'deterministic_alignment_score':36,'required_core_coverage_score':30,'preferred_coverage_score':55,'evidence_strength_score':69}
            cmp={'status':'equivalent'}
            self.assertIsNotNone(authenticated_quality(old,h1));self.assertIsNotNone(authenticated_quality(new,h2))
            self.assertTrue(prefer_historical_quality(old,new,a,b,cmp,scores,scores))
            self.assertFalse(prefer_historical_quality(old,new,a,b,{'status':'improved'},scores,scores))
            self.assertFalse(prefer_historical_quality(old,new,a,b,cmp,{**scores,'evidence_strength_score':68},scores))
            self.assertFalse(prefer_historical_quality(old,new,a,{**b,'jd_sha256':'other'},cmp,scores,scores))
            self.assertFalse(prefer_historical_quality(old,new,{**a,'candidate_docx_sha256':'bad'},b,cmp,scores,scores))
            self.assertFalse(prefer_historical_quality({**old,'page_count':2},new,a,b,cmp,scores,scores))

    def test_real_car_and_merger_for_recovered_query_detail(self):
        r=row(QLEAD,SETUP,SECURITY)
        c=propose(r,items(r,FEATURE))
        self.assertTrue(any(m=='trim_repeated_integration_context' for _,m,*_ in c))
        rich=next(x for x,m,*_ in c if m=='restore_specific_integration_detail')
        self.assertEqual(specific_integration_credit(project(rich)),1)
        self.assertIn('login, note submission, and ticket editing',rich['draft_bullets'][1])
        self.assertEqual(rich['draft_bullets'][2],SECURITY)

    def test_source_contracts_for_cumulative_and_historical_guards(self):
        root=Path(__file__).resolve().parents[1]
        c=(root/'tailoring/joint_gap_campaign_b228d5.py').read_text(encoding='utf8')
        m=(root/'database/phase9f_tailoring_execution_manager.py').read_text(encoding='utf8')
        self.assertIn('b239b1_known_overlap_regressed',c)
        self.assertIn('b239b1_cumulative_quality_frontiers',c)
        self.assertIn('b239b1_stale_overlap_candidates_skipped',c)
        # Historical protection authenticates and rechecks the exact fitted
        # artifact. It is independent of the warm-start approval compatibility
        # gate, which has a different policy contract.
        h=m.split('def _retain_compatible_verified_draft(',1)[1].split('def run_phase9f_normal_fit(',1)[0]
        self.assertIn('reasons = historical_draft_reasons(',h)
        self.assertIn('get_latest_tailoring_verification(',h)
        self.assertIn('read_only=True',h)
        self.assertNotIn('recorded_approval_matches(receipt, candidate)',h)
        self.assertIn('authenticate_final(',h)
        self.assertIn('snapshot_fingerprint=build_phase8_generation_snapshot_fingerprint(candidate)',h)
        self.assertIn('final_sha=digest',h)
        self.assertIn('base.get("selected_base_docx_sha256") != artifact["sha256"]',h)
        self.assertIn('audit_fit(fit)["status"] != "checked"',h)
        self.assertIn('authenticated_quality(',h)
        self.assertIn('compare_native_evidence(current_analysis, old_analysis)',h)
        self.assertIn('fresh, fresh_jd = old_verifier(candidate["fit_result"])',h)
        self.assertIn('fresh_decision.get("candidate_docx_sha256") != digest',h)
        self.assertIn('parity(old_analysis, fresh_analysis)["status"] != "matched"',h)
        self.assertIn('display.get("duplicates")',h)
        self.assertIn('display.get("category_observations")',h)
        self.assertIn('preserves_native_bonus(current_bonus, bonus(fresh, fit))',h)
        self.assertIn('reason = historical_preference(fresh_decision, current, fresh_analysis, current_analysis,',h)
        self.assertIn('compare_native_evidence(current_analysis, fresh_analysis)',h)
        self.assertLess(h.index('authenticate_final('),h.index('fresh, fresh_jd = old_verifier('))
        self.assertLess(h.index('fresh, fresh_jd = old_verifier('),h.index('reason = historical_preference('))
        self.assertLess(h.index('reason = historical_preference('),h.index('retained.append('))
        self.assertIn('_historical_native_page_matches(candidate["fit_result"], digest=digest, artifact=artifact)',h)
        self.assertIn('recorded_approval_matches(receipt, candidate)',m)
        self.assertIn('b239b1_warm_start_diagnostics',m)
