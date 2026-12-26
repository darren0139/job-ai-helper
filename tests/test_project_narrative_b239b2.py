"""Compact candidates are proposals, not scoring or approval authority."""
import unittest
from copy import deepcopy
from pathlib import Path
from tailoring.project_narrative_b239b import (
    propose, compact_engine_team, compact_integration_wording, specific_integration_credit,
    reintroduced, PROOF, quality)
from tailoring.optimizer_consolidation_b234 import compact_ci_wording, _proof_valid, consolidation_credit
from tailoring.optimizer_quality_b233 import compatible_search_policy_revision
from tests.test_project_narrative_b239b import (
    row, items, proposals, project, LEAD, CI_A, CI_B, ASSET, BROAD2, AUDIO)
from tests.test_project_narrative_b239b1 import QLEAD, SETUP, FEATURE, SECURITY

class CompactTests(unittest.TestCase):
    def test_ci_all_facts_and_proof(self):
        r=row(LEAD,CI_A)
        c,m,added,p=next(x for x in proposals(r,CI_B) if x[1]=='compact_ci_consolidation' and x[0]['draft_bullets'][1].startswith('Developed '))
        t=c['draft_bullets'][1]
        for fact in ('30-job corpus regression/audit tooling','automated unit tests','Windows/Ubuntu','scoring, taxonomy resolution, sessions, and UI workflows','dependency checks','compilation','full test suite','Streamlit startup health check'):
            self.assertIn(fact,t)
        self.assertTrue(_proof_valid(p,c['draft_bullets']))
        self.assertEqual(consolidation_credit(project(c)),1)
        self.assertFalse(_proof_valid({**p,'retained':t.replace('unit tests','integration tests')},[LEAD,t.replace('unit tests','integration tests')]))
        self.assertFalse(_proof_valid(p,[*c['draft_bullets'],CI_A]))
        self.assertEqual(set(c['bullet_evidence_priorities'][1]['supported_requirement_ids']),{'req_1','extra'})
        full=next(x[0]['draft_bullets'][1] for x in proposals(r,CI_B) if x[1]=='consolidate_unprinted_source_and_vary_verb')
        self.assertLess(len(t),len(full))
        self.assertEqual(r['draft_bullets'],[LEAD,CI_A])

    def test_compact_query_retains_features_lead_security(self):
        r=row(QLEAD,SETUP,SECURITY)
        c=next(x[0] for x in proposals(r,FEATURE) if x[1]=='compact_specific_integration_detail')
        self.assertEqual(c['draft_bullets'],[QLEAD,compact_integration_wording(QLEAD,SETUP,FEATURE),SECURITY])
        self.assertIn('login, note submission, and ticket editing',c['draft_bullets'][1])
        self.assertEqual(specific_integration_credit(project(c)),1)
        tampered=deepcopy(c);tampered['draft_bullets'].append(SETUP)
        self.assertTrue(reintroduced(project(tampered)))
        self.assertFalse(any(x[1].startswith('compact_') for x in proposals(r,FEATURE,car=False)))

    def test_broad_engine_source_and_matching_team(self):
        r=row(ASSET,BROAD2,AUDIO)
        r['bullet_evidence_priorities'][1].update(protect_during_fitting=False,protected_requirement_ids=[],unique_required_core_count=0)
        c=next(x[0] for x in proposals(r) if x[1]=='compact_engine_team_context')
        self.assertEqual(len(c['draft_bullets']),2)
        self.assertEqual(c['draft_bullets'][0],ASSET)
        self.assertIn('eight-person engine team',c['draft_bullets'][1])
        self.assertIn('proximity-based audio logic',c['draft_bullets'][1])
        self.assertGreater(quality(project(c)),quality(project(r)))
        self.assertFalse(compact_engine_team(BROAD2.replace('8-person','7-person'),ASSET,AUDIO))
        self.assertFalse(any(x[1]=='compact_engine_team_context' for x in proposals(r,sources=items(r)[1:])))
        self.assertFalse(any(x[1]=='compact_engine_team_context' for x in proposals(r,car=False)))
        r['bullet_evidence_priorities'][1]['protect_during_fitting']=True
        self.assertFalse(any(x[1]=='compact_engine_team_context' for x in proposals(r)))

    def test_compact_never_uses_live_only(self):
        r=row(LEAD,CI_A);p=items(r,CI_B);p[-1]['admission']='ineligible'
        self.assertFalse(any(x[1]=='compact_ci_consolidation' for x in proposals(r,sources=p)))
        self.assertIsNone(compact_ci_wording(CI_A,CI_B.replace('automated unit tests','manual reviews')))

    def test_whitelist_and_unknown_policies(self):
        prefix='b228d6-live-joint-v2+b228h-complete-pool-search-'
        new=prefix+'v10-b239b2';old=prefix+'v9-b239b1'
        self.assertTrue(compatible_search_policy_revision(old,new))
        self.assertFalse(compatible_search_policy_revision(old,old))
        self.assertFalse(compatible_search_policy_revision('unknown',new))
        self.assertFalse(compatible_search_policy_revision(old,None))

    def test_source_guards_and_search_version(self):
        root=Path(__file__).resolve().parents[1]
        manager=(root/'database/phase9f_tailoring_execution_manager.py').read_text(encoding='utf8')
        self.assertIn("reasons == ['fit_setting:joint_optimization_policy']",manager)
        self.assertIn('recorded_approval_matches(receipt, candidate)',manager)
        self.assertIn('verification, raw_jd = verify(previous)',manager)
        search=(root/'tailoring/b228h_candidate_search.py').read_text(encoding='utf8')
        self.assertIn('compact_narrative_space_reinvestment',search)
        # Version successors must be explicitly registered, not substring matches.
        from tailoring.b228h_candidate_search import VERSION
        prefix = 'b228d6-live-joint-v2+'
        baseline = prefix + 'b228h-complete-pool-search-v10-b239b2'
        active = prefix + VERSION
        self.assertTrue(active == baseline or compatible_search_policy_revision(baseline, active))
        self.assertFalse(compatible_search_policy_revision(baseline, prefix + 'unknown'))

    def test_real_compact_ci_and_query_preserve_prior_candidates(self):
        # Real CAR/merger are required on the user's complete checkout. If a
        # compact variant fails CAR, the existing rich alternative stays.
        a=propose(row(LEAD,CI_A),items(row(LEAD,CI_A),CI_B))
        self.assertTrue(any(x[1]=='consolidate_unprinted_source_and_vary_verb' for x in a))
        for c,m,_,p in a:
            if m=='compact_ci_consolidation':self.assertTrue(_proof_valid(p,c['draft_bullets']))
        r=row(QLEAD,SETUP,SECURITY);a=propose(r,items(r,FEATURE))
        self.assertTrue(any(x[1]=='restore_specific_integration_detail' for x in a))
        for c,m,*_ in a:
            if m=='compact_specific_integration_detail':self.assertEqual(specific_integration_credit(project(c)),1)

    def test_specific_feature_replaces_only_unprotected_setup(self):
        r=row(QLEAD,SETUP,SECURITY)
        r['bullet_evidence_priorities'][1].update(protect_during_fitting=False,protected_requirement_ids=[],unique_required_core_count=0)
        c=next(x[0] for x in proposals(r,FEATURE) if x[1]=='compact_specific_feature_replacement')
        self.assertEqual(c['draft_bullets'],[QLEAD,'Implemented login, note submission, and ticket editing for the help-desk frontend.',SECURITY])
        self.assertEqual(specific_integration_credit(project(c)),1)
        self.assertEqual(c['bullet_evidence_priorities'][1]['supported_requirement_ids'],['extra'])
        r['bullet_evidence_priorities'][1]['protect_during_fitting']=True
        self.assertFalse(any(x[1]=='compact_specific_feature_replacement' for x in proposals(r,FEATURE)))
